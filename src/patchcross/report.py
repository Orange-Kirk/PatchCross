"""Local-only reports. Never embed captured stdout, tracebacks or environment values."""

import html
import json
import shlex
from importlib.resources import files
from pathlib import Path

from .engine import CELLS
from .snapshots import InputError

TITLE = {
    "verified": "Reproduced and fixed in this scope",
    "review": "Review required",
    "inconclusive": "Incomplete evidence",
    "not_reproduced": "No failing assertion turned green",
}
LABELS = {
    "reproduced": "Fail → pass",
    "old_break": "Old test broke",
    "new_break": "New regression",
    "hidden": "Hidden by test edits",
    "base_failed": "Failed on base",
    "still_failing": "Fails on head",
    "removed": "Test removed",
    "uncertain": "Uncertain",
    "always_passed": "New test passed both",
    "unchanged": "Unchanged",
}
ORDER = [
    "hidden",
    "old_break",
    "new_break",
    "still_failing",
    "uncertain",
    "removed",
    "reproduced",
    "base_failed",
    "always_passed",
    "unchanged",
]


def rank(row):
    return min(ORDER.index(t) for t in row["tags"]), row["node"]


def command(record):
    if record.get("example") == "checkout":
        return "python examples/checkout_demo.py"
    parts = [
        "patchcross",
        "verify",
        "--base",
        record["base"],
        "--head",
        record["head"],
        "--tests",
        record["suite"],
        "--repeat",
        str(record["repeat"]),
        "--timeout",
        str(record["timeout"]),
    ]
    for node in record["select"]:
        parts.extend(["--select", node])
    if record.get("test_diff"):
        parts.append("--include-test-diff")
    return shlex.join(parts)


def cell_mark(states):
    return " · ".join(f"{num} {label}" for label, num in sorted(states.items())) or "No cases"


def safe(text):
    return (
        html.escape(str(text))
        .replace("|", "&#124;")
        .replace("`", "&#96;")
        .replace("\n", " ")
        .replace("\r", " ")
    )


def markdown(record):
    counts = record["counts"]
    lines = [
        f"### PatchCross · {TITLE[record['verdict']]}",
        "",
        f"**{counts.get('reproduced', 0)}** fail → pass · **{counts.get('old_break', 0)}** old tests broke · "
        f"**{counts.get('hidden', 0)}** hidden by test changes · **{counts.get('uncertain', 0)}** uncertain",
        "",
        f"Compared `{record['base'][:12]}` → `{record['head'][:12]}` · {record['repeat']} run(s) per cell.",
        "",
        "| Code | Original tests | Proposed tests |",
        "| --- | --- | --- |",
    ]
    cells = record["cells"]
    for name, left, right in (("Base", "base_old", "base_new"), ("Head", "head_old", "head_new")):
        lines.append(
            f"| {name} | {cell_mark(cells[left]['counts'])} | {cell_mark(cells[right]['counts'])} |"
        )
    for key in CELLS:
        for issue in cells[key]["errors"]:
            lines.append(f"\n- **{key}** · {safe(issue)}")
    if record["settings_changed"]:
        lines.append(
            "\nTest settings changed outside the suite. Review "
            + ", ".join(f"`{safe(s)}`" for s in record["settings_changed"])
            + "."
        )
    changes = [r for r in record["rows"] if r["tags"] != ["unchanged"]]
    if changes:
        lines.extend(
            [
                "",
                "| Test | Proposed tests on base → head | Original tests on base → head | Finding |",
                "| --- | --- | --- | --- |",
            ]
        )
        for row in sorted(changes, key=rank)[:20]:
            a, b, c, d = row["states"]
            detail = cells["base_new"]["cases"].get(row["node"], {}).get("at")
            note = " · ".join(LABELS[t] for t in row["tags"])
            if detail:
                note += f" at `{safe(detail)}`"
            lines.append(f"| `{safe(row['node'])}` | {b} → {d} | {a} → {c} | {note} |")
        if len(changes) > 20:
            lines.append(f"\n{len(changes) - 20} more findings in report.html.")
    lines += [
        "",
        "Reproduce from the repository root using the same dependencies (POSIX shell).",
        "",
        "```sh",
        record["command"].replace("`", "&#96;"),
        "```",
        "",
        f"PatchCross {record['patchcross']} · Python {record['python']} · pytest {', '.join(record['pytest']) or 'unknown'} · {record['platform']}.",
        "The result describes the selected tests. Review the failing assertions and any intentional behavior changes.",
        "",
    ]
    return "\n".join(lines)


def page(records, lang="en"):
    template = files("patchcross").joinpath("template.html").read_text(encoding="utf-8")
    data = (
        json.dumps(records, ensure_ascii=True, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    return template.replace('<html lang="en">', f'<html lang="{lang}">').replace(
        "__PATCHCROSS_DATA__", data
    )


def write(path: Path, text: str):
    if path.is_symlink() or path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise InputError("Report output must be a regular, unlinked file.")
    path.write_text(text, encoding="utf-8", newline="\n")


def save(record, directory: Path):
    record["rows"].sort(key=rank)
    record["command"] = command(record)
    write(directory / "report.json", json.dumps(record, indent=2) + "\n")
    write(directory / "report.md", markdown(record))
    write(directory / "report.html", page([record]))
