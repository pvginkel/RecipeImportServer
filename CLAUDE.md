# RecipeImportServer

Writes a Trello recipe card from a recipe page or photos of paper, for the recipe import Android app, and serves that app's releases

## Repo structure

- **Root** — the `run-suite` orchestrator (`tools/suite_runner/`, CI's single entry point), the
  shared `Procfile.dev` dev stack and its `scripts/dev.py` launcher, the `Jenkinsfile`, and the
  `Jenkinsfile.architecture` that publishes the architecture model in `docs/architecture/`.
- **`backend/`** — the Flask API (Python, uv).
- **`golden/`** — the golden suite: the backend against the real Trello and OpenAI, on the golden
  pages and paper recipes the spec repo keeps, run in this environment only and never in CI
  ([`docs/change-discipline.md`](docs/change-discipline.md), "Testability is critical"). Tests
  call no paid model by default: the `kc project` component `golden`, in every `kc project test`,
  leaves out the tests that call OpenAI, and `golden-live` runs them, the live draft check, as
  `LIVE_CHECK=1 kc project test --project golden-live`, only when a prompt, the schema or a model
  setting changes ([`docs/slice-test-plan.md`](docs/slice-test-plan.md), 1.1).

The app is backend-only: the root template's `use_frontend` is off, so it has no `frontend/` and
CI, the dev stack and the environment have no frontend in them. A web UI is added later by
generating `frontend/` from the frontend template and turning `use_frontend` on at the root with
`copier update` (ModernAppTemplate's `docs/copier_approach.md`, "Backend-only apps", has the steps).

Everything builds through `kc project build|test|lint|setup`, run **from the repo root** — those
verbs are cwd-bound. The toolchain lives in the `modern-app` sidecar, so ad-hoc `uv` commands need
`cexec modern-app`. The root and `backend/` are two uv projects, each with its own `uv.lock`;
`kc project setup` writes both on a fresh app, and they are committed, because CI and the image sync
`--locked`. `scripts/dev.py` starts the dev stack and `scripts/dev.py stop` stops it from another
shell. `cexec modern-app python3 scripts/check_updates.py` reports the dependencies with a newer
release, major, minor and patch, in every component it finds.

## Template ownership

The root and `backend/` are each generated from a ModernAppTemplate Copier template
(`.copier-answers.yml` in each). Files are either **template-owned** (overwritten by
`copier update`) or **app-owned** (generated once, never overwritten). Never modify a
template-owned file to add app behaviour; use the extension points instead:

| Need | Put it in |
|------|-----------|
| New API endpoints | `backend/app/api/`, registered in `register_blueprints()` in `backend/app/startup.py` |
| Routes outside `/api`, which the sign-in hook does not guard | `backend/app/api/`, registered in `register_root_blueprints()` in `backend/app/startup.py` |
| New services | `backend/app/services/`, wired in `backend/app/services/container.py` |
| CLI commands | `backend/app/startup.py` |
| Test fixtures | `backend/tests/conftest.py` |
| Sidecars CI must wait for | `backend/scripts/wait-for-services.py` (the suite runner calls it) |

If the template lacks an extension point you need, add it to the template first.

## The deploy repo

A push of `main` deploys: the Jenkins job `RecipeImportServer` tests the backend, builds its image
and pins it into `../RecipeImportDeploy`, the service's chart and the Terraform its PreSync hook
applies, and Argo CD applies whatever reaches that repo's `main`. So a commit reaches that `main`
only at a SHA a plan Job has read, CI's image pins alone exempt, and only a phase whose `Target:` is
that repo commits there. A change the doc phase or the wrap-up finds it needs goes to the close-out
report, for a later slice's phase to commit and its plan Job to land.
[`docs/slice-test-plan.md`](docs/slice-test-plan.md) step 3.1 has how a commit is planned and lands.

## Architecture model

RecipeImportServer is a producer in the estate's federated architecture model. Its model is
hand-authored in `docs/architecture/*.yaml`. `Jenkinsfile.architecture`, the job
`AaC/RecipeImportServer`, validates it against the architecture service on every push and archives it
for AaC/Architecture to collect; `kc project lint` validates it too (`arch-validate`, in the
`aac-tools` sidecar).

The model is kept current centrally, not from here: the central architecture update in
`pvginkel/Architecture` (`tooling/fleet.py update`) reads the commits since the model last changed
and commits what they change in it. Nothing needs to run here after a change.

**While `docs/architecture/` holds no model, nudge the operator to seed it.** A new app starts
without one, and the AaC job has nothing to validate until it exists. In order:

1. Seed the model with the `/seed-architecture` skill. It is not installed here: it comes with the
   kit that `python3 tooling/fleet.py stage RecipeImportServer`, run in the Architecture repo, stages
   into a clone of this repo. It is interactive (the operator triages the candidate elements), so it
   runs in a session of its own.
2. Commit and push the model.
3. The operator creates the job `AaC/RecipeImportServer` through the Jenkins API, from the pipeline
   guide's `config.xml` template (Script Path `Jenkinsfile.architecture`), and registers the
   producer in Architecture's `pipeline-producers.yaml` (`repo: pvginkel/RecipeImportServer`,
   `jenkinsJob: AaC/RecipeImportServer`).

`Jenkinsfile.architecture` is the app's own, and `copier update` leaves it alone.
