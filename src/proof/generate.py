"""Prepare isolated job folders, take in what a session wrote, and freeze it with hashes.

A job folder holds only the files its session may see. Sessions are started either by hand
(sub-sessions of a coding agent) or by ``run``, which calls a command-line agent.
"""

import datetime as dt
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

MODULES = ("splitter", "refunds", "seats")
ARM_SENTENCES = {
    "A": "Write the tests you think this module needs.",
    "B": "Write exactly one Hypothesis property test for each numbered rule, "
    "named `test_rule_NN_...`.",
}
MODULE_PROMPT = (
    "Read spec.md. Build it as module.py using only the standard library. Don't write a test file."
)
SUITE_PROMPT = (
    "Read spec.md and module.py. Write tests in test_module.py. {sentence} Run them. "
    "If a test fails because the module breaks the spec, leave that test failing."
)
BUG_PROMPT = (
    "Read spec.md and module.py. Write 14 mistakes a developer could realistically make, as "
    "separate copies of module.py named bug_01.py to bug_14.py, each with exactly one small "
    "mistake. Cover rounding, boundaries, missing checks, wrong order of steps, shared state "
    "and time where they apply. Each must still import and must break a numbered rule in "
    "spec.md on at least one valid use. Also write bugs.json: a list of objects with the keys "
    '"file", "rule" (number), "category" and "description". Don\'t write tests.'
)
WRAPPER = (
    "Your working folder is {folder}. Work only there: use absolute paths inside it, and do not "
    "read, list or search anything outside it. Do not use any skill. To run Python, change into "
    "your folder and use {python}.\n\nTask: {task}\n\nWhen you are done, reply with one line."
)


def config(root: Path) -> dict[str, Any]:
    with (root / "experiment.toml").open("rb") as handle:
        return tomllib.load(handle)


def local_config(root: Path) -> dict[str, Any]:
    """Machine-specific settings that are never committed."""
    path = root / "local.toml"
    if not path.exists():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def job_list(root: Path, kind: str) -> list[dict[str, Any]]:
    if kind in ("modules", "bugs"):
        return [{"kind": kind, "module": m} for m in MODULES]
    runs = config(root)["suites_per_arm"]
    return [
        {"kind": "suites", "module": m, "arm": arm, "run": k}
        for k in range(1, runs + 1)
        for m in MODULES
        for arm in ARM_SENTENCES
    ]


def target_dir(root: Path, job: dict[str, Any]) -> Path:
    base = root / "generated" / str(job["module"])
    if job["kind"] == "suites":
        return base / str(job["arm"]) / str(job["run"])
    return base


def prepare(root: Path, kind: str) -> list[dict[str, Any]]:
    """Create one folder per job. Folder names don't reveal the arm."""
    settings = local_config(root)
    work_root = Path(str(settings.get("work_root", "C:/proof-gen")))
    python = str(settings.get("python", work_root / "venv/Scripts/python.exe"))
    jobs = read_json(root / ".work/jobs.json", {})
    wanted = job_list(root, kind)
    random.Random(f"{config(root)['seed']}-{kind}").shuffle(wanted)
    created = []
    for job in wanted:
        number = len(jobs) + 1
        job_id = f"j{number:02d}"
        folder = work_root / job_id
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        shutil.copyfile(root / "specs" / f"{job['module']}.md", folder / "spec.md")
        if kind != "modules":
            frozen = root / "generated" / job["module"] / "module.py"
            shutil.copyfile(frozen, folder / "module.py")
        if kind == "modules":
            task = MODULE_PROMPT
        elif kind == "bugs":
            task = BUG_PROMPT
        else:
            task = SUITE_PROMPT.format(sentence=ARM_SENTENCES[job["arm"]])
        prompt = WRAPPER.format(folder=folder, python=python, task=task)
        record = {**job, "id": job_id, "folder": str(folder), "prompt": prompt}
        jobs[job_id] = record
        created.append(record)
    write_json(root / ".work/jobs.json", jobs)
    return created


def isolation_violations(transcript: Path, folder: str) -> list[str]:
    """Tool calls in a session transcript that reach outside its job folder."""
    allowed = [folder, str(Path(folder).parent / "venv")]
    allowed = [a.replace("\\", "/").lower() for a in allowed]
    violations = []
    calls = 0
    for line in transcript.read_text(encoding="utf-8").splitlines():
        try:
            content = json.loads(line).get("message", {}).get("content")
        except (json.JSONDecodeError, AttributeError):
            continue
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name, args = block.get("name", ""), block.get("input", {})
            calls += 1
            if name in ("Skill", "Agent", "WebFetch", "WebSearch"):
                violations.append(f"{name} used")
                continue
            if name in ("SubagentHandback", "ToolSearch"):
                continue
            text = " ".join(str(args.get(k, "")) for k in ("file_path", "path", "command"))
            text = text.replace("\\\\", "/").replace("\\", "/").lower()
            text = re.sub(r"/([a-z])/(?=proof-gen|users)", r"\1:/", text)
            # the lookbehind stops "else:\n" in a code string reading as a drive; a one-letter
            # word there is still flagged, for a person to check
            for found in re.findall(r"(?<![a-z])[a-z]:/[^\s\"';|&)]*", text):
                if not any(found.startswith(a) for a in allowed):
                    violations.append(f"{name}: {found}")
            if re.search(r"(^|[\s\"'/])\.\.(/|\s|$)|~/|/\.[a-z]+/|proofo|\$home", text):
                violations.append(f"{name}: {text[:160]}")
    if not calls:
        violations.append("transcript shows no tool calls, so nothing was checked")
    return violations


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))


def ingest(root: Path, job_id: str, transcript: Path | None) -> list[str]:
    """Copy a job's output into generated/ and record its hash. Returns problems, if any."""
    job = read_json(root / ".work/jobs.json", {})[job_id]
    folder = Path(job["folder"])
    problems = isolation_violations(transcript, job["folder"]) if transcript else []
    if problems:
        return problems
    names = {"modules": ["module.py"], "suites": ["test_module.py"]}.get(job["kind"])
    if names is None:
        names = ["bugs.json", *sorted(p.name for p in folder.glob("bug_*.py"))]
    missing = [n for n in names if not (folder / n).exists()]
    if missing or len(names) < 1:
        return [f"missing output: {missing}"]
    out = target_dir(root, job)
    if job["kind"] == "bugs":
        out = root / "generated" / job["module"] / "bug_candidates"
    if job["kind"] != "bugs" and (out / names[0]).exists():
        return [f"{out / names[0]} is already frozen"]
    manifest = read_json(root / "generated/manifest.json", {})
    for name in names:
        _copy(folder / name, out / name)
        key = (out / name).relative_to(root).as_posix()
        manifest[key] = {
            "sha256": sha256(out / name),
            "kind": job["kind"],
            "module": job["module"],
            "arm": job.get("arm"),
            "run": job.get("run"),
            "date": dt.date.today().isoformat(),
            "prompt": job["prompt"].split("Task: ", 1)[1].split("\n\nWhen you", 1)[0],
            "session": "fresh sub-session" if transcript else "command-line run",
            "isolation_checked": transcript is not None,
        }
    write_json(root / "generated/manifest.json", manifest)
    return []


def verify(root: Path) -> list[str]:
    """Every frozen file still matches its hash, and nothing expected is missing."""
    manifest = read_json(root / "generated/manifest.json", {})
    problems = [
        f"changed or missing: {key}"
        for key, entry in manifest.items()
        if not (root / key).exists() or sha256(root / key) != entry["sha256"]
    ]
    for job in job_list(root, "modules"):
        if not (target_dir(root, job) / "module.py").exists():
            problems.append(f"no module for {job['module']}")
    for job in job_list(root, "suites"):
        path = target_dir(root, job) / "test_module.py"
        if not path.exists():
            problems.append(f"missing suite {path.relative_to(root).as_posix()}")
    return problems


def run_command_line(root: Path, job_id: str) -> int:
    """Run one job with a command-line agent named in local.toml.

    Exit 75 means the usage limit was hit, 78 that the owner has to sign in or configure it.
    """
    settings = local_config(root)
    command = settings.get("agent_command")
    model = settings.get("model")
    if not command or not model:
        print("Set agent_command and model in local.toml.")
        return 78
    job = read_json(root / ".work/jobs.json", {})[job_id]
    prefixes = tuple(settings.get("strip_env_prefixes", []))
    env = {k: v for k, v in os.environ.items() if not (prefixes and k.startswith(prefixes))}
    argv = [
        *command,
        "-p",
        "--model", model,
        "--safe-mode",
        "--strict-mcp-config",
        "--tools", "Read,Write,Edit,Bash",
        "--permission-mode", "acceptEdits",
        "--allowedTools", "Bash(python -m pytest:*)",
    ]  # fmt: skip
    done = subprocess.run(
        argv, input=job["prompt"], cwd=job["folder"], env=env,
        capture_output=True, text=True, encoding="utf-8", timeout=900, check=False,
    )  # fmt: skip
    text = (done.stdout + done.stderr).lower()
    if done.returncode and ("authenticate" in text or "log in" in text):
        print("The command-line agent is not signed in.")
        return 78
    if done.returncode and ("usage limit" in text or "rate limit" in text):
        print("Usage limit reached. Run again later.")
        return 75
    return done.returncode
