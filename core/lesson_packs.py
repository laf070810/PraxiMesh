"""Reviewed additions for existing sites. Package names never resolve caller paths."""

OBSERVATORY = "observatory"
REGRESSION = "first-regression-2027"
TINY_NETWORK = "tiny-network"
DIPHOTON = "diphoton"
DECODER = "mini-transformer"
PACKS = (OBSERVATORY, REGRESSION, TINY_NETWORK, DIPHOTON, DECODER)
OBSERVATORY_DIGEST = "f2fa1d11233b9374d4645cd6a2cd8367b915087e4ffdc5120e2de5cab8d80d6f"
OBSERVATORY_EN_DIGEST = "de41557f1a463156de108fbd602f7aea30476838cabb754e3adec82fbd9987e5"
REGRESSION_DIGEST = "ad22229636b1a6e81bd15734b03248db342df939a5c49eab79eca9dd5547662d"
NETWORK_DIGEST = "c65b7b8e3c4edc2ecc5bb7a25cc06ea9315f8ed40adb3d90dbf3edc423d42a86"
NETWORK_EN_DIGEST = "cd521641bbb4cfa14cdbcd02c1b98e3a66f95b1e17e5cd12b4fee8e5511aac55"
DIPHOTON_DIGEST = "5f9fc31b4ece5dcb11b4a3d026817fc00936e73b4cff8cad2b486ca9dc4dd2a3"
DIPHOTON_EN_DIGEST = "6c0c4e1080de00f874b8f676edbd773cc4438594a84bfd2e66d15040f5c2be13"
DECODER_DIGEST = "886b4e0a10ba1b94544f5f09eee67dc60054aff9503b86986092e7da954e60ab"
DECODER_EN_DIGEST = "70341cc2b6451ef59bc4c6ea8123ef5332676dbac942102d6fabcc3c42aaf242"
DECODER_PROJECT = "0633ce1acc632218c4c12a852ad241b751cdf0a905a555b9019a6708acafe245"
DECODER_PROJECT_EN = "7dfacc5fbeb8edbd13ca2b56c0d19de3289093583e4cc9d71479311f087ed906"


def arguments(parser):
    parser.allow_abbrev = False
    parser.add_argument("packs", nargs="+", choices=PACKS)
    parser.add_argument(
        "--apply", action="store_true", help="Publish the additions after checking them"
    )


def _lessons(root, name, source_digest, translation_digest, *, apply):
    from core.content import ContentError, _read_package, digest, extend_official_catalog
    from localization.packages import import_translations, load_translations

    fragment = _read_package(root / f"candidates/{name}.json")
    english = load_translations(root / f"candidates/{name}-en.json")
    if digest(fragment) != source_digest or digest(english) != translation_digest:
        raise ContentError(f"The {name} lesson or its translations differ from the reviewed files.")
    additions = extend_official_catalog(fragment, apply=apply)
    result = {}
    for group in ("nodes", "problems"):
        added = {row["id"] for row in additions[group]}
        present = {row["id"] for row in fragment[group]} - added
        result[group] = {"add": sorted(added), "keep": sorted(present)}
        # Never republish an existing or deliberately withdrawn translation.
        english[group] = [row for row in english[group] if row["id"] in added]
    if apply:
        import_translations(english)
    if name == DECODER:
        result["projects"] = _decoder_project(root, fragment, apply=apply)
    return result


def _decoder_project(root, fragment, *, apply):
    from core.content import ContentError, digest
    from localization.activities import english_text
    from projects.catalog import import_package, load_package
    from projects.models import Project

    plans = load_package(root / "projects.json")["projects"]
    plan = next((entry for entry in plans if entry["id"] == DECODER), None)
    if not plan or digest(plan) != DECODER_PROJECT:
        raise ContentError("The Mini Transformer project differs from the reviewed plan.")
    english = english_text("projects", DECODER, plan["revision"], DECODER_PROJECT)
    if not english or digest(english) != DECODER_PROJECT_EN:
        raise ContentError(
            "The Mini Transformer project translation differs from the reviewed text."
        )
    # In a preview the new problems have no database IDs yet. Check every pin
    # against the same fragment that passed the catalog collision checks.
    pins = [(p["id"], p["revision"], digest(p)) for p in fragment["problems"]]
    if pins != [(s["problem"], s["problem_revision"], s["problem_digest"]) for s in plan["stages"]]:
        raise ContentError("Project stages do not match the lesson exercises.")
    if apply:
        project, new = Project.objects.select_for_update().get_or_create(pk=DECODER)
    else:
        project = Project.objects.filter(pk=DECODER).first()
        new = project is None
    if not new and (
        not project.published
        or not project.current
        or project.current.project_id != DECODER
        or project.current.revision != plan["revision"]
        or project.current.digest != DECODER_PROJECT
    ):
        raise ContentError("The Mini Transformer project has changed or was withdrawn.")
    if apply or not new:
        import_package({"schema_version": 1, "projects": [plan]}, check_only=not new)
    return {"add": [DECODER] if new else [], "keep": [] if new else [DECODER]}


def regression(root, *, apply):
    from challenges.catalog import import_package, load_package
    from challenges.models import Challenge
    from core.content import ContentError, digest
    from core.models import Problem

    plans = load_package(root / "challenges.json")["challenges"]
    plan = next((item for item in plans if item["id"] == REGRESSION), None)
    if not plan or digest(plan) != REGRESSION_DIGEST:
        raise ContentError("The regression challenge differs from the reviewed activity.")
    stored = Challenge.objects.select_related("current").filter(pk=REGRESSION).first()
    if stored and (
        not stored.published
        or not stored.current
        or stored.current.challenge_id != REGRESSION
        or stored.current.revision != plan["revision"]
        or stored.current.digest != REGRESSION_DIGEST
    ):
        raise ContentError("The regression challenge has changed or was withdrawn.")
    for task in plan["tasks"]:
        problem = Problem.objects.select_related("current").filter(pk=task["problem"]).first()
        if (
            not problem
            or not problem.published
            or not problem.current
            or problem.current.problem_id != problem.pk
            or problem.current.revision != task["problem_revision"]
            or problem.current.digest != task["problem_digest"]
            or digest(problem.current.data) != task["problem_digest"]
        ):
            raise ContentError(
                f"Challenge task is not the current reviewed version: {task['problem']}"
            )
    import_package(
        {"schema_version": 1, "challenges": [plan]}, check_only=not apply or stored is not None
    )
    return {
        "challenges": {
            "add": [] if stored else [REGRESSION],
            "keep": [REGRESSION] if stored else [],
        }
    }


def extend(packs, *, apply=False):
    from django.conf import settings
    from django.db import transaction

    from core.content import ContentError
    from organizations.publishing import publication_lock

    selected = set(packs)
    if not selected or not selected.issubset(PACKS) or len(selected) != len(packs):
        raise ContentError("Select each reviewed lesson at most once.")
    result = {"mode": "apply" if apply else "preview"}
    with transaction.atomic():
        publication_lock()
        for name, source, english in (
            (OBSERVATORY, OBSERVATORY_DIGEST, OBSERVATORY_EN_DIGEST),
            (TINY_NETWORK, NETWORK_DIGEST, NETWORK_EN_DIGEST),
            (DIPHOTON, DIPHOTON_DIGEST, DIPHOTON_EN_DIGEST),
            (DECODER, DECODER_DIGEST, DECODER_EN_DIGEST),
        ):
            if name in selected:
                result[name] = _lessons(settings.CONTENT_ROOT, name, source, english, apply=apply)
        if REGRESSION in selected:
            result[REGRESSION] = regression(settings.CONTENT_ROOT, apply=apply)
    return result
