# Slice documentation plan

Which documentation surfaces a shipped slice brings up to date. This is the doc `.aiworkflowrc`
names as `doc_phase.plan`: the doc phase is "read this and execute it", working from the whole
slice's merged diff, in one pass. Each surface below is owed an update only when the diff reached
what it describes.

## The surfaces

1. **`CLAUDE.md`**, the orientation page every session loads, every turn. It is app-owned: the
   template generated it once and `copier update` leaves it alone. It stays at about one screen
   and states each fact once; nothing the pipeline reads by machine goes in it (that is
   `.aiworkflowrc`). A slice that changed the repo's shape (a component, a verb, the repo
   structure, an extension point) brings it along. When a standing rule genuinely belongs there
   and the page is full, something else moves out to a `docs/` doc. Its "Architecture model"
   section changes with the model's seeding, not here.
2. **`docs/`** holds the three procedure docs: [`change-discipline.md`](change-discipline.md),
   [`slice-test-plan.md`](slice-test-plan.md) and this one. A slice that changed how the repo is
   changed, verified or documented updates the matching doc: a new suite convention goes in the
   change discipline's testing section, and a new boot step, probe, or setting the dev stack needs
   in the test plan's dev stack step.
3. **`backend/README.md`** is app-owned (the backend template's `_skip_if_exists`). It describes
   the service in a line and points at `CLAUDE.md` for how to run, test and lint it, and is owed an
   update only when one of those stops being true.
4. **`backend/.env.example`** is app-owned and documents every setting. The code phase that adds,
   renames or removes a setting changes it; this phase checks that every setting the slice touched
   reads right there, and closes a gap it finds.
5. **The OpenAPI document**, served at `/api/docs/openapi.json`, is the contract with the app. It is
   generated from the code's schemas and its routes' docstrings, so it is edited there: a slice
   that changed an endpoint keeps its schemas' and fields' descriptions and its docstring right and
   complete, the docstring alone where a part has no schema
   ([`change-discipline.md`](change-discipline.md), "Never hand-edit generated artifacts"). Never
   edit a copy of the document.
6. **`.kubecoder/project.yaml`'s comments** say why each verb is what it is. A slice that changed a
   verb brings its comment along.
7. **`../RecipeImportClient/README.md`** says what the app is, how it builds and tests, and how it
   is released. A slice that changed any of them brings it along. The edit is committed on that
   repo's checked-out `main`, which the driver pushes; like every push of it, that push runs the
   app's release job ([`slice-test-plan.md`](slice-test-plan.md), 3.5).
8. **`../RecipeImportDeploy/README.md`** says what the deploy repo holds. It is read here and never
   committed: every commit to RecipeImportDeploy reaches its `main` only at a SHA a plan Job has
   read, and only the test phase's push meets that ([`slice-test-plan.md`](slice-test-plan.md),
   step 3.1), so the code phase that changes the deploy (a setting, a secret, a volume, a Keycloak
   client) keeps the README true in its own commit. A gap this phase finds there goes in the
   close-out `--for` the next slice still to run that changes RecipeImportDeploy, from the spec
   repo's `slices/` or `slices/backlog/`: that slice's code phase commits the README and its plan
   Job lands it. With no such slice, it goes `--for` the next free slice number, which the operator
   holds. Never to the wrap-up: the driver pushes the wrap-up's commit to RecipeImportDeploy's
   `main` with no plan Job.

**The architecture model in `docs/architecture/` is not this phase's.** It is kept current
centrally from this repo's commits, as `CLAUDE.md` says, and while none exists, seeding it is the
operator's.

**The design is named, not edited.** The design (`docs/design_recipe_import.md` in
pvginkel/ConvertBoodschappen, at `bc86c42`) is what the product is. Where the shipped behaviour
diverges from it, the close-out says what changed and which of its sections it touches; this phase
never edits that repo.

There is no manual and no docs site. A behaviour that needs a page none of these surfaces gives
goes in the close-out as doc debt, for the operator to give it a home; this phase starts no new
doc.

## What "up to date" means

**State the design as it is**, as implemented. Where the implementation diverged from the plan,
the doc describes what shipped. No changelog entries, no "as of slice NNN", no tombstones: rewrite
the doc, per [`change-discipline.md`](change-discipline.md). **Ground every claim in the shipped
source**; a sentence that cannot be checked against the merged tree does not go in.

This repo is public: no hostnames, addresses or tokens in its docs, and the
private design is cited by its repo, path and commit, never quoted.

## Gates

The doc phase must not move code. From `/work/RecipeImportServer`:

```bash
kc project lint                       # still green
kc project test --project backend     # when a schema's description changed
```

Read each verb's own exit status, never a pipe's. Check that relative links resolve, then commit.

## When there is little to do

A slice that changed no design, convention, contract or reader-facing surface owes nothing here,
and saying so plainly is the correct outcome. Do not invent doc work.
