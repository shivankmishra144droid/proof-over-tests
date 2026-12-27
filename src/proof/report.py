"""Turn summary.json into the sentences and tables used by the site, README and resume."""

from typing import Any

ARM_NAMES = {"A": "Default tests", "B": "One test per rule", "C": "Hand-written"}


def headline(summary: dict[str, Any]) -> str:
    low, high = summary["interval_95"]
    a, b = summary["arms"]["A"], summary["arms"]["B"]
    of = summary["bugs_scored"]
    medians = (
        f"(median {a['median']:g} of {of} for default tests, {b['median']:g} of {of} "
        "for one test per rule)"
    )
    if low > 0:
        return f"Asking for one test per rule caught more planted bugs {medians}."
    if high < 0:
        return f"Default tests caught more planted bugs than one test per rule {medians}."
    return f"No clear difference between the two ways of asking {medians}."


def pct(share: float) -> str:
    return f"{100 * share:.0f}%"


def results_table(summary: dict[str, Any]) -> list[tuple[str, str, str]]:
    a, b = summary["arms"]["A"], summary["arms"]["B"]
    of = summary["bugs_scored"]

    def spread(arm: dict[str, Any]) -> str:
        return f"{arm['median']:g} of {of} ({arm['low']:g} to {arm['high']:g})"

    rows = [
        ("Planted bugs caught per suite set: median (range)", spread(a), spread(b)),
        ("Average share of suites catching a bug", pct(a["mean_share"]), pct(b["mean_share"])),
        ("Bugs caught by at least one suite",
         f"{a['caught_by_any_suite']} of {of}", f"{b['caught_by_any_suite']} of {of}"),
    ]  # fmt: skip
    if summary["mutants"]:
        arms = summary["mutants"]["arms"]
        rows.append(("Automatic mutants caught, average share",
                     pct(arms["A"]["mean_share"]), pct(arms["B"]["mean_share"])))  # fmt: skip
    return rows


def difference(summary: dict[str, Any]) -> str:
    low, high = summary["interval_95"]
    return (
        "Difference (one test per rule minus default): "
        f"{100 * summary['difference_b_minus_a']:+.1f} "
        f"points per bug, 95% interval {100 * low:+.1f} to {100 * high:+.1f}, "
        f"paired permutation p = {summary['p_value']:.3f}."
    )


def hard_headline(hard: dict[str, Any]) -> str:
    a, b = hard["arms"]["A"], hard["arms"]["B"]
    counts = f"{a['caught']} of {a['of']} against {b['caught']} of {b['of']}"
    low, high = hard["interval_95"]
    if low <= 0 <= high:
        return f"No clear difference on hard bugs either: {counts}."
    more, fewer = (ARM_NAMES["B"], "default tests") if low > 0 else (
        ARM_NAMES["A"], "one test per rule")  # fmt: skip
    if hard["p_value"] < 0.05:
        return f"{more} caught more hard bugs than {fewer}: {counts}."
    return (
        f"{more} caught more hard bugs than {fewer}, {counts}, but with {hard['bugs']} bugs "
        "that gap could still be chance."
    )


def rounds_table(
    summary: dict[str, Any], hard: dict[str, Any]
) -> list[tuple[str, str, str, str]]:
    """Runs that caught their bug: round, default, one per rule, both."""
    rows = []
    for name, data in (("Easy bugs", summary), ("Hard bugs", hard)):
        of = hard["arms"]["A"]["of"]
        a, b = (sum(data["arms"][arm]["totals"]) for arm in ("A", "B"))
        rows.append((name, f"{a} of {of}", f"{b} of {of}", f"{a + b} of {2 * of}"))
    return rows


def without_random_row(hard: dict[str, Any]) -> tuple[str, str, str, str]:
    left, b = hard["without_random"], hard["arms"]["B"]
    a = left["caught"]
    both = f"{a + b['caught']} of {left['of'] + b['of']}"
    name = "Hard bugs, random-series tests left out"
    return name, f"{a} of {left['of']}", f"{b['caught']} of {b['of']}", both


def resume_line(summary: dict[str, Any], hard: dict[str, Any]) -> str:
    easy, rare = rounds_table(summary, hard)
    suites = 2 * len(summary["arms"]["A"]["modules"]) * summary["suites_per_arm"]
    return (
        f"Built a harness that measures whether AI-written tests catch bugs; ran {suites} "
        f"generated test suites against {summary['bugs_scored'] + hard['bugs']} planted bugs: "
        f"they caught {easy[3]} easy cases but only {rare[3]} rare ones (bugs seen in under "
        f"1 in {hard['rarer_than']} random uses)."
    )
