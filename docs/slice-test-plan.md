# Slice testing strategy

How a slice is proven once its phases are merged. This is the doc `.aiworkflowrc` names as
`test_phase.strategy`: the run loop's test phase is "read this and execute it". Read it top to
bottom and do what it says.

## What this phase proves

**Verification is local, then the push.** Nothing is deployed yet. No Jenkins job builds any of the
three repositories, so a push reaches `origin` and nothing else, which is why `.aiworkflowrc` says
`deploys = false`. **There is no deploy to verify:** no build to follow, no image, no roll, no
deployed service to probe. The deploy (the Jenkins job, the image, the chart, the Keycloak client)
is later work. The slice that builds it rewrites step 4 and sets `deploys = true`. There is no dev
instance either, so there is no devlock.

No gate is known red: a failure in step 1 is this slice's and blocks.

## 0. Preconditions

The driver has ff-merged every code phase into the base branch, `main`, in each repo. Confirm that
`git status --short` is clean in `/work/RecipeImportServer`, `/work/RecipeImportClient` and
`/work/RecipeImportDeploy`: a dirty tree means an earlier phase left something behind, and that is
a finding. Run every `kc project` verb from `/work/RecipeImportServer`: the CLI is cwd-bound, and
this repo's `client` component runs the app's verbs, the two its own manifest carries, in
`../RecipeImportClient`.

## 1. The gates

```bash
cd /work/RecipeImportServer
kc project build    # client: ./gradlew assembleRelease, unsigned, with Android Lint's fatal checks
kc project test     # backend: pytest; client: ./gradlew testReleaseUnitTest, JVM only
kc project lint     # root: ruff, and arch-validate; backend: ruff, mypy, vulture
```

All three must exit 0. Run each on its own and read its own exit status, never through a pipe:
`$?` after a pipe is the pipe's status. Each verb prints a status line per statement and names its
full log on its last line, `/tmp/kc/project/<verb>-*.log`, which ends `exit status: <n>`. Read the
counts from that log:

- **The backend suite** reads `N passed, 1 skipped`. The skip is
  `tests/test_openapi_cache.py`, which has no frontend to compare against. Any other skip is read:
  a test that skips because a system is down breaks the modern app guide's TEST-2, and is a
  finding.
- **The app** reads `BUILD SUCCESSFUL` for both Gradle verbs. There is no emulator: what only a
  device shows is not verified here (step 3).
- **`arch-validate`** prints `No architecture model in docs/architecture/ yet` while there is none,
  and passes. Once a model exists, it is a network call to the architecture service: exit 1 is a
  finding, and exit 2 (transport) is *not verified*, reported as such, never passed.

The Gradle verbs run in the `android` tool container. A verb whose connection to it drops while
`kc env describe` says the container restarted for memory is run again on its own, once; a second
drop is *not verified*.

## 2. The live check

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
  slice added is in it;
- `openapi 200`;
- both published probes `200`, and the log's last lines show them arriving from an address other
  than `127.0.0.1`: the environment's ingress.

**The slice's own endpoints are exercised on this same instance**, with `curl`, their status codes
and bodies checked against the slice's criteria. With OIDC off the dev stack checks no token; the
sign-in and its roles are the suite's to prove, on the template's token fixtures.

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

## 3. Check off `verification.json`

Mark each acceptance criterion with the evidence that settled it: the command run and what it
returned. A criterion nothing in steps 1 and 2 exercised is an untested criterion (a finding) or a
check missing from this doc, not "passed by inspection". Nothing here installs or runs the app on a
device, and nothing reaches a deployed service: a criterion only one of those settles is `owed`
where the plan marks it `owed_after`, and otherwise a finding, never a pass.

## 4. Push

Push only when step 1 is green and this round appended no phase. A round with findings hands back
without pushing, and the round after the fix phases pushes. Pushing is then this phase's job,
honouring any repo named in `plan.md`'s `## Push holds`: after this phase the driver checks every
repo the slice committed to against its `origin`, and an unpushed one stops the run.

The repos are this one, and `../RecipeImportClient` and `../RecipeImportDeploy` where the slice
changed them. The spec repo is not this phase's to push. See which are ahead:

```bash
for r in /work/RecipeImportServer /work/RecipeImportClient /work/RecipeImportDeploy; do
  git -C "$r" fetch origin && echo "$r: ahead $(git -C "$r" rev-list --count origin/main..main), behind $(git -C "$r" rev-list --count main..origin/main)"
done
```

Push each repo that is ahead, in that order. Nothing deploys yet, so the order serves nothing but
reading the log. In each, rebase first:

```bash
cd <repo>
git rebase origin/main
```

A repo that was also behind now has the slice's commits on top of new ones. Run step 1 again, all
three verbs, on the rebased head before pushing it; the deploy repo has no gate of its own. Then:

```bash
git push origin HEAD:main
git fetch origin && test "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" && echo pushed
```

Nothing follows the push: no build starts, so there is nothing to wait for or track.

## Findings

Blocking findings come back as appended phases; sub-bar findings go in the close-out report. A check
that cannot be run is reported as *not verified*, never as passed.
