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


def resume_line(summary: dict[str, Any]) -> str:
    a, b = summary["arms"]["A"], summary["arms"]["B"]
    of = summary["bugs_scored"]
    suites = 2 * len(summary["arms"]["A"]["modules"]) * summary["suites_per_arm"]
    lead = "Built a harness that measures whether AI-written tests catch bugs; "
    if summary["interval_95"][0] > 0:
        return (
            f"{lead}asking for one test per spec rule caught a median "
            f"{b['median']:g}/{of} planted bugs against {a['median']:g}/{of} for default "
            f"tests, across {suites} generated suites."
        )
    mutants = summary["mutants"]
    extra = f" and {mutants['told_apart']} mutants" if mutants else ""
    return (
        f"{lead}scored {suites} generated suites on {of} planted bugs{extra} and found "
        f"no clear gain from asking for one test per spec rule (median {b['median']:g}/{of} "
        f"against {a['median']:g}/{of})."
    )
