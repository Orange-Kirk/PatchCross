"""Read committed blobs without checking out branches or running Git filters."""

import os
import re
import shutil
import subprocess
from pathlib import Path, PurePosixPath

_DEVICE = re.compile(r"^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]) *(?:\.|$)", re.I)


class InputError(Exception):
    """An input we cannot replay reliably."""


def relative(name: str) -> str:
    parts = name.split("/")
    if (
        not name
        or name.startswith("-")
        or "\\" in name
        or ":" in name
        or any(c in name for c in "\r\n\0")
        or any(p in {"", ".", ".."} or p.casefold() == ".git" for p in parts)
        or any(p.endswith((" ", ".")) or _DEVICE.match(p) for p in parts)
    ):
        raise InputError(f"Expected a portable repository-relative path, got {name!r}")
    return name


class Repo:
    def __init__(self, directory: Path):
        self.directory = directory.resolve(strict=True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
        self.directory = Path(os.fsdecode(self.git("rev-parse", "--show-toplevel").rstrip(b"\r\n")))

    def git(self, *args: str) -> bytes:
        result = subprocess.run(
            ["git", "-C", self.directory, *args], capture_output=True, env=self.env, timeout=90
        )
        if result.returncode:
            reason = result.stderr.decode(errors="replace").strip()
            raise InputError(reason or "No common ancestor. Fetch both histories first.")
        return result.stdout

    def commit(self, ref: str) -> str:
        return (
            self.git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
            .decode()
            .strip()
        )

    def revisions(self, base: str, head: str) -> tuple[str, str, str]:
        tip, after = self.commit(base), self.commit(head)
        ancestors = self.git("merge-base", "--all", tip, after).decode().splitlines()
        if len(ancestors) != 1:
            raise InputError("Expected a single merge base. Check the branch history.")
        return tip, ancestors[0], after

    def tree(self, commit: str) -> dict[str, str]:
        entries = {}
        known = set()
        for row in self.git("ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
            if not row:
                continue
            meta, name = row.split(b"\t", 1)
            mode, kind, oid = meta.decode().split()
            path = relative(name.decode())
            if kind != "blob" or mode not in {"100644", "100755"}:
                raise InputError(f"Symlinks and submodules are unsupported: {path}")
            if path.casefold() in known:
                raise InputError(f"Case-colliding files: {path}")
            known.add(path.casefold())
            entries[path] = mode + ":" + oid
        return entries

    def materialize(self, commit: str, dest: Path, manifest: dict[str, str]) -> None:
        dest.mkdir()
        # Use a file as stdin to avoid deadlocks on large trees. No shell, smudge
        # filters, worktree hooks, export-ignore, or copies of untracked files.
        with (dest.parent / f"{commit}.ids").open("w+b") as ids:
            for value in manifest.values():
                ids.write(value.split(":")[1].encode() + b"\n")
            ids.seek(0)
            with subprocess.Popen(
                ["git", "-C", self.directory, "cat-file", "--batch"],
                env=self.env,
                stdin=ids,
                stdout=subprocess.PIPE,
            ) as proc:
                try:
                    for name, value in manifest.items():
                        mode, oid = value.split(":")
                        header = proc.stdout.readline().split()
                        if len(header) != 3 or header[0].decode() != oid or header[1] != b"blob":
                            raise InputError(f"Missing Git object for {name}. Use a full clone.")
                        remaining = int(header[2])
                        path = dest / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        with path.open("xb") as out:
                            while remaining:
                                data = proc.stdout.read(min(remaining, 1024 * 1024))
                                if not data:
                                    raise InputError(f"Truncated Git object for {name}")
                                out.write(data)
                                remaining -= len(data)
                        if proc.stdout.read(1) != b"\n":
                            raise InputError(f"Unexpected Git stream at {name}")
                        if mode == "100755":
                            path.chmod(0o755)
                    if proc.wait(timeout=30) != 0:
                        raise InputError("Git could not export the requested snapshots.")
                except BaseException:
                    proc.kill()
                    raise


def assemble(code: Path, tests: Path, suite: str, dest: Path) -> None:
    """Build a new copy, replacing the whole test tree including deletions and fixtures."""
    test_dir = code / suite
    if test_dir.is_file() or (tests / suite).is_file():
        raise InputError("--tests must name a directory.")

    def omit(folder, names):
        return [name for name in names if Path(folder) / name == test_dir]

    shutil.copytree(code, dest, ignore=omit)
    if (tests / suite).is_dir():
        shutil.copytree(tests / suite, dest / suite)


def changed_settings(before: dict[str, str], after: dict[str, str], suite: str) -> list[str]:
    """Surface changes that can affect pytest even when the tests directory is frozen."""
    names = {
        "conftest.py",
        "pytest.ini",
        ".pytest.ini",
        "pytest.toml",
        ".pytest.toml",
        "setup.cfg",
        "tox.ini",
        "pyproject.toml",
    }
    return sorted(
        file
        for file in set(before) | set(after)
        if PurePosixPath(file).name in names
        and before.get(file) != after.get(file)
        and not file.startswith(suite + "/")
    )
