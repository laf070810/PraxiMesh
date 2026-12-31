import copy
import json
import os
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.core.management import call_command
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import override

from core import queue
from core.content import (
    ContentError,
    compose_package,
    digest,
    public_execution,
    public_problem,
    validate_package,
)
from core.models import Problem, WorkerHealth
from core.result_evidence import InvalidResult, is_formal_evidence, safe_result, verified_metrics
from judge.evaluator import evaluate
from judge.numpy_arrays import feedback, public_diagnostic, validate_cases
from judge.numpy_wasi import EVALUATOR, PROFILE
from judge.sandbox import SandboxUnavailable
from judge.wasi import WasiSandbox
from localization.presentation import localized_public_cases

ROOT = Path(__file__).resolve().parents[1]
SLUG = "numpy-scaled-dot-product-attention"


@pytest.fixture(scope="module")
def exercise():
    return json.loads((ROOT / "content/candidates/numpy-attention.json").read_text())["problems"][0]


@pytest.mark.parametrize(
    "value", [[], [1.0, 2.0], [[1.0], [2.0, 3.0]], [[True]], [[float("inf")]], [[1] * 129]]
)
def test_numerical_content_requires_finite_nonempty_rectangular_matrices(exercise, value):
    tested = copy.deepcopy(exercise)
    tested["tests"][0]["args"][0] = value
    with pytest.raises(ValueError):
        validate_cases(tested)


def test_public_diagnostics_distinguish_shape_numeric_error_and_scalar():
    expected = [[1, 2], [3, 4]]
    assert public_diagnostic([[1, 2], [4, 4]], expected) == {
        "expected_shape": [2, 2],
        "returned_shape": [2, 2],
        "max_abs_error": 1.0,
    }
    assert public_diagnostic([1, 2], expected)["returned_shape"] == [2]
    assert public_diagnostic(4, expected)["returned_shape"] == []
    assert public_diagnostic([[1], [2, 3]], expected)["returned_shape"] is None


@pytest.mark.parametrize(
    "actual,zh,en",
    [
        ([[1], [2, 3]], "逐行检查", "row by row"),
        (4, "需要二维矩阵", "single value"),
        ([1, 2], "一维数组", "one-dimensional"),
        ([[[1]], [[2]]], "多套一层", "extra list"),
        ([[1, 2]], "正好对调", "reversed"),
        ([[1, 2], [3, 4]], "每行应有 1 个元素，实际有 2 个", "returned width is 2"),
        ([[1], [2], [3]], "应有 2 行，实际有 3 行", "returned height is 3"),
        ([[1, 2, 3]], "行数和列数都不同", "Both counts differ"),
        ([[False], [True]], "有限的数", "finite number"),
        ([[800], [900]], "手算一个元素", "one entry by hand"),
    ],
)
def test_feedback_uses_only_verified_public_shapes(exercise, actual, zh, en):
    version = SimpleNamespace(data=exercise)
    first = exercise["tests"][0]
    row = {
        "name": first["name"],
        "verdict": "wrong_answer",
        "numerical": public_diagnostic(actual, first["expected"]),
        "matrix_hint": "PRIVATE LABEL",
    }
    result = {
        "verdict": "wrong_answer",
        "passed": 0,
        "total": len(exercise["tests"]),
        "elapsed_ms": 1,
        "public_cases": [row],
    }
    safe = feedback(version, result, "submit")
    problem = public_problem(version)
    for language, message in [("zh-hans", zh), ("en", en)]:
        with override(language):
            (case,) = localized_public_cases(version, safe, problem)
            html = render_to_string("numpy_feedback.html", {"case": case})
            assert message in html and "PRIVATE" not in html
    row["name"] = next(t["name"] for t in exercise["tests"] if not t["public"])
    with pytest.raises(ValueError):
        feedback(version, result, "submit")


@pytest.mark.django_db
def test_default_catalog_direct_filters_translations_and_hidden_cases(client, exercise):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    version = Problem.objects.get(pk=SLUG).current
    assert version.digest == digest(exercise)
    response = client.get(
        "/practice/",
        {
            "domain": "deep-learning",
            "topic": "attention-mechanisms",
            "concept": "scaled-dot-product-attention",
            "language": "python",
            "library": "numpy",
        },
        HTTP_ACCEPT_LANGUAGE="en",
    )
    assert [r["id"] for r in response.context["page"]] == [SLUG]
    assert b"Scaled dot-product attention with NumPy" in response.content
    data = client.get("/api/v1/problems/" + SLUG + "/").json()
    assert len(data["public_tests"]) == 2 and data["formal_result"] is False
    assert all(case["public"] for case in public_execution(version)["tests"])
    assert all(
        v["name"] not in str(data) for v in exercise["tests"] if not v["public"]
    ) and exercise["reference"] not in str(data)
    base = compose_package(
        settings.CONTENT_ROOT / "starter.json",
        [settings.CONTENT_ROOT / "candidates/numpy-attention.json"],
    )
    wrong = copy.deepcopy(base)
    wrong["problems"][-1]["language"] = "javascript"
    with pytest.raises(ContentError):
        validate_package(wrong)


@pytest.mark.django_db
def test_only_a_fresh_matching_numerical_worker_can_admit_or_claim(settings, user, client):
    settings.JUDGE_BACKEND = "wasi"
    settings.JUDGE_ENABLED = True
    call_command("content_import")
    p = Problem.objects.get(pk=SLUG).current
    cpu = Problem.objects.get(pk="sum-positive").current
    fp = queue.configured_fingerprint()
    state = WorkerHealth.objects.create(
        id="test-wasi", ready=True, fingerprint=fp, checked_at=timezone.now()
    )
    assert queue.available(cpu) and not queue.available(p)
    assert client.get(f"/problems/{cpu.problem_id}/readiness/").json()["available"]
    assert not client.get(f"/problems/{p.problem_id}/readiness/").json()["available"]
    with pytest.raises(queue.AdmissionError):
        queue.enqueue(user, p, "def solve(): pass", "submit")
    state.numpy_ready = True
    state.checked_at = timezone.now() - timedelta(minutes=2)
    state.save()
    assert not queue.available(p)
    state.checked_at = timezone.now()
    state.fingerprint = "0" * 64
    state.save()
    assert not queue.available(p)
    state.fingerprint = fp
    state.save()
    assert client.get(f"/problems/{p.problem_id}/readiness/").json()["available"]
    job = queue.enqueue(user, p, "def solve(): pass", "submit")
    assert queue.claim(fp, numpy_ready=False) is None
    assert queue.claim(fp, numpy_ready=True).pk == job.pk


def test_numerical_bundle_publication_never_replaces_an_existing_directory(tmp_path):
    from scripts.build_numpy_wasi import publish_directory

    source = tmp_path / "built"
    source.mkdir()
    (source / "manifest.json").write_text("first")
    existing = tmp_path / "existing"
    existing.mkdir()
    with pytest.raises(FileExistsError):
        publish_directory(source, existing)
    assert not list(existing.iterdir()) and (source / "manifest.json").is_file()
    output = tmp_path / "new"
    publish_directory(source, output)
    assert (output / "manifest.json").read_text() == "first" and not source.exists()


def test_nfs_publication_links_manifest_last_and_preserves_concurrent_files(tmp_path, monkeypatch):
    from scripts.build_numpy_wasi import publish_with_links

    source, output = tmp_path / "built", tmp_path / "published"
    library = source / "numpy" / "library"
    library.parent.mkdir(parents=True)
    library.write_bytes(b"verified library")
    (source / "manifest.json").write_text("verified manifest")
    real_link = os.link

    def introduce_conflict(src, dst):
        if src == library:
            dst.write_bytes(b"another file")
        real_link(src, dst)

    monkeypatch.setattr(os, "link", introduce_conflict)
    with pytest.raises(FileExistsError):
        publish_with_links(source, output)
    assert (output / "numpy/library").read_bytes() == b"another file"
    assert not (output / "manifest.json").exists() and library.is_file()
    with pytest.raises(FileExistsError):
        publish_with_links(source, output)

    clean = tmp_path / "fresh"

    def check_order(src, dst):
        assert not (clean / "manifest.json").exists()
        if src.name == "manifest.json":
            assert (clean / "numpy/library").samefile(library)
        real_link(src, dst)

    monkeypatch.setattr(os, "link", check_order)
    publish_with_links(source, clean)
    assert not source.exists()
    assert (clean / "manifest.json").read_text() == "verified manifest"


def test_legacy_bundle_does_not_dispatch_numerical_code(tmp_path, monkeypatch):
    sandbox = WasiSandbox(tmp_path, "a" * 64)
    monkeypatch.setattr(sandbox, "verify_bundle", lambda **kwargs: {"format": 3})
    with pytest.raises(SandboxUnavailable, match="does not contain NumPy"):
        sandbox.execute_numpy("def solve(): return 1", "solve", [])


def test_redact_diagnostics_and_require_the_numerical_environment(exercise):
    from hashlib import sha256

    checked = timezone.now()
    bundle = "a" * 64
    policy = "b" * 64
    version = SimpleNamespace(data=exercise)
    result = {
        "verdict": "accepted",
        "passed": 7,
        "total": 7,
        "elapsed_ms": 10,
        "public_cases": [
            {
                "name": c["name"],
                "verdict": "accepted",
                "label": "old",
                "numerical": public_diagnostic(c["expected"], c["expected"])
                | {"private": "secret"},
            }
            for c in exercise["tests"]
            if c["public"]
        ],
        "private": "secret",
    }
    job = SimpleNamespace(
        mode="submit",
        status="finished",
        started_at=checked,
        finished_at=checked,
        execution_started_at=checked,
        budget_state="consumed",
        budget_policy="cpu-invocations-v1",
        budget_units=7,
        version=version,
        verdict="accepted",
        result=result,
        evaluation_fingerprint=sha256(f"wasi:{bundle}:{policy}".encode()).hexdigest(),
        environment={
            "policy": "wasi-functions-v2",
            "policy_digest": policy,
            "bundle": bundle,
            "python": "3.14.9",
            "quickjs": "2026-06-04",
            "wasmtime": "50.0.1",
            "languages": ["python", "javascript"],
            "language": "python",
            "evaluator": EVALUATOR,
            "numpy": PROFILE,
            "evaluators": [EVALUATOR],
        },
    )
    assert is_formal_evidence(job) and "secret" not in str(safe_result(job))
    with pytest.raises(InvalidResult):
        verified_metrics(job)
    job.environment.pop("numpy")
    assert not is_formal_evidence(job)
    result["public_cases"][0]["name"] = "hidden"
    assert safe_result(job) == {}


@pytest.mark.sandbox
def test_real_numpy_references_and_targeted_wrong_programs(exercise):
    if os.environ.get("RUN_SANDBOX_TESTS") != "1":
        pytest.skip("Requires a verified WASI bundle")
    sandbox = WasiSandbox(settings.JUDGE_WASI_BUNDLE, settings.JUDGE_WASI_SHA256)
    if "numpy" not in sandbox.preflight():
        pytest.skip("This functions bundle has no numerical profile")
    variants = json.loads((ROOT / "tests/numpy_incorrect_solutions.json").read_text())[SLUG]
    for src, mode, verdict in [
        (exercise["reference"], "run", "accepted"),
        (exercise["reference"], "submit", "accepted"),
        *(
            (v["source"], "submit", "runtime_error" if i == 3 else "wrong_answer")
            for i, v in enumerate(variants)
        ),
    ]:
        result = evaluate(exercise, src, mode, sandbox)
        assert result["verdict"] == verdict
        assert feedback(SimpleNamespace(data=exercise), result, mode) == result
