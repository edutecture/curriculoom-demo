# User guide

Curriculoom is for reviewers of programme and course syllabus data. This guide
covers the web UI and the command line. In this distribution snapshots come from
the fictional **demo** source (`CURRICULOOM_SOURCE=demo`); see the README. The
demo has two programmes, 1000 (Master in Applied Demo Studies) and 2000
(Bachelor in Demo Sciences), each with two academic years (2025-2026 and
2026-2027), one *final* capture per year and two courses. In demo mode the
server stores these captures when it starts, so both programmes are on the
dashboard and the Dumps page from the first visit (see the README).

## Vocabulary

- **Snapshot** (also called a *dump* in the UI and the files): one capture of
  one programme in one academic year. Snapshots are permanent and are never
  edited; only the derived `validation.json` can be re-created.
- **Academic year**: a school year such as `2025-2026`, recorded on the snapshot.
- **Check** (rule): one automated test over a snapshot, identified by `R04`,
  `R06`, and so on. See [Checks](#checks).
- **Finding**: one result of a check, with a status (`pass`, `fail`, `warn`,
  `manual`, `na`, `error`) and evidence.
- **ILO** (intended learning outcome): a learning goal. *Programme ILOs*
  belong to the programme; a course declares its own goals (*course ILOs*),
  and each of those should be connected to one or more programme ILOs.
- **Acknowledgement**: a reviewer's note that a finding is acceptable. It is
  display-only, kept separate from the snapshot, and keyed by academic year,
  course code, check id and finding, so it applies to every later snapshot of
  the same academic year. The next academic year starts without it; the page
  then shows that it was given last year. More about what it covers is under
  [Acknowledgements](#acknowledgements) below.

## Pages

| Page | Path | What it does |
|------|------|--------------|
| Dashboard | `/` | Latest snapshot and its validation summary; rebuild the index. |
| New snapshot | `/snapshot/new` | Create a snapshot from the active source (demo programmes, years and captures). |
| Dumps | `/dumps` | All snapshots, grouped by programme; open, compare, export. |
| Snapshot | `/dumps/<id>` | Manifest, counts, programme outline; run or re-run validation; downloads. |
| Validation report | `/dumps/<id>/validation` | All findings by check, with acknowledgement and copy buttons. |
| Course, assessment | `/dumps/<id>/courses/<id>`, `/dumps/<id>/assessments/<id>` | One course or assessment with its details and missing required fields. Another part of the outline that is shown as a link has its page at `/dumps/<id>/outline/<id>`; parts shown as plain text, such as the programme itself, have none. |
| Courses | `/courses`, `/courses/<code>` | Courses across snapshots; each course page lists every check and the years it appears in. |
| Course diff | `/courses/<code>/diff` | What changed in a course between two snapshots (also `diff.md`; without `a` and `b` both take the two newest snapshots of one programme that hold the course). A course that only one of the two snapshots holds reads as added or removed. |
| Compare | `/compare` | Pairwise comparison of any two snapshots; reached from *Dumps* (*Compare two snapshots*). |
| Course information | `/fields` | The list of course details, with their help text. |
| One detail, every course | `/fields/values` | One course detail for every course of an academic year, optionally beside a second year with the changes marked word by word. No menu links to it: open it by its address. |
| Reports | `/reports` | Build a circulatable report (Markdown or PDF). |
| Audit log | `/audit` | Append-only log of what happened (snapshots stored, acknowledgements set, ...). |

## Typical workflow

1. **Open or create a snapshot.** In demo mode the bundled captures are stored
   when the server starts, so *Dumps* already lists them. To create one, open
   *New snapshot*, choose a demo programme (1000 or 2000), academic year and
   capture, then *Create demo snapshot*. A job page shows progress and links
   to the stored snapshot. An unchanged capture is not stored twice: the job
   then says "No change since …" and links to the snapshot already stored. If
   the page says creating snapshots is not configured, the data source is
   `api`: set `CURRICULOOM_SOURCE=demo`.
2. **Run the checks.** On the snapshot page press *Run validation* (the job
   also validates automatically after creation). Open the *Validation report*.
3. **Read findings.** Within a check the findings are not sorted by status:
   they come in the order the check produces them, mostly course by course
   (R04 lists its failures per goal before its per-course verdicts), so a pass
   can stand above a warning. The status and counts of each check, and the
   status filters at the top of the report, show what is open. The evidence
   explains the finding. *Copy* buttons produce paste-ready text for the
   course owner.
4. **Acknowledge.** For a finding you accept, set an acknowledgement, with a
   note saying why if you like. It is shown as "OK despite fail/warn" and does
   not change the counts in the snapshot. The previous year's verdict is shown
   next to the same course.
5. **Compare.** Use *Compare two snapshots* on the *Dumps* page, or a course's
   diff page, to see changes between two snapshots of the same programme. Both
   say so when the two snapshots are of different programmes, and when a
   snapshot holds two courses with the same code (only the first is compared).
   Assessments of one course that share a name are listed as "Exam",
   "Exam (2)" and so on; one that did not change is compared with itself. A
   programme ILO that was reworded is no change of a course, and the overview
   marks the courses that connect to it.
6. **Circulate.** In *Reports*, choose a kind (*checks* for one snapshot or *diff*
   for two), the checks, verdicts, courses and page size, and a format. The report
   is one self-contained file. PDF needs typst; if it is missing, or the compile fails, the job fails
   with a clear message. The failed job page offers no download, but the
   `.typ` source is kept at `/reports/<job>/report.typ` (the job id is in the
   job page's address). A diff report compares course data only: it ignores
   the checks, verdicts and acknowledgement choices of the form.

## Downloads

From a snapshot page: the whole snapshot as a `.zip`;
`assessments-per-ilo.csv` (distinct assessments per programme ILO, split by
assessment purpose); `ilo-coverage.csv` (a TRUE/FALSE grid of courses against
programme ILOs). From *Courses*: `findings.csv` and `actions.md`, each for one
snapshot, the newest validated one of the year shown. `findings.csv` has every
finding; `actions.md` has only the failures unless you open it as
`actions.md?status=` (everything) or, for example, `actions.md?status=warn`
(one status). Both mark acknowledged findings and carry their notes, so an
acknowledged warning and its note are missing from the default `actions.md`.
From a course diff: `diff.md`. From *Dumps*: `/dumps/export.zip` for every
snapshot in the archive. The snapshot ZIPs (one snapshot or the whole archive)
hold snapshots only: acknowledgements and the audit log are not in them (see
[Acknowledgements](#acknowledgements)).

`assessments-per-ilo.csv` starts with an `assessment purpose` column and
`ilo-coverage.csv` with `code` and `name` (the course); every further column
is one programme ILO. An ILO of another curriculum than the snapshot's own
carries its programme's name in brackets, and a head that would repeat another
one has the ILO's id added.

## Acknowledgements

An acknowledgement says "this finding is acceptable" for one course, one check
and one academic year. Set it with the OK box next to a finding.

- **A note.** The field under the OK box takes the reason, in one line of at
  most 300 characters; it is optional. Type it before ticking the box, or
  change it later with *Save note*. The note is shown next to the finding and
  printed in `findings.csv`, `actions.md` (which lists only failures unless
  asked otherwise; see [Downloads](#downloads)) and the checks report, and it
  is in the audit log. Ticking the box is what acknowledges: Enter in the field
  does not. A note belongs to the acknowledgement it was given with; a finding
  that is un-ticked and ticked again starts without one.

- **What it is tied to.** The academic year, the course code, the check and
  the finding. A finding about the course as a whole has one key per check. A
  finding about one assessment is tied to that assessment's name. A finding
  about one goal is tied to the goal's abbreviation together with the first 80
  characters of its description: rewording those makes it a new finding that
  has to be acknowledged again, while a change further on in a long
  description does not.
- **What it keeps covering.** It is not tied to the verdict or to the text of
  the finding: if a later snapshot of the same year makes the same check
  report something else for that course, the acknowledgement still covers it.
  Look at the acknowledged rows again after a new snapshot of the same year.
  The audit log records, for every acknowledgement, the snapshot it was set
  on and the verdict and text it was set for.
- **Only findings about a course can be acknowledged.** A finding about the
  programme as a whole, or about a goal that no course declares, has no OK
  box, on the report or on any course page.
- **A pass cannot be acknowledged.** The box is offered on findings that ask
  for something; an acknowledgement that is already there can always be
  cleared.
- **A finding that several courses share** (a goal that two courses declare)
  is acknowledged per course, on each course's page. The validation report,
  `findings.csv` and `actions.md` count it as acknowledged once every one of
  those courses has acknowledged it, and say for which of them that was done
  until then.
- **Courses are identified by their code.** Two programmes that use the same
  course code in the same academic year share the acknowledgements of that
  course, and *Courses* lists it once.
- **Where they are kept.** In `overrides.sqlite` in the data directory, not in
  the snapshots. The exports do not contain them: back that file up together
  with the data directory.
- **A limit.** At most `CURRICULOOM_MAX_ACK_CHANGES_PER_HOUR` changes per hour
  are accepted (600 unless set otherwise), because every change is a line in
  the audit log.

## Checks

This release has five checks. An id keys the acknowledgements and is written
into every stored `validation.json`. The checks were renumbered once, in an
earlier release: a report or acknowledgement stored before that carries the
old ids (old R06 is today's R04, old R13 is today's R06), and the program
translates them when it reads them, without changing the stored files. Since
then an id is never reused for another check. The ids in the gaps belong to checks that are
not part of this release.

Every finding has one status: `pass`, `fail`, `warn`, `manual` (a person has
to look), `na` (nothing to check) or `error` (the check itself crashed; the
traceback is in the audit log). A check's own status is the worst of its
findings, in the order fail, error, warn, manual, pass, na. Every course and
assessment in the snapshot is judged, also one marked archived or not visible
at the source.

- **R04 - Course ILOs connected to programme ILOs.** Every goal a course
  references must be connected to at least one programme ILO that is in the
  snapshot. `fail` per goal with no connection, with a connection to an ILO
  that is gone, or missing from the snapshot; one `pass` per course whose
  goals are all connected. A course offered again under the same name (marked
  as a repeat or copy) is judged together with its other offerings: their
  goals are combined and the group gets one course verdict. `na` when the
  course, or that combined group, has no goals at all.
- **R05 - Course goals are unique.** No two goals of one curriculum may share
  an abbreviation (ignoring case) or a description (ignoring case and
  whitespace). `warn` per group of duplicates; one programme-level `pass` when
  there are none. Empty abbreviations and descriptions are not compared. Goals
  of another curriculum that no course or assessment in the snapshot refers
  to are left out: duplicates among only
  those goals do not count, and the pass says how many were left out.
- **R06 - Assessment weights sum to 100%.** Per course, every assessment needs
  a weight from 0 to 100 (0 for one that does not count) and the weights must
  add up to 100 (99.5 to 100.5). `warn` for a missing or unreadable weight, for
  a weight below 0 or above 100 (even when the sum is 100), and for a sum
  outside that range; `pass` per course when none of these occurs. A course
  without assessments of its own is `manual`, unless it has sub-courses: then
  it is `na` and each sub-course is judged as a course. A weight may be
  written `40`, `40%` or `12,5`.
- **R07 - Required fields are filled.** Every field marked required that a
  course or assessment carries in the snapshot must have a value. Fields
  hidden on that record and section headings are not judged, and a field the
  record does not carry at all is not reported. `warn` per course or
  assessment with empty required fields; its text also names any required
  document that could not be checked. `manual` when the only problem is a
  required document that the source holds but whose text is not in the
  snapshot. One programme-level `pass` when nothing is reported.
- **R12 - Orphan, remnant and ghost-assessed goals.** The goals must agree
  with the courses and assessments: a goal a course declares but no
  assessment covers is a `warn`; a goal an assessment grades while no course
  declares it, or that its own course does not declare, is a `fail`. Goals
  nothing refers to are counted once, as `manual`. Reports leave this check
  out unless it is ticked.

A `pass` means that the condition of that one check holds, nothing more.

## Selecting checks

`CURRICULOOM_RULES=R04,R06` restricts the checks that run and are shown; `none`
turns validation off; the default is every check shipped. Report forms offer the
same selection per report.

## Command line

```
python3 -m app.cli validate <dump_id>          run the checks on a snapshot (exit 2: a check failed or could not be run)
python3 -m app.cli index                       rebuild the SQLite index
python3 -m app.cli list                        list snapshots
python3 -m app.cli export <dump_id> [--out f.zip]
python3 -m app.cli export-all [--out f.zip]
python3 -m app.cli verify [<dump_id>] [--all]  re-hash the stored source responses against the manifest
python3 -m app.cli source                      show the active source and its status
python3 -m app.cli snapshot --programme ID [--academic-year AY] [--label L]
```

Take a `<dump_id>` from `list`. On the bundled demo snapshots `validate`
exits with 2, because some checks fail there on purpose.

`verify` checks the raw responses of a data source, when a snapshot has them.
Snapshots from the demo source have none, so it reports that nothing was
checked; `manifest.json` and `model.json` are not hashed.

`snapshot` exits with code 3 when the data source is not configured, 4 when the
content equals the latest snapshot of that programme and year (nothing is
stored; `--force` stores it anyway) and 5 when the hourly limit is reached.
Everything reads `CURRICULOOM_DATA` (default: the `data` folder of the
repository, whatever the working directory), so point it at a scratch directory
when experimenting. In the container the working directory is read-only: give
`export` and `export-all` an `--out` path under `/data`.

## Access control

By default the UI is open, which is fine on localhost. To require a login set
`CURRICULOOM_UI_PASSWORD` (HTTP Basic; user `reviewer` unless
`CURRICULOOM_UI_USER` is set) and serve it over TLS only. The JSON API under
`/api/v1` is separate: it is disabled until `CURRICULOOM_API_TOKEN` is set, then
needs `Authorization: Bearer <token>`. `/healthz` and `/static` are always open,
and `/healthz` answers under any host name.
The interactive API pages (`/docs`, `/redoc`) are switched off; the
machine-readable description `/openapi.json` is served only when a login is
configured, and only behind it.

## JSON API

`GET /api/v1/health` (open), then with the bearer token: `/dumps`,
`/dumps/<id>`, `/dumps/<id>/model`, `/dumps/<id>/validation`, `/courses`,
`/courses/<code>`, `/courses/<code>/diff`, `/jobs/<id>` and `/rules`.
