"""Exercise the embedded action step without depending on a GitHub runner."""

import os
import subprocess
import sys
import textwrap
from pathlib import Path


def test_composite_step_writes_summary_and_preserves_exit(tmp_path):
    root = Path(__file__).resolve().parents[1]
    source = (root / "action.yml").read_text(encoding="utf8")
    step = textwrap.dedent(source.split("      run: |\n", 1)[1])
    env = os.environ.copy()
    summary = tmp_path / "summary.md"
    env.update(
        GITHUB_ACTION_PATH=str(root),
        GITHUB_STEP_SUMMARY=str(summary),
        FY_REPO=str(tmp_path),
        FY_BASE="main",
        FY_HEAD="HEAD",
        FY_TESTS="tests",
        FY_REPEAT="1",
        FY_TIMEOUT="30",
    )
    # Reuse the exact demo from the README.
    from runpy import run_path

    create = run_path(str(root / "examples/checkout_demo.py"))["create"]
    create(tmp_path)
    result = subprocess.run([sys.executable, "-c", step], cwd=tmp_path, env=env)
    assert result.returncode == 1
    text = summary.read_text(encoding="utf-8")
    assert "Old test broke" in text and "Hidden by test edits" in text


def test_composite_accepts_a_fix_that_preserves_the_boundary(tmp_path):
    from runpy import run_path

    root = Path(__file__).resolve().parents[1]
    sample = tmp_path / "demo with spaces"
    sample.mkdir()
    run_path(str(root / "examples/checkout_demo.py"))["create"](sample, preserve_boundary=True)
    summary = tmp_path / "review.md"
    step = (root / "action.yml").read_text(encoding="utf8").split("      run: |\n", 1)[1]
    env = dict(
        os.environ,
        GITHUB_ACTION_PATH=str(root),
        GITHUB_STEP_SUMMARY=str(summary),
        FY_REPO=str(sample),
        FY_BASE="main",
        FY_HEAD="HEAD",
        FY_TESTS="tests",
        FY_REPEAT="1",
        FY_TIMEOUT="30",
    )
    result = subprocess.run([sys.executable, "-c", textwrap.dedent(step)], cwd=tmp_path, env=env)
    assert result.returncode == 0
    assert "Reproduced and fixed in this scope" in summary.read_text(encoding="utf8")
