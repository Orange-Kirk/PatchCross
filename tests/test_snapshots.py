from pathlib import Path

import pytest

from patchcross.report import write
from patchcross.snapshots import InputError, assemble, changed_settings


def test_copy_replaces_directory_including_fixture_deletions(tmp_path):
    old, new, built = (tmp_path / s for s in ["old", "new", "built"])
    for root in [old, new]:
        (root / "src/tests").mkdir(parents=True)
        (root / "src/module.py").write_text(root.name)
    (old / "src/tests/obsolete.txt").write_text("old fixture")
    (new / "src/tests/new.txt").write_text("new fixture")
    assemble(old, new, "src/tests", built)
    assert not (built / "src/tests/obsolete.txt").exists()
    assert (built / "src/tests/new.txt").read_text() == "new fixture"
    assert (built / "src/module.py").read_text() == "old"
    assert (old / "src/tests/obsolete.txt").is_file()


def test_metadata_change_is_not_silent():
    assert changed_settings(
        {"pyproject.toml": "1", "tests/conftest.py": "foo"},
        {"pyproject.toml": "2", "tests/conftest.py": "bar"},
        "tests",
    ) == ["pyproject.toml"]


def test_do_not_overwrite_another_file_through_a_hardlink(tmp_path: Path):
    source = tmp_path / "keep"
    source.write_text("unchanged")
    path = tmp_path / "report.html"
    path.hardlink_to(source)
    with pytest.raises(InputError):
        write(path, "overwrite")
    assert source.read_text() == "unchanged"


def test_do_not_follow_report_symlinks(tmp_path: Path):
    path = tmp_path / "report.md"
    source = tmp_path / "other"
    source.write_text("preserve")
    try:
        path.symlink_to(source)
    except OSError:
        pytest.skip("File symlinks unavailable on this platform")
    with pytest.raises(InputError):
        write(path, "overwrite")
    assert source.read_text() == "preserve"
