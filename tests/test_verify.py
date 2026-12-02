from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from app import cli, config
from app.store import archive

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DUMP_ID = "20260101T000000Z__programme-1000__demo"
FIXTURE_DUMP_DIR = PROJECT_ROOT / "tests" / "fixtures" / "dumps" / FIXTURE_DUMP_ID

RAW_BODIES = {
    "one.bin": b"first sample body",
    "two.bin": b"second sample body",
    "three.bin": b"third sample body",
}


def stage_dump(dump_id: str = FIXTURE_DUMP_ID) -> archive.Dump:
    dest = config.DUMPS_DIR / dump_id
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(FIXTURE_DUMP_DIR, dest)
    dump = archive.Dump(dest)
    dump.raw_dir.mkdir(exist_ok=True)
    requests = []
    for name, body in RAW_BODIES.items():
        (dump.raw_dir / name).write_bytes(body)
        requests.append({"file": name, "sha256": hashlib.sha256(body).hexdigest()})
    requests.append({})
    manifest = dump.manifest()
    manifest["requests"] = requests
    dump.write_manifest(manifest)
    return dump


def flip_a_byte(path: Path) -> None:
    body = bytearray(path.read_bytes())
    body[5] ^= 0x01
    path.write_bytes(bytes(body))


def tree_fingerprint(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_clean_dump_verifies_ok(tmp_data, capsys):
    stage_dump()
    rc = cli.main(["verify", FIXTURE_DUMP_ID])
    out = capsys.readouterr().out
    assert rc == 0
    assert f"OK      {FIXTURE_DUMP_ID}  3 files, 3 ok" in out
    assert "1 dump verified clean" in out


def test_flipped_byte_is_reported_and_exits_non_zero(tmp_data, capsys):
    dump = stage_dump()
    flip_a_byte(dump.raw_dir / "two.bin")
    rc = cli.main(["verify", FIXTURE_DUMP_ID])
    captured = capsys.readouterr()
    assert rc != 0 and rc == 2
    assert "FAILED" in captured.out and "1 MISMATCHED" in captured.out
    assert "2 ok" in captured.out
    assert "mismatched: two.bin" in captured.err


def test_missing_file_is_reported(tmp_data, capsys):
    dump = stage_dump()
    (dump.raw_dir / "three.bin").unlink()
    rc = cli.main(["verify", FIXTURE_DUMP_ID])
    captured = capsys.readouterr()
    assert rc == 2
    assert "3 files, 2 ok, 1 missing" in captured.out
    assert "missing: three.bin" in captured.err


def test_file_the_manifest_never_mentions_is_an_anomaly(tmp_data, capsys):
    dump = stage_dump()
    (dump.raw_dir / "stowaway.bin").write_bytes(b"{}")
    rc = cli.main(["verify", FIXTURE_DUMP_ID])
    captured = capsys.readouterr()
    assert rc == 2
    assert "1 unexpected in raw/" in captured.out
    assert "unexpected: stowaway.bin" in captured.err


def test_verify_all_covers_every_dump_and_fails_on_one_bad(tmp_data, capsys):
    good = stage_dump("20280101T000000Z__programme-1000__good")
    bad = stage_dump("20290101T000000Z__programme-1000__bad")
    flip_a_byte(bad.raw_dir / "one.bin")
    rc = cli.main(["verify", "--all"])
    captured = capsys.readouterr()
    assert rc == 2
    assert f"OK      {good.dump_id}" in captured.out
    assert f"FAILED  {bad.dump_id}" in captured.out
    assert "1 of 2 dumps FAILED verification" in captured.err


def test_verify_writes_nothing(tmp_data):
    stage_dump()
    before = tree_fingerprint(config.DUMPS_DIR)
    assert cli.main(["verify", "--all"]) == 0
    assert tree_fingerprint(config.DUMPS_DIR) == before
    assert not config.AUDIT_LOG.exists()


def test_unknown_dump_and_missing_target_are_usage_errors(tmp_data, capsys):
    assert cli.main(["verify", "no-such-dump"]) == 1
    assert "no such dump" in capsys.readouterr().err
    assert cli.main(["verify"]) == 1
    assert "needs a dump id or --all" in capsys.readouterr().err


def test_verify_dump_result_shape(tmp_data):
    dump = stage_dump()
    result = cli.verify_dump(dump)
    assert result == {
        "dump_id": FIXTURE_DUMP_ID, "checked": 3, "ok": 3,
        "mismatched": [], "missing": [], "unhashed": [], "unexpected": [],
        "invalid": [], "clean": True,
    }


def test_a_file_that_is_not_a_bare_name_is_invalid_and_never_opened(
        tmp_data, tmp_path, capsys, monkeypatch):
    outside = tmp_path / "outside-secret.txt"
    outside.write_bytes(b"not archive evidence")
    digest = hashlib.sha256(outside.read_bytes()).hexdigest()
    dump = stage_dump()
    hostile = ["../../../" + str(outside).lstrip("/"), str(outside),
               "sub/one.bin", "..\\x.bin", "..", ".", "a\x00b.bin"]
    manifest = dump.manifest()
    for name in hostile:
        manifest["requests"].append({"file": name, "sha256": digest})
    dump.write_manifest(manifest)

    touched = []
    real_exists, real_read = Path.exists, Path.read_bytes
    monkeypatch.setattr(Path, "exists",
                        lambda self: touched.append(str(self)) or real_exists(self))
    monkeypatch.setattr(Path, "read_bytes",
                        lambda self: touched.append(str(self)) or real_read(self))

    result = cli.verify_dump(dump)
    assert len(result["invalid"]) == len(hostile)
    assert result["clean"] is False
    assert result["ok"] == 3 and result["checked"] == 3
    assert not [t for t in touched if "outside-secret" in t or ".." in t]

    rc = cli.main(["verify", FIXTURE_DUMP_ID])
    captured = capsys.readouterr()
    assert rc == 2
    assert f"{len(hostile)} invalid file name" in captured.out
    assert "invalid:" in captured.err
