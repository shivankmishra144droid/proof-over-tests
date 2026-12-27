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
from markupsafe import Markup, escape

from proof import builder, demo, generate, report

HERE = Path(__file__).parent
ROOT = Path(os.environ.get("PROOF_ROOT", "."))

app = FastAPI(title="Proof Over Tests")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters["pct"] = report.pct
templates.env.filters["rupees"] = demo.rupees
templates.env.filters["code"] = lambda text: Markup(
    re.sub(r"`([^`]+)`", r"<code>\1</code>", str(escape(text)))
)
REPO = "https://github.com/shivankmishra144droid/proof-over-tests"


def summary() -> dict[str, Any] | None:
    found: dict[str, Any] | None = generate.read_json(ROOT / "results/summary.json", None)
    return found


def hard_summary() -> dict[str, Any] | None:
    found: dict[str, Any] | None = generate.read_json(ROOT / "results/round2_summary.json", None)
    return found


def rules(module: str) -> list[str]:
    text = (ROOT / "specs" / f"{module}.md").read_text(encoding="utf-8")
    return re.findall(r"^\d+\. (.+)$", text, flags=re.MULTILINE)


def bugs() -> list[dict[str, Any]]:
    """Each planted bug of both rounds with how many suites of each arm caught it."""
    listed = [
        {**bug, "hard": hard, "path": ROOT / folder / bug["module"] / f"{bug['id']}.py"}
        for hard, folder, manifest in ((False, "bugs", "bugs/manifest.json"),
                                       (True, "round2/bugs", "round2/manifest.json"))
        for bug in generate.read_json(ROOT / manifest, {"bugs": []})["bugs"]
    ]  # fmt: skip
    rows = [r for name in ("planted", "round2")
            for r in generate.read_json(ROOT / f"results/{name}.json", [])]  # fmt: skip
    for bug in listed:
        mine = [r for r in rows if r["version"] == bug["id"]]
        bug["arms"] = {
            arm: (sum(r["caught"] for r in mine if r["arm"] == arm),
                  sum(r["arm"] == arm for r in mine))
            for arm in ("A", "B", "C")
        }  # fmt: skip
        bug["marks"] = {
            arm: [r["caught"] for r in mine if r["arm"] == arm] for arm in ("A", "B")
        }
        bug["noticed"] = [r for r in mine if r["caught"]]
    found: list[dict[str, Any]] = listed
    return found


def diff(bug: dict[str, Any], around: int = 3) -> list[tuple[str, str]]:
    original = ROOT / "generated" / bug["module"] / "module.py"
    lines = difflib.unified_diff(
        original.read_text(encoding="utf-8").splitlines(),
        bug["path"].read_text(encoding="utf-8").splitlines(),
        lineterm="",
        n=around,
    )
    kinds = {"+": "added", "-": "removed", "@": "where"}
    return [(kinds.get(line[:1], "same"), line) for line in list(lines)[2:]]


def refund_code(bug: dict[str, Any]) -> list[tuple[str, str]]:
    """The refund function with the planted change marked, less the class's indent."""
    whole = [(kind, line[:1] + line[5:]) for kind, line in diff(bug, 99) if kind != "where"]
    start = next(i for i, (_, line) in enumerate(whole) if line[1:].startswith("def refund("))
    end = next(i for i, (_, line) in enumerate(whole) if line[1:].startswith("def status("))
    kept = whole[start:end]
    return kept[:-1] if not kept[-1][1].strip() else kept


def follow_up() -> dict[str, int] | None:
    """How many rule-by-rule suites never reached the missed bug, even with more tries."""
    found = generate.read_json(ROOT / "results/more_tries.json", None)
    if not found or any(run["caught"] for runs in found.values() for run in runs):
        return None
    pairs = zip(found["200"], found["1000"], strict=True)
    return {"never": sum(a["times_reached"] + b["times_reached"] == 0 for a, b in pairs)}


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
    context |= {"summary": summary(), "arm_names": report.ARM_NAMES, "repo": REPO}
    return templates.TemplateResponse(request, name, context)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def wall(arm: str, hard: bool = False) -> list[list[bool]]:
    """One row per test suite, one square per planted bug: was it caught?"""
    scores, listed = ("round2", "round2") if hard else ("planted", "bugs")
    rows = [r for r in generate.read_json(ROOT / f"results/{scores}.json", []) if r["arm"] == arm]
    listing = generate.read_json(ROOT / listed / "manifest.json", {"bugs": []})["bugs"]
    order = [bug["id"] for bug in listing]
    caught = {(r["suite"].rsplit("/", 1)[1], r["version"]): r["caught"] for r in rows}
    runs = sorted({run for run, _ in caught})
    return [[caught[run, bug] for bug in order if (run, bug) in caught] for run in runs]


def stats(data: dict[str, Any], walls: dict[str, list[list[bool]]]) -> dict[str, int]:
    planted = sum(len(row) for rows in walls.values() for row in rows)
    suites = len(data["suites"])
    mutants = data["mutants"]["told_apart"] if data["mutants"] else 0
    return {
        "suites": suites,
        "tests": sum(data["tests_by_triage"].values()),
        "mutants": mutants,
        "runs": 2 * planted + mutants * suites // len(generate.MODULES),  # two rounds
    }


def rounds(easy: dict[str, Any], hard: dict[str, Any]) -> list[dict[str, Any]]:
    """What the opening shows: every run of both rounds, by way of asking."""
    out = []
    for name, data, is_hard in (("Easy bugs", easy, False), ("Hard bugs", hard, True)):
        walls = {arm: wall(arm, is_hard) for arm in ("A", "B")}
        out.append({
            "name": name, "walls": walls,
            "hits": {arm: sum(data["arms"][arm]["totals"]) for arm in walls},
            "of": {arm: sum(map(len, rows)) for arm, rows in walls.items()},
        })  # fmt: skip
    return out


def random_histories() -> dict[str, int]:
    """Hard bugs caught by default tests, and how many a long random series helped to catch."""
    caught = [r["tests"] for r in generate.read_json(ROOT / "results/round2.json", [])
              if r["arm"] == "A" and r["caught"]]  # fmt: skip
    names = ("random_operations", "match_model")
    helped = sum(any(name in test for test in tests for name in names) for tests in caught)
    return {"helped": helped, "caught": len(caught)}


def scenario(bug: str) -> dict[str, Any]:
    if bug not in demo.SCENARIOS:
        raise HTTPException(404, "No such demo")
    return demo.SCENARIOS[bug]


@app.get("/", response_class=HTMLResponse)
def home(request: Request, bug: str = "refunds-03") -> HTMLResponse:
    chosen = scenario(bug)
    data = summary()
    hard = hard_summary()
    walls = {arm: wall(arm) for arm in ("A", "B")}
    easiest = generate.read_json(ROOT / "results/round1_difficulty.json", None)
    planted = next(b for b in bugs() if b["id"] == bug)
    return page(request, "home.html", bug=planted, chosen=chosen, scenarios=demo.SCENARIOS,
                shown=demo.receipts(ROOT, bug, chosen["steps"]), paid=demo.PAID,
                tries=demo.TRIES, code=refund_code(planted), rules=rules("refunds"), hard=hard,
                rounds=rounds(data, hard) if data and hard else [], histories=random_histories(),
                easy_rate=round(easiest["tries"] / easiest["rarest_hits"]) if easiest else None,
                stats=stats(data, walls) if data else None)  # fmt: skip


@app.get("/demo/receipts", response_class=HTMLResponse)
def demo_receipts(request: Request, bug: str, steps: str = "") -> HTMLResponse:
    scenario(bug)
    try:
        shown = demo.receipts(ROOT, bug, demo.parse(steps))
    except ValueError as error:
        raise HTTPException(400, "Steps must be amounts in paise, or 'again'") from error
    context = {"shown": shown, "paid": demo.PAID}
    return templates.TemplateResponse(request, "receipts.html", context)


@app.get("/demo/test")
def demo_test(bug: str, rule: int) -> dict[str, Any]:
    """Run one AI-written test against the broken code, now."""
    scenario(bug)
    if not 1 <= rule <= len(rules("refunds")):
        raise HTTPException(404, "No such rule")
    return {"rule": rule, "passed": demo.passes(ROOT, bug, rule)}


@app.get("/results", response_class=HTMLResponse)
def results(request: Request) -> HTMLResponse:
    data = summary()
    extra: dict[str, Any] = {}
    if data:
        extra = {
            "headline": report.headline(data),
            "table": report.results_table(data),
            "difference": report.difference(data),
            "follow_up": follow_up(),
        }
    if data and (hard := hard_summary()):
        extra |= {
            "hard": hard,
            "both": [*report.rounds_table(data, hard), report.without_random_row(hard)],
            "own": builder.summary(ROOT),
            "hard_headline": report.hard_headline(hard),
            "hard_difference": report.difference(hard),
            "histories": random_histories(),
        }
    return page(request, "results.html", **extra)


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
    second = (ROOT / "docs/ROUND2.md").read_text(encoding="utf-8")
    return page(request, "method.html", specs=specs, registered=registered, second=second)
