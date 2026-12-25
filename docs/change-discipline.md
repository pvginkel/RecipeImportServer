# Change discipline

The rules every code change in this repo, and in the app beside it, obeys. This is the doc
`.aiworkflowrc` names as `design_philosophy`: it is handed to every `code-writer`, `code-reviewer`,
`plan-writer` and `plan-reviewer` the pipeline dispatches, and a reviewer cites it when sending work
back. It states rules. What the product is comes from the design below; what the code does is in
the code.

## The design is the source

The recipe import's ruled design is `docs/design_recipe_import.md` in pvginkel/ConvertBoodschappen,
at commit `bc86c42`. That repository is private, so this one cites the design by its path and
commit and never quotes it. The design names the parts, the decisions the operator ruled and the
slices the build is split into; a slice builds what its `slice.md` asks, within that design.

- **The design's open questions are the operator's.** A decision the design does not make, and
  that changes what the product does, what it costs or what it asks of a person, is a
  requirements ask in planning, or a `question` in the close-out; it is never settled in code or
  in a test. How the code does what the design says, such as an endpoint's shape or a module's
  layout, is the plan's to decide.
- **A departure from the design** stands in the plan's rulings with the operator's ruling, or it
  is not made.
- **Where what shipped differs from the design**, the close-out names the difference and the
  design's section. ConvertBoodschappen is never edited from here.

## The repositories

- **RecipeImportServer**, this repo: the Flask service in `backend/`, and the root's suite runner,
  dev stack and CI. Public.
- **`../RecipeImportClient`**: the Android app, Kotlin and Jetpack Compose with Material 3.
  Private. It is built and tested from its own root, `/work/RecipeImportClient`, by the `build` and
  `test` verbs of its own `.kubecoder/project.yaml`: `kc project test` from this repo's root does
  not cover it. A phase on the app has `Target: ../RecipeImportClient`, and a slice that touches the
  app has the app's verbs in its full test run. Its `README.md` says how it builds and tests, how
  its screenshots are recorded, and how a push of its `main` releases it.
- **`../RecipeImportDeploy`**: the deploy repo, private: the service's chart, its prd
  configuration and the Terraform its PreSync hook applies, which Argo CD applies from its `main`.
  A commit reaches that `main` only at a SHA a plan Job has read, CI's image pins alone exempt, and
  only a phase whose `Target:` is that repo commits there; what the doc phase or the wrap-up finds
  it needs goes to the close-out report. [`slice-test-plan.md`](slice-test-plan.md) step 3.1 has
  how a commit is planned and lands.
- **`../RecipeImportServerSpecs`**: the spec repo, private, holding the slices of all three, and
  in its `golden/` the golden pages, the paper recipes' photos and their kept cards, which the
  golden suite reads and this public repo does not hold. The tracker's project RecipeImportServer
  (RIS) holds the cards of all three.

## The service's API is the app's contract

The HTTP API the service answers is read by clients this repo does not hold: the app beside it, and
any other client the design names. The contract is the OpenAPI document the backend serves at
`/api/docs/openapi.json`, generated from the code's schemas and its routes' docstrings; neither side
reads the other's code.

Inside the environment, **fix the callers**: no shim, adapter, compatibility route or response field
that keeps an old shape alive. A slice that changes a route the app calls changes the app's calls in
the same slice, and whatever in the app's tests answers that route. An app already installed on a
phone keeps calling the API it was built against until it updates, so a breaking change to a route
an installed app calls is made only where the slice says so, and the close-out names it.

## Template ownership

The root and `backend/` are generated from ModernAppTemplate (`.copier-answers.yml` in each).
`CLAUDE.md`'s "Template ownership" table lists the extension points; a template-owned file is
never modified to add app behaviour. The `kubecoder:modern-app` skill says when a template-owned
file may be fixed in the app's own copy.

The service has no database, no S3 and no SSE: `use_database`, `use_s3` and `use_sse` are off, and
so is `use_frontend`. A slice that needs one of them turns the flag on with `copier update`, on a
ruling of its plan; it never hand-writes what the template would generate.

## The modern app guide

Backend code follows the modern app guide. Load the
`kubecoder:modern-app` skill before writing or reviewing backend code: it names the guide's hard
rules by id, and a rule's page holds its wording and its recipe. Read the page before writing code
to a rule; a reviewer cites the rule by its id. None of the rules is restated here. The guide rules
`backend/` only: the app is not a modern app.

## No tombstones

Delete replaced code completely. No "moved to X" comments, forwarding stubs, deprecated aliases,
commented-out blocks, dead re-exports or unused settings. Superseded prose is rewritten, not
annotated; git history records what things used to be. `vulture` runs in `kc project lint` to
catch the code half. When it flags something that is genuinely reachable, the entry goes in
`backend/vulture_whitelist.py` with its reason, not a `# noqa` at the site.

## No defensive coding

No `try`/`except` that swallows an error, no drop-the-bad-input-and-keep-going path, no null-guard
for a condition the code already prevents, no silent fallback for configuration the service
requires. The guide's BE-2 and BE-3 say how an error is raised.

**Boundary validation is the exception, and it is the point.** Validate what crosses in from
outside: request bodies, environment variables, and the answers of the services the design has the
service call. A service that is down or refuses is an expected condition: it surfaces to the caller
as an error, never as a silent default.

Settings the app adds live in `backend/app/app_config.py`, each secret annotated `Sensitive` as the
module says, and each setting is documented in `backend/.env.example` in the same change.

## Testability is critical

**Every change ships with its tests.** "I verified it by hand" is not a substitute: the test runs
again next time.

- **The backend's suite** is pytest under `backend/tests/`, run as `kc project test --project
  backend`, and held to the guide's TEST rules. Tests run against the real systems (TEST-1). The
  template's token fixtures in `backend/tests/conftest_infrastructure.py` stand in for the identity
  provider. A fake of any other system needs the operator's approval, recorded as a ruling in the
  slice's plan; none is approved. Where the design says how an upstream system is tested, that is
  the ruling to follow. OpenAI and Trello are the golden suite's: the backend's suite tests what
  needs neither, such as a service without their keys, and CI calls neither.
- **The golden suite**, `golden/` at the repo's root, is the backend against the real Trello and
  OpenAI, in this environment only, as two `kc project` components. **Tests call no paid model by
  default**: a test that calls OpenAI spends its credits, so it is marked `live` and a plain run
  leaves it out (`golden/pytest.ini`). `golden` runs the rest, as `kc project test --project
  golden` and with every `kc project test` from the root, and reads no OpenAI key. `golden-live`
  runs the live tests, the golden check, the paper check, the grader and OpenAI's readiness, as
  `LIVE_CHECK=1 kc project test --project golden-live`, once in a slice that changes a prompt, the
  schema or a model setting ([`slice-test-plan.md`](slice-test-plan.md), 1.1); without
  `LIVE_CHECK=1` it runs no test, since a bare `kc project test` runs every component. CI runs
  neither: the suite runner runs the backend's suite alone, whose pytest collects `backend/tests`
  only. The suite builds the backend's app on the template's fixtures and hands it the
  environment's `TRELLO_API_KEY_SECRET` and `TRELLO_TOKEN_SECRET`, and in a live run
  `OPENAI_API_KEY_SECRET` (`.kubecoder/config.yaml`'s `secrets:`), named apart from the backend's
  own settings so that no other suite reads them. Its cards go on the Trello board
  `Recepten - TEST`, never the recipe board, and each test deletes the cards it made. Without a
  Trello key, that board, the kept cards or the paper recipes, the run stops before its first test,
  saying what to do; so does a live run without the OpenAI key, or with one OpenAI refuses for
  either of the backend's models.
- **The golden check**, `golden/test_drafts.py`, drafts each golden page through the draft route
  and compares the draft with the page's kept card, field by field (`golden/comparison.py`). A page
  not in Dutch, by its `<html lang>`, is worded anew on every draft: its amounts are compared
  exactly, and its ingredient lines and group headings are judged by a model grader
  (`golden/grader.py`), the wording free, on `OPENAI_MODEL` whichever model wrote the draft; its
  title, never translated, is compared exactly. A page is `NAME.html` beside its kept card
  `NAME.txt` in the spec repo's `golden/`, byte for byte. A run with
  `GOLDEN_WRITE_MISSING_CARDS=1` writes a new page's card from its draft, for a person to read and
  keep, and fails that page; the next run checks it. A run with `GOLDEN_DRAFTS_DIR` set to a
  folder writes every draft there, a page's and a paper recipe's, under its kept card's file name
  and in its shape, before it is compared, so that a failing draft is there too. `GOLDEN_FOLDER`
  points the suite at another copy of the folder, such as a worktree of the spec repo.
- **The paper check**, in the same module, drafts each paper recipe through the photo draft route,
  its photos in their order, each sent as the app sends a page: turned upright by its orientation
  tag, at most 2,000 px on its long side, a JPEG (`golden/paper.py`). The draft is compared with
  the recipe's kept card as a page's in the paper's language, but for its picture: it is on the
  kept card's photo, its box overlapping the kept one by at least `BOX_BAR`. A paper recipe is its
  photos, `NAME-1.jpg`, `NAME-2.jpg` and on, beside its kept card `NAME.LANG.txt`, LANG the
  paper's language, in the spec repo's `golden/paper/`. Its card is typed out from the photos by a
  person, never written from a draft: a paper recipe without one fails.
- **`backend/tests/test_openapi_cache.py` skips**, because there is no frontend beside the backend.
  It is the one skip the suite has.
- **The app's suite** is the JVM unit tests under `app/src/test/` in `../RecipeImportClient`, run
  as `kc project test` from its root, `/work/RecipeImportClient`.
  The environment has no emulator and no device; how the app's screens are tested is the design's
  ruling: Robolectric draws them at a phone's and a tablet's size, on a fake of the service that
  lives with the tests. The client has no lint verb, so its phase gate runs only its tests: a
  change to the app also runs `kc project build` before it hands back, because the release build
  carries Android Lint's fatal checks.
- **The app's screenshots**, `app/screenshots/` in `../RecipeImportClient`, are a PNG of each
  screen and state its UI tests capture. The suite's plain run neither writes nor compares them, so
  a change to what a screen draws records them again, with the whole suite, and commits the folder
  with the code; the app's `README.md` has the commands.

## Never hand-edit generated artifacts

The OpenAPI document is generated from the code's schemas and its routes' docstrings: an API change
is a change to those, never to a copy of the document. Two parts of it have no schema, which
SpecTree cannot handle there, so the route's docstring is their whole description: the update
channel `/updates`, whose download answers the APK as a file, and the release upload's multipart
form. The lockfiles, `uv.lock` at the root and in `backend/`, change through `uv`
(`cexec modern-app uv …`), never by hand.

## The architecture model is not a slice's

The model in `docs/architecture/` is kept current centrally, from this repo's commits, as
`CLAUDE.md` says. A slice does not edit it, and while none exists, seeding it is the operator's
session, not a slice's.

## This is a public repo

RecipeImportServer is world-readable; the app, the deploy repo, the spec repo and the design are
private. No secrets, tokens, hostnames or addresses go in this repo's code, tests,
fixtures, docs or commit messages: they belong in the private repos and the environment. A
secret's value is the operator's to set, never a slice's.
