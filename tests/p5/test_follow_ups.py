import runpy
import types
from pathlib import Path

import pytest

from proof import builder, differ, round2

ROOT = Path.cwd()
SCRIPT = runpy.run_path(str(ROOT / "scripts/why_missed.py"))


@pytest.mark.parametrize("bug_id", SCRIPT["EDITS"])
def test_counters_fire_on_the_calls_that_show_the_bug(bug_id: str, tmp_path: Path) -> None:
    bug = next(b for b in round2.load(ROOT) if b["id"] == bug_id)
    source = (ROOT / f"round2/bugs/{bug['module']}/{bug_id}.py").read_text(encoding="utf-8")
    for old, new in SCRIPT["EDITS"][bug_id]:
        source = source.replace(old, new)
    counted = types.ModuleType("counted")
    exec(source + SCRIPT["HEAD"].format(path=str(tmp_path / "log")), counted.__dict__)
    differ.DRIVERS[bug["module"]][1](counted, bug["witness"]["calls"])
    assert counted.__dict__["_n"]["set_up"] > 0
    assert counted.__dict__["_n"]["wrong"] > 0


def test_leaving_random_series_out_only_touches_default_tests() -> None:
    assert {suite.split("/")[1] for suite in round2.RANDOM_SERIES} == {"A"}
    assert round2.without_random(ROOT)["of"] == 150


def test_builder_work_is_frozen_and_scored() -> None:
    assert builder.verify(ROOT) == []
