from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path



def _bare_filename(name: str) -> bool:
    return (bool(name) and "\x00" not in name and "/" not in name
            and "\\" not in name and name not in (".", "..")
            and Path(name).name == name)


def verify_dump(dump) -> dict:
    raw_dir = dump.raw_dir
    claimed: set[str] = set()
    ok = 0
    mismatched: list[str] = []
    missing: list[str] = []
    unhashed: list[str] = []
    invalid: list[str] = []
    for rec in dump.manifest().get("requests") or []:
        name = str(rec.get("file") or "")
        if not name.strip():
            continue
        if not _bare_filename(name):
            invalid.append(ascii(name))
            continue
        claimed.add(name)
        path = raw_dir / name
        if not path.exists():
            missing.append(name)
            continue
        expected = (rec.get("sha256") or "").strip()
        if not expected:
            unhashed.append(name)
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            ok += 1
        else:
            mismatched.append(name)
    on_disk = {p.name for p in raw_dir.glob("*") if p.is_file()} if raw_dir.is_dir() else set()
    unexpected = sorted(on_disk - claimed)
    return {
        "dump_id": dump.dump_id,
        "checked": len(claimed),
        "ok": ok,
        "mismatched": sorted(mismatched),
        "missing": sorted(missing),
        "unhashed": sorted(unhashed),
        "unexpected": unexpected,
        "invalid": sorted(invalid),
        "clean": not (mismatched or missing or unexpected or invalid),
    }


def _verify_report(result: dict) -> None:
    if not result["checked"] and result["clean"]:
        print(f"OK      {result['dump_id']}  0 files checked (no raw evidence archived)")
        return
    bits = [f"{result['checked']} files", f"{result['ok']} ok"]
    for label, key in (("MISMATCHED", "mismatched"), ("missing", "missing"),
                       ("unhashed", "unhashed"), ("unexpected in raw/", "unexpected"),
                       ("invalid file name", "invalid")):
        if result.get(key):
            bits.append(f"{len(result[key])} {label}")
    status = "OK    " if result["clean"] else "FAILED"
    print(f"{status}  {result['dump_id']}  {', '.join(bits)}")
    for key in ("mismatched", "missing", "unhashed", "unexpected", "invalid"):
        for name in result.get(key, ()):
            print(f"    {key}: {name}", file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="curriculoom")
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser(
        "validate", help="run the selected checks on a complete snapshot",
        description="Run the selected checks on one snapshot and print the summary. "
                    "Refuses (exit 2) a snapshot that is not complete or not readable; "
                    "also exits 2 when any check fails or could not be run.")
    v.add_argument("dump_id", help="snapshot id (see `list`)")

    sub.add_parser("index", help="rebuild the SQLite index from all dumps")
    sub.add_parser("list", help="list dumps")

    e = sub.add_parser("export", help="write one snapshot as a zip")
    e.add_argument("dump_id")
    e.add_argument("--out", type=Path, default=None,
                   help="output path (default <dump_id>.zip)")

    ea = sub.add_parser("export-all", help="write the whole archive as a zip")
    ea.add_argument("--out", type=Path, default=None,
                    help="output path (default curriculoom-archive.zip)")

    vy = sub.add_parser("verify", help="re-hash raw responses against the manifest")
    vy.add_argument("dump_id", nargs="?", default=None)
    vy.add_argument("--all", action="store_true", dest="all_dumps",
                    help="verify every dump in the archive")

    sub.add_parser("source", help="show the active snapshot source status")
    sn = sub.add_parser("snapshot", help="store a snapshot from the active source")
    sn.add_argument("--programme", required=True)
    sn.add_argument("--academic-year", default="")
    sn.add_argument("--label", default="")
    sn.add_argument("--force", action="store_true",
                    help="store even if the content equals the latest snapshot of "
                         "the same programme, academic year and scope")

    args = ap.parse_args(argv)

    if args.cmd in ("source", "snapshot"):
        from app.sources import registry
        from app.sources.base import SnapshotRequest, SourceNotConfigured
        try:
            source = registry.active_source()
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        st = source.status()
        if args.cmd == "source":
            print(f"{st.kind}: {st.state} - {st.detail}")
            return 0 if st.state == "ready" else 3
        try:
            from app.sources.ingest import (DuplicateSnapshot, SnapshotRateLimited,
                                            store_snapshot)
            dump = store_snapshot(source.fetch(SnapshotRequest(
                programme_id=args.programme, academic_year=args.academic_year,
                label=args.label)), force=args.force)
        except DuplicateSnapshot as exc:
            print(f"{exc} (use --force to store it anyway)", file=sys.stderr)
            return 4
        except SnapshotRateLimited as exc:
            print(str(exc), file=sys.stderr)
            return 5
        except SourceNotConfigured as exc:
            print(str(exc), file=sys.stderr)
            return 3
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(dump.dump_id)
        return 0

    if args.cmd == "validate":
        from app.store.archive import DumpInProgress, UnsupportedVocabulary, get_dump
        from app.validation.engine import run_validation
        from app.validation import selection
        try:
            selection.validate()
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if not selection.selected_ids():
            print("no checks are selected (CURRICULOOM_RULES=none), so nothing "
                  "would be validated", file=sys.stderr)
            return 3
        dump = get_dump(args.dump_id)
        if not dump:
            print(f"no such dump: {args.dump_id}", file=sys.stderr)
            return 1
        from app import coverage
        from app.validation.engine import refusal
        why = refusal(dump)
        if why:
            print(why, file=sys.stderr)
            return 2
        try:
            results = run_validation(dump)
        except (RuntimeError, UnsupportedVocabulary, DumpInProgress) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        dump.write_validation(results)
        summary = coverage.with_scope(results.get("summary", {}), dump.manifest())
        print(json.dumps(summary, indent=2))
        return 2 if summary.get("fail") or summary.get("error") else 0

    if args.cmd == "index":
        from app.store.index import rebuild
        rebuild()
        print("index rebuilt")
        return 0

    if args.cmd == "list":
        from app.store.archive import list_dumps
        for dump in list_dumps():
            m = dump.manifest()
            print(f"{dump.dump_id}  status={m.get('status')}  "
                  f"user={((m.get('source_user') or {}).get('name'))}  "
                  f"programme={((m.get('programme') or {}).get('name'))}")
        return 0

    if args.cmd == "export":
        from app.store.archive import get_dump
        from app.store import export
        dump = get_dump(args.dump_id)
        if not dump:
            print(f"no such dump: {args.dump_id}", file=sys.stderr)
            return 1
        out = args.out or Path(f"{dump.dump_id}.zip")
        with out.open("wb") as f:
            n = export.write_dump_zip(dump, f)
        print(f"wrote {out} ({n} files)")
        return 0

    if args.cmd == "export-all":
        from app.store import export
        out = args.out or Path("curriculoom-archive.zip")
        with out.open("wb") as f:
            n_dumps, n_files = export.write_archive_zip(f)
        print(f"wrote {out} ({n_dumps} dumps, {n_files} files)")
        return 0

    if args.cmd == "verify":
        from app.store.archive import get_dump, list_dumps
        if args.all_dumps:
            dumps = list_dumps()
        elif args.dump_id:
            dump = get_dump(args.dump_id)
            if not dump:
                print(f"no such dump: {args.dump_id}", file=sys.stderr)
                return 1
            dumps = [dump]
        else:
            print("verify needs a dump id or --all", file=sys.stderr)
            return 1
        bad = 0
        empty = 0
        for dump in dumps:
            result = verify_dump(dump)
            _verify_report(result)
            bad += 0 if result["clean"] else 1
            empty += 1 if (result["clean"] and not result["checked"]) else 0
        noun = "dump" if len(dumps) == 1 else "dumps"
        if bad:
            print(f"{bad} of {len(dumps)} {noun} FAILED verification", file=sys.stderr)
            return 2
        if empty == len(dumps):
            print(f"{len(dumps)} {noun}: 0 files checked (no raw evidence archived)")
        elif empty:
            print(f"{len(dumps) - empty} of {len(dumps)} {noun} verified clean; "
                  f"{empty} had 0 files checked (no raw evidence archived)")
        else:
            print(f"{len(dumps)} {noun} verified clean")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
