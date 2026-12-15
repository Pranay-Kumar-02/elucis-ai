"""Milestone quality check (IMP-75): suggest milestones for a workspace's newest roadmap through
the public API, then check every milestone independently of the job's own checks.

Per milestone, re-checked here:

* every [E…] marker names a record of its evidence pack, and every goal and rationale
  statement cites at least one;
* every cited record exists in the workspace (``GET /feedback/{id}``) and the pack's quote is
  its masked text (or the start of it, for quotes cut to 500 characters);
* every number in the title, goal and rationale is among the facts and grouping reasons;
* the total effort equals the sum of its items' efforts on the roadmap, and every item is on
  the roadmap in the milestone's lane (an item may sit in one milestone only).

Usage (from backend/, with the API and worker running)::

    uv run python scripts/check_milestones.py --account ../data/evaluation/eval-account.txt \
        --workspace Evaluation --out ../docs/evaluation/MILESTONE_QUALITY.md

The account file holds ``email=`` and ``password=`` lines; it is read, never printed.
"""

from __future__ import annotations

import argparse
import re
import time
import urllib.error
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from check_prds import Client

MARKER = re.compile(r"\[(E\d{1,3})\]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
EVIDENCE_ID = re.compile(r"\bE\d{1,3}\b")


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(EVIDENCE_ID.sub("", text))}


def statements(markdown: str) -> list[str]:
    return [s for line in markdown.splitlines() if (s := line.strip().lstrip("-*").strip())]


def check(
    client: Client, ws: str, m: dict[str, Any], lanes: dict[str, str], efforts: dict[str, float]
) -> dict[str, Any]:
    pack = {e["code"]: e for e in m["evidence"]}
    lines = statements(m["goal"]) + statements(m["rationale"])
    markers = [c for line in lines for c in MARKER.findall(line)]
    uncited = sum(1 for line in lines if not any(c in pack for c in MARKER.findall(line)))
    real = 0
    for code in dict.fromkeys(c for c in markers if c in pack):
        e = pack[code]
        try:
            record = client.call("GET", f"/workspaces/{ws}/feedback/{e['record_id']}")
        except urllib.error.HTTPError:
            continue
        text = record.get("processed_text") or ""
        quote = e["text"].removesuffix("…")
        real += text == e["text"] or (e["text"].endswith("…") and text.startswith(quote))
    allowed = set().union(
        *(numbers(f) for f in m["facts"]), *(numbers(r["text"]) for r in m["reasons"])
    )
    written = [m["title"], *(MARKER.sub("", line) for line in lines)] if m["written"] else []
    invented = sorted(set().union(*(numbers(t) for t in written)) - allowed) if written else []
    items = m["items"]
    return {
        "statements": len(lines),
        "markers": len(markers),
        "valid": sum(c in pack for c in markers),
        "distinct_cited": len({c for c in markers if c in pack}),
        "real": real,
        "uncited": uncited,
        # Record IDs written in the prose itself (style only: citations are in the markers).
        "ids_in_text": sum(bool(EVIDENCE_ID.search(MARKER.sub("", line))) for line in lines),
        "invented": invented,
        "effort_ok": abs(m["effort_weeks"] - sum(efforts[i["item_id"]] for i in items)) < 1e-9,
        "lane_ok": all(lanes.get(i["item_id"]) == m["lane"] for i in items),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--account", type=Path, required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    client = Client(args.account)
    ws = next(
        m["workspace_id"] for m in client.memberships if m["workspace_name"] == args.workspace
    )
    roadmaps = client.call("GET", f"/workspaces/{ws}/roadmaps")["items"]
    if not roadmaps:
        raise SystemExit("The workspace has no roadmap; propose one first.")
    rid = roadmaps[0]["id"]
    roadmap = client.call("GET", f"/workspaces/{ws}/roadmaps/{rid}")
    lanes = {i["item_id"]: lane for lane, items in roadmap["lanes"].items() for i in items}
    efforts = {
        i["item_id"]: i["effort_weeks"] for items in roadmap["lanes"].values() for i in items
    }

    started = time.monotonic()
    client.call("POST", f"/workspaces/{ws}/roadmaps/{rid}/milestones")
    while (out := client.call("GET", f"/workspaces/{ws}/roadmaps/{rid}/milestones"))["generating"]:
        time.sleep(3)
    seconds = time.monotonic() - started
    suggested = [m for m in out["milestones"] if m["status"] == "suggested"]
    results = [(m, check(client, ws, m, lanes, efforts)) for m in suggested]
    grouped = [i["item_id"] for m in suggested for i in m["items"]]
    once = len(grouped) == len(set(grouped))
    print(f"{len(suggested)} milestones, run {out['last_run']}, {seconds:.0f} s", flush=True)

    written = [r for m, r in results if m["written"]]
    markers = sum(r["markers"] for r in written)
    valid = sum(r["valid"] for r in written)
    real = sum(r["real"] for r in written)
    distinct = sum(r["distinct_cited"] for r in written)
    invented = sorted({n for r in written for n in r["invented"]})
    lines = [
        "# Milestone quality check (indicative)",
        "",
        f"Generated {datetime.now(UTC):%d %b %Y %H:%M} UTC by `scripts/check_milestones.py` on "
        f'workspace "{args.workspace}", newest roadmap ({sum(len(v) for v in roadmap["lanes"].values())}'
        f" items). The product grouped the items; the local model wrote each title, goal and "
        "rationale with prompt CP-11 (IMP-75). Every figure below is re-checked by the script, "
        "independently of the job's own checks.",
        "",
        "## Summary",
        "",
        f"- Run: {out['last_run']}, {seconds:.0f} s for {len(suggested)} milestones.",
        f"- Text written within the rules: {len(written)} of {len(suggested)} milestones.",
        f"- Citation markers naming a pack record: {valid} of {markers}.",
        f"- Cited records found in the workspace with the quoted masked text: {real} of {distinct}.",
        f"- Statements without a citation: {sum(r['uncited'] for r in written)}.",
        f"- Statements that also name record IDs in their prose (style, not a citation "
        f"error): {sum(r['ids_in_text'] for r in written)} of "
        f"{sum(r['statements'] for r in written)}.",
        f"- Numbers not among the facts or reasons: {len(invented)}"
        + (f" ({', '.join(invented)})" if invented else "")
        + ".",
        f"- Total effort equal to the sum of the items' efforts: "
        f"{sum(r['effort_ok'] for _, r in results)} of {len(results)}.",
        f"- Items in the milestone's lane: {sum(r['lane_ok'] for _, r in results)} of "
        f"{len(results)}; each item in one milestone only: {'yes' if once else 'no'}.",
        "",
        "## Milestones",
        "",
        "| # | Lane | Title | Items | Effort | Written | Grouped by | Markers valid | Records real |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for n, (m, r) in enumerate(results, start=1):
        kinds = ", ".join(dict.fromkeys(x["kind"].replace("_", " ") for x in m["reasons"]))
        lines.append(
            f"| {n} | {m['lane'].title()} | {m['title']} | {len(m['items'])} | "
            f"{m['effort_weeks']:g} weeks | {'yes' if m['written'] else 'no'} | {kinds} | "
            f"{r['valid']} of {r['markers']} | {r['real']} of {r['distinct_cited']} |"
        )
    shown = next((m for m in suggested if m["written"]), None)
    if shown:
        lines += [
            "",
            f"## First written milestone, as stored: {shown['title']}",
            "",
            "**Goal**",
            "",
            shown["goal"],
            "",
            "**Why these belong together**",
            "",
            shown["rationale"],
            "",
            "**How they were grouped (computed)**",
            "",
            *(f"- {x['text']}" for x in shown["reasons"]),
            "",
            "**Facts given to the model**",
            "",
            *(f"- {f}" for f in shown["facts"]),
        ]
    lines += [
        "",
        "## Limits",
        "",
        "- The checks prove that each citation names a real record and that numbers come from "
        "the facts; they do not prove that a record supports the statement. Read the goals with "
        "their quotes (the Roadmap shows them under each statement).",
        "- One roadmap on one workspace; the grouping is computed and repeatable.",
        "- During development (CP-11 1.0.0 to 1.2.0) `qwen3:4b` often named record IDs in the "
        'prose ("records E1-E4 show…"). A hard rule against it made one goal in five fail '
        "all retries, so the prompt asks for it and this check counts it instead of refusing.",
        "- The model runs at temperature 0, so repeated runs on the same data give the same "
        "text; another roadmap or analysis can behave differently.",
        "- Grouping uses shared records, declared dependencies, shared linked metrics and rank "
        "order only; it does not read the item texts.",
    ]
    kinds = {x["kind"] for m in suggested for x in m["reasons"]}
    if kinds <= {"priority"}:
        lines.append(
            "- On this roadmap every milestone was grouped by priority: no two items in one lane "
            "share enough records, a dependency or a linked metric. The other rules are covered "
            "by the unit tests (`tests/test_milestones.py`)."
        )
    text = "\n".join(lines) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
