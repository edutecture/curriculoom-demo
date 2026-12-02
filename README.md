# Curriculoom

Curriculoom is a reviewer tool for programme and course syllabus data. It keeps
**snapshots** of a programme (courses, assessments, learning goals, programme
outcomes), runs a set of **checks** over each snapshot, lets you **compare** any
two snapshots, produces **circulatable reports** (Markdown or PDF) for people
who do not run the tool, and records reviewer **acknowledgements** ("OK despite
this warning"). An acknowledgement is kept apart from the snapshots: it stays
with its course and check for the academic year it was given in, and the next
year's pages show that it was given and what last year's verdict was. It is not
carried into the next year: a finding that comes back is open again.

It is a small FastAPI + Jinja web application with a command-line companion.
Snapshots are plain JSON files on disk and are never deleted by the program.

## Demo mode only (read this first)

This distribution ships **without** a live data integration. The API source
adapter (`CURRICULOOM_SOURCE=api`, the default) is a stub that reports *"not
configured"* and creates nothing. Snapshots can therefore only be created in
**demo mode**, from the two fictional programmes bundled in `app/demo/snapshots/`
(1000, Master in Applied Demo Studies, and 2000, Bachelor in Demo Sciences; each
with two academic years and two courses):

```bash
export CURRICULOOM_SOURCE=demo
```

All demo data is invented. Add your own integration behind the `SnapshotSource`
interface in `app/sources/base.py` to feed your own data.

In demo mode the server stores every bundled demo capture into the data directory
when it starts and the bundled demo set has changed since the last start (a fresh
data directory counts as changed), so the dashboard and the Dumps page show both
programmes straight away, and a data volume kept across image updates catches up
with the new demo set by itself. It only adds snapshots, never deletes one, and
skips captures the archive already holds unchanged. `CURRICULOOM_DEMO_SEED=0`
turns it off.

## Quick start

With Python 3.12+:

```bash
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
CURRICULOOM_SOURCE=demo .venv/bin/python -m uvicorn app.main:app --port 8000
```

Open <http://127.0.0.1:8000/>. Both demo programmes are already there: at
start the server stored the four bundled captures in the `data/` folder of
this checkout (set `CURRICULOOM_DATA` to keep them elsewhere) and ran the
checks on them (see above). Open one from **Dumps** and read its *Validation report*, or
compare the two years of a programme with *Compare two snapshots* on that page.
A snapshot id starts with the time it was stored. When two snapshots of a
programme are stored in the same second, as the start-up seeding does, the
second id gets `-2`: the suffix only keeps the ids apart and says nothing about
the academic year. The year is on each snapshot's page and in the *Compare*
selectors; the Dumps list and `app.cli list` do not show it.

**New snapshot** (`/snapshot/new`) stores a snapshot only when its content
differs from the latest one of the same programme and year. The demo data does
not change, so creating one of the bundled captures again answers "No change
since …" and links to the snapshot that is already stored. To watch a snapshot
being created, start with an empty data directory and `CURRICULOOM_DEMO_SEED=0`.

With Docker:

```bash
docker compose up --build
```

The compose file sets `CURRICULOOM_SOURCE: demo`, publishes the UI on
`127.0.0.1:8000` only, and keeps snapshots in `./data`.

The image bundles typst, which is pinned for x86_64 only, so the build stops with
a clear message on any other architecture. On an arm64 host build for the
emulated platform: `docker build --platform linux/amd64 -f docker/Dockerfile .`
(or `DOCKER_DEFAULT_PLATFORM=linux/amd64 docker compose up --build`).

With podman, build with `podman build --format docker` so the image's HEALTHCHECK is kept (podman's default OCI format drops it).

**Data directory permissions.** The container runs as uid 1000 with a read-only
root filesystem. `/data` is the only place where it can keep anything (`/tmp`
is an in-memory scratch area that is gone when the container stops). The
repository ships an empty `data/` folder for this reason: a fresh clone owns
it as you, and on the usual Linux host (your user is uid 1000) `docker compose
up` works as it is. If your user is not uid 1000 (check with `id -u`), or
`./data` does not exist and Docker created it as root, the container prints
the fix and exits. The compose file restarts a stopped container, so the
message repeats in `docker compose logs` until the folder is fixed:

```bash
mkdir -p data && sudo chown 1000:1000 data
```

Alternatively replace the bind mount with a named volume (`volumes: - curriculoom-data:/data`
plus a top-level `volumes:` entry), which Docker creates with the right owner.
Snapshots then live in Docker's volume store instead of `./data`, so back that up
with `docker cp` or `docker run` rather than copying a folder.

Command line (same data directory):

```bash
export CURRICULOOM_SOURCE=demo
.venv/bin/python -m app.cli source
.venv/bin/python -m app.cli snapshot --programme 1000
.venv/bin/python -m app.cli list
.venv/bin/python -m app.cli validate <dump_id>
.venv/bin/python -m app.cli export-all --out archive.zip
```

- `source` shows which source is active, and its status.
- `snapshot --programme 1000` stores a demo snapshot (use 2000 for the other
  demo programme). It exits with 4 when the data has not changed, and then
  stores nothing.
- `list` shows the stored snapshots; `validate` takes an id from it.
- `export-all` writes every stored snapshot into one zip.

`validate` prints a summary of every check and exits with 2 when a check
failed or could not be run. Every bundled demo snapshot has failing checks on
purpose, so 2 is the expected result there, not an error of the command.

## The checks

This release has five checks. Their ids are stable identifiers (reports stored before an earlier renumbering are translated when read). The ids in the gaps belong to checks that are not part of this release; nothing here needs them. Details are in
[the user guide](docs/USER_GUIDE.md#checks).

| Id  | Check |
|-----|-------|
| R04 | Course ILOs connected to programme ILOs |
| R05 | Course goals are unique |
| R06 | Assessment weights sum to 100% |
| R07 | Required fields are filled |
| R12 | Orphan / remnant / ghost-assessed goals |

The report form leaves the orphan-goal check (R12) unticked by default, and every
checks report states which checks were left out. A diff report compares course
data only: it ignores the check, verdict and acknowledgement choices of the form.

A `pass` means that the condition of that one check holds, nothing more. The
checks do not read the credit or workload figures, do not compare a course with
its description in any other system, and judge a document only as empty or not
empty. `manual` means the tool could not decide and a person has to look.

## Provenance recorded with your data

Acknowledgements record the identity the UI authenticated: the HTTP Basic user
name, or the fixed word `local` when authentication is off. Audit entries and manifests also carry
the user reported by the snapshot source, if it reports one (the demo source
reports a fictional examiner). The program does not record the operating-system
user name or host name of the machine running it. Treat an archive or export as
containing these names before you share it.

## Tests

Run them from the repository root:

```bash
.venv/bin/pip install --require-hashes -r requirements-dev.txt
.venv/bin/python -m pytest -q -rs
```

The tests that compile a PDF report and read it back need `typst` (0.13.1) and
`pdftotext` (poppler-utils) on `PATH`; without them 11 tests are skipped, and
`-rs` lists them.

Tests never touch the network and never write into `data/`: every data path
points into pytest's temporary directory for the whole run. A guard
(`tests/fsguard.py`) refuses any deletion, move or `chmod` that Python code
attempts outside that directory during the run. It does not cover plain writes
or child processes.

`docker/smoke-test.sh` builds the image, starts it with `docker compose`,
creates a snapshot through the web form and checks the seeded demo programmes.
It needs an empty `data/` folder and leaves its snapshots there.

What is and is not tested:

- The suite is run on Linux with Python 3.12 (the version in the image, and
  the only one CI uses) and, by hand outside CI, with 3.14.
  It has not been run on macOS or Windows.
- The image is built and started on x86_64 only (see the typst note above).
- There is no test against a live data source: this distribution has none.
- `.github/workflows/ci.yml` runs the suite, an image vulnerability scan and
  the smoke test. It is started by hand; nothing runs on a push or a pull
  request.

## Configuration

All settings are environment variables read in `app/config.py` (and
`app/reports/compile.py` for the typst ones, `app/sources/api.py` for the two
`CURRICULOOM_SOURCE_API_*` ones).

| Variable | Default | Meaning |
|----------|---------|---------|
| `CURRICULOOM_SOURCE` | `api` | Snapshot source: `demo` (fictional, bundled) or `api` (not configured here). |
| `CURRICULOOM_DEMO_SEED` | on | Demo mode only: at server start, store the bundled demo captures the data directory lacks, once per change of the bundled demo set (adds only). `0`/`off` turns it off. |
| `CURRICULOOM_RULES` | all | Checks in force: empty/`all`, `none`, or a list such as `R04,R06`. Unknown ids refuse to start. |
| `CURRICULOOM_ROOT` | repository root | Project root. |
| `CURRICULOOM_DATA` | `<root>/data` | Where snapshots, the index, the audit log and reports live. An empty value counts as unset, here and for the other three path settings. |
| `CURRICULOOM_OVERRIDES_DB` | `<data>/overrides.sqlite` | Acknowledgements store. |
| `CURRICULOOM_REPORTS` | `<data>/reports` | Generated reports. |
| `CURRICULOOM_REPORTS_KEEP` | `20` | Report directories kept; older ones are pruned. Like every numeric setting below, a value that is not a whole number refuses to start. |
| `CURRICULOOM_UI_USER` | `reviewer` | User name for HTTP Basic auth. |
| `CURRICULOOM_UI_PASSWORD` | empty | Setting it enables HTTP Basic auth on the HTML UI. Use only behind TLS. |
| `CURRICULOOM_AUTH` | empty | Identity backend: `open` or `basic` (empty = basic if a password is set, else open). Unknown values refuse to start. |
| `CURRICULOOM_API_TOKEN` | empty | Bearer token for the JSON API under `/api/v1`. Empty = every endpoint except `/api/v1/health` answers 503. |
| `CURRICULOOM_SOURCE_API_URL` | empty | Reserved for a future input API integration; read, but nothing uses it yet. |
| `CURRICULOOM_SOURCE_API_TOKEN` | empty | Reserved credential for that input integration (separate from `CURRICULOOM_API_TOKEN`, which only guards the output JSON API). Nothing uses it yet. |
| `CURRICULOOM_MAX_SNAPSHOTS_PER_HOUR` | `30` | New snapshots allowed per rolling hour across the archive (web and CLI); `0` = no cap. |
| `CURRICULOOM_MAX_CONCURRENT_EXPORTS` | `1` | Whole-archive exports that may run at once; others get HTTP 429. |
| `CURRICULOOM_MAX_BODY_BYTES` | `1048576` | Largest request body accepted on any non-GET request; larger gets HTTP 413. `0` = no cap. |
| `CURRICULOOM_MAX_OVERRIDE_ROWS` | `100000` | Most acknowledgements the store holds; new ones past it are refused (HTTP 409); existing ones can still be changed; nothing is deleted. `0` = no cap. |
| `CURRICULOOM_MAX_ACK_CHANGES_PER_HOUR` | `600` | Acknowledgements set or cleared per rolling hour, counted in the running process; more are refused (HTTP 429). Each change is one line in the audit log, which is never trimmed. `0` = no cap. |
| `CURRICULOOM_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Comma list of accepted `Host` header values (`host` or `host:port`); any other Host is answered 400, which stops DNS-rebinding pages from reaching a local instance. Set it to the name(s) users reach the app by; `*` turns the check off. `/healthz` is answered under any Host, so a container health check needs no entry. A reverse proxy must pass the original `Host` header through (for example `proxy_set_header Host $host;` in nginx). |
| `CURRICULOOM_DEBUG` | off | Local-dev browser auto-reload. Never set it in production. |
| `CURRICULOOM_TYPST` | `typst` | Path of the typst binary used for PDF reports. |
| `CURRICULOOM_TYPST_TIMEOUT` | `120` | Seconds before a PDF compile is abandoned: a positive number, decimals allowed. Anything else refuses to start. |

PDF reports need [typst](https://typst.app/) (0.13.1 is installed in the Docker
image). Markdown reports need nothing extra.

## Running it for other people

The defaults are for one person on one machine: the UI is open and the port is
bound to loopback. Before you put it on a network, set
`CURRICULOOM_UI_PASSWORD`, serve it over TLS, and set
`CURRICULOOM_ALLOWED_HOSTS`. The application has no general request rate limit
of its own. What it caps is what grows the data directory: new snapshots and
acknowledgement changes per hour, the number of acknowledgements, report
folders and running jobs (see the table above). The audit log
(`data/audit.jsonl`) is append-only and never trimmed, and snapshots are never
deleted, so put a rate limit in the proxy in front of it and watch the size of
the data directory. Run a single server process: jobs and their limits live in
the process.

Pages are sent with `Cache-Control: no-store`, whether the login is this
application's own or a proxy's. The container starts the server through
`app/serve.py`, which is uvicorn with the same arguments; it ends with status
0 when it is stopped, also under a container security profile that does not
let a process signal itself (see that file).

## Licence

Curriculoom is source-available under the O'Saasy licence: MIT-style permissions,
with one extra condition. You may not offer the software (or a modified version) to
third parties as a competing hosted or SaaS product. See [LICENSE.md](LICENSE.md).

## Third-party software

See [THIRD-PARTY.md](THIRD-PARTY.md) for bundled third-party files and licences.

## Changes and pull requests

This repository is published as release snapshots from a separate development
tree, so pull requests are not merged here. Bug reports are welcome as issues;
a fix appears in the next release. Security problems: see
[SECURITY.md](SECURITY.md).

## Documentation

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) - using the web UI and CLI
