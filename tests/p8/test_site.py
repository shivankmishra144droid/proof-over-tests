import pytest
from fastapi.testclient import TestClient

from proof import web

client = TestClient(web.app)


@pytest.mark.parametrize("path", ["/", "/bugs", "/guess", "/method", "/health"])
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
    for path in ["/", "/bugs", "/guess", "/method"]:
        text = client.get(path).text
        assert 'src="http' not in text and 'href="http' not in text
