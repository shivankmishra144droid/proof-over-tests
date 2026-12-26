"""The website. It only reads files; it needs no keys and makes no outside calls."""

import difflib
import os
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from proof import generate, report

HERE = Path(__file__).parent
ROOT = Path(os.environ.get("PROOF_ROOT", "."))

app = FastAPI(title="Proof Over Tests")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters["pct"] = report.pct


def summary() -> dict[str, Any] | None:
    found: dict[str, Any] | None = generate.read_json(ROOT / "results/summary.json", None)
    return found


def rules(module: str) -> list[str]:
    text = (ROOT / "specs" / f"{module}.md").read_text(encoding="utf-8")
    return re.findall(r"^\d+\. (.+)$", text, flags=re.MULTILINE)


def bugs() -> list[dict[str, Any]]:
    """Each planted bug with how many suites of each arm caught it."""
    listed = generate.read_json(ROOT / "bugs/manifest.json", {"bugs": []})["bugs"]
    rows = generate.read_json(ROOT / "results/planted.json", [])
    for bug in listed:
        mine = [r for r in rows if r["version"] == bug["id"]]
        bug["arms"] = {
            arm: (sum(r["caught"] for r in mine if r["arm"] == arm),
                  sum(r["arm"] == arm for r in mine))
            for arm in ("A", "B", "C")
        }  # fmt: skip
        bug["noticed"] = [r for r in mine if r["caught"]]
    found: list[dict[str, Any]] = listed
    return found


def diff(bug: dict[str, Any]) -> list[tuple[str, str]]:
    original = ROOT / "generated" / bug["module"] / "module.py"
    broken = ROOT / "bugs" / bug["module"] / f"{bug['id']}.py"
    lines = difflib.unified_diff(
        original.read_text(encoding="utf-8").splitlines(),
        broken.read_text(encoding="utf-8").splitlines(),
        lineterm="",
        n=3,
    )
    kinds = {"+": "added", "-": "removed", "@": "where"}
    return [(kinds.get(line[:1], "same"), line) for line in list(lines)[2:]]


def calls(bug: dict[str, Any]) -> list[str]:
    """The witness as readable calls."""
    trace = bug["witness"]["calls"]
    if not trace:
        return []
    names = {"add": "add_expense"}
    out = []
    if bug["module"] == "seats":
        count, hold = trace["new"]
        out.append(f"seats = Seats(count={count}, hold_seconds={hold}, clock)")
    for kind, *args in trace["ops"]:
        if kind == "tick":
            out.append(f"# the clock moves on {args[0]} s")
        elif kind == "meddle":
            out.append("# edit what balances() and simplify() returned")
        elif kind == "add":
            out.append(f"add_expense({args[0]!r}, {args[1]}, {dict(args[2])})")
        else:
            out.append(f"{names.get(kind, kind)}({', '.join(repr(a) for a in args)})")
    out.append("# then compare what the module reports with what the spec requires")
    return out


def page(request: Request, name: str, **context: Any) -> HTMLResponse:
    context |= {"summary": summary(), "arm_names": report.ARM_NAMES}
    return templates.TemplateResponse(request, name, context)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    data = summary()
    extra: dict[str, Any] = {}
    if data:
        extra = {
            "headline": report.headline(data),
            "table": report.results_table(data),
            "difference": report.difference(data),
        }
    return page(request, "home.html", **extra)


@app.get("/bugs", response_class=HTMLResponse)
def grid(request: Request) -> HTMLResponse:
    return page(request, "bugs.html", bugs=bugs())


@app.get("/bugs/{bug_id}", response_class=HTMLResponse)
def one(request: Request, bug_id: str) -> HTMLResponse:
    bug = next((b for b in bugs() if b["id"] == bug_id), None)
    if bug is None:
        raise HTTPException(404, "No such bug")
    rule = rules(bug["module"])[bug["rule"] - 1] if 0 < bug["rule"] <= 12 else ""
    return page(request, "bug.html", bug=bug, rule=rule, diff=diff(bug), calls=calls(bug))


@app.get("/guess", response_class=HTMLResponse)
def guess(request: Request, n: int = 0, answer: str | None = None) -> HTMLResponse:
    listed = bugs()
    if not listed:
        return page(request, "guess.html", bug=None)
    # The bugs where the arms differ make the interesting rounds, so they come first.
    listed.sort(key=lambda b: (-abs(b["arms"]["A"][0] - b["arms"]["B"][0]), b["id"]))
    bug = listed[n % len(listed)]
    a, b = bug["arms"]["A"][0], bug["arms"]["B"][0]
    truth = "A" if a > b else "B" if b > a else "same"
    return page(request, "guess.html", bug=bug, diff=diff(bug), n=n % len(listed),
                total=len(listed), answer=answer, truth=truth)  # fmt: skip


@app.get("/method", response_class=HTMLResponse)
def method(request: Request) -> HTMLResponse:
    specs = {m: rules(m) for m in generate.MODULES}
    registered = (ROOT / "docs/PREREGISTRATION.md").read_text(encoding="utf-8")
    return page(request, "method.html", specs=specs, registered=registered)
