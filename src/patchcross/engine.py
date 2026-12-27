"""Run both versions of a pytest suite against both versions of the source."""

import json
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from . import __version__
from .snapshots import InputError, Repo, assemble, changed_settings, relative

CELLS = ("base_old", "base_new", "head_old", "head_new")
INCOMPLETE = {"incomplete", "error", "skipped", "xfail", "xpass", "unstable"}


def environment(home: Path) -> dict[str, str]:
    # Drop inherited tokens, PYTHONPATH, Git overrides and pytest flags. This is
    # hygiene, not a security boundary. Tests must be trusted.
    keep = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "LANG",
        "LC_ALL",
        "SYSTEMDRIVE",
        "NUMBER_OF_PROCESSORS",
        "TZ",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update(
        dict.fromkeys(
            [
                "HOME",
                "USERPROFILE",
                "TMPDIR",
                "TEMP",
                "TMP",
                "APPDATA",
                "LOCALAPPDATA",
                "XDG_CACHE_HOME",
                "XDG_CONFIG_HOME",
                "XDG_DATA_HOME",
            ],
            str(home),
        )
    )
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1")
    return env


def stop(proc):
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        proc.kill()
    proc.wait()


def run_once(code, tests, args, scratch, log_name):
    with tempfile.TemporaryDirectory(dir=scratch) as folder:
        root = Path(folder)
        checkout, home = root / "source", root / "profile"
        home.mkdir()
        assemble(code, tests, args.tests, checkout)
        data_file = root / "cases.json"
        worker = Path(__file__).resolve().with_name("_worker.py")
        command = [
            sys.executable,
            "-I",
            "-B",
            "-X",
            "utf8",
            str(worker),
            str(data_file),
            args.tests,
            *args.select,
        ]
        log = (args.out if args.keep_logs else root) / log_name
        started = time.monotonic()
        error = None
        if log.is_symlink() or log.exists() and (not log.is_file() or log.stat().st_nlink != 1):
            raise InputError("Log output must be a regular, unlinked file.")
        with log.open("wb") as stream:
            with subprocess.Popen(
                command,
                cwd=checkout,
                env=environment(home),
                stdout=stream,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=os.name == "posix",
            ) as proc:
                try:
                    proc.wait(timeout=args.timeout)
                except subprocess.TimeoutExpired:
                    stop(proc)
                    error = "Timeout"
                except BaseException:
                    stop(proc)
                    raise
        result = {"items": {}, "errors": []}
        if error:
            result["errors"].append(error)
        else:
            try:
                result = json.loads(data_file.read_text(encoding="utf-8"))
                if not isinstance(result.get("items"), dict) or not isinstance(
                    result.get("errors"), list
                ):
                    raise ValueError("Invalid report")
            except (OSError, ValueError, AttributeError):
                result = {"items": {}, "errors": ["Worker produced no valid pytest record"]}
        if not result["items"]:
            result["errors"].append("No tests recorded")
        if proc.returncode not in (0, 1) or proc.returncode != result.get("pytest_exit"):
            result["errors"].append(f"Abnormal exit ({proc.returncode})")
        failed = any(c["outcome"] in {"assertion", "error"} for c in result["items"].values())
        if proc.returncode in (0, 1) and bool(proc.returncode) != failed:
            result["errors"].append("Exit code disagrees with test results")
        result["seconds"] = round(time.monotonic() - started, 3)
        return result


def combine(runs):
    """Collapse retries only when node, outcome, exception and failure location agree."""
    ids = sorted({node for run in runs for node in run["items"]})
    errors = sorted({s for run in runs for s in run["errors"]})
    cases = {}
    for node in ids:
        states = [run["items"].get(node, {"outcome": "absent"}) for run in runs]
        if all(s == states[0] for s in states):
            cases[node] = states[0]
        else:
            cases[node] = {"outcome": "unstable", "attempts": [s["outcome"] for s in states]}
    return {
        "cases": cases,
        "errors": errors,
        "seconds": round(sum(r["seconds"] for r in runs), 3),
        "counts": dict(Counter(case["outcome"] for case in cases.values())),
        "exits": [r.get("pytest_exit") for r in runs],
    }


def classify(states):
    a, b, c, d = states
    tags = []
    if b == "assertion" and d == "pass":
        tags.append("reproduced")
    if a == "pass" and c == "assertion":
        tags.append("old_break")
        if d in ("pass", "absent", "xfail", "skipped"):
            tags.append("hidden")
    if b == "pass" and d == "assertion":
        tags.append("new_break")
    if a == "assertion":
        tags.append("base_failed")
    if d == "assertion":
        tags.append("still_failing")
    if a != "absent" and b == "absent" and d == "absent":
        tags.append("removed")
    if a == c == "absent" and b == d == "pass":
        tags.append("always_passed")
    if (
        any(s in INCOMPLETE for s in states)
        or ((a == "absent") != (c == "absent"))
        or ((b == "absent") != (d == "absent"))
    ):
        tags.append("uncertain")
    return tags or ["unchanged"]


def assess(cells, config):
    nodes = sorted({node for cell in cells.values() for node in cell["cases"]})
    rows = []
    for node in nodes:
        states = [cells[key]["cases"].get(node, {}).get("outcome", "absent") for key in CELLS]
        rows.append({"node": node, "states": states, "tags": classify(states)})
    counts = Counter(tag for row in rows for tag in row["tags"])
    partial = bool(config or counts["uncertain"] or any(s["errors"] for s in cells.values()))
    risks = ("old_break", "new_break", "base_failed", "still_failing", "removed")
    if partial or not nodes:
        verdict = "inconclusive"
    elif any(counts[t] for t in risks):
        verdict = "review"
    elif not counts["reproduced"]:
        verdict = "not_reproduced"
    else:
        verdict = "verified"
    return {"verdict": verdict, "counts": dict(counts), "rows": rows}


def verify(args):
    repo = Repo(args.repo)
    tip, base, head = repo.revisions(args.base, args.head)
    suite = relative(args.tests)
    for node in args.select:
        path = relative(node.split("::", 1)[0])
        if not (path == suite or path.startswith(suite + "/")):
            raise InputError(f"Select a file or node under {suite}/")
    old, new = repo.tree(base), repo.tree(head)
    if not any(name.startswith(suite + "/") for name in old.keys() | new.keys()):
        raise InputError(
            f"Missing {suite}/ on both revisions. Set --tests to the tracked test directory."
        )
    settings = changed_settings(old, new, suite)
    test_diff = ""
    if args.include_test_diff:
        patch = repo.git(
            "diff",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--unified=2",
            base,
            head,
            "--",
            ":(literal)" + suite,
        )
        test_diff = patch[:64000].decode("utf-8", errors="replace")
        if len(patch) > 64000:
            test_diff += "\n[Preview truncated at 64 KB]"
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="patchcross-") as folder:
        scratch = Path(folder)
        before, after = scratch / "before", scratch / "after"
        repo.materialize(base, before, old)
        repo.materialize(head, after, new)
        matrices = [(before, before), (before, after), (after, before), (after, after)]
        cells = {}
        versions = set()
        for cell, (code, tests) in zip(CELLS, matrices, strict=True):
            runs = []
            for rep in range(args.repeat):
                print(f"  {cell:10}  {rep + 1}/{args.repeat}", file=sys.stderr, flush=True)
                run = run_once(code, tests, args, scratch, f"{cell}-{rep + 1}.log")
                if run.get("pytest_version"):
                    versions.add(run["pytest_version"])
                runs.append(run)
            cells[cell] = combine(runs)
    return {
        "schema": 1,
        "patchcross": __version__,
        "python": platform.python_version(),
        "platform": platform.system(),
        "pytest": sorted(versions),
        "base_tip": tip,
        "base": base,
        "head": head,
        "suite": suite,
        "select": args.select,
        "repeat": args.repeat,
        "timeout": args.timeout,
        "settings_changed": settings,
        "test_diff": test_diff,
        "cells": cells,
        **assess(cells, settings),
    }
