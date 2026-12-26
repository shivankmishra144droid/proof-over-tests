import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("name", "rules"), [("splitter", 12), ("refunds", 10), ("seats", 10)])
def test_every_rule_number_is_present(name: str, rules: int) -> None:
    text = (ROOT / "specs" / f"{name}.md").read_text(encoding="utf-8")
    found = [int(n) for n in re.findall(r"^(\d+)\. ", text, flags=re.MULTILINE)]
    assert found == list(range(1, rules + 1))
    assert "**For all modules**" in text
    assert "A rejected call changes nothing." in text


def test_health() -> None:
    from fastapi.testclient import TestClient

    from proof.web import app

    assert TestClient(app).get("/health").json() == {"status": "ok"}
