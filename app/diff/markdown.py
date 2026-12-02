from __future__ import annotations

import re

from app.store import archive


_MD_SPECIAL = re.compile(r"([\\`*<>\[\]|~&$@])")
_MD_AUTOLINK = re.compile(r"(?i)\b(?:(https?|ftp)(://)|(www)(\.))")
_MD_UNDERSCORE = re.compile(r"_+")
_MD_LINE_START = re.compile(r"^(#|[-+](?=\s|$)|(\d+)(?=[.)]))")


def _escape_edge_underscores(m) -> str:
    s, a, b = m.string, m.start(), m.end()
    inside = (a > 0 and (s[a - 1].isalnum())) and (b < len(s) and s[b].isalnum())
    return m.group(0) if inside else "\\" + "\\".join(m.group(0))


def md_escape(text, line_start: bool = True, line_sep: str = " ") -> str:
    text = "" if text is None else str(text)
    text = text.replace("\r", " ")
    if line_sep == " ":
        text = text.replace("\n", " ").strip()
    else:
        text = line_sep.join(part.strip() for part in text.split("\n")
                             if part.strip())
    text = _MD_SPECIAL.sub(r"\\\1", text)
    text = _MD_AUTOLINK.sub(
        lambda m: (m.group(1) + "\\" + m.group(2)) if m.group(1)
        else (m.group(3) + "\\" + m.group(4)), text)
    text = _MD_UNDERSCORE.sub(_escape_edge_underscores, text)
    if not line_start:
        return text
    return _MD_LINE_START.sub(
        lambda m: ("\\" + m.group(0)) if not m.group(2) else m.group(2) + "\\", text, count=1)


def _md_cell(text: str, line_sep: str = " ") -> str:
    return md_escape(text, line_start=False, line_sep=line_sep) or "—"


def _md_value(field: dict, side: str) -> str:
    is_list = bool(field.get("a_goals") or field.get("b_goals"))
    return _md_cell(field[f"{side}_value"], line_sep="; " if is_list else " ")


def _md_code(text) -> str:
    return str(text if text is not None else "").replace("`", "'").replace(
        "\r", " ").replace("\n", " ")


def _side_line(side: dict) -> str:
    label = _md_code(side["snapshot_id"])
    when = md_escape(side.get("when") or "?", line_start=False)
    year = f" · {md_escape(side['year'], line_start=False)}" if side.get("year") else ""
    if not side.get("present"):
        return f"`{label}` ({when}{year}) — **course not present**"
    return f"`{label}` ({when}{year})"


def _md_connections(present: bool, abbrs: list) -> str:
    if not present:
        return "—"
    return _md_cell(", ".join(abbrs)) if abbrs else "not connected"


def to_markdown(diff: dict, all_fields: bool = False) -> str:
    a, b = diff["a"], diff["b"]
    lines: list[str] = []
    code = md_escape(diff["code"], line_start=False)
    lines.append(f"# Course diff — {code}")
    lines.append("")
    a_label = md_escape(a.get("label") or "OLD", line_start=False)
    b_label = md_escape(b.get("label") or "NEW", line_start=False)
    lines.append(f"- **{a_label}:** {_side_line(a)}")
    lines.append(f"- **{b_label}:** {_side_line(b)}")
    if a.get("demo") or b.get("demo"):
        lines.append(f"- **Data:** {archive.DEMO_NOTICE}"
                     + ("" if a.get("demo") and b.get("demo")
                        else f" (snapshot {'A' if a.get('demo') else 'B'} only)"))
    if a.get("programme") or b.get("programme"):
        lines.append(f"- **Programme:** {_md_cell(a.get('programme'))} "
                     f"→ {_md_cell(b.get('programme'))}")
    if a.get("year") or b.get("year"):
        lines.append(f"- **Year / curriculum:** {_md_cell(a.get('year'))} "
                     f"→ {_md_cell(b.get('year'))}")
    lines.append("")
    if diff.get("sides_reversed"):
        lines.append(f"> **These sides are the wrong way round.** The first "
                     f"snapshot ({a_label}) is the LATER of the two, but every "
                     f"row below reads it as OLD and the other as NEW: a value "
                     f"shown as changed from the first column to the second "
                     f"in fact changed the other way. Swap the two snapshots "
                     f"to read it chronologically.")
        lines.append("")
    if (a.get("programme") or b.get("programme")) and diff.get("same_programme") is False:
        lines.append("> **Different programmes.** The two snapshots are of "
                     "different programmes; the course is compared by its code "
                     "all the same.")
        lines.append("")
    for side in ("a", "b"):
        if diff[side].get("duplicate_code"):
            lines.append(f"> Snapshot {side.upper()} holds more than one course "
                         f"with the code {code}. Only the first one is compared "
                         "here; the others are not shown.")
            lines.append("")

    if not a.get("present") or not b.get("present"):
        which = "B" if a.get("present") else "A" if b.get("present") else "neither side"
        if a.get("present") != b.get("present"):
            side = "B" if not b.get("present") else "A"
            lines.append(f"> Course **{code}** is missing from snapshot "
                         f"**{side}**; field values below are shown against the "
                         f"snapshot that has it.")
        else:
            lines.append(f"> Course **{code}** is present in {which}.")
        lines.append("")

    rows = diff["fields"] if all_fields else [f for f in diff["fields"] if f["changed"]]
    heading = "All fields" if all_fields else "Changed fields"
    changed_n = sum(1 for f in diff["fields"] if f["changed"])
    lines.append(f"## {heading}")
    lines.append("")
    if not rows:
        lines.append("_No field changes._" if not all_fields else "_No fields._")
    else:
        if not all_fields:
            lines.append(f"{changed_n} field(s) changed.")
            lines.append("")
        lines.append(f"| Field | {a_label} | {b_label} |")
        lines.append("| --- | --- | --- |")
        for f in rows:
            mark = " 🔸" if (all_fields and f["changed"]) else ""
            if f["changed"] and f.get("whitespace_only"):
                mark += " (spaces or line breaks only)"
            lines.append(f"| {_md_cell(f['name'])}{mark} "
                         f"| {_md_value(f, 'a')} | {_md_value(f, 'b')} |")
    lines.append("")

    if diff["added_fields"]:
        lines.append("### Added fields (present in B only)")
        lines.append("")
        for c in diff["added_fields"]:
            lines.append(f"- `{_md_code(c)}`")
        lines.append("")
    if diff["removed_fields"]:
        lines.append("### Removed fields (present in A only)")
        lines.append("")
        for c in diff["removed_fields"]:
            lines.append(f"- `{_md_code(c)}`")
        lines.append("")

    cpl = diff.get("ilo_coupling") or {}
    cpl_rows = [r for r in cpl.get("rows") or []
                if all_fields or r.get("status") != "same"]
    counts = cpl.get("counts") or {}
    lines.append("## Course ILO connections")
    lines.append("")
    if not cpl_rows:
        lines.append("_No connection changes._" if not all_fields
                     else "_No course ILOs._")
    else:
        lines.append(f"{counts.get('changed', 0)} course ILO(s) with changed "
                     f"connections, {counts.get('added', 0)} added, "
                     f"{counts.get('removed', 0)} removed.")
        lines.append("")
        lines.append(f"| Course ILO | Change | {a_label} | {b_label} |")
        lines.append("| --- | --- | --- | --- |")
        for r in cpl_rows:
            change = {"same": "unchanged"}.get(r["status"], r["status"])
            lines.append(f"| {_md_cell(r['goal'])} | {change} "
                         f"| {_md_connections(r['in_a'], r['a_ilos'])} "
                         f"| {_md_connections(r['in_b'], r['b_ilos'])} |")
    if cpl.get("reworded"):
        lines.append("")
        lines.append(f"{cpl['reworded']} course ILO(s) keep a connection to a "
                     "programme ILO whose wording differs between the two "
                     "snapshots; the connection itself did not change.")
    if cpl.get("any_opaque"):
        lines.append("")
        lines.append("Some connections point at a programme ILO this snapshot "
                     "does not hold; they are listed as they are and were not "
                     "compared.")
    lines.append("")

    adiff = diff["assessments_diff"]
    lines.append("## Assessments")
    lines.append("")
    if not adiff:
        lines.append("_No assessment changes._")
    else:
        for entry in adiff:
            badge = {"added": "➕ added", "removed": "➖ removed",
                     "changed": "✏️ changed"}.get(entry["status"], entry["status"])
            lines.append(f"### {_md_cell(entry['name'])} — {badge}")
            lines.append("")
            lines.append(f"| Property | {a_label} | {b_label} |")
            lines.append("| --- | --- | --- |")
            for f in entry["fields"]:
                mark = " 🔸" if f["changed"] else ""
                if f["changed"] and f.get("whitespace_only"):
                    mark += " (spaces or line breaks only)"
                lines.append(f"| {_md_cell(f['field'])}{mark} "
                             f"| {_md_value(f, 'a')} | {_md_value(f, 'b')} |")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


