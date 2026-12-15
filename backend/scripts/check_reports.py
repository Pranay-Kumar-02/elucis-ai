"""Report quality check (IMP-76): write executive summaries for a workspace through the public
API, then check each one independently of the job's own checks.

Per report, re-checked here:

* every [E…] marker names a record of its evidence pack, and every statement outside the open
  questions cites at least one;
* every cited record exists in the workspace (``GET /feedback/{id}``) and the pack's quote is
  its masked text (or the start of it, for quotes cut to 300 characters);
* every number in the narrative is among the facts the model was given, and every number in
  the facts is in the snapshot of database figures;
* the snapshot equals the database read again now: the framework, the top priorities (rank,
  title, score, effort, records), the pain points and the newest roadmap's lanes.

Usage (from backend/, with the API and worker running)::

    uv run python scripts/check_reports.py --account ../data/evaluation/eval-account.txt \
        --workspace Evaluation --runs 3 --out ../docs/evaluation/REPORT_QUALITY.md

The account file holds ``email=`` and ``password=`` lines; it is read, never printed.
"""

from __future__ import annotations

import argparse
import json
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


def snapshot_numbers(value: Any) -> set[str]:
    """Every number in the snapshot, as written in it and in the forms the facts use."""
    out: set[str] = set()
    if isinstance(value, dict):
        for v in value.values():
            out |= snapshot_numbers(v)
    elif isinstance(value, list):
        for v in value:
            out |= snapshot_numbers(v)
    elif isinstance(value, bool):
        pass
    elif isinstance(value, int | float):
        out |= {f"{value:g}", str(value), f"{abs(value) * 100:.0f}"}
    elif isinstance(value, str):
        out |= numbers(value)
    return out


def figures_match(client: Client, ws: str, snap: dict[str, Any]) -> list[str]:
    """Differences between the snapshot and the database read again through the API."""
    problems = []
    ranking = client.call("GET", f"/workspaces/{ws}/priorities")
    if snap["framework"] != ranking["scoring"]["name"]:
        problems.append("framework")
    if snap["item_count"] != len(ranking["items"]):
        problems.append("item count")
    want = [
        (i["rank"], i["kind"], i["title"], i["score"], i["effort"]["value"], i["record_count"])
        for i in ranking["items"][: len(snap["priorities"])]
    ]
    got = [
        (p["rank"], p["kind"], p["title"], p["score"], p["effort"], p["records"])
        for p in snap["priorities"]
    ]
    if want != got:
        problems.append("priorities")
    themes = [i for i in ranking["items"] if i["kind"] == "theme"][: len(snap["pain_points"])]
    if [(i["rank"], i["title"], i["record_count"], i["trend"]) for i in themes] != [
        (p["rank"], p["title"], p["records"], p["trend"]) for p in snap["pain_points"]
    ]:
        problems.append("pain points")
    roadmaps = client.call("GET", f"/workspaces/{ws}/roadmaps")["items"]
    if roadmaps and snap["roadmap"]:
        road = client.call("GET", f"/workspaces/{ws}/roadmaps/{roadmaps[0]['id']}")
        for lane in ("now", "next", "later"):
            if [i["title"] for i in road["lanes"][lane]] != snap["roadmap"]["lanes"][lane]:
                problems.append(f"roadmap {lane}")
    elif bool(roadmaps) != bool(snap["roadmap"]):
        problems.append("roadmap presence")
    return problems


def check(client: Client, ws: str, r: dict[str, Any]) -> dict[str, Any]:
    pack = {e["code"]: e for e in r["evidence"]}
    cited_lines = [
        line for s in r["sections"] if s["key"] != "open_questions" for line in statements(s["markdown"])
    ]  # fmt: skip
    all_lines = [line for s in r["sections"] for line in statements(s["markdown"])]
    markers = [c for s in r["sections"] for c in MARKER.findall(s["markdown"])]
    real = 0
    distinct = list(dict.fromkeys(c for c in markers if c in pack))
    for code in distinct:
        e = pack[code]
        try:
            record = client.call("GET", f"/workspaces/{ws}/feedback/{e['record_id']}")
        except urllib.error.HTTPError:
            continue
        text = record.get("processed_text") or ""
        quote = e["text"].removesuffix("…")
        real += text == e["text"] or (e["text"].endswith("…") and text.startswith(quote))
    facts = set().union(*(numbers(f) for f in r["facts"]))
    written = set().union(*(numbers(MARKER.sub("", line)) for line in all_lines))
    snap_numbers = snapshot_numbers(r["snapshot"])
    return {
        "statements": len(all_lines),
        "cited_statements": len(cited_lines),
        "markers": len(markers),
        "valid": sum(c in pack for c in markers),
        "distinct_cited": len(distinct),
        "real": real,
        "uncited": sum(1 for line in cited_lines if not any(c in pack for c in MARKER.findall(line))),
        "invented": sorted(written - facts),
        "facts_not_in_snapshot": sorted(facts - snap_numbers),
        "figure_problems": figures_match(client, ws, r["snapshot"]),
        "flags": len(r["issues_list"]),
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--account", type=Path, required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    client = Client(args.account)
    ws = next(
        m["workspace_id"] for m in client.memberships if m["workspace_name"] == args.workspace
    )
    runs: list[tuple[dict[str, Any], float, dict[str, Any] | None]] = []
    for n in range(args.runs):
        started = time.monotonic()
        doc_id = client.call("POST", f"/workspaces/{ws}/reports")["resource_id"]
        while (r := client.call("GET", f"/workspaces/{ws}/reports/{doc_id}"))[
            "status"
        ] == "generating":
            time.sleep(3)
        seconds = time.monotonic() - started
        result = check(client, ws, r) if r["status"] == "draft" else None
        runs.append((r, seconds, result))
        print(f"run {n + 1}: {r['status']}, {seconds:.0f} s, {json.dumps(result)}", flush=True)

    ok = [(r, s, x) for r, s, x in runs if x is not None]
    total = lambda key: sum(x[key] for _, _, x in ok)  # noqa: E731
    invented = sorted({n for _, _, x in ok for n in x["invented"]})
    unbacked = sorted({n for _, _, x in ok for n in x["facts_not_in_snapshot"]})
    figure_problems = sorted({p for _, _, x in ok for p in x["figure_problems"]})
    times = sorted(s for _, s, _ in runs)
    snap = ok[-1][0]["snapshot"] if ok else None
    lines = [
        "# Report quality check (indicative)",
        "",
        f"Generated {datetime.now(UTC):%d %b %Y %H:%M} UTC by `scripts/check_reports.py` on "
        f'workspace "{args.workspace}". The product read the figures from the database; the '
        "local model wrote the narrative of each section with prompt CP-08 (IMP-76). Every "
        "figure below is re-checked by the script, independently of the job's own checks.",
        "",
        "## Summary",
        "",
        f"- Reports written within the rules: {len(ok)} of {len(runs)}"
        f" ({', '.join(f'{s:.0f}' for s in times)} s each, from the click to the saved draft).",
        f"- Citation markers naming a pack record: {total('valid')} of {total('markers')}.",
        f"- Cited records found in the workspace with the quoted masked text: {total('real')} of "
        f"{total('distinct_cited')}.",
        f"- Statements outside the open questions without a citation: {total('uncited')} of "
        f"{total('cited_statements')}.",
        f"- Numbers in the narrative not among the facts: {len(invented)}"
        + (f" ({', '.join(invented)})" if invented else "")
        + ".",
        f"- Numbers in the facts not in the database snapshot: {len(unbacked)}"
        + (f" ({', '.join(unbacked)})" if unbacked else "")
        + ".",
        "- Snapshot equal to the database read again (framework, priorities, pain points, "
        "roadmap lanes): "
        + ("yes, every report" if not figure_problems else f"no: {', '.join(figure_problems)}")
        + ".",
        f"- Citation flags saved with the reports: {total('flags')}.",
    ]
    if snap:
        lines += [
            "",
            "## Inputs of the last report",
            "",
            f"- {snap['item_count']} priority items ranked by {snap['framework']}; "
            f"{len(snap['pain_points'])} pain points, {len(snap['requests'])} requests and "
            f"{len(snap['priorities'])} priorities in the report.",
            f"- Usage data: {'imported' if snap['usage']['behaviour_data'] else 'none'}, "
            f"{len(snap['usage']['linked'])} linked metrics.",
            "- Roadmap: "
            + (
                "none"
                if not snap["roadmap"]
                else f"{sum(len(v) for v in snap['roadmap']['lanes'].values())} items, "
                f"{len(snap['roadmap']['milestones'])} accepted milestones"
            )
            + f"; evidence pack of {len(ok[-1][0]['evidence'])} records.",
            "",
            "## Narrative of the last report",
            "",
            "As written by the model, after the checks (markers name the evidence records).",
            "",
        ]
        for s in ok[-1][0]["sections"]:
            lines += [f"### {s['title']}", "", s["markdown"] or "(no narrative)", ""]
    lines += [
        "## Limits",
        "",
        "- The checks prove that each cited record exists and that every number comes from the "
        "database; they do not prove that a record supports the statement citing it. That needs "
        "a human reading the quotes (the report shows them under each statement).",
        "- Wording is not checked: a statement may call a count of records a count of users "
        "or customers, which the data does not say.",
        "- One workspace, a handful of runs: indicative, not a benchmark.",
    ]
    if args.out:
        args.out.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
