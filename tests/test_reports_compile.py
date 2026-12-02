from __future__ import annotations

from pathlib import Path

import pytest

from app.reports import compile as rcompile
from app.reports.doc import ReportDoc, Row, Section
from app.reports.render_typst import render

requires_typst = pytest.mark.skipif(
    not rcompile.typst_available(),
    reason="typst binary not installed (set CURRICULOOM_TYPST to point at it)")


def _doc() -> ReportDoc:
    return ReportDoc(
        title="Checks — Demo", kind="checks",
        meta=(("Snapshot", "20260101T000000Z__programme-1000__demo"),),
        summary_columns=("Course", "fail"),
        summary_rows=(Row(cells=("DEMO-02", "2")),),
        sections=(Section(key="DEMO-02", title='Weird #name "quoted"',
                          columns=("Rule", "Status", "Finding"),
                          rows=(Row(cells=("R06", "fail", "weights sum to 90%"),
                                    status="fail"),)),),
    )


def test_invocation_uses_an_argument_list_and_never_a_shell(monkeypatch, tmp_path):
    seen = {}

    class Result:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(args, **kw):
        seen["args"] = args
        seen["kw"] = kw
        (tmp_path / "r.pdf").write_bytes(b"%PDF-1.7\n")
        return Result()

    monkeypatch.setattr(rcompile.subprocess, "run", fake_run)
    src = tmp_path / "r.typ"
    src.write_text("#none")
    rcompile.compile_pdf(src)

    assert isinstance(seen["args"], list)
    assert seen["kw"].get("shell") in (None, False)
    assert seen["kw"].get("timeout")
    assert Path(seen["kw"]["cwd"]) == tmp_path


def test_a_failed_compile_raises_with_the_captured_stderr(monkeypatch, tmp_path):
    class Result:
        returncode = 1
        stdout = ""
        stderr = "error: unexpected token"

    monkeypatch.setattr(rcompile.subprocess, "run", lambda *a, **k: Result())
    src = tmp_path / "r.typ"
    src.write_text("#none")
    with pytest.raises(rcompile.CompileError) as e:
        rcompile.compile_pdf(src)
    assert "unexpected token" in str(e.value)


def test_a_missing_binary_raises_a_clear_message(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise FileNotFoundError("typst")

    monkeypatch.setattr(rcompile.subprocess, "run", boom)
    src = tmp_path / "r.typ"
    src.write_text("#none")
    with pytest.raises(rcompile.CompileError) as e:
        rcompile.compile_pdf(src)
    assert "typst" in str(e.value).lower()


def test_a_present_but_non_executable_binary_raises_a_clean_compile_error(
        monkeypatch, tmp_path):
    fake_bin = tmp_path / "typst-not-executable"
    fake_bin.write_text("#!/bin/sh\necho nope\n")
    fake_bin.chmod(0o644)
    monkeypatch.setattr(rcompile, "TYPST_BIN", str(fake_bin))

    assert rcompile.typst_available() is False

    def boom(*a, **k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(rcompile.subprocess, "run", boom)
    src = tmp_path / "r.typ"
    src.write_text("#none")
    with pytest.raises(rcompile.CompileError) as e:
        rcompile.compile_pdf(src)
    assert "typst" in str(e.value).lower()


def test_the_child_env_is_minimal(monkeypatch, tmp_path):
    seen = {}

    class Result:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(args, **kw):
        seen["env"] = kw.get("env")
        (tmp_path / "r.pdf").write_bytes(b"%PDF-1.7\n")
        return Result()

    monkeypatch.setattr(rcompile.subprocess, "run", fake_run)
    monkeypatch.setenv("CURRICULOOM_TOTALLY_SECRET_TOKEN", "sekrit")
    src = tmp_path / "r.typ"
    src.write_text("#none")
    rcompile.compile_pdf(src)

    env = seen["env"]
    assert env is not None
    assert "XDG_CACHE_HOME" in env
    assert "CURRICULOOM_TOTALLY_SECRET_TOKEN" not in env



@requires_typst
def test_the_rendered_template_actually_compiles(tmp_path):
    src = tmp_path / "report.typ"
    src.write_text(render(_doc()), encoding="utf-8")
    pdf = rcompile.compile_pdf(src)
    assert pdf.exists() and pdf.stat().st_size > 1000
    assert pdf.read_bytes().startswith(b"%PDF")


@requires_typst
def test_hostile_course_names_still_compile(tmp_path):
    hostile = 'A #let x = 1 $sum$ *b* _c_ @d <e> "f" \\ g'
    doc = ReportDoc(title=hostile, kind="checks",
                    sections=(Section(key="x", title=hostile,
                                      columns=("Rule", "Status"),
                                      rows=(Row(cells=("R06", "fail"),
                                                status="fail"),)),))
    src = tmp_path / "hostile.typ"
    src.write_text(render(doc), encoding="utf-8")
    assert rcompile.compile_pdf(src).exists()


@requires_typst
def test_a_filename_starting_with_a_dash_is_not_parsed_as_a_flag(tmp_path):
    src = tmp_path / "-weird.typ"
    src.write_text("#none", encoding="utf-8")
    pdf = rcompile.compile_pdf(src)
    assert pdf.exists()
    assert pdf.read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("raw", ["abc", "0", "-5", "nan", "inf", "12s"])
def test_an_invalid_timeout_refuses_to_start_with_one_line(monkeypatch, raw):
    monkeypatch.setenv("CURRICULOOM_TYPST_TIMEOUT", raw)
    with pytest.raises(SystemExit) as exc:
        rcompile.check_settings()
    message = str(exc.value)
    assert "CURRICULOOM_TYPST_TIMEOUT" in message and "\n" not in message


@pytest.mark.parametrize("raw, expected", [("", 120.0), ("  ", 120.0),
                                           ("30", 30.0), ("2.5", 2.5)])
def test_a_valid_or_unset_timeout_is_accepted(monkeypatch, raw, expected):
    monkeypatch.setenv("CURRICULOOM_TYPST_TIMEOUT", raw)
    rcompile.check_settings()
    assert rcompile._timeout_setting() == expected
