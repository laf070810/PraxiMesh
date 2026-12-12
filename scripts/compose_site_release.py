"""Switch a prepared installation to an independently migrated PostgreSQL volume."""

import hashlib
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from judge.container_journal import private
from judge.gpu_device_lock import DeviceLock
from scripts.compose_generation import (
    CURRENT,
    generation_directory,
    generation_model,
    load_generation,
    model_bytes,
)
from scripts.compose_gpu_selection import idle_observer, lock_identity, selection_uuid
from scripts.compose_postgres_backup import (
    cluster_identity,
    postgres_instance,
    recovery_volume,
    verify_backup,
)
from scripts.compose_readiness import public_health
from scripts.compose_site_maintenance import wait_postgres
from scripts.compose_site_services import SiteServices, command, replace_private
from scripts.compose_upgrade_resources import UpgradeError, UpgradeResources, locked_directory
from scripts.deploy import atomic_json
from scripts.deploy_gpu_oom import observe_daemon, validate_daemon
from scripts.prepare_compose import (
    compose_command,
    frozen_release,
    gpu_worker_settings,
    publish,
    read_private,
    sources,
)
from scripts.release import sha256
from scripts.upgrade_compose import release_pair, stage


class ComposeRelease:
    def __init__(self, source):
        self.source = source
        self.engine, self.saved, self.state = source.engine, source.saved, source.state
        self.op = source.record.get("transition") if source.record else None
        self.target = None

    def begin(self, options):
        if self.op:
            if (
                str(options.release),
                options.sha256,
                str(options.output),
                options.paused_token,
            ) != (
                self.op["release"],
                self.op["sha256"],
                str(self.source.output),
                self.source.record["previous_pause"],
            ):
                raise UpgradeError(
                    "Continue the original release operation using its recorded options."
                )
            return
        previous, target = release_pair(
            self.saved, options.release, options.sha256, self.source.services.generation
        )
        frozen_release(options.release, options.sha256)
        if self.saved["gpu"] and (
            "gpu" not in target or target["gpu"]["management"] != previous["gpu"]["management"]
        ):
            raise UpgradeError("The target release requires a different physical GPU installation.")
        switching = self.source.record and self.source.record.get("gpu_switch")
        if (
            not switching
            and (self.source.services.generation or self.saved)["release_sha256"] == options.sha256
        ):
            raise UpgradeError("The target is already the current release.")
        self.source.freeze(options.output, options.timeout, options.paused_token)
        if "web_port" not in self.source.record:
            raise UpgradeError(
                "Recover the earlier source-only operation before applying a release."
            )
        self.op = {
            "source": self.source.current_pointer(),
            "release": str(options.release),
            "sha256": options.sha256,
            "id": str(uuid.uuid4()),
            "decision": None,
            "target": None,
            "stages": [],
            "copies": [],
            "members": {},
            "starts": {},
            "stops": [],
            "evidence": {},
            "round": str(uuid.uuid4()),
        }
        self.source.record.update(schema=2, transition=self.op)
        self.source.save()

    def migrated_archive(self, timeout):
        original = self.source.record["backup"]
        if self.op.get("archive"):
            archive = self.op["archive"]
            if sha256(Path(archive["backup"])) != archive["sha256"]:
                raise UpgradeError("The verified candidate archive changed.")
            return archive
        if self.op["stages"]:
            old = self.source.output / self.op["stages"][-1]
            receipt = old / "result.json"
            if receipt.exists():
                report = json.loads(read_private(receipt))
                if (
                    report["source_backup"],
                    report["source_release"],
                    report["target_release"],
                    report["site"],
                    report["backup"],
                ) != (
                    original["sha256"],
                    self.source.record["source_release"],
                    self.op["sha256"],
                    self.source.site.spec["site_id"],
                    str(old / "cluster.tar"),
                ) or sha256(old / "cluster.tar") != report["sha256"]:
                    raise UpgradeError("The recorded migration receipt changed.")
                self.op["archive"] = report
                self.source.save()
                return report
            if (old / "resources.json").exists():
                with locked_directory(old) as locked:
                    UpgradeResources(old, locked).cleanup()
        name = "migration-" + uuid.uuid4().hex
        self.op["stages"].append(name)
        self.source.save()
        report = stage(
            SimpleNamespace(
                state=self.state,
                output=self.source.output / name,
                backup=Path(original["file"]),
                backup_sha256=original["sha256"],
                release=Path(self.op["release"]),
                sha256=self.op["sha256"],
                docker_socket=str(self.engine.path),
                timeout=timeout,
            ),
            expected_data_sha256=self.source.record["data_sha256"],
        )
        self.op["archive"] = report
        self.source.save()
        return report

    def held_volume(self, timeout):
        if self.op.get("postgres"):
            pg = self.op["postgres"]
            volume, status = recovery_volume(self.engine, pg["container"], pg["name"])
            if (
                volume != pg["volume"]
                or status["StartedAt"] != pg["started"]
                or status["Status"] != "exited"
                or status["ExitCode"] != 0
            ):
                raise UpgradeError("The candidate volume holder changed.")
            return pg
        if self.op["copies"]:
            previous = self.op["copies"][-1]
            if previous.get("container"):
                users = (
                    self.engine.run(
                        "ps", "-aq", "--no-trunc", "--filter", "volume=" + previous["volume"]
                    )
                    .stdout.decode()
                    .split()
                )
                if users:
                    volume, status = recovery_volume(
                        self.engine, previous["container"], previous["name"]
                    )
                    if (
                        users != [previous["container"]]
                        or volume != previous["volume"]
                        or status["Status"] not in {"created", "exited"}
                    ):
                        raise UpgradeError("An interrupted recovery copy is still in use.")
                    self.engine.run("container", "rm", "--volumes", previous["container"])
            elif (
                self.engine.run("container", "inspect", previous["name"], check=False).returncode
                == 0
            ):
                raise UpgradeError("An interrupted volume creation lacks a confirmed container ID.")

        def remember(name, identifier, volume):
            if identifier is None:
                self.op["copies"].append({"name": name})
            else:
                record = self.op["copies"][-1]
                if record != {"name": name}:
                    raise UpgradeError("The candidate volume creation intent changed.")
                record.update(container=identifier, volume=volume)
            self.source.save()

        archive = self.op["archive"]
        restored = verify_backup(
            self.engine.path,
            Path(archive["backup"]),
            archive["sha256"],
            timeout,
            keep_copy=True,
            observe_copy=remember,
        )
        if (restored["site"], restored["system_identifier"], restored["database"]) != (
            self.source.site.spec["site_id"],
            self.source.record["system_identifier"],
            self.source.site.name,
        ):
            raise UpgradeError("The candidate volume is not a copy of the original installation.")
        pg = self.op["copies"][-1].copy()
        _, status = recovery_volume(self.engine, pg["container"], pg["name"])
        pg.update(started=status["StartedAt"], pgdata=restored["pgdata"])
        self.op["postgres"] = pg
        self.source.save()
        return pg

    def tutor_image(self, release, directory):
        source = self.source.services
        old_image = source.inspect(self.source.record["services"]["tutor"]["id"])["Image"]
        recipe = (
            "deploy/tutor.Dockerfile",
            "scripts/build_compose_tutor.py",
            "scripts/compose_tutor.py",
            "scripts/fetch_verified.py",
        )
        if all(
            release["source_files"][name] == source.release["source_files"][name] for name in recipe
        ):
            return old_image
        # Build the verified target recipe using its pinned base and model, without
        # giving the build any installation credentials, GPU, or database mounts.
        image = (
            command(
                self.engine,
                [
                    "build",
                    "--quiet",
                    "--file",
                    str(directory / "source/deploy/tutor.Dockerfile"),
                    str(directory / "source"),
                ],
                1800,
            )
            .decode()
            .strip()
        )
        if not image.startswith("sha256:") or len(image) != 71:
            raise UpgradeError("Could not identify the tutor built from the target release.")
        return image

    def selected_binding(self):
        return self.source.record.get("gpu_switch") or (self.source.services.generation or {}).get(
            "gpu_binding"
        )

    @contextmanager
    def target_guard(self, release):
        binding = self.source.record.get("gpu_switch")
        if not binding:
            yield
            return
        device = selection_uuid(binding)
        if (
            device == self.source.services.saved["gpu"]
            or lock_identity(self.state, device) != binding["lock"]
        ):
            raise UpgradeError("The requested GPU lock or selection changed.")
        with DeviceLock(self.state / "gpu/locks", device) as guard:
            if idle_observer(device, release) != binding["observer"]:
                raise UpgradeError("The selected GPU changed before candidate preparation.")
            yield
            guard.assert_held()

    def prepare_target(self, timeout):
        if not self.op["target"]:
            archive = self.migrated_archive(timeout)
            pg = self.held_volume(timeout)
            release, contents = frozen_release(Path(self.op["release"]), self.op["sha256"])
            directory = generation_directory(self.state, self.op["id"])
            directory.parent.mkdir(mode=0o700, exist_ok=True)
            private(directory.parent.lstat(), directory=True)
            directory.mkdir(mode=0o700, exist_ok=True)
            private(directory.lstat(), directory=True)
            if directory.resolve() != directory:
                raise UpgradeError("The candidate generation directory changed.")
            sources(directory / "source", contents, existing=False)
            tutor = self.tutor_image(release, directory) if self.saved["ai"] else None
            st = directory.stat()
            data = {
                "schema": 1,
                "id": self.op["id"],
                "project": "px-"
                + self.saved["bootstrap"]["instance"]
                + "-g"
                + uuid.UUID(self.op["id"]).hex[:12],
                "release": self.op["release"],
                "release_sha256": self.op["sha256"],
                "installation_sha256": self.source.digest,
                "site": self.source.site.spec["site_id"],
                "directory_identity": [st.st_dev, st.st_ino],
                "web_port": self.source.record["web_port"],
                "postgres_port": self.source.record["postgres_port"],
                "postgres": pg,
                "tutor_image": tutor,
                "archive_sha256": archive["sha256"],
                "source_operation": self.source.record["id"],
            }
            with (
                self.source.services.device_guard(),
                self.target_guard(release),
                self.source.database() as (db, _, _),
            ):
                self.source.require_stopped()
                db.freeze_gpu(self.source.site.name, self.source.record["token"])
                if self.saved["gpu"]:
                    source = self.source.services
                    selected = self.selected_binding()
                    effective = self.saved
                    if selected:
                        data["gpu_binding"] = selected
                        effective = self.saved | {"gpu": selection_uuid(selected)}
                        original = json.loads(source.mounts)
                        mounts = original | {"device_observer": selected["observer"]}
                        publish(directory / "mounts.json", model_bytes(mounts))
                    publish(
                        directory / "worker.json",
                        model_bytes(gpu_worker_settings(effective, release)),
                    )
                model = model_bytes(
                    generation_model(
                        self.source.services.base_model, self.saved, release, data, directory
                    )
                )
                publish(directory / "compose.json", model)
                data["model_sha256"] = hashlib.sha256(model).hexdigest()
                publish(directory / "generation.json", model_bytes(data))
            pointer = {
                "schema": 1,
                "id": data["id"],
                "sha256": sha256(directory / "generation.json"),
            }
            publish(directory / "pointer.json", model_bytes(pointer))
            self.op["target"] = pointer
            self.source.save()
        self.load_target()

    def load_target(self):
        data = load_generation(self.state, self.saved, self.op["target"])
        if data.get("gpu_binding") != self.selected_binding():
            raise UpgradeError("The GPU selected for the candidate changed.")
        self.target = SiteServices(
            self.state, self.saved, self.engine, generation=data, check_launcher=False
        )
        return self.target

    def project_members(self):
        return (
            self.engine.run(
                "ps",
                "-aq",
                "--no-trunc",
                "--filter",
                "label=com.docker.compose.project=" + self.target.project,
            )
            .stdout.decode()
            .split()
        )

    def create_members(self):
        if not self.op["members"]:
            if self.project_members():
                raise UpgradeError(
                    "A candidate container exists without a confirmed creation identity."
                )
            self.op["creating"] = True
            self.op["oom"] = observe_daemon(self.engine)
            self.source.save()
            args = compose_command(
                self.saved, self.state, project=self.target.project, model=self.target.model_file
            )
            command(
                self.engine,
                [
                    *args[args.index("compose") :],
                    "create",
                    "--no-build",
                    "--pull",
                    "never",
                    "--no-recreate",
                ],
                150,
            )
            found = self.target.inventory()
            if any(i["State"]["Status"] != "created" for i in found.values()):
                raise UpgradeError("A candidate service already started during its creation.")
            self.op["members"] = {r: self.target.snapshot(i) for r, i in found.items()}
            self.source.save()
        self.inventory()

    def inventory(self):
        found = self.target.inventory()
        if set(found) != set(self.op["members"]):
            raise UpgradeError("The candidate project gained or lost a service.")
        for role, info in found.items():
            self.member(role, info)
        return found

    def member(self, role, info=None):
        record = self.op["members"][role]
        value = self.target.inspect(record["id"]) if info is None else info
        runtime = value
        if value["State"]["Status"] != "created":
            daemon = self.op.get("oom")
            if daemon is None:
                raise UpgradeError(
                    "Missing original Docker peer observation for the candidate startup."
                )
            validate_daemon(daemon)
            host = value["HostConfig"]
            if (
                "OomKillDisable" not in host
                or host["OomKillDisable"] is not None
                and host["OomKillDisable"] is not False
                or type(host.get("OomScoreAdj")) is not int
                or host["OomScoreAdj"] != max(0, daemon["oom_score_adj"])
            ):
                raise UpgradeError("The candidate effective OOM settings changed.")
            runtime = value | {"HostConfig": host | {"OomKillDisable": False, "OomScoreAdj": 0}}
            if role == "tutor":
                # Docker replaces the initial short-ID hostname with the network
                # peer's hostname when this service joins the original Web namespace.
                web = self.member("web")
                if (
                    self.target.model["services"][role].get("network_mode") != "service:web"
                    or host["NetworkMode"] != "container:" + web["Id"]
                    or value["Config"]["Hostname"] != web["Config"]["Hostname"]
                ):
                    raise UpgradeError("The tutor did not inherit its recorded Web network peer.")
                runtime = runtime | {"Config": value["Config"] | {"Hostname": value["Id"][:12]}}
        if (
            value["Id"] != record["id"]
            or self.target.snapshot(runtime)["runtime"] != record["runtime"]
        ):
            raise UpgradeError(
                "The recorded candidate container or its runtime configuration changed."
            )
        return value

    @contextmanager
    def database(self):
        site = self.source.site
        endpoint = postgres_instance(self.engine, site.spec, self.target.generation)
        pg = self.member("postgres")
        if endpoint != (
            pg["Id"],
            self.op["starts"]["postgres"].get("started"),
            self.target.generation["postgres_port"],
        ):
            raise UpgradeError("The selected candidate PostgreSQL startup or endpoint changed.")
        db = site.database
        db.host, db.port = "127.0.0.1", endpoint[2]
        with site.state.locked(), db.operation_lock():
            if cluster_identity(site) != self.source.record["system_identifier"]:
                raise UpgradeError("The selected candidate cluster changed.")
            yield db
            if postgres_instance(self.engine, site.spec, self.target.generation) != endpoint:
                raise UpgradeError("The candidate PostgreSQL service changed during observation.")

    def start(self, role):
        info = self.member(role)
        state = info["State"]
        record = self.op["starts"].get(role)
        if record:
            if (not record.get("started") and state["StartedAt"] != record["previous"]) or state[
                "StartedAt"
            ] == record.get("started"):
                if (
                    state["Running"]
                    or role == "bootstrap"
                    and state["Status"] == "exited"
                    and state["ExitCode"] == 0
                ):
                    if not record.get("started"):
                        record["started"] = state["StartedAt"]
                        self.source.save()
                    return info
                raise UpgradeError(
                    "The recorded candidate service exited. Its original database and tasks are retained."
                )
            if record.get("started"):
                raise UpgradeError(
                    "The candidate service was restarted outside the release operation."
                )
        elif state["Status"] != "created":
            raise UpgradeError(
                "A candidate service was already started outside the release operation."
            )
        if observe_daemon(self.engine) != self.op["oom"]:
            raise UpgradeError("The original Docker peer or OOM default changed before startup.")
        if role == "gpu-worker":
            with (
                self.target.device_guard(),
                self.database() as db,
                db.gpu_configuration_guard([self.source.site.name], self.source.record["token"]),
            ):
                self.target.require_idle_device()
        self.op["starts"][role] = {"previous": state["StartedAt"]}
        self.source.save()
        command(self.engine, ["start", info["Id"]], 45)
        current = self.member(role)
        if current["State"]["StartedAt"] == state["StartedAt"]:
            raise UpgradeError("The candidate service start was not observed.")
        self.op["starts"][role]["started"] = current["State"]["StartedAt"]
        self.source.save()
        return current

    def original_offline(self):
        self.source.require_stopped()
        pg = self.source.original("postgres")["State"]
        if (
            "postgres" not in self.source.record["stops"]
            or pg["Status"] != "exited"
            or pg["StartedAt"] != self.source.record["services"]["postgres"]["started"]
        ):
            raise UpgradeError("The source PostgreSQL service is no longer frozen and stopped.")

    def start_workers(self):
        self.original_offline()
        self.start("postgres")
        wait_postgres(self.engine, self.member("postgres")["Id"])
        if not self.op.get("invalidated"):
            with self.database() as db:
                with db.gpu_configuration_guard(
                    [self.source.site.name], self.source.record["token"]
                ):
                    pass
                db.invalidate_health(self.source.site.name)
            self.op["invalidated"] = True
            self.source.save()
        init = self.start("bootstrap")
        code = command(self.engine, ["wait", init["Id"]], 100).strip()
        if code != b"0" or self.member("bootstrap")["State"]["ExitCode"] != 0:
            raise UpgradeError(
                "The frozen target application could not reopen the migrated database."
            )
        for role in ("worker", "gpu-worker"):
            if role in self.op["members"]:
                if role == "gpu-worker" and role in self.op["starts"]:
                    from scripts.compose_candidate_recovery import resume_failed_check

                    resume_failed_check(self)
                self.start(role)

    def apply(self, options):
        if (
            self.op is None
            and self.source.record is None
            and self.source.services.generation
            and self.source.services.generation["release_sha256"] == options.sha256
        ):
            output = options.output
            if not output.is_absolute() or output.resolve() != output:
                raise UpgradeError("Use the original completed release output.")
            info = output.lstat()
            private(info, directory=True)
            record = json.loads(read_private(output / "release.json"))
            previous = record.get("transition", {})
            if (
                record.get("schema") != 2
                or record.get("identity") != self.source.locked()
                or record.get("installation") != self.source.digest
                or record.get("output") != str(output)
                or record.get("output_identity") != [info.st_dev, info.st_ino]
                or record.get("previous_pause") != options.paused_token
                or previous.get("decision") != "target"
                or previous.get("target") != self.source.current_pointer()
                or previous.get("release") != str(options.release)
                or previous.get("sha256") != options.sha256
                or previous.get("result", {}).get("operation") != record.get("id")
            ):
                raise UpgradeError("This is not the completed operation for the current release.")
            return previous["result"]
        self.begin(options)
        if self.op["decision"] == "source":
            raise UpgradeError("Source recovery has already been selected.")
        if self.op["decision"] == "target":
            self.load_target()
            return self.expose()
        self.prepare_target(options.timeout)
        self.source.stop_database()
        self.create_members()
        self.start_workers()
        from scripts.compose_site_checks import CandidateChecks

        checks = CandidateChecks(self)
        checks.verify()
        self.original_offline()
        self.inventory()
        checks.confirm()
        self.op["decision"] = "target"
        self.source.save()
        return self.expose()

    def expose(self):
        self.original_offline()
        self.inventory()
        pointer = self.source.current_pointer()
        if pointer == self.op["source"]:
            atomic_json(self.state / CURRENT, self.op["target"])
        elif pointer != self.op["target"]:
            raise UpgradeError("The selected target generation changed.")
        # Never expose the original database after this durable decision.
        launcher = self.state / "compose.sh"
        current = read_private(launcher)
        if current not in self.source.services.launchers | self.target.launchers:
            raise UpgradeError("The installation launcher changed during the release.")
        if current != self.target.guarded:
            replace_private(launcher, current, self.target.guarded)
        self.start("web")
        if self.saved["ai"]:
            self.start("tutor")
        web = self.member("web")
        deadline = time.monotonic() + 90
        while True:
            try:
                health = public_health(web, self.saved["bind"])
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise UpgradeError("The selected Web endpoint has not opened.") from None
                time.sleep(0.4)
        if self.saved["ai"]:
            deadline = time.monotonic() + 150
            while self.member("tutor")["State"].get("Health", {}).get("Status") != "healthy":
                if time.monotonic() >= deadline:
                    raise UpgradeError("The selected tutor has not regained readiness.")
                time.sleep(1)

        def gate(*args):
            return json.loads(
                command(
                    self.engine,
                    ["exec", web["Id"], "python", "manage.py", "judge_admission", *args],
                    25,
                )
            )

        gate_status = gate("status")
        previous = self.source.record["previous_pause"]
        if gate_status["token"] == self.source.record["token"]:
            from scripts.compose_site_checks import CandidateChecks

            CandidateChecks(self).confirm()
            if not previous:
                self.op["resuming"] = True
                self.source.save()
                gate_status = gate("resume", "--token", self.source.record["token"])
        elif not self.op.get("resuming") and not self.op.get("result"):
            raise UpgradeError("The selected release has a different admission pause.")
        health = public_health(self.member("web"), self.saved["bind"])
        if gate_status["admission"] == "open" and (
            health.get("evaluation") != "available"
            or self.saved["gpu"]
            and health.get("gpu_evaluation") != "available"
        ):
            raise UpgradeError("The selected release has not published assessment readiness.")
        result = {
            "phase": "active",
            "operation": self.source.record["id"],
            "site": self.source.site.spec["site_id"],
            "release": self.op["sha256"],
            "project": self.target.project,
            "port": self.target.generation["web_port"],
            "health": health,
            "admission": gate_status["admission"],
        }
        receipt = self.source.output / "release.json"
        if os.path.lexists(receipt):
            if (
                read_private(receipt) != read_private(self.source.path)
                or self.op.get("result", {}).get("phase") != "active"
            ):
                raise UpgradeError(
                    "The completed release receipt differs from its original operation."
                )
            result = self.op["result"]
        else:
            self.op["result"] = result
            self.source.save()
            publish(receipt, read_private(self.source.path))
        self.source.locked()
        self.source.path.unlink()
        fd = os.open(self.state, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return result

    def recover(self):
        if "gpu_recovery" in self.op:
            raise UpgradeError("Continue the original apply to complete GPU reservation recovery.")
        if self.op["decision"] == "target":
            self.load_target()
            return self.expose()
        if self.op["decision"] is None:
            # Selecting the source is irreversible. Preserve the apply path
            # while its original candidate still has physical work to settle.
            if "gpu-worker" in self.op.get("evidence", {}) and not self.op.get("gpu_cleanup"):
                self.load_target()
                with self.database() as db:
                    snapshot = db.gpu_worker_snapshot(
                        self.source.site.name, self.source.record["token"], self.target.saved["gpu"]
                    )
                    if snapshot["reservations"] or snapshot["pending"]:
                        raise UpgradeError(
                            "Candidate GPU work remains. Continue the original apply before rollback."
                        )
            self.op["decision"] = "source"
            self.source.save()
        if self.op["decision"] != "source":
            raise UpgradeError("Unknown release recovery direction.")
        if self.op["target"]:
            self.load_target()
            if not self.op["members"] and self.project_members():
                self.require_unstarted_project()
            if self.op["members"]:
                self.stop_candidate()
        return self.source.recover()

    def require_unstarted_project(self):
        # An interrupted Compose create may have left only part of the new
        # project. Never adopt or remove those objects. Source recovery can
        # proceed if no candidate start was requested or ever occurred.
        if not self.op.get("creating") or self.op["starts"]:
            raise UpgradeError("The incomplete candidate has unconfirmed startup history.")
        identifiers = set(self.project_members())
        for identifier in identifiers:
            state = self.target.inspect(identifier)["State"]
            if (
                state["Status"] != "created"
                or state["StartedAt"] != "0001-01-01T00:00:00Z"
                or state["Running"]
            ):
                raise UpgradeError("A candidate with an unconfirmed creation identity was started.")
        keeper = self.target.generation["postgres"]
        volume, status = recovery_volume(self.engine, keeper["container"], keeper["name"])
        users = set(
            self.engine.run("ps", "-aq", "--no-trunc", "--filter", "volume=" + volume)
            .stdout.decode()
            .split()
        )
        if (
            volume != keeper["volume"]
            or status["Status"] != "exited"
            or status["ExitCode"] != 0
            or status["StartedAt"] != keeper["started"]
            or not users <= (identifiers | {keeper["container"]})
            or set(self.project_members()) != identifiers
        ):
            raise UpgradeError("The interrupted candidate database volume is in use.")
        self.op["unstarted_project"] = sorted(identifiers)
        self.source.save()

    def stop_candidate(self):
        from scripts.compose_site_checks import CandidateChecks

        self.inventory()
        for role in ("web", "tutor"):
            if role in self.op["members"] and self.member(role)["State"]["Status"] != "created":
                raise UpgradeError("A candidate Web or tutor started before the exposure decision.")
        CandidateChecks(self).close_helpers()
        for role, attempt in list(self.op["starts"].items()):
            state = self.member(role)["State"]
            if not attempt.get("started") and state["StartedAt"] != attempt["previous"]:
                if state["Running"] or (
                    role == "bootstrap" and state["Status"] == "exited" and state["ExitCode"] == 0
                ):
                    self.start(role)
                else:
                    raise UpgradeError(
                        "A candidate service exited before its startup was acknowledged."
                    )
        if "postgres" in self.op["starts"] and self.member("postgres")["State"]["Running"]:
            with (
                self.database() as db,
                db.gpu_configuration_guard([self.source.site.name], self.source.record["token"]),
            ):
                pass
        for role in ("gpu-worker", "worker", "bootstrap", "postgres"):
            if role not in self.op["members"]:
                continue
            info = self.member(role)
            if info["State"]["Running"]:
                started = self.op["starts"].get(role)
                if not started or started.get("started") != info["State"]["StartedAt"]:
                    raise UpgradeError("Candidate shutdown cannot adopt an unconfirmed startup.")
                if role == "postgres":
                    with self.target.device_guard(), self.database() as db:
                        db.freeze_gpu(self.source.site.name, self.source.record["token"])
                if role not in self.op["stops"]:
                    self.op["stops"].append(role)
                    self.source.save()
                command(self.engine, ["stop", "--time", "240", info["Id"]], 255)
            if self.member(role)["State"]["Status"] not in {"created", "exited"}:
                raise UpgradeError("The candidate service did not stop.")
        with self.target.device_guard():
            self.inventory()
