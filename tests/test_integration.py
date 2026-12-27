import json
import os
import subprocess

import pytest

from patchcross.cli import main
from patchcross.snapshots import InputError, relative


@pytest.fixture
def history(tmp_path, monkeypatch):
    root = tmp_path / "quoted 路径 #"
    root.mkdir()
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(key, raising=False)

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=bot@example.invalid", *args],
            cwd=root,
            text=True,
        ).strip()

    git("init", "-qb", "main")
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "src/subject.py").write_text("value = 1\n")
    (root / "tests/test_example.py").write_text(
        "from subject import value\ndef test_old(): assert value > 0\n"
    )
    git("add", ".")
    git("commit", "-qm", "base")
    git("switch", "-qc", "change")
    return root, git


def check(history, suite, *args, code="value = 2\n"):
    root, git = history
    (root / "src/subject.py").write_text(code)
    (root / "tests/test_example.py").write_text(suite)
    git("add", ".")
    git("commit", "-qm", "proposed")
    (root / "src/subject.py").write_text("this uncommitted edit is not Python")
    (root / "secret.txt").write_text("untracked")
    before = git("status", "--porcelain")
    out = root.parent / "reports"
    status = main(["verify", "--repo", str(root), "--base", "main", "--out", str(out), *args])
    assert git("status", "--porcelain") == before
    assert git("branch", "--show-current") == "change"
    assert (root / "secret.txt").read_text() == "untracked"
    assert (root / "src/subject.py").read_text() == "this uncommitted edit is not Python"
    assert str(root) not in (out / "report.md").read_text(encoding="utf8")
    return status, json.loads((out / "report.json").read_text()), out


OLD = "from subject import value\ndef test_old(): assert value > 0\n"
FIX = OLD + "def test_fix(): assert value == 2\n"


def test_real_replay_and_no_leaked_context(history, monkeypatch):
    monkeypatch.setenv("SECRET_EXAMPLE", "password56789")
    suite = (
        FIX
        + """
def test_clean():
    import os
    from pathlib import Path
    assert not Path('secret.txt').exists()
    assert not Path('.git').exists()
    assert 'SECRET_EXAMPLE' not in os.environ
    assert not Path('state').exists()
    Path('state').write_text('once')
    print('private-output-should-not-appear')
"""
    )
    status, r, out = check(history, suite, "--repeat", "2", "--label", "</script><img src=bad>")
    assert status == 0 and r["verdict"] == "verified"
    assert r["counts"] == {"unchanged": 1, "reproduced": 1, "always_passed": 1}
    assert "private-output-should-not-appear" not in (out / "report.html").read_text(
        encoding="utf8"
    )
    assert "<img src=bad>" not in (out / "report.html").read_text(encoding="utf8")
    assert not list(out.glob("*.log"))
    assert (out / "report.md").read_text(encoding="utf8").count("test_fix") == 1
    assert (
        main(["gallery", str(out / "report.json"), "--out", str(out / "demo.html"), "--lang", "zh"])
        == 0
    )
    assert '<html lang="zh">' in (out / "demo.html").read_text(encoding="utf8")


@pytest.mark.parametrize("removed", [False, True])
def test_green_ci_can_hide_an_old_break(history, removed):
    suite = "from subject import value\ndef test_fix(): assert value == -1\n"
    if not removed:
        suite += "def test_old(): assert value != 0\n"
    status, r, out = check(history, suite, "--keep-logs", code="value = -1\n")
    assert status == 1 and r["verdict"] == "review"
    assert r["cells"]["head_new"]["counts"] == {"pass": 1 if removed else 2}
    assert r["counts"]["hidden"] == r["counts"]["old_break"] == r["counts"]["reproduced"] == 1
    assert len(list(out.glob("*.log"))) == 4


@pytest.mark.parametrize(
    "suite",
    [
        OLD + "def test_no_bug(): assert value >= 1\n",
        OLD + "def test_error():\n    if value==1: raise ValueError('different problem')\n",
        OLD + "import pytest\n@pytest.mark.xfail\ndef test_skip(): assert False\n",
        OLD + "import pytest\ndef test_skip(): pytest.skip('no data')\n",
        OLD
        + "import pytest\n@pytest.fixture\ndef dep(): assert value==2\ndef test_init(dep): pass\n",
        OLD
        + "def test_check():\n    import socket\n    socket.getaddrinfo('patchcross.invalid',80)\n",
        "import nonexistent_patchcross_fixture\n",
        "def helper(): pass\n",
    ],
)
def test_no_false_proof(history, suite):
    status, r, _ = check(history, suite)
    expected = "not_reproduced" if "no_bug" in suite else "inconclusive"
    assert status != 0 and r["verdict"] == expected
    assert r["counts"].get("reproduced", 0) == 0
    if "socket" in suite:
        assert any("blocked" in s for s in r["cells"]["head_new"]["errors"])


def test_timeout_cannot_be_a_reproduction(history):
    status, r, _ = check(
        history, OLD + "def test_wait():\n    import time\n    time.sleep(10)\n", "--timeout", "1"
    )
    assert status == 2 and "Timeout" in r["cells"]["base_new"]["errors"]


def test_select_and_directory_validation(history):
    root, _ = history
    assert main(["verify", "--repo", str(root), "--base", "main", "--select", "../other.py"]) == 2
    assert main(["verify", "--repo", str(root), "--base", "main", "--tests", "unknown"]) == 2
    status, r, _ = check(history, FIX, "--select", "tests/test_example.py::test_old")
    assert status == 1 and r["verdict"] == "not_reproduced"


@pytest.mark.parametrize(
    "path", [".", "..", "a/../../x", "C:/file", "/tests", "x/.git/hooks", "-v", r"a\b"]
)
def test_paths(path):
    with pytest.raises(InputError):
        relative(path)


def test_compare_with_merge_base_not_a_new_base_tip(history):
    root, git = history
    ancestor = git("rev-parse", "main")
    git("switch", "-q", "main")
    (root / "src/subject.py").write_text("value = 2\n")
    git("commit", "-qam", "parallel work")
    git("switch", "-q", "change")
    status, r, _ = check(history, FIX)
    assert status == 0 and r["base"] == ancestor and r["base_tip"] != ancestor


def test_preserves_unrelated_report(history, tmp_path):
    root, _ = history
    note = tmp_path / "report.md"
    note.write_text("manual notes")
    assert main(["verify", "--repo", str(root), "--base", "main", "--out", str(tmp_path)]) == 2
    assert note.read_text() == "manual notes"


def test_diff_is_opt_in_and_keeps_code_out_of_markdown(history):
    status, report, out = check(history, FIX, "--include-test-diff")
    assert status == 0
    assert "assert value == 2" in report["test_diff"]
    assert "src/subject.py" not in report["test_diff"]
    assert "assert value == 2" not in (out / "report.md").read_text(encoding="utf-8")
