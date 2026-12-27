"""Run a test suite against one version of a module, in its own folder with a time limit."""

import concurrent.futures
import dataclasses
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

# Fixed seed, no saved examples, 200 examples unless the suite sets its own number.
CONFTEST = '''
import json, os, sys
from hypothesis import settings


def _cap_memory(limit=1 << 30):
    """A broken version that loops while filling a list must not exhaust the machine."""
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        return
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", wintypes.DWORD),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                    ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process", ctypes.c_size_t),
                    ("job", ctypes.c_size_t), ("peak1", ctypes.c_size_t),
                    ("peak2", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    info = Extended()
    info.basic.flags = 0x100  # limit each process's memory
    info.process = limit
    if not (kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        raise OSError(ctypes.get_last_error(), "could not cap memory")


_cap_memory()

settings.register_profile(
    "proof", derandomize=True, database=None, deadline=None, max_examples=200
)
settings.load_profile("proof")
_log = open(os.environ["PROOF_LOG"], "a", encoding="utf-8")


def _write(**row):
    _log.write(json.dumps(row) + "\\n")
    _log.flush()


def pytest_collection_modifyitems(config, items):
    skip = set(json.loads(os.environ.get("PROOF_DESELECT", "[]")))
    items[:] = [item for item in items if item.nodeid not in skip]


def pytest_runtest_logstart(nodeid, location):
    _write(start=nodeid)


def pytest_runtest_logreport(report):
    if report.failed or report.skipped or report.when == "call":
        message = report.longreprtext[-1500:] if report.failed else ""
        _write(test=report.nodeid, outcome=report.outcome, message=message)


def pytest_collectreport(report):
    if report.failed:
        _write(collect_error=str(report.longrepr)[-1500:])
'''


@dataclasses.dataclass
class Run:
    outcomes: dict[str, str]
    messages: dict[str, str]
    timed_out: bool = False
    hung_test: str | None = None
    collect_error: str | None = None
    exit_code: int = 0
    seconds: float = 0.0
    coverage: dict[str, int] | None = None

    @property
    def failed(self) -> list[str]:
        return sorted(t for t, o in self.outcomes.items() if o == "failed")


def verdict(run: Run) -> tuple[bool, str, list[str]]:
    """Did this run notice that something is wrong?"""
    if run.timed_out:
        return True, "timeout", [run.hung_test] if run.hung_test else []
    if run.failed:
        return True, "failed", run.failed
    if run.collect_error:
        return True, "import error", []
    if run.exit_code not in (0, 5):  # includes "a test failed" with no room left to say which
        return True, "crash", []
    return False, "missed", []


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False
        )
    else:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _call(argv: list[str], folder: str, env: dict[str, str], timeout: float) -> int | None:
    """Exit code, or None if the time limit was hit and the process tree was killed."""
    flags = 0
    if sys.platform == "win32":  # an if block, so the type check passes on Linux too
        flags = subprocess.CREATE_NEW_PROCESS_GROUP
    process = subprocess.Popen(
        argv, cwd=folder, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags,
        start_new_session=sys.platform != "win32",
    )  # fmt: skip
    try:
        return process.wait(timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        return None


def run_suite(
    module_source: str,
    suite_source: str,
    *,
    timeout: float = 60.0,
    deselect: Iterable[str] = (),
    stop_first: bool = False,
    coverage: bool = False,
) -> Run:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        base = Path(folder)
        for name, text in (
            ("module.py", module_source),
            ("test_module.py", suite_source),
            ("conftest.py", CONFTEST),
            ("pytest.ini", "[pytest]\n"),
        ):
            (base / name).write_text(text, encoding="utf-8", newline="\n")
        log = base / "log.jsonl"
        env = {
            **os.environ,
            "PROOF_LOG": str(log),
            "PROOF_DESELECT": json.dumps(sorted(deselect)),
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        }
        argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        if stop_first:
            argv.append("-x")
        if coverage:
            argv[1:1] = ["-m", "coverage", "run", "--branch", "--include=module.py"]
        started = time.monotonic()
        code = _call(argv, folder, env, timeout)
        run = Run({}, {}, timed_out=code is None, exit_code=code or 0)
        run.seconds = time.monotonic() - started
        _read_log(log, run)
        if coverage and code is not None:
            run.coverage = _read_coverage(base, env)
        return run


def _read_log(log: Path, run: Run) -> None:
    if not log.exists():
        return
    current = None
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:  # the process was killed mid-write
            continue
        if "start" in row:
            current = row["start"]
        elif "collect_error" in row:
            run.collect_error = row["collect_error"]
        elif row["outcome"] == "failed" or run.outcomes.get(row["test"]) != "failed":
            run.outcomes[row["test"]] = row["outcome"]
            if row["message"]:
                run.messages[row["test"]] = row["message"]
    if run.timed_out:
        run.hung_test = current


def _read_coverage(base: Path, env: dict[str, str]) -> dict[str, int] | None:
    argv = [sys.executable, "-m", "coverage", "json", "-q", "-o", "coverage.json"]
    subprocess.run(argv, cwd=base, env=env, capture_output=True, check=False)
    path = base / "coverage.json"
    if not path.exists():
        return None
    totals: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["totals"]
    keys = ("covered_lines", "num_statements", "covered_branches", "num_branches")
    return {key: totals[key] for key in keys}


@dataclasses.dataclass
class Task:
    name: str
    module_source: str
    suite_source: str
    timeout: float
    deselect: Sequence[str] = ()
    stop_first: bool = False

    def digest(self) -> str:
        parts = [self.module_source, self.suite_source, sorted(self.deselect), self.stop_first]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def run_many(tasks: Sequence[Task], cache: Path, workers: int = 5) -> dict[str, dict[str, Any]]:
    """Run tasks in parallel. Finished ones are saved, so a killed run carries on."""
    done: dict[str, dict[str, Any]] = {}
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            done[row["digest"]] = row["result"]
    cache.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def work(task: Task) -> None:
        run = run_suite(
            task.module_source, task.suite_source,
            timeout=task.timeout, deselect=task.deselect, stop_first=task.stop_first,
        )  # fmt: skip
        caught, how, tests = verdict(run)
        result = {"caught": caught, "how": how, "tests": tests, "seconds": round(run.seconds, 3)}
        with lock:
            digest = task.digest()
            done[digest] = result
            with cache.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps({"digest": digest, "result": result}) + "\n")

    pending = {t.digest(): t for t in tasks if t.digest() not in done}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for count, _ in enumerate(pool.map(work, pending.values()), 1):
            if count % 100 == 0:
                print(f"  {count}/{len(pending)} runs", flush=True)
    return {t.name: done[t.digest()] for t in tasks}
