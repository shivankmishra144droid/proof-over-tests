import json
import shutil
from pathlib import Path

import pytest

from proof import generate

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    shutil.copytree(ROOT / "specs", root / "specs")
    shutil.copyfile(ROOT / "experiment.toml", root / "experiment.toml")
    work = (tmp_path / "work").as_posix()
    (root / "local.toml").write_text(f'work_root = "{work}"\n')
    return root


def transcript(path: Path, command: str) -> Path:
    block = {"type": "tool_use", "name": "Bash", "input": {"command": command}}
    path.write_text(json.dumps({"message": {"content": [block]}}) + "\n")
    return path


def test_job_folders_hold_only_the_spec_and_hide_the_arm(project: Path) -> None:
    for job in generate.prepare(project, "modules"):
        assert [p.name for p in Path(job["folder"]).iterdir()] == ["spec.md"]
        assert job["module"] not in Path(job["folder"]).name


def test_arm_prompts_differ_only_by_one_sentence() -> None:
    first, second = (generate.SUITE_PROMPT.format(sentence=s) for s in ("X.", "Y."))
    assert first.replace("X.", "Y.") == second


def test_reaching_outside_the_folder_is_flagged(tmp_path: Path) -> None:
    folder = "C:\\proof-gen\\j01"
    inside = transcript(tmp_path / "a", "cd /c/proof-gen/j01 && python -m pytest -q")
    assert generate.isolation_violations(inside, folder) == []
    code = transcript(tmp_path / "d", 'python -c "s = \'if to:\\n    pass\'"')
    assert generate.isolation_violations(code, folder) == []
    outside = transcript(tmp_path / "b", "type C:\\Users\\someone\\notes.txt")
    assert generate.isolation_violations(outside, folder)
    parent = transcript(tmp_path / "c", "ls ..")
    assert generate.isolation_violations(parent, folder)


def test_an_empty_transcript_is_not_a_pass(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.write_text("")
    assert generate.isolation_violations(empty, "C:/proof-gen/j01")


def test_ingest_freezes_and_verify_notices_changes(project: Path) -> None:
    job = generate.prepare(project, "modules")[0]
    (Path(job["folder"]) / "module.py").write_bytes(b"x = 1\r\n")
    assert generate.ingest(project, job["id"], None) == []
    target = project / "generated" / job["module"] / "module.py"
    assert target.read_bytes() == b"x = 1\n"
    assert generate.ingest(project, job["id"], None), "a frozen file must not be replaced"
    target.write_text("x = 2\n")
    assert any("changed" in p for p in generate.verify(project))


def test_command_line_run_without_settings_asks_for_the_owner(project: Path) -> None:
    assert generate.run_command_line(project, "j01") == 78
