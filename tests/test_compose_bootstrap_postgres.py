"""Real PostgreSQL bootstrap/retry and least privileges; no Compose or GPU proof.

The owned regression container supplies the TCP endpoint. Only that transport
address is adapted; commands, full migrations, content and journal use real SQL.
"""

import copy
import json
import multiprocessing
import os
import secrets
import select
import signal
import uuid
from types import SimpleNamespace

import pytest
from django.conf import settings
from psycopg import sql

from core.compose_bootstrap import Bootstrap, configuration_digest
from core.compose_bootstrap_state import initialize
from core.compose_lessons import on_ready_site
from core.content import digest, load_catalog
from scripts.compose_upgrade_database import PASSWORDS, rotate_database
from scripts.deploy_database import DeploymentDatabase, DeploymentDatabaseError
from tests.test_deploy_database_postgres import owned_pg as owned_pg

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def installation(owned_pg, monkeypatch, tmp_path, request):
    original = owned_pg.database
    name = owned_pg.new_name()
    config = dict(original.config, container=f"px-{original.instance}-postgres")
    spec = {
        "schema": 1,
        "instance": original.instance,
        "site_id": original.site_id,
        "generation": name[-12:],
        "source_id": "a" * 64,
        "release_sha256": "b" * 64,
        "initial_content": getattr(request, "param", True),
        "database": config,
        "application_secret": "private-bootstrap-test-secret-" + uuid.uuid4().hex,
        "wasi_sha256": "c" * 64,
    }
    database = DeploymentDatabase.for_compose_bootstrap(config)
    database.host, database.port = original.host, original.port
    url = database.url
    monkeypatch.setattr(
        database,
        "url",
        lambda name, role: url(name, role).replace(
            "@" + config["container"] + ":5432/", f"@127.0.0.1:{original.port}/"
        ),
    )
    directory = tmp_path / "bootstrap-state"
    initialize(directory, configuration_digest(spec))
    bootstrap = Bootstrap(spec, database, state_directory=directory)
    try:
        yield SimpleNamespace(
            spec=spec,
            database=database,
            bootstrap=bootstrap,
            name=name,
            runtime=lambda role: owned_pg.runtime(name, role),
            directory=directory,
        )
    finally:
        with original._connect("postgres") as connection:
            marker = connection.execute(
                "SELECT obj_description(oid,'pg_namespace') FROM pg_namespace WHERE nspname=%s",
                (bootstrap.schema,),
            ).fetchone()
            if marker is not None:
                assert marker == (bootstrap.marker,)
                connection.execute(
                    sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(bootstrap.schema))
                )


def private_user(item):
    with item.runtime("web") as connection:
        return connection.execute(
            "INSERT INTO auth_user (username,password,first_name,last_name,email,is_staff,"
            "is_active,is_superuser,date_joined) VALUES ('bootstrap-private-user','!',"
            "'private name','','',false,true,false,now()) RETURNING id"
        ).fetchone()[0]


def test_interrupted_rotation_rolls_back_both_passwords_and_bootstrap(installation, monkeypatch):
    item = installation
    item.bootstrap.run()
    user = private_user(item)
    db = item.database
    credentials = {k: secrets.token_urlsafe(48) for k in (*PASSWORDS, "application_secret")}
    check = db._require_operation_lock
    checks = []

    def interrupted():
        check()
        checks.append(True)
        if len(checks) == 2:
            raise RuntimeError("before commit")

    def verifiers():
        with db._connect("postgres") as connection:
            return dict(
                connection.execute(
                    "SELECT rolname, rolpassword FROM pg_authid WHERE rolname = ANY(%s)",
                    ([*db.roles.values(), db.config["owner_user"]],),
                ).fetchall()
            )

    before = verifiers()
    assert len(before) == 3
    with db.operation_lock():
        with monkeypatch.context() as patch:
            patch.setattr(db, "_require_operation_lock", interrupted)
            with pytest.raises(RuntimeError, match="before commit"):
                rotate_database(item.bootstrap, credentials)
        assert item.bootstrap.journal() == ("ready", len(item.bootstrap.commands()))
        assert verifiers() == before
        db._verify_permissions(item.name, connected=True)
    with item.runtime("web") as connection:
        assert connection.execute("SELECT id FROM auth_user WHERE id=%s", (user,)).fetchone() == (
            user,
        )


def reviewed_problem_digests():
    base = json.loads((settings.CONTENT_ROOT / "starter.json").read_text())
    expected = {problem["id"]: digest(problem) for problem in base["problems"]}
    expected.update(
        {
            "cuda-vector-add": "b3173d705a215b8c3f76ddc8f375e614e7cd3657bff9e09c235971734247f4ce",
            "cuda-matrix-product": "2cc626a9ef1cb1077c6ffbbd5207c775a356b2c231084bfbd496aecec876e7d3",
            "numpy-scaled-dot-product-attention": "233ab1e1ba686ae8d9366210e0460165d01c4c95411533b566d7030481d1d296",
            "observing-nights": "cfaa4fe1b944d3b0b7d4bbb8048dc2c402242fe304c9ab02ba7f5ad988339393",
            "supply-routes": "0724986f911b4ac4eaae0b609f6025fd29ece86956dddeac3539b5225e4f12a4",
            "telescope-windows": "f4d471dacc5f0f71bddde59ecf782abfe93da86e7e63b4b5ccc3a697c727940c",
            "relu-layer": "6d4536926ccf9ff5c3844cda6a94c61826ef50f103b91bd56519bf9c4960ae5c",
            "two-layer-prediction": "44dd815cbb44da8f6dbd075189fcd8bf36998d3f75b5a04b0cdb43001acf6f17",
            "minibatch-update": "2c842668647849b1e4f6f96ad9648796c7e001071dc17818341026fd1d7cd6a0",
            "diphoton-mass": "2e728154a35045aa4cfe9607e3afa180ab36d6102ac05c5192ee3de9ce69f2c2",
            "mass-histogram": "100ab21c942c8544775706ec6c7c2a81771e97ec39158e25e8a3f8e592630199",
            "sideband-yield": "77bb9baee2acdab7f07ededfbc7629d211f1c1a186ac082c34b2c7174cd3764e",
            "causal-attention": "0516a2e90f77b41bf88b281b2f43a7af5b5e1753e731c6a0a718dd4d8395d31b",
            "token-layer-norm": "9a56f6253946c175577869bd0c0550621cdf79985f51721c5b73b94e5f2fef4b",
            "decoder-block": "92a57a2dab109f18f3822b6ba5f03ed9c33154e0b4a4b35a92fab61a9d3ac746",
            "cached-decoder-step": "5da9164b76e9e3d99e6c32f6dd4a423bfd71722ef8a359e0a9b3603204da22f3",
            "stage-files": "4dd8ff47846fb634df49260b670085f700400c3f43c791ebc5887322b560f1b2",
            "file-status": "3db18201d16af6bf9847b9139b490e5bd31c89e511502666b817aec5cf19f5ec",
            "merge-snapshots": "b62738bf5f1dafebaa7a5b8ba9083912c555906a165c3e7baa69d3198d11c617",
            "note-route": "8fd2f1ed9b9e5fae571d32390bad967a55b2cf8697379dfa435341c2b2bca461",
            "read-note": "489dff4e77447a82f8f135591cddacd27766ed0a6cb8fdad388cee0549378b2a",
            "conditional-save": "a27aace4609da0b7d255293e9000dc98612c8e4023c1271d449b47133972451a",
            "translate-pages": "6d5a129cf60cd20c9f2a2b324689182abb466e04a26b7df09675c4288e33b1e3",
            "trace-page-faults": "17112e67312f34df6afcd6202666c3f11258ba560aaeba0cb76cbb9806ad23c7",
            "action-return": "5c881bc86838ea1980b08ac71853773215bce2256e9c208e0f4daab083a6289d",
            "policy-value": "529610abc40a0568c732e52918429f3ddd045896cfd2036a555ca67fc36340f7",
            "rover-planner": "6a0536ddbbe1586662a5fa9c4023eb76272be0f7774cd526cb8e71d079e4ff8a",
            "pixel-patch": "fee148272492c998944a6954b90493031e20eaa36dcb8145c6b8377a5e6071e4",
            "kernel-scan": "c90c74f67f6b5cf191c19024be49b8934e0fa3351f2cc6795914a27dc82835f9",
            "pool-switches": "d376b8405f94ea2ed5a7d23a8097b8006ac4cb2e8a9861994d9a0e99146c13f5",
            "edge-landmarks": "16ea4f98d4b6b549e95174fdb4cbb247b107765a9905686bc8a1ffeb3118a6bb",
            "writeback-pager": "c6e6c6b5a6592c6dfa1b52e15881d0a0e347dfa6d5d474e36de2a69048198cff",
            "note-service": "c8010f07cbe03a98405af7b708e4374916c826e883986368c35abbb7d94a2dc2",
            "replay-repository": "642b91873622cec5381917bdfe1541f45c78f6384780b1986d20160beb1ad2fd",
        }
    )
    return expected


def test_default_catalog_matches_the_bootstrap_expectations():
    # Catch a stale list in the regular suite, even without a PostgreSQL container.
    catalog = load_catalog()
    assert {p["id"]: digest(p) for p in catalog["problems"]} == reviewed_problem_digests()


def assert_reviewed_problems(connection):
    rows = connection.execute(
        "SELECT p.id, v.digest FROM core_problem p JOIN core_problemversion v "
        "ON v.id=p.current_id WHERE p.published"
    ).fetchall()
    assert dict(rows) == reviewed_problem_digests()
    expected = reviewed_problem_digests()
    for project, stages in {
        "mini-transformer": [
            ("attention", "causal-attention"),
            ("normalization", "token-layer-norm"),
            ("block", "decoder-block"),
            ("increment", "cached-decoder-step"),
        ],
        "http-notes": [
            ("route", "note-route"),
            ("read", "read-note"),
            ("guard", "conditional-save"),
            ("serve", "note-service"),
        ],
        "mini-git": [
            ("stage", "stage-files"),
            ("status", "file-status"),
            ("merge", "merge-snapshots"),
            ("replay", "replay-repository"),
        ],
    }.items():
        pins = connection.execute(
            "SELECT s.key, v.problem_id, v.digest FROM projects_project p "
            "JOIN projects_projectstage s ON s.revision_id=p.current_id "
            "JOIN core_problemversion v ON v.id=s.problem_version_id "
            "WHERE p.published AND p.id=%s ORDER BY s.position",
            (project,),
        ).fetchall()
        assert pins == [(key, slug, expected[slug]) for key, slug in stages]


def test_real_new_database_full_content_permissions_and_same_version_reopen(installation):
    item = installation
    assert item.bootstrap.run() == {"initialized": True, "database": item.name}
    with item.runtime("web") as connection:
        assert_reviewed_problems(connection)
        assert connection.execute("SELECT count(*) FROM core_gpudevice").fetchone() == (0,)
    user = private_user(item)
    assert item.bootstrap.run() == {"initialized": False, "database": item.name}
    with item.runtime("web") as connection:
        assert connection.execute(
            "SELECT first_name FROM auth_user WHERE id=%s", (user,)
        ).fetchone() == ("private name",)
    with item.database.operation_lock():
        item.database._verify_permissions(item.name, connected=True)
        assert item.bootstrap.journal() == ("ready", 4)


@pytest.mark.parametrize("installation", [False], indirect=True)
def test_initial_catalog_requires_explicit_selection(installation):
    item = installation
    item.bootstrap.run()
    with item.runtime("web") as connection:
        assert connection.execute("SELECT count(*) FROM core_problem").fetchone() == (0,)


@pytest.mark.parametrize("installation", [False], indirect=True)
def test_ready_site_can_extend_a_custom_catalog_without_reinitializing(installation):
    item = installation
    site = item.bootstrap
    selected = ["observatory", "first-regression-2027"]
    with pytest.raises(DeploymentDatabaseError):
        on_ready_site(site, selected, apply=True)
    site.run()
    user = private_user(item)
    site.manage(("content_import", str(settings.CONTENT_ROOT / "starter.json")))
    preview = on_ready_site(site, selected)
    assert len(preview["observatory"]["nodes"]["add"]) == 8
    with item.runtime("web") as connection:
        assert connection.execute("SELECT count(*) FROM core_problem").fetchone() == (26,)
    assert on_ready_site(site, selected, apply=True) == dict(preview, mode="apply")
    assert not on_ready_site(site, selected, apply=True)["observatory"]["problems"]["add"]
    assert not site.run()["initialized"]
    with item.runtime("web") as connection:
        assert connection.execute("SELECT count(*) FROM core_problem").fetchone() == (29,)
        assert connection.execute("SELECT count(*) FROM challenges_challengetask").fetchone() == (
            3,
        )
        assert connection.execute(
            "SELECT first_name FROM auth_user WHERE id=%s", (user,)
        ).fetchone() == ("private name",)
    with item.database.operation_lock():
        assert site.journal() == ("ready", 1)
        item.database._verify_permissions(item.name, connected=True)


@pytest.mark.parametrize(
    "command", ["migrate", "content_import", "project_import", "challenge_import"]
)
def test_lost_initialization_acknowledgement_resumes_original_closed_database(
    installation, monkeypatch, command
):
    item = installation
    manage = item.bootstrap.manage

    def interrupted(arguments):
        manage(arguments)
        if arguments[0] == command:
            raise RuntimeError("Injected response loss after actual command completion")

    monkeypatch.setattr(item.bootstrap, "manage", interrupted)
    with pytest.raises(RuntimeError, match="Injected response loss"):
        item.bootstrap.run()
    with item.database.operation_lock():
        item.database._require_frozen(item.name)
    monkeypatch.setattr(item.bootstrap, "manage", manage)
    item.bootstrap.run()
    with item.runtime("web") as connection:
        assert_reviewed_problems(connection)


def test_lost_final_acknowledgement_keeps_live_connections_and_new_writes(
    installation, monkeypatch
):
    item = installation
    save = item.bootstrap.save

    def lost_ack(phase, completed):
        if phase == "ready":
            raise RuntimeError("Injected acknowledgement loss after grants")
        return save(phase, completed)

    monkeypatch.setattr(item.bootstrap, "save", lost_ack)
    with pytest.raises(RuntimeError, match="after grants"):
        item.bootstrap.run()
    user = private_user(item)
    monkeypatch.setattr(item.bootstrap, "save", save)
    with item.runtime("web") as connection:
        pid = connection.execute("SELECT pg_backend_pid()").fetchone()[0]
        item.bootstrap.run()
        assert connection.execute("SELECT pg_backend_pid()").fetchone() == (pid,)
        assert connection.execute(
            "SELECT first_name FROM auth_user WHERE id=%s", (user,)
        ).fetchone() == ("private name",)


@pytest.mark.parametrize("field", ["source_id", "release_sha256", "generation", "initial_content"])
def test_new_version_or_changed_configuration_cannot_migrate_existing_installation(
    installation, field, monkeypatch
):
    item = installation
    item.bootstrap.run()
    changed = copy.deepcopy(item.spec)
    changed[field] = (
        not changed[field] if type(changed[field]) is bool else "d" * len(changed[field])
    )
    other = Bootstrap(changed, item.database, state_directory=item.directory)
    monkeypatch.setattr(
        other, "manage", lambda _: pytest.fail("Changed configuration reached migration")
    )
    with pytest.raises(DeploymentDatabaseError, match="configuration"):
        other.run()
    item.database._verify_permissions(item.name, connected=True)


def test_completed_installation_never_recreates_a_missing_database(installation):
    item = installation
    item.bootstrap.run()
    with item.database._connect("postgres", autocommit=True) as connection:
        connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(item.name)))
    with pytest.raises(DeploymentDatabaseError, match="missing"):
        item.bootstrap.run()
    assert not item.database.owned_exists(item.name)


@pytest.mark.parametrize("remove_application_database", [False, True])
def test_missing_postgres_metadata_cannot_turn_bound_installation_into_new_site(
    installation, remove_application_database
):
    item = installation
    item.bootstrap.run()
    with item.database._connect("postgres", autocommit=True) as connection:
        connection.execute(
            sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(item.bootstrap.schema))
        )
        if remove_application_database:
            connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(item.name)))
    with pytest.raises(DeploymentDatabaseError, match="metadata is missing"):
        item.bootstrap.run()
    assert item.database.owned_exists(item.name) is not remove_application_database
    with item.database._connect("postgres") as connection:
        assert (
            connection.execute(
                "SELECT 1 FROM pg_namespace WHERE nspname=%s", (item.bootstrap.schema,)
            ).fetchone()
            is None
        )


@pytest.mark.parametrize("checkpoint", ["migration-complete", "grants-complete"])
def test_actual_bootstrap_process_kill_resumes_original_database(installation, checkpoint):
    item = installation
    receiving, sending = os.pipe()

    def child():
        os.close(receiving)

        def pause():
            os.write(sending, b"original-bootstrap-checkpoint")
            os.kill(os.getpid(), signal.SIGSTOP)
            raise AssertionError("Paused original child must be killed, never resumed")

        if checkpoint == "migration-complete":
            manage = item.bootstrap.manage

            def interrupted(arguments):
                manage(arguments)
                if arguments[0] == "migrate":
                    pause()

            item.bootstrap.manage = interrupted
        else:
            save = item.bootstrap.save

            def interrupted(phase, completed):
                if phase == "ready":
                    pause()
                return save(phase, completed)

            item.bootstrap.save = interrupted
        item.bootstrap.run()

    process = multiprocessing.get_context("fork").Process(target=child)
    process.start()
    os.close(sending)
    try:
        assert select.select([receiving], [], [], 45)[0], "Original bootstrap missed its checkpoint"
        assert os.read(receiving, 128) == b"original-bootstrap-checkpoint"
        assert process.is_alive()
        user = private_user(item) if checkpoint == "grants-complete" else None
        # This unreaped child belongs to this Process object; its PID cannot be reused.
        process.kill()
        process.join(10)
        assert process.exitcode == -signal.SIGKILL
        item.bootstrap.run()
        with item.runtime("web") as connection:
            assert_reviewed_problems(connection)
            if user is not None:
                assert connection.execute(
                    "SELECT first_name FROM auth_user WHERE id=%s", (user,)
                ).fetchone() == ("private name",)
    finally:
        os.close(receiving)
        if process.is_alive():
            process.kill()
            process.join(10)


def test_existing_owned_database_without_bootstrap_record_is_not_adopted(installation):
    item = installation
    with item.database.operation_lock():
        item.database.ensure_roles()
        item.database.create(item.name)
    with pytest.raises(DeploymentDatabaseError, match="no bootstrap journal"):
        item.bootstrap.run()
    with item.database._connect("postgres") as connection:
        assert (
            connection.execute(
                "SELECT 1 FROM pg_namespace WHERE nspname=%s", (item.bootstrap.schema,)
            ).fetchone()
            is None
        )
