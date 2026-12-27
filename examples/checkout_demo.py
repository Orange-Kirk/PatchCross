"""Build a small local Git history with a genuine fix and an accidentally weakened test."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = """def shipping(total):
    return 0 if total >= 50 else 5
"""
HEAD = """def shipping(total):
    return 0 if total == 0 or total > 50 else 5
"""
CHECKS = """from cart import shipping


def test_free_shipping_boundary():
    assert shipping(50) == 0


def test_small_orders_pay_shipping():
    assert shipping(20) == 5
"""
EXTRA = """

def test_empty_cart_is_free():
    assert shipping(0) == 0
"""


def create(folder, *, preserve_boundary=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
        GIT_COMMITTER_DATE="2026-01-01T00:00:00Z",
    )

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", *args],
            cwd=folder,
            env=env,
            check=True,
            capture_output=True,
        )

    git("init", "-q", "-b", "main")
    (folder / "tests").mkdir()
    proposed = HEAD.replace("> 50", ">= 50") if preserve_boundary else HEAD
    tests = CHECKS if preserve_boundary else CHECKS.replace("shipping(50)", "shipping(51)")
    for name, code, suite in [
        ("original", BASE, CHECKS),
        ("fix-empty-cart", proposed, tests + EXTRA),
    ]:
        if name != "original":
            git("switch", "-c", name)
        (folder / "cart.py").write_text(code, encoding="utf8", newline="\n")
        (folder / "tests/test_cart.py").write_text(suite, encoding="utf8", newline="\n")
        git("add", "cart.py", "tests/test_cart.py")
        git("commit", "-qm", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(".patchcross/demo"))
    dest = parser.parse_args().out
    with tempfile.TemporaryDirectory() as folder:
        create(Path(folder))
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "patchcross",
                "verify",
                "--repo",
                folder,
                "--base",
                "main",
                "--repeat",
                "2",
                "--include-test-diff",
                "--out",
                str(dest),
                "--label",
                "Checkout · Demo",
            ]
        )
        if result.returncode != 1:
            raise SystemExit("Expected a review verdict. See the diagnostics above.")
        from patchcross.report import save

        report = json.loads((dest / "report.json").read_text(encoding="utf-8"))
        assert report["counts"].get("hidden") == report["counts"].get("reproduced") == 1
        report["example"] = "checkout"
        save(report, dest)
        print("The proposed suite passed but the old test at exactly 50 failed, as expected.")
