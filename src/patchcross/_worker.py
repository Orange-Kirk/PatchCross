"""Entry point launched by absolute path with python -I in one disposable snapshot."""

import ipaddress
import json
import sys
from pathlib import Path

import pytest


def restrict_network(errors):
    """Prevent accidental lookups/requests by ordinary Python socket users.

    This audit hook doesn't cover native libraries or subprocesses. Run only trusted code.
    """

    def audit(event, args):
        if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
            address = args[1]
            if not isinstance(address, tuple):  # e.g. a local Unix domain socket
                return
            host = address[0]
        elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
            host = args[0]
        else:
            return
        if isinstance(host, bytes):
            host = host.decode("ascii", errors="replace")
        if host is None or host in ("", "localhost", "localhost."):
            return
        try:
            if ipaddress.ip_address(host).is_loopback:
                return
        except ValueError:
            pass
        message = "External Python socket access blocked"
        if message not in errors:
            errors.append(message)
        raise PermissionError(message)

    sys.addaudithook(audit)


class Recorder:
    def __init__(self, root: Path, suite: str):
        self.root = root
        self.suite = root / suite
        self.items = {}
        self.errors = []

    def pytest_collection_finish(self, session):
        for item in session.items:
            if item.nodeid in self.items:
                self.errors.append("Duplicate node id")
            self.items[item.nodeid] = {"outcome": "incomplete", "phases": []}

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.errors.append("Collection " + report.outcome)

    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item, call):
        result = yield
        report = result.get_result()
        case = self.items.get(item.nodeid)
        if case is None:
            self.errors.append("Unexpected node id")
            return
        case["phases"].append(call.when)
        if hasattr(report, "wasxfail"):
            case["outcome"] = "xpass" if report.passed else "xfail"
        elif report.skipped:
            case["outcome"] = "skipped"
        elif report.failed:
            case["outcome"] = "error"
            if call.excinfo is not None:
                case["exception"] = call.excinfo.type.__name__
                trace = call.excinfo.traceback
                if trace:
                    frame = trace[-1]
                    path = Path(str(frame.path)).resolve()
                    if path.is_relative_to(self.root):
                        case["at"] = f"{path.relative_to(self.root).as_posix()}:{frame.lineno + 1}"
                    if (
                        call.when == "call"
                        and isinstance(call.excinfo.value, AssertionError)
                        and path.is_relative_to(self.suite)
                    ):
                        case["outcome"] = "assertion"
        elif call.when == "call" and report.passed and case["outcome"] == "incomplete":
            case["outcome"] = "pass"


def main():
    dest, suite, *selectors = sys.argv[1:]
    root = Path.cwd().resolve()
    sys.path[:0] = [str(root / "src"), str(root)]
    recorder = Recorder(root, suite)
    restrict_network(recorder.errors)
    status = pytest.main(
        [
            "-q",
            "--tb=short",
            "--color=no",
            "-p",
            "no:cacheprovider",
            "--rootdir",
            str(root),
            "--",
            *(selectors or [suite]),
        ],
        plugins=[recorder],
    )
    for record in recorder.items.values():
        phases = record.pop("phases")
        if record["outcome"] in {"pass", "assertion"} and phases != ["setup", "call", "teardown"]:
            record["outcome"] = "incomplete"
    Path(dest).write_text(
        json.dumps(
            {
                "items": recorder.items,
                "errors": recorder.errors,
                "pytest_exit": int(status),
                "pytest_version": pytest.__version__,
            }
        ),
        encoding="utf-8",
    )
    return int(status)


if __name__ == "__main__":
    raise SystemExit(main())
