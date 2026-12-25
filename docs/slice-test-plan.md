# Slice testing strategy

How a slice is proven once its phases are merged. This is the doc `.aiworkflowrc` names as
`test_phase.strategy`: the run loop's test phase is "read this and execute it". Read it top to
bottom and do what it says.

## What this phase proves

**Verification is local, then the push, then production.** A push of this repo's `main` runs the
Jenkins job `RecipeImportServer` (the `Jenkinsfile`): the backend's suite in a Kubernetes Job, the
image `recipe-import-server`, and a commit pinning it into `../RecipeImportDeploy`
(`config/prd/values.yaml`, `images.recipeImportServer`), from which Argo CD's Application
`recipe-import-prd` rolls the Deployment `recipe-import` in the namespace `recipe-import-prd`.
**The push to `main` is the production deploy**, which is why `.aiworkflowrc` says
`deploys = true`. The Deployment is `Recreate`: the service is down from the old pod's stop until
the new one is ready. There is one stage, prd, and no dev instance, so there is no devlock.

So this phase proves the slice here first, the gates, the live draft check where the slice needs
it, and the dev stack, then pushes in the order of step 3 and checks the deployed service in step 4.
The service's name is RecipeImportDeploy's (`host:` in its `config/prd/values.yaml`): every step
reads it from there, and it is never written in this public repo.

**A push of `../RecipeImportClient`'s `main` releases the app**: its Jenkins job,
`RecipeImportClient` (its `Jenkinsfile`), runs the app's suite, builds the release APK at the build
number, signs it and publishes it to the deployed service, whose update channel then offers it to
the installed app.

No gate is known red: a failure in step 1 is this slice's and blocks.

## 0. Preconditions

The driver has ff-merged every code phase into the base branch, `main`, in each repo. Confirm that
`git status --short` is clean in `/work/RecipeImportServer`, `/work/RecipeImportClient` and
`/work/RecipeImportDeploy`, and in `/work/scratch/ArgoCDDeploy` when `state.json`'s `bases` names
it: a dirty tree means an earlier phase left something behind, and that is a finding. Run every
`kc project` verb from its repo's root: the CLI is cwd-bound, and each repo's own manifest has its
verbs, so the app is built and tested from `/work/RecipeImportClient`.

**This phase may run twice.** Step 3.1 stops it with an `action` while a plan Job is still to be
run, and the round after the answer runs this doc from the top again. Steps 1 and 2 stand from the
round that asked when no repo's `main` has moved since and `verification.json` holds their
verdicts; otherwise run them again first.

## 1. The gates

```bash
cd /work/RecipeImportServer
kc project test     # backend, golden: pytest; golden-live: no test (1.1)
kc project lint     # root: ruff, and arch-validate; backend: ruff, mypy, vulture; golden: ruff, mypy
```

When the slice changed the app, a phase with `Target: ../RecipeImportClient`, the app's own verbs
too:

```bash
cd /work/RecipeImportClient
kc project build    # ./gradlew assembleRelease, unsigned, with Android Lint's fatal checks
kc project test     # ./gradlew testReleaseUnitTest, JVM
```

When the slice changed `../RecipeImportDeploy`, its own verbs too, and when it changed
ArgoCDDeploy, that repo's. They run in the `iac` and `aac-tools` tool containers:

```bash
cd /work/RecipeImportDeploy
kc project lint     # chart-deps, helm lint, terraform fmt
kc project test     # the chart rendered as Argo CD renders prd, the Terraform's mocked plans, the keycloak-client module's tests
cd /work/scratch/ArgoCDDeploy
kc project lint     # helm lint of the chart and of the registry
kc project test     # the registry rendered, then ArgoCDDeploy's own architecture model generated and validated
```

All must exit 0. Run each on its own and read its own exit status, never through a pipe: `$?`
after a pipe is the pipe's status. Each verb prints a status line per statement and names its full
log on its last line, `/tmp/kc/project/<verb>-*.log`, which ends `exit status: <n>`. Read the
counts from that log:

- **The backend suite** reads `N passed, 1 skipped`. The skip is
  `tests/test_openapi_cache.py`, which has no frontend to compare against. Any other skip is read:
  a test that skips because a system is down breaks the modern app guide's TEST-2, and is a
  finding.
- **The golden suite** reads `N passed, M deselected`, with no skip. It makes its cards on the test
  board and reads the kept cards and paper recipes; the deselected are its tests that call OpenAI,
  which are 1.1's, and it reads no OpenAI key ([`change-discipline.md`](change-discipline.md),
  "Testability is critical"). Without Trello's keys, the test board, or the spec repo's kept cards
  and paper recipes beside this repo, it stops before its first test with exit 1, naming what is
  missing.
- **`golden-live`** prints `golden-live ran no test` and passes: without `LIVE_CHECK=1` it runs
  nothing, and 1.1 says when it is run.
- **The app** reads `BUILD SUCCESSFUL` for both Gradle verbs. There is no emulator: what only a
  device shows is not verified here (step 5).
- **`arch-validate`** prints `No architecture model in docs/architecture/ yet` while there is none,
  and passes. Once a model exists, it is a network call to the architecture service: exit 1 is a
  finding, and exit 2 (transport) is *not verified*, reported as such, never passed. ArgoCDDeploy's
  `test` makes the same call, read the same way.

The Gradle verbs run in the `android` tool container. A verb whose connection to it drops while
`kc env describe` says the container restarted for memory is run again on its own, once; a second
drop is *not verified*.

### 1.1 The live draft check

The golden check and the paper check (`golden/test_drafts.py`), the grader
(`golden/test_grader.py`) and OpenAI's readiness (`golden/test_openai.py`) call OpenAI and spend its
credits, so no default verb runs them: tests call no paid model by default. They run once in a slice
that changed what the model is asked or which model answers:

- a prompt: `_INSTRUCTIONS` or `_PHOTOS_INSTRUCTIONS` in `backend/app/services/draft_service.py`,
  or the grader's `_INSTRUCTIONS` in `golden/grader.py`;
- the schema: the answers' models in `backend/app/services/draft_service.py`, `_Answer`,
  `_PhotosAnswer` and what they hold, `Recipe` and its parts in
  `backend/app/services/recipe_card.py` among them, or `answer_schema` and `photos_answer_schema`;
- a model setting: `OPENAI_MODEL` or `OPENAI_PHOTOS_MODEL` in `backend/app/app_config.py`, or what
  `backend/app/services/openai_service.py` sends with the call.

```bash
cd /work/RecipeImportServer
LIVE_CHECK=1 kc project test --project golden-live
```

It reads `N passed, M deselected`, with no skip: the deselected are the golden suite's other tests,
step 1's. Without the environment's OpenAI key, or with one OpenAI refuses for either of the
backend's models, it stops before its first test with exit 1, naming what is missing. A slice that
changed none of these skips it and says so. It is not one of step 1's verbs: a second round of this
phase, or step 1 run again after a rebase, runs it again only when one of those files changed since
its last pass.

## 2. The dev stack

Do this when the slice touched `backend/`, `Procfile.dev`, `scripts/`, or the root's
`pyproject.toml` or `uv.lock`, which hold the stack's honcho. A slice that changed none of them
skips to step 3 and says so.

Boot the dev stack from the repo root in the dev container, not under `cexec`: `scripts/dev.py`
calls `cexec modern-app` itself. Port 3801 must be free first (curl exit 7). If it answers,
`logs/dev.pid` names the supervisor of a stack this tree left running: stop it as below, then go
on. With no `logs/dev.pid`, something else holds the port: stop with `blocked`, naming it.

```bash
cd /work/RecipeImportServer
curl -s -o /dev/null --max-time 5 http://localhost:3801/health/healthz; echo "curl exit $?"
kc project setup
rm -f logs/backend.log
setsid nohup python3 scripts/dev.py </dev/null >/tmp/dev.out 2>&1 &
for i in $(seq 1 60); do grep -q 'Running on http://127.0.0.1:3801' logs/backend.log 2>/dev/null && break; sleep 1; done
grep 'Running on http://127.0.0.1:3801' logs/backend.log
```

The banner comes within a few seconds. The stack boots with no `backend/.env`, on the defaults,
with OIDC off. A boot that never reaches the banner is a finding: read `logs/backend.log` and
`/tmp/dev.out` for the cause.

Then the probes, on localhost and through the environment's published URL, which
`kc env describe` lists under `ports:` for `backend` and which is never written in this public repo:

```bash
for p in /health/healthz /health/readyz; do curl -sS --max-time 10 -w ' %{http_code}\n' "http://localhost:3801$p"; done
curl -sS --max-time 10 -o /dev/null -w 'openapi %{http_code}\n' http://localhost:3801/api/docs/openapi.json
URL=$(kc env describe --output=json | python3 -I -c 'import json,sys; print(next(p["url"] for p in json.load(sys.stdin)["ports"] if p["name"] == "backend"))')
for p in /health/healthz /health/readyz; do curl -sS --max-time 10 -o /dev/null -w "published $p %{http_code}\n" "$URL$p"; done
tail -n 4 logs/backend.log
```

It reads:

- `/health/healthz`: `200`, `{"ready": true, "status": "alive"}`;
- `/health/readyz`: `200`, with `"ready": true`, `"stage": "local-dev"` and `"status": "ok"`. Its
  `checks` holds the readiness checks the service registers, each with its result: a check the
  slice added is in it. `openai` and `trello` read `disabled`, naming the settings not set: the dev
  stack has no OpenAI or Trello key and no board;
- `openapi 200`;
- both published probes `200`, and the log's last lines show them arriving from an address other
  than `127.0.0.1`: the environment's ingress.

**The slice's own endpoints are exercised on this same instance**, with `curl`, their status codes
and bodies checked against the slice's criteria. With OIDC off the dev stack checks no token; the
sign-in and its roles are the suite's to prove, on the template's token fixtures. A route that
needs OpenAI or Trello answers `503` with code `NOT_CONFIGURED` there; what those systems answer is
the golden suite's, in step 1, and the live draft check's, in 1.1.

Stop the stack by its supervisor's pid, never the `cexec` client's: killing the client lets honcho
die without stopping its services, which keep running in the tool container.

```bash
kill -TERM "$(cat logs/dev.pid)"
sleep 3
curl -s -o /dev/null --max-time 5 http://localhost:3801/health/healthz; echo "curl exit $?"
ls logs
cexec modern-app ps -eo pid,ppid,etime,args --no-headers
git status --short
```

The stack exits within about two seconds: `curl exit 7`, and `logs/` no longer holds `dev.pid`.
The tool containers share one process list, so `ps` shows the whole pod. Read it whole rather than
counting matches: a `grep` can match its own command line. No process of the stack is left: no
`scripts/dev.py`, `honcho`, `watchmedo` or `run.py`, and no `uv run` that started one. The rest
are not the stack's: the run loop's driver, other sessions' processes, and the Gradle and Kotlin
daemons the client's builds leave, which are expected. `git status --short` is as clean as in
step 0: `logs/` is ignored.

## 3. Push and deploy

Push only when step 1 is green and this round appended no phase. A round with findings hands back
without pushing, and the round after the fix phases pushes. Pushing is then this phase's job,
honouring any repo named in `plan.md`'s `## Push holds`: after this phase the driver checks every
repo the slice committed to against its `origin`, and an unpushed one stops the run. The spec repo
is not this phase's to push.

The order: RecipeImportDeploy (3.1), this repo (3.2), a Jenkins job the slice adds (3.3),
ArgoCDDeploy (3.4), RecipeImportClient (3.5). A repo the slice did not change is skipped.
RecipeImportDeploy goes first so that the chart already sets what the new image needs (a setting, a
secret, a volume) when the image rolls; where its change removes what the running image still
reads, this repo goes first instead.

Every waiter below is `kubecoder:track-build`'s `track_build.py`, never one of your own. Each runs
for many minutes: run it the way this session runs a long command.

Whether the service is deployed yet decides the waits below:

```bash
cexec iac kubectl --context prd get application -n argocd-prd recipe-import-prd
```

`NotFound` means this is the first deploy: no Application follows RecipeImportDeploy until
ArgoCDDeploy's registry entry is pushed, in 3.4, once the first build has pinned, so that the
service never rolls on the pin slot's placeholder.

### 3.1 RecipeImportDeploy: planned, then landed

Argo CD applies whatever reaches RecipeImportDeploy's `main`, the Terraform its PreSync hook applies
included (the Keycloak clients, the release volume), so a commit reaches that `main` only at a SHA
a plan Job has read; CI's image-pin commits alone skip it. Starting the plan Job is a write this
environment cannot make: Pilot's Ansible work item runs it. So the push takes two passes of this
phase: the first stops on an `action` for the plan Job, and the round after it reads the plan and
lands `main`. Which pass this is, `origin` says:

```bash
cd /work/RecipeImportDeploy
git fetch origin
git log --oneline main..origin/main
```

Commits listed there landed after the slice began, CI's pins among them: `git rebase origin/main`,
and run step 1's RecipeImportDeploy verbs again on the rebased head. Then:

```bash
BRANCH=slice-<NNN>; SHA=$(git rev-parse HEAD)    # <NNN>: the slice's number
git rev-parse origin/main; git rev-parse -q --verify "origin/$BRANCH"
```

- **`$SHA` is `origin/main`**: RecipeImportDeploy has nothing of the slice left to push. Where
  `origin/$BRANCH` still stands, a pass landed `main` and ended before it finished: run the landing
  block below from its `track_build.py` line on. Then go on to 3.2.
- **The branch is missing, or its head is not `$SHA`**: the plan to read is still to come. Push
  the branch, `git push --force-with-lease origin "HEAD:refs/heads/$BRANCH"`, mark in
  `verification.json` what steps 1 and 2 settled, and hand back `action`. Its `summary` asks for
  Pilot's Ansible work item, with `$SHA` in full: "Run the plan Job of
  https://pvginkel.github.io/SOPs/runbooks/argocd.html#planning-a-stages-terraform-as-its-hook-applies-it
  for RecipeImportDeploy's stage `prd`: `REPO=RecipeImportDeploy APP_PATH= STAGE=prd
  NS=recipe-import-prd BRANCH=slice-<NNN>`, its `REV` `<SHA>`, the head of that branch. Leave the
  Job standing: skip the sheet's last `delete job`." Its `paste_back` asks for the log's `presync:`
  lines from `presync: planning against` on, and the Job's exit code. A moved `origin/main` brings
  the run back here, since the rebase gives a new SHA.
- **The branch's head is `$SHA`**: read the plan. The paste-back is in `plan.md`'s rulings
  section; the Job's own log, which the read-only kubeconfig in `iac` reads, is what decides:

```bash
J=(cexec iac kubectl --context prd -n argocd-hooks)
"${J[@]}" get job tf-plan-recipe-import-prd -o jsonpath='{.status.conditions[-1:].type}{"\n"}'
"${J[@]}" logs job/tf-plan-recipe-import-prd | grep '^presync: '
```

`Complete` is exit 0, since the Job runs once (`backoffLimit: 0`); `Failed` is a plan that could
not finish. A Job whose pod is gone left its log in Elasticsearch, each attempt a pod of its own
name; read the newest:

```bash
curl -s -u "$ELASTIC_USER:$ELASTIC_PASSWORD" "$ELASTIC_URL/filebeat-*/_search" -H 'Content-Type: application/json' -d '{"size":5000,"sort":[{"@timestamp":"asc"}],"_source":["kubernetes.pod.name","message"],"query":{"bool":{"filter":[{"term":{"kubernetes.namespace":"argocd-hooks"}},{"wildcard":{"kubernetes.pod.name":"tf-plan-recipe-import-prd-*"}}]}}}' | python3 -I -c '
import json,sys
for h in json.load(sys.stdin)["hits"]["hits"]:
    s=h["_source"]; m=s.get("message","")
    if m.startswith("presync: "): print(s["kubernetes"]["pod"]["name"], m)'
```

The plan lands `main` only when all of these hold:

- it planned `$SHA` as stage `prd`: `presync: cloning https://github.com/pvginkel/RecipeImportDeploy.git
  at <SHA>`, `presync: terraform runs as stage=prd, namespace=recipe-import-prd` and
  `presync: planning against argocd/RecipeImportDeploy/prd/terraform.tfstate: nothing is applied`;
- it finished: `Complete`, and last `presync: plan only: nothing was applied and no volume was
  reattached`. Read from Elasticsearch, which keeps no exit code, that last line stands for it: the
  hook prints it as its final step, once the plan has succeeded;
- `presync: the plan carries N change(s):` lists the changes the slice's acceptance criteria name,
  each `presync:   <address>: <action>` with the action they name, and nothing else. A stage's
  first plan creates and does nothing else.

A change they do not name, one with another action (a `replace` where they name an `update`), or
a plan that failed is a blocking finding, quoting the change list as read, and the commit does not
land. No plan of `$SHA`, a Job that was never run or one that cloned another SHA, asks again: hand
back the same `action`, with `$SHA` in full. Otherwise `main` fast-forwards to the SHA the plan
read, the roll is followed, and the topic branch goes:

```bash
git ls-remote origin "refs/heads/$BRANCH"    # still $SHA
git push origin "$SHA:refs/heads/main"
timeout 3300 ~/.local/bin/track_build.py --deploy RecipeImportDeploy main "$SHA" --roll-timeout 1800
cexec iac kubectl --context prd -n argocd-hooks logs job/tf-presync-recipe-import-prd | grep 'Apply complete!'
git push origin --delete "$BRANCH"
```

On the first deploy, leave out the `track_build.py` and `Apply complete!` lines: no Application
follows RecipeImportDeploy yet, so `main`'s landing syncs nothing, and 3.4 reads the hook's apply.
The push to `main` is a fast-forward and never forced: one that is refused means `origin/main`
moved after the rebase, so run this step again from the top, which asks for the plan again. The
hook's apply reads `Apply complete! Resources: <n> added, <m> changed, <d> destroyed.`, each count
the plan's.

### 3.2 This repo: the build

```bash
cd /work/RecipeImportServer
git fetch origin
git log --oneline main..origin/main
```

Commits listed there landed after the slice began: `git rebase origin/main`, and run step 1 again,
all three verbs, on the rebased head. Then, **the production deploy**:

```bash
git push origin HEAD:main
SHA=$(git rev-parse HEAD)
git fetch origin && test "$SHA" = "$(git rev-parse origin/main)" && echo pushed
timeout 3300 ~/.local/bin/track_build.py RecipeImportServer --hash "$SHA" --roll-timeout 1800 --diagnose
```

On the first deploy the job does not exist yet: the push builds nothing, and 3.3 creates the job
and follows its first build in place of the last line.

`track_build.py` follows the build, the pin commit it pushes to RecipeImportDeploy and Argo CD's
roll of it, and its summary says how each went. Its exit status:

- `0`: the build is green and `recipe-import-prd` rolled the pin commit.
- `1`: the build failed; `--diagnose` printed the console tail. A finding.
- `3`: an operational problem (auth, a build that never appeared, a fetch). Fix the cause and run it
  again; the build is not re-run.
- `5`, `6`, `7`: the roll failed, timed out, or Argo CD did not pick it up. The diagnosis it wrote to
  disk is named in the summary. A blocking finding: the service is down, or on the image it ran
  before, until a fix phase lands.

A `NOT_BUILT` build superseded by a newer push is not a failure: read the build that replaced it.
The build is green when its stages `Checkout`, `Test`, `Build recipe-import-server image` and
`Write image pins` all are. Its pin commit is `ci: image pins from RecipeImportServer #<n>` on
RecipeImportDeploy's `main`, `<n>` the build's number. Bring the local clone up to it:

```bash
cd /work/RecipeImportDeploy
git fetch origin && git merge --ff-only origin/main
git log -1 --format='%H %s' origin/main
```

### 3.3 A Jenkins job the slice adds

When the slice adds a Jenkins job, `RecipeImportServer` on the first deploy, it is created once its
repo's push is on `origin`, never before. Creating it with its push trigger installs the repo's
push hook, and a job made before the push would build whatever reached `main` first, another
environment's push included, without the slice's code. The job is the `Job:` of its repo's
`Jenkinsfile` header; Jenkins answers 404 for it while it does not exist:

```bash
curl -s -o /dev/null -w '%{http_code}\n' -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/<job>/api/json"
```

It is made as the `kubecoder:jenkins-pipelines` skill's new-repo guide says (NEW-1 to NEW-3): from
the guide's `config.xml` template with its push trigger, `REPO` the repo's name, written to a
directory of its own under `/work/scratch/`, at the controller's root, since no folder of the
recipe import's exists. The architecture producer's job, `AaC/<repo>`, is the operator's
(`CLAUDE.md`), never made here.

```bash
curl -fsS -u "$JENKINS_USER:$JENKINS_TOKEN" -X POST -H 'Content-Type: application/xml' \
    --data-binary @config.xml "$JENKINS_URL/createItem?name=<job>"
gh api repos/pvginkel/<repo>/hooks --jq '.[] | [.active, (.events | join(",")), .config.url] | @tsv'
curl -fsS -u "$JENKINS_USER:$JENKINS_TOKEN" -X POST "$JENKINS_URL/job/<job>/build"
```

The hook list shows the hook Jenkins installed within seconds: `true`, `push`, and a URL ending
`/github-webhook/`. Creating the job starts no build, and the push came before the hook, so the
first build is started through the API. It is the job's build 1. Follow it, with
`--no-follow-argocd` while `recipe-import-prd` does not exist, since nothing follows its pin
commit until 3.4:

```bash
timeout 3300 ~/.local/bin/track_build.py <job> --buildnr 1 --no-follow-argocd --diagnose
curl -fsS -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/<job>/1/wfapi/describe" | python3 -I -c 'import json,sys; [print(s["name"], s["status"]) for s in json.load(sys.stdin)["stages"]]'
curl -fsS -u "$JENKINS_USER:$JENKINS_TOKEN" "$JENKINS_URL/job/<job>/1/api/json?tree=actions%5Bcauses%5BshortDescription%5D,lastBuiltRevision%5BSHA1%5D%5D"; echo
```

Its exit statuses and stages read as in 3.2. Its cause is `Started by user …`, and its revision
the SHA its repo's push put on `main`, or a later head of `main` where another push came between.
Then check the `Jenkinsfile`'s `Controller config:` block against the job: its path, its SCM repo
and branch, its script path. Bring RecipeImportDeploy's clone up to the pin commit as 3.2 does.

### 3.4 ArgoCDDeploy: the registry entry

Only when the slice changed ArgoCDDeploy, as the first deploy does with the entry `recipe-import`
in `releases/values.yaml`, and only once the first build has pinned: the entry makes Argo CD create
`recipe-import-prd`, whose first sync rolls whatever `images.recipeImportServer` holds. Other
projects push ArgoCDDeploy's `main` too. From the driver's clone:

```bash
cd /work/scratch/ArgoCDDeploy
git fetch origin
git log --oneline main..origin/main
```

Commits listed there landed after the slice began: `git rebase origin/main`, and run step 1's
ArgoCDDeploy verbs again on the rebased head. Then:

```bash
git push origin HEAD:main
SHA=$(git rev-parse HEAD)
timeout 1800 ~/.local/bin/track_build.py --deploy ArgoCDDeploy main "$SHA"
timeout 1800 ~/.local/bin/track_build.py AaC/ArgoCDDeploy --hash "$SHA"
```

The first waiter follows `releases`, whose sync creates `recipe-import-prd`; the push also runs
ArgoCDDeploy's architecture job, which the second follows. `recipe-import-prd` then syncs on its
own: its PreSync hook applies the Terraform the plan Job read in 3.1, then the chart rolls on the
pin. Follow it to the end, with room for the first apply:

```bash
cd /work/RecipeImportDeploy
git fetch origin && git merge --ff-only origin/main
timeout 3300 ~/.local/bin/track_build.py --deploy RecipeImportDeploy main "$(git rev-parse origin/main)" --roll-timeout 1800
cexec iac kubectl --context prd -n argocd-hooks logs job/tf-presync-recipe-import-prd | grep 'Apply complete!'
```

The waiter's exit statuses read as in 3.2, and the hook's apply as in 3.1.

### 3.5 RecipeImportClient

When the slice changed it, last, once the service has rolled:

```bash
cd /work/RecipeImportClient
git fetch origin
git log --oneline main..origin/main
```

Commits listed there landed after the slice began: `git rebase origin/main`, and run step 1's
`kc project build` and `kc project test` again, from this same root. Then:

```bash
git push origin HEAD:main
SHA=$(git rev-parse HEAD)
git fetch origin && test "$SHA" = "$(git rev-parse origin/main)" && echo pushed
timeout 3300 ~/.local/bin/track_build.py RecipeImportClient --hash "$SHA" --no-follow-argocd --diagnose
```

The push runs the job `RecipeImportClient`, which pins nothing, so nothing in Argo CD follows it.
Its exit statuses read as in 3.2. The build is green when its stages `Checkout`, `Test`,
`Build apk` and `Publish apk` all are, its artifact the signed `app-release.apk`; its publish prints
`RecipeImportServer answered 201`, and step 4 reads the release it published.

## 4. The deployed checks

After the last push that deploys. Argo CD and the cluster first, read with the read-only
kubeconfig in `iac`:

```bash
K=(cexec iac kubectl --context prd)
"${K[@]}" get application -n argocd-prd recipe-import-prd -o jsonpath='{.status.sync.status} {.status.health.status} {.status.sync.revision}{"\n"}'
"${K[@]}" get deploy -n recipe-import-prd recipe-import -o jsonpath='{.status.readyReplicas} {range .spec.template.spec.containers[*]}{.name} {.image}{end}{"\n"}'
"${K[@]}" get pods,externalsecret,pvc -n recipe-import-prd
```

- `Synced Healthy <SHA>`, `<SHA>` the pin commit of the build 3.2 or 3.3 followed, or a later
  commit of RecipeImportDeploy's `main`;
- `1 backend …/recipe-import-server:<n>`, `<n>` that build's number;
- the pod `1/1` `Running` with no restarts, each ExternalSecret `SecretSynced` and ready, and the
  release volume's claim `Bound`. The pod's readiness probe is `/health/readyz`, so a ready pod
  already answered it.

Then the service at its name, on the home CA's certificate:

```bash
HOST=$(sed -n 's/^host: //p' /work/RecipeImportDeploy/config/prd/values.yaml)
CA=/usr/local/share/ca-certificates/homelab-root.crt
dig +short "$HOST"
echo | openssl s_client -connect "$HOST:443" -servername "$HOST" -verify_hostname "$HOST" -CAfile "$CA" -no-CApath -no-CAstore 2>/dev/null | grep -E '^issuer=|Verify return code'
for p in /health/healthz /health/readyz '/updates?action=version'; do curl -sS --max-time 10 -w " $p %{http_code}\n" "https://$HOST$p"; done
for p in /api/ui-setup /api/docs/openapi.json; do curl -sS --max-time 10 -o /dev/null -w "$p %{http_code}\n" "https://$HOST$p"; done
curl -sS --max-time 10 -o /dev/null -w "POST /api/app-releases %{http_code}\n" -X POST "https://$HOST/api/app-releases"
```

It reads:

- `dig`: an address, published by the homelab DNS from the Service's annotations;
- `Verify return code: 0 (ok)`: the certificate verifies against the home CA's root alone, the name
  included, and its issuer is the home CA's intermediate. A new name's certificate may still be on
  its way at the first handshake, so one that does not verify is checked once more after the rest
  of this step; a second failure is a finding;
- `/health/healthz`: `{"ready": true, "status": "alive"}` and `200`;
- `/health/readyz`: `200`, with `"ready": true`, `"stage": "prd"` and `"status": "ok"`, its `checks`
  the readiness checks the service registers, `openai` and `trello` among them `ok`: the pod has
  their keys and the recipe board. Neither check is critical, so either failing leaves readyz `200`
  with `"status": "degraded"`;
- `/updates?action=version`: `200` with no token, its body the highest version code kept, empty
  while none is. Where the slice pushed the app, it is the number of the build 3.5 followed, or of
  a later build;
- `/api/ui-setup` and `POST /api/app-releases`: `401`, the API refusing a call without a token;
  `/api/docs/openapi.json`: `200`, the OpenAPI document served without one.

**A Keycloak client with a sign-in flow that the slice added or changed** answers an authorization
request with the realm's sign-in form. Its client id and redirect are those RecipeImportDeploy's
`terraform/keycloak.tf` declares; the realm is the backend's issuer:

```bash
ISSUER=$(sed -n 's/^  issuerUrl: //p' /work/RecipeImportDeploy/config/prd/values.yaml)
curl -sS --max-time 20 -G "$ISSUER/protocol/openid-connect/auth" --data-urlencode client_id=<client> \
    --data-urlencode redirect_uri=<redirect> --data-urlencode response_type=code --data-urlencode scope=openid \
    --data-urlencode code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM --data-urlencode code_challenge_method=S256 \
    -o /tmp/kc.html -w '%{http_code}\n'
grep -o -e 'id="kc-form-login"' -e 'id="kc-error-message"' /tmp/kc.html | sort -u
```

It prints `200` and `id="kc-form-login"` alone. Keycloak's error page, for an unknown client or a
redirect the client does not allow, answers `400` with `id="kc-error-message"`: a finding. The rest
of a client, its roles, grants and mappers, is settled by the plan Job's reading and the hook's
apply (3.1).

**Then each criterion only the deployed service settles**, checked against the slice's criteria,
read-only. Nothing here signs in, mints a token or installs the app.

## 5. Check off `verification.json`

Mark each acceptance criterion with the evidence that settled it: the command run and what it
returned. A criterion nothing in steps 1 to 4 exercised is an untested criterion (a finding) or a
check missing from this doc, not "passed by inspection". A criterion only a sign-in, a token, or the
app on a device settles is `owed` where the plan marks it `owed_after`, and otherwise a finding,
never a pass.

## Findings

Blocking findings come back as appended phases; sub-bar findings go in the close-out report. A check
that cannot be run is reported as *not verified*, never as passed. A fix to RecipeImportDeploy is a
phase's commit, which step 3.1 plans and lands like any other; one the doc phase or the wrap-up
finds goes to the close-out (`CLAUDE.md` § The deploy repo).
