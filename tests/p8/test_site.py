import pytest
from fastapi.testclient import TestClient

from proof import demo, web

client = TestClient(web.app)


@pytest.mark.parametrize("path", ["/", "/results", "/bugs", "/guess", "/method", "/health"])
def test_page_loads(path: str) -> None:
    assert client.get(path).status_code == 200


def test_every_bug_page_loads_with_its_change() -> None:
    for bug in web.bugs():
        text = client.get(f"/bugs/{bug['id']}").text
        assert 'class="added"' in text or 'class="removed"' in text


def test_guess_reveals_only_after_an_answer() -> None:
    assert 'role="status"' not in client.get("/guess?n=0").text
    assert 'role="status"' in client.get("/guess?n=0&answer=A").text


def test_unknown_bug_is_not_found() -> None:
    assert client.get("/bugs/nothing").status_code == 404


def test_pages_make_no_outside_calls() -> None:
    for path in ["/", "/results", "/bugs", "/guess", "/method"]:
        text = client.get(path).text
        assert 'src="http' not in text and '<link rel="stylesheet" href="http' not in text


@pytest.mark.parametrize(
    ("bug", "broken"), [("refunds-03", {1}), ("refunds-06", {3}), ("refunds-09", {7})]
)
def test_demo_shows_the_bug_and_its_own_rule_fails(bug: str, broken: set[int]) -> None:
    assert "verdict wrong" in client.get("/", params={"bug": bug}).text
    asks = [{"bug": bug, "rule": n} for n in range(1, 11)]
    failed = {a["rule"] for a in asks if not client.get("/demo/test", params=a).json()["passed"]}
    assert broken <= failed


def test_demo_tests_pass_on_working_code() -> None:
    assert all(demo.passes(web.ROOT, None, rule) for rule in range(1, 11))


def test_overpaid_receipt() -> None:
    shown = demo.receipts(web.ROOT, "refunds-03", ["20000", "50000"])
    assert (shown["good"]["paid_back"], shown["bad"]["paid_back"]) == (20000, 70000)


@pytest.mark.parametrize("steps", ["-5", "abc", "1,2,3,4,5,6,7,8,9", "9" * 9])
def test_demo_refuses_other_input(steps: str) -> None:
    query = {"bug": "refunds-03", "steps": steps}
    assert client.get("/demo/receipts", params=query).status_code == 400


def test_demo_only_offers_its_own_bugs() -> None:
    assert client.get("/demo/test", params={"bug": "../x", "rule": 1}).status_code == 404
    assert client.get("/demo/test", params={"bug": "refunds-03", "rule": 11}).status_code == 404


def test_wall_matches_the_summary() -> None:
    data = web.summary()
    assert data is not None
    for arm in ("A", "B"):
        assert [sum(row) for row in web.wall(arm)] == data["arms"][arm]["totals"]


def test_hard_wall_matches_its_summary() -> None:
    data = web.hard_summary()
    assert data is not None
    for arm in ("A", "B"):
        assert [sum(row) for row in web.wall(arm, hard=True)] == data["arms"][arm]["totals"]


def test_both_rounds_are_listed() -> None:
    assert [bug["hard"] for bug in web.bugs()].count(True) == 30
    assert len(web.bugs()) == 60
