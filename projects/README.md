# Owner-published multi-stage projects

Each project combines 2–20 exercises into a final integration task. In the
sensor analysis project, for example, learners can start with the report
or practice the three components first. Each completed stage links to the
learner's own result.

The second project, **A Mini Transformer in plain Python**, combines causal
attention, layer normalization and a single decoder block. The last stage
predicts the next token scores from a new vector and previously cached keys
and values. Use the same fixed weights for both forms of inference. Compare
each incremental prediction to the corresponding row of the full output.
The project checks numerical results and cache contents. It does not rank
solutions by speed.

**Build an HTTP notes service in Python** follows two people editing the
same rota. After routing, reading and checking preconditions, learners
implement a request handler. The judge sends a sequence of parsed requests
to each instance. The [two-editor demo](../docs/http-notes.md) shows how an
old draft can conflict with a later change. Run
`scripts/browser_acceptance.py --http-notes --extend-lessons` to try the
project on a temporary site with the original catalog.

**Build a Mini Git in Python** models a repository as dictionaries of file
contents. Learners stage selected files, report two sets of changes and
merge two snapshots against a common base. In the final stage they replay
an editing session, preserve each commit and preview a merge that excludes
pending edits. The [walkthrough](../docs/mini-git.md) uses one report to
show how a staged deletion and an untracked file can have the same path.

The English interface lists the first example as **Sensor data report**. Its four
stage descriptions and suggested prerequisites follow the selected project
revision. Each exercise uses its own pinned translation. See the
[translation guide](../docs/localization.md#activity-text) for custom plans.

## Continue a project

Try the final report first. Once it passes, your result page shows **1 / 4**
and links to **Summarize the readings**. You can do that next or choose any
other stage. A pass from the command line counts just like a pass on the web.

When you come back, open **My learning → My projects**. The three projects
where you most recently passed a new stage appear first. **All projects**
opens the full directory. After you complete a project, **View integration
result** takes you back to your first accepted solution for the final task.

No signup for a project is needed. If two projects use the same version of
an exercise, each shows its own next stage. A newer exercise can count
toward a learning path while the project still uses your earlier result.
The next link skips exercises you can no longer submit. Their stages stay
in the total.

## Publishing a project

The current `content/projects.json` pins the exercises for all four projects.
On an older installation, [add a course](../docs/deployment/README.md#add-lessons)
with its project in a single transaction. Select `mini-transformer`, `mini-git` or `http-notes`
to keep your other projects and exercises intact.

Publish the reviewed problem catalog first. The database owner can check a
plan, publish it or withdraw a project. The last command below **withdraws**
the sensor project. Run it only when you intend to remove that project from
the catalog.

```sh
python manage.py project_import /path/to/plans.json --check
python manage.py project_import /path/to/plans.json
python manage.py project_withdraw sensor-analysis
```

The import is atomic and only publishes IDs present in the supplied file. An
omitted project is unchanged. A same-revision import must match the complete
immutable plan and its stored stage bindings. Older project revisions cannot
replace a newer current revision. Each stage pins a stable problem ID, revision
number and content digest, with a foreign key to `ProblemVersion`.

The stage page shows that version's public examples and grading criteria. A
linear-model task includes its public training data, holdout and error limits.
A CUDA task shows the input arrays, expected output and numerical tolerances.
Challenge tasks and organization course units use the same presentation.

Use distinct tasks. Put the single integration task last. Recommendations refer to earlier stages, form an acyclic graph,
and connect every component to the final task. They do not gate navigation or
submission. Review the content and run the tasks in the sandbox to check that
the final task actually uses the component skills.

## Permissions and learner progress

Django serves the project pages under `/projects/`. The routes in
`projects.urls` are `projects:index`, `projects:detail(slug)`,
`projects:revision(slug, number)` and `projects:stage(slug, number, key)`.
They are read-only. Give Web **SELECT only** on `projects_project`,
`projects_projectrevision` and `projects_projectstage`. The worker needs no
access. Only the database owner publishes or withdraws plans.

A stage counts once the signed-in learner passes a formal submission for
the pinned version and the accepted counts check out. Sample runs, pending
jobs, platform errors, malformed results, other accounts and other versions
do not count. Progress comes from private submissions, so it follows their
existing export and deletion rules.

Updating a problem preserves earlier project results. An archived stage
still shows its original statement and examples. Learners can practice the
current version separately. Publish a new project revision to change which
version counts. Withdrawing a problem hides the stage content and practice
links while preserving the learner's private history.

## Check the complete learner journey

Run `.venv/bin/python scripts/browser_acceptance.py --mini-git` to check
staging, all four project stages and the matching learning path. Add
`--extend-lessons` to install just this course on the earlier catalog.

Run `.venv/bin/python scripts/browser_acceptance.py --mini-transformer` to
check all four decoder stages and the learning path. Add `--extend-lessons`
to begin with the earlier 29-exercise catalog and the sensor project.
The temporary learner can solve the cache task first. The project links to
the same private submissions that count toward the path. The check follows
the next stage with the keyboard on a 320 px screen with JavaScript off.

Configure a WASI functions bundle in a development environment with the judge
and browser dependencies, then run the following command. It starts a temporary
site, imports the reviewed sensor analysis project and runs a real worker.
[WASI setup](../docs/deployment/wasi.md) · [Browser setup](../docs/deployment/validation.md)

```sh
.venv/bin/python scripts/browser_acceptance.py --project
```

The learner submits the final report first, then opens the project revision
from the completed-stage filter in Practice and follows each component's link
to its pinned exercise. The check reads back the private grade linked on each
stage card as progress advances from 1/4 to 4/4. A public Run, an incorrect
submission and a second correct submission for the same stage leave the count
unchanged. A second learner sees 0/4 and cannot open the first learner's four
results. The run writes the submission IDs to `practice-browser.json` in
`BROWSER_ARTIFACTS` (by default `test-results/`) and deletes both test accounts.
