"""Freeze writes to an original prepared site, take its final backup, or reopen that same site."""

import hashlib
import json
import os
import time
import uuid
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from core.compose_bootstrap import Bootstrap
from judge.container_journal import private
from judge.container_service import LocalEngine
from scripts.compose_generation import CURRENT, load_generation
from scripts.compose_postgres_backup import (
    cluster_identity,
    copy_cluster,
    postgres_instance,
    prepared_installation,
    verify_backup,
)
from scripts.compose_readiness import public_health, worker_evidence
from scripts.compose_recovery_record import verify_location, write_record
from scripts.compose_site_services import SiteServices, command, fingerprint
from scripts.compose_upgrade_resources import UpgradeError, locked_directory
from scripts.deploy import atomic_json
from scripts.deploy_database import write_private_backup
from scripts.deploy_gpu_readiness import FRESH_SECONDS, STARTUP_SECONDS
from scripts.prepare_compose import publish, read_private
from scripts.release import cpu_startup_seconds, sha256

STOP_ORDER = ("gpu-worker", "worker", "tutor", "web")
START_ORDER = ("worker", "gpu-worker", "web", "tutor")
SOURCE_PHASES = {
    "planned",
    "draining",
    "stopping",
    "freezing",
    "copying",
    "frozen",
    "recovering",
    "resuming",
    "opening",
    "recovered",
}


class DockerBindingError(UpgradeError):
    """Only report which identity changed, never Docker output or installation data."""

    def __init__(self, *, engine_changed):
        reason = (
            "Docker engine changed. Check the original daemon and data directory."
            if engine_changed
            else "Docker socket changed. Verify your backups before restoring the site."
        )
        super().__init__(f"{reason} See docs/deployment/operations.md#compose-status.")


class SiteMaintenance:
    def __init__(self, state, locked, *, release_operation=False):
        self.state, self.locked = state, locked
        self.saved, raw, _ = prepared_installation(state)
        self.digest = hashlib.sha256(raw).hexdigest()
        self.engine = LocalEngine(self.saved["socket"])
        if self.engine.verify()["ID"] != self.saved["engine_id"]:
            raise DockerBindingError(engine_changed=True)
        if list(self.engine.identity) != self.saved["socket_identity"]:
            raise DockerBindingError(engine_changed=False)
        self.site = Bootstrap(self.saved["bootstrap"], state_directory=state / "bootstrap")
        self.path = state / "maintenance.json"
        self.record = None
        generation = "current"
        if self.path.exists() or self.path.is_symlink():
            self.record = json.loads(read_private(self.path))
            if type(self.record.get("schema")) is int and self.record["schema"] == 2:
                if not release_operation:
                    raise UpgradeError(
                        "A release transition is pending. Use its apply or recover command."
                    )
                operation = self.record["transition"]
                pointer = operation["source"]
                actual = self.current_pointer()
                if actual != pointer and not (
                    operation.get("decision") == "target" and actual == operation.get("target")
                ):
                    raise UpgradeError("The selected Compose release changed during maintenance.")
                generation = load_generation(state, self.saved, pointer) if pointer else None
        self.services = SiteServices(
            state,
            self.saved,
            self.engine,
            generation=generation,
            check_launcher=not (self.record and self.record["schema"] == 2),
        )
        if self.record is not None:
            if (
                type(self.record.get("schema")) is not int
                or self.record["schema"] not in (1, 2)
                or self.record.get("phase") not in SOURCE_PHASES
                or self.record.get("node") != self.services.node_identity
                or self.record["installation"] != self.digest
                or self.record["identity"] != locked()
            ):
                raise UpgradeError(
                    "The recorded maintenance belongs to another installation or lock."
                )
            self.output = Path(self.record["output"])
            self.check_output()

    def current_pointer(self):
        return (
            json.loads(read_private(self.state / CURRENT))
            if os.path.lexists(self.state / CURRENT)
            else None
        )

    def check_output(self):
        info = self.output.lstat()
        private(info, directory=True)
        if (
            self.output.resolve() != self.output
            or [info.st_dev, info.st_ino] != self.record["output_identity"]
        ):
            raise UpgradeError("The original maintenance output directory changed.")

    def save(self, phase=None):
        self.locked()
        self.check_output()
        if phase is not None:
            self.record["phase"] = phase
        atomic_json(self.path, self.record)

    def original(self, role):
        saved = self.record["services"][role]
        info = self.services.inspect(saved["id"])
        snap = self.services.snapshot(info)
        if snap["runtime"] != saved["runtime"]:
            raise UpgradeError("Original Compose service configuration changed during maintenance.")
        return info

    def inventory(self):
        found = self.services.inventory()
        if {r: i["Id"] for r, i in found.items()} != {
            r: v["id"] for r, v in self.record["services"].items()
        }:
            raise UpgradeError("Original Compose services were lost or replaced.")
        for role in found:
            self.original(role)
        return found

    def gate(self, action, *args, timeout=25):
        return self.web_gate(self.original("web"), action, *args, timeout=timeout)

    def web_gate(self, info, action, *args, timeout=25):
        if not info["State"]["Running"]:
            raise UpgradeError("Original Web service must be running for this admission command.")
        raw = command(
            self.engine,
            ["exec", info["Id"], "python", "manage.py", "judge_admission", action, *args],
            timeout,
        )
        return json.loads(raw)

    @contextmanager
    def database(self):
        endpoint = postgres_instance(self.engine, self.site.spec, self.services.generation)
        member = self.record and self.record["services"]["postgres"]
        started = self.record and self.record["starts"].get("postgres", {}).get("started")
        if member and (
            endpoint[0] != member["id"] or endpoint[1] != (started or member["started"])
        ):
            raise UpgradeError("The original PostgreSQL container or its startup changed.")
        db = self.site.database
        db.host, db.port = "127.0.0.1", endpoint[2]
        with self.site.state.locked(), db.operation_lock():
            cluster = cluster_identity(self.site)
            if self.record and cluster != self.record["system_identifier"]:
                raise UpgradeError("The original PostgreSQL cluster changed.")
            yield db, cluster, endpoint[0]
            if postgres_instance(self.engine, self.site.spec, self.services.generation) != endpoint:
                raise UpgradeError("The original PostgreSQL service changed during maintenance.")

    def begin(self, output, requested_token, *, gpu_switch=None):
        if self.record:
            if self.output != output or self.record["previous_pause"] != requested_token:
                raise UpgradeError(
                    "Continue the current maintenance with its original output and options."
                )
            return
        if (
            not output.is_absolute()
            or output.resolve() != output
            or output.is_relative_to(self.state)
        ):
            raise UpgradeError("Use a new absolute private output outside the installation.")
        found = self.services.inventory()
        if (
            not found["web"]["State"]["Running"]
            or found["bootstrap"]["State"]["Status"] != "exited"
            or found["bootstrap"]["State"]["ExitCode"] != 0
        ):
            raise UpgradeError(
                "Planned maintenance requires the initialized original site and Web service."
            )
        web_ports = found["web"]["NetworkSettings"]["Ports"].get("8000/tcp") or []
        if len(web_ports) != 1 or web_ports[0]["HostIp"] != self.saved["bind"]:
            raise UpgradeError("Could not identify the original Web endpoint.")
        with self.database() as (db, system_id, _):
            postgres_port = int(db.port)
            with db.connection(self.site.name) as c:
                row = c.execute("SELECT pause_token FROM core_queuelock WHERE id=1").fetchone()
            previous = str(row[0]) if row and row[0] else None
            if previous != requested_token:
                raise UpgradeError(
                    "The existing admission pause differs from the requested maintenance."
                )
        self.output = output
        output.mkdir(mode=0o700)
        st = output.stat()
        self.record = {
            "schema": 1,
            "id": str(uuid.uuid4()),
            "installation": self.digest,
            "identity": self.locked(),
            "node": self.services.node_identity,
            "output": str(output),
            "output_identity": [st.st_dev, st.st_ino],
            "phase": "planned",
            "system_identifier": system_id,
            "source_release": (self.services.generation or self.saved)["release_sha256"],
            "web_port": int(web_ports[0]["HostPort"]),
            "postgres_port": postgres_port,
            "previous_pause": previous,
            "token": previous or str(uuid.uuid4()),
            "services": {r: self.services.snapshot(v) for r, v in found.items()},
            "stops": [],
            "starts": {},
            "copies": [],
            "backup": None,
        }
        if gpu_switch is not None:
            self.record["gpu_switch"] = gpu_switch
        self.save()

    def stop_services(self):
        self.inventory()
        for role in STOP_ORDER:
            if role not in self.record["services"]:
                continue
            original = self.record["services"][role]
            info = self.original(role)
            current = info["State"]
            if (
                current["StartedAt"] != original["started"]
                or current["Restarting"]
                or current["Paused"]
            ):
                raise UpgradeError("Original service startup changed before shutdown.")
            if not current["Running"]:
                if original["running"] and role not in self.record["stops"]:
                    raise UpgradeError("Original service exited outside the recorded maintenance.")
                continue
            if not original["running"]:
                raise UpgradeError("A previously stopped service was started.")
            if role not in self.record["stops"]:
                self.record["stops"].append(role)
                self.save()
            command(self.engine, ["stop", "--time", "240", info["Id"]], 255)
            if self.original(role)["State"]["Status"] != "exited":
                raise UpgradeError("Original service shutdown was not confirmed.")

    def require_stopped(self):
        found = self.inventory()
        if any(
            i["State"]["Status"] not in {"created", "exited"}
            or i["State"]["StartedAt"] != self.record["services"][r]["started"]
            for r, i in found.items()
            if r != "postgres"
        ):
            raise UpgradeError("An application or worker is still running on the source.")

    def stop_database(self):
        if self.record["phase"] != "frozen":
            raise UpgradeError("The original database has not been frozen.")
        self.require_stopped()
        info = self.original("postgres")
        if info["State"]["StartedAt"] != self.record["services"]["postgres"]["started"]:
            raise UpgradeError("Original PostgreSQL was restarted outside maintenance.")
        if not info["State"]["Running"]:
            if "postgres" not in self.record["stops"] or info["State"]["Status"] != "exited":
                raise UpgradeError("Original PostgreSQL shutdown was not recorded.")
            return
        with self.services.device_guard(), self.database() as (db, _, _):
            db.freeze_gpu(self.site.name, self.record["token"])
            if fingerprint(db._signature(self.site.name)) != self.record["data_sha256"]:
                raise UpgradeError("The old database differs from the final snapshot.")
            if "postgres" not in self.record["stops"]:
                self.record["stops"].append("postgres")
                self.save()
        command(self.engine, ["stop", "--time", "90", info["Id"]], 105)
        if self.original("postgres")["State"]["Status"] != "exited":
            raise UpgradeError("The original PostgreSQL service did not exit.")

    def freeze(self, output, timeout, requested_token=None):
        if not 0 < timeout <= 3600:
            raise UpgradeError("Choose a drain timeout from 1 to 3600 seconds.")
        self.begin(output, requested_token)
        self.services.guard_launcher()
        phase = self.record["phase"]
        if phase in {"planned", "draining"}:
            self.save("draining")
            gate = self.gate(
                "drain",
                "--token",
                self.record["token"],
                "--timeout",
                str(timeout),
                timeout=timeout + 15,
            )
            if gate["token"] != self.record["token"] or any(
                gate[k] for k in ("queued", "running", "gpu_reserved")
            ):
                raise UpgradeError(
                    "The original admission queue or GPU reservations did not drain."
                )
            self.save("stopping")
        if self.record["phase"] == "stopping":
            self.stop_services()
            self.save("freezing")
        if self.record["phase"] not in {"freezing", "copying", "frozen"}:
            raise UpgradeError("An original recovery is already in progress.")
        with self.services.device_guard(), self.database() as (db, _, identifier):
            self.require_stopped()
            db.freeze_gpu(self.site.name, self.record["token"])
            signature = fingerprint(db._signature(self.site.name))
            if self.record.get("data_sha256", signature) != signature:
                raise UpgradeError("The frozen source data changed after the maintenance snapshot.")
            self.record["data_sha256"] = signature
            if not self.record["backup"]:
                path = self.output / ("source-" + uuid.uuid4().hex + ".tar")
                self.record["copies"].append(path.name)
                self.save("copying")
                write_private_backup(
                    path,
                    lambda target: copy_cluster(
                        self.engine, identifier, db.config, timeout, target
                    ),
                )
                db._require_frozen(self.site.name)
                self.require_stopped()
                copy = {"file": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}
            else:
                copy = self.record["backup"]
        verified = verify_backup(self.engine.path, Path(copy["file"]), copy["sha256"], timeout)
        if (verified["site"], verified["database"], verified["system_identifier"]) != (
            self.site.spec["site_id"],
            self.site.name,
            self.record["system_identifier"],
        ):
            raise UpgradeError("The final snapshot did not reopen as the original cluster.")
        with self.services.device_guard(), self.database() as (db, _, _):
            self.require_stopped()
            db.freeze_gpu(self.site.name, self.record["token"])
            if fingerprint(db._signature(self.site.name)) != self.record["data_sha256"]:
                raise UpgradeError(
                    "The original source changed while its final backup was created."
                )
        self.record["backup"] = copy
        self.save("frozen")
        atomic_json(
            self.output / "source.json",
            {
                "phase": "frozen",
                "operation": self.record["id"],
                "site": verified["site"],
                "database": verified["database"],
                "system_identifier": verified["system_identifier"],
                "source_release": self.record["source_release"],
                "data_sha256": self.record["data_sha256"],
                "backup": copy,
            },
        )
        return {
            "phase": "frozen",
            "operation": self.record["id"],
            "backup": copy,
            "site": verified["site"],
        }

    def start_original(self, role):
        member = self.record["services"][role]
        info = self.original(role)
        state = info["State"]
        attempt = self.record["starts"].get(role)
        if state["Running"]:
            if (not attempt and state["StartedAt"] != member["started"]) or (
                attempt and attempt.get("started") and state["StartedAt"] != attempt["started"]
            ):
                raise UpgradeError("Original service was restarted outside the recovery operation.")
            if attempt and not attempt.get("started"):
                if state["StartedAt"] == attempt["previous"]:
                    raise UpgradeError(
                        "Recovery did not observe a new startup after the original exit."
                    )
                attempt["started"] = state["StartedAt"]
                self.save()
            return
        if not member["running"] or role not in self.record["stops"]:
            raise UpgradeError("Recovery cannot adopt an unrecorded service shutdown.")
        if state["Status"] != "exited" or (
            attempt and attempt.get("started") and attempt["started"] != state["StartedAt"]
        ):
            raise UpgradeError("The recorded source startup or exit could not be confirmed.")
        with ExitStack() as guards:
            if role == "gpu-worker":
                guards.enter_context(self.services.device_guard())
                self.services.require_idle_device()
                db, _, _ = guards.enter_context(self.database())
                guards.enter_context(
                    db.gpu_configuration_guard([self.site.name], self.record["token"])
                )
            if attempt:
                self.record.setdefault("previous_starts", {}).setdefault(role, []).append(attempt)
            self.record["starts"][role] = {
                "previous": state["StartedAt"],
                "finished": state["FinishedAt"],
            }
            self.save()
        command(self.engine, ["start", member["id"]], 35)
        info = self.original(role)
        if not info["State"]["Running"] or info["State"]["StartedAt"] == state["StartedAt"]:
            raise UpgradeError("Original service restart was not confirmed.")
        self.record["starts"][role]["started"] = info["State"]["StartedAt"]
        self.save()

    def recovery_roles(self):
        members = self.record["services"]
        roles = [r for r in ("worker", "gpu-worker") if members.get(r, {}).get("running")]
        # A switch may start with the original GPU offline. A supplemental start
        # needs the same evidence as a worker we stopped during maintenance.
        attempt = self.record["starts"].get("gpu-worker")
        if "gpu-worker" not in roles and attempt is not None:
            if (
                attempt.get("source_gpu") is not True
                or not attempt.get("started")
                or attempt["started"] == attempt["previous"]
                or self.record.get("phase") != "opening"
            ):
                raise UpgradeError("Confirm the original GPU startup before resuming admission.")
            state = self.original("gpu-worker")["State"]
            if (
                state["StartedAt"] != attempt["started"]
                or not state["Running"]
                or state["Status"] != "running"
                or state["Paused"]
                or state["Restarting"]
            ):
                raise UpgradeError("The recorded GPU worker changed or exited during rollback.")
            roles.append("gpu-worker")
        return roles

    def require_ready(self):
        roles = self.recovery_roles()
        if not roles or not self.record["stops"]:
            return
        self.observe_workers(roles, self.original, self.record["token"], self.record["starts"])

    def observe_workers(self, roles, inspect, token, starts):
        # A running service that was never stopped gets only the regular heartbeat
        # window. A new startup keeps the deadline measured from its real start.
        observed = {}
        evidence = {}
        for r in roles:
            info = inspect(r)
            start = datetime.fromisoformat(info["State"]["StartedAt"].replace("Z", "+00:00"))
            observed[r] = (info["Id"], info["State"]["StartedAt"])
            if r in starts:
                budget = (
                    STARTUP_SECONDS
                    if r == "gpu-worker"
                    else cpu_startup_seconds(self.services.release)
                )
                elapsed = (datetime.now(UTC) - start).total_seconds()
                if elapsed < 0:
                    raise UpgradeError("Worker startup time is in the future.")
                deadline = max(0, budget - elapsed)
            else:
                deadline = FRESH_SECONDS
            end = time.monotonic() + deadline
            while True:
                info = inspect(r)
                if (
                    not info["State"]["Running"]
                    or (info["Id"], info["State"]["StartedAt"]) != observed[r]
                ):
                    raise UpgradeError(
                        "Original worker exited or restarted during readiness checks."
                    )
                with self.database() as (db, _, _):
                    evidence[r] = worker_evidence(self.services, r, info, db, self.site.name, token)
                if evidence[r]:
                    break
                if time.monotonic() >= end:
                    raise UpgradeError("Original worker has not regained readiness.")
                time.sleep(1)
        gate = self.web_gate(inspect("web"), "status")
        for r in roles:
            info = inspect(r)
            with self.database() as (db, _, _):
                confirmation = worker_evidence(self.services, r, info, db, self.site.name, token)
            if (
                not gate["gpu_worker_available" if r == "gpu-worker" else "worker_available"]
                or confirmation != evidence[r]
                or inspect(r)["State"]["StartedAt"] != observed[r][1]
                or (info["Id"], info["State"]["StartedAt"]) != observed[r]
            ):
                raise UpgradeError("Original worker startup changed at the end of recovery.")

    def resume_current(self, token):
        if self.record:
            raise UpgradeError("Finish the recorded maintenance before resuming the current site.")
        members = {r: self.services.snapshot(v) for r, v in self.services.inventory().items()}

        def inspect(role):
            original = members[role]
            value = self.services.inspect(original["id"])
            if self.services.snapshot(value) != original or not original["running"]:
                raise UpgradeError(
                    "A current Compose service stopped, changed or restarted during resume."
                )
            return value

        gate = self.web_gate(inspect("web"), "status")
        if gate["token"] != token:
            raise UpgradeError("The current site does not hold the requested admission pause.")
        roles = [r for r in ("worker", "gpu-worker") if r in members]
        inspect("postgres")
        self.observe_workers(roles, inspect, token, roles)
        inspect("postgres")
        status = self.web_gate(inspect("web"), "resume", "--token", token)
        return {
            "site": self.site.spec["site_id"],
            "admission": status["admission"],
            "health": public_health(inspect("web"), self.saved["bind"]),
        }

    def recover(self):
        if not self.record:
            return {"phase": "idle", "site": self.site.spec["site_id"]}
        if self.record.get("transition") and self.record["transition"].get("decision") != "source":
            raise UpgradeError("The release decision does not authorize source recovery.")
        self.services.guard_launcher()
        self.inventory()
        previous_phase = self.record["phase"]
        if previous_phase not in {"recovering", "resuming", "opening", "recovered"}:
            self.record["recover_from"] = previous_phase
            self.save("recovering")
        if self.record["phase"] == "recovering":
            if "postgres" in self.record["stops"]:
                self.start_original("postgres")
                wait_postgres(self.engine, self.original("postgres")["Id"])
            with self.database() as (db, _, _):
                with db._connect("postgres") as c:
                    access = {
                        c.execute(
                            "SELECT has_database_privilege(%s,%s,'CONNECT')", (user, self.site.name)
                        ).fetchone()[0]
                        for user in db.roles.values()
                    }
            if access == {False}:
                with self.services.device_guard(), self.database() as (db, _, _):
                    self.require_stopped()
                    db.freeze_gpu(self.site.name, self.record["token"])
                    db.thaw(self.site.name)
            elif access != {True}:
                raise UpgradeError("Original database CONNECT privileges are inconsistent.")
            self.save("resuming")
        if self.record["phase"] == "resuming":
            for role in START_ORDER:
                if self.record["services"].get(role, {}).get("running"):
                    self.start_original(role)
            gate = self.gate("status")
            if gate["token"] == self.record["token"]:
                self.require_ready()
            elif self.record["recover_from"] not in {"planned", "draining"} or self.record["stops"]:
                raise UpgradeError("The original admission pause changed before reopening.")
            self.save("opening")
        if self.record["phase"] == "opening":
            gate = self.gate("status")
            if gate["token"] == self.record["token"]:
                self.require_ready()
                if not self.record["previous_pause"]:
                    gate = self.gate("resume", "--token", self.record["token"])
            elif gate["token"] != self.record["previous_pause"]:
                if (
                    self.record["recover_from"] not in {"planned", "draining"}
                    or self.record["stops"]
                ):
                    raise UpgradeError("Another admission pause appeared during recovery.")
            self.record["recovered_admission"] = gate["admission"]
            self.record["recovered_health"] = public_health(
                self.original("web"), self.saved["bind"]
            )
            recovered_roles = self.recovery_roles()
            for key, service in (("evaluation", "worker"), ("gpu_evaluation", "gpu-worker")):
                if (
                    gate["admission"] == "open"
                    and service in recovered_roles
                    and self.record["recovered_health"].get(key) != "available"
                ):
                    raise UpgradeError(
                        "The recovered Web endpoint has not regained evaluation readiness."
                    )
            self.save("recovered")
        raw = read_private(self.path)
        publish(self.output / "source-recovery.json", raw)
        self.locked()
        if read_private(self.path) != raw:
            raise UpgradeError("The original maintenance record changed during completion.")
        self.path.unlink()
        fd = os.open(self.state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return {
            "phase": "recovered",
            "site": self.site.spec["site_id"],
            "release": self.record["source_release"],
            "admission": self.record["recovered_admission"],
            "health": self.record["recovered_health"],
        }


def wait_postgres(engine, identifier):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if (
            engine.run(
                "exec", identifier, "pg_isready", "-q", "-h", "127.0.0.1", check=False
            ).returncode
            == 0
        ):
            return
        time.sleep(0.3)
    raise UpgradeError("The recorded PostgreSQL container did not become ready.")


def maintenance(options):
    with locked_directory(options.state, lock_name="prepare.lock") as locked:
        site = SiteMaintenance(
            options.state,
            locked,
            release_operation=options.action in {"apply", "recover", "switch-gpu"},
        )
        if options.action == "switch-gpu":
            from scripts.compose_gpu_selection import switch_gpu

            return switch_gpu(site, options)
        if site.record and site.record.get("gpu_switch") and options.action != "recover":
            raise UpgradeError("Continue the pending GPU switch or recover the original operation.")
        if options.action == "apply" or (site.record and site.record["schema"] == 2):
            from scripts.compose_site_release import ComposeRelease

            op = ComposeRelease(site)
            return op.apply(options) if options.action == "apply" else op.recover()
        if options.action == "resume":
            return site.resume_current(options.token)
        if options.action == "freeze":
            path = getattr(options, "recovery_record", None)
            if path is not None:
                verify_location(path)
                if path.is_relative_to(options.state) or path == options.output / "source.json":
                    raise UpgradeError(
                        "Keep the recovery record outside the original installation and source report."
                    )
            result = site.freeze(options.output, options.timeout, options.paused_token)
            if path is not None:
                record = site.record
                result["recovery_record"] = write_record(
                    path,
                    site.saved,
                    record["source_release"],
                    {
                        **record["backup"],
                        "site": site.site.spec["site_id"],
                        "database": site.site.name,
                        "system_identifier": record["system_identifier"],
                    },
                    data_sha256=record["data_sha256"],
                )
            return result
        return site.recover()
