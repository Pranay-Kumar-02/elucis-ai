"""User story quality check (IMP-71): write user stories for the newest PRD drafts of a workspace
through the public API, then check every story again, independently of the product's own checks.

Per PRD: whether stories were saved, the time it took, the number of stories and acceptance
criteria, whether every story cites at least one record and every marker names a record in the
PRD's evidence, numbers that are not among the PRD's facts or requirements, the format (every
part of "As a ..., I want to ..., so that I can ..." and of each Given/When/Then filled), and the
content-word overlap with the cited records (a hint for a reviewer, as in check_prds.py, not a
verdict).

Usage (from backend/, with the API and worker running)::

    uv run python scripts/check_stories.py --account ../data/evaluation/eval-account.txt \
        --workspace Evaluation --top 3 --out ../docs/evaluation/STORY_QUALITY.md

Each run adds a version with stories to those PRDs. The account file is read, never printed.
"""

from __future__ import annotations

import argparse
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from check_prds import Client, words

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
EVIDENCE_ID = re.compile(r"\bE\d{1,3}\b")


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(EVIDENCE_ID.sub("", text))}


def story_texts(story: dict[str, Any]) -> list[str]:
    parts = [story["as_a"], story["i_want"], story["so_that"]]
    return parts + [c[k] for c in story["criteria"] for k in ("given", "when", "then")]


def measure(doc: dict[str, Any]) -> dict[str, Any]:
    pack = {e["code"]: e["text"] for e in doc["evidence"]}
    requirements = next((s["markdown"] for s in doc["sections"] if s["key"] == "requirements"), "")
    allowed = set().union(*(numbers(f) for f in doc["facts"]), numbers(requirements))
    stories = doc["stories"]
    markers = [c for s in stories for c in s["evidence"]]
    invented = sorted(set().union(*(numbers(t) for s in stories for t in story_texts(s))) - allowed)
    overlaps = []
    for s in stories:
        mine = words(" ".join([s["i_want"], s["so_that"]]))
        cited = set().union(*(words(pack.get(c, "")) for c in s["evidence"]))
        overlaps.append(len(mine & cited) / len(mine) if mine else 0.0)
    return {
        "stories": len(stories),
        "criteria": sum(len(s["criteria"]) for s in stories),
        "cited": sum(any(c in pack for c in s["evidence"]) for s in stories),
        "markers": len(markers),
        "valid_markers": sum(c in pack for c in markers),
        "invented": invented,
        "complete": sum(all(t.strip() for t in story_texts(s)) for s in stories),
        "mean_overlap": sum(overlaps) / len(overlaps) if overlaps else 0.0,
        "flags": sum(i["section"] == "stories" for i in doc["issues_list"]),
    }


def write_stories(client: Client, ws: str, doc: dict[str, Any]) -> tuple[dict[str, Any], float]:
    before = doc["current_version"]
    started = time.monotonic()
    client.call("POST", f"/workspaces/{ws}/documents/{doc['id']}/stories")
    while True:
        time.sleep(3)
        now = client.call("GET", f"/workspaces/{ws}/documents/{doc['id']}")
        if now["stories_status"] != "writing":
            break
    seconds = time.monotonic() - started
    return (now if now["current_version"] > before else {**now, "stories": []}), seconds


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--account", type=Path, required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--top", type=int, default=3)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    client = Client(args.account)
    ws = next(
        m["workspace_id"] for m in client.memberships if m["workspace_name"] == args.workspace
    )
    drafts = [
        d
        for d in client.call("GET", f"/workspaces/{ws}/documents")["items"]
        if d["status"] == "draft"
    ][: args.top]
    results = []
    for summary in drafts:
        doc = client.call("GET", f"/workspaces/{ws}/documents/{summary['id']}")
        doc, seconds = write_stories(client, ws, doc)
        result = {"doc": doc, "seconds": seconds, "saved": bool(doc["stories"])}
        if result["saved"]:
            result |= measure(doc)
        results.append(result)
        print(f"{doc['title'][:60]}: {len(doc['stories'])} stories in {seconds:.0f} s", flush=True)

    lines = [
        "# User story quality check (indicative)",
        "",
        f"Generated {datetime.now(UTC):%d %b %Y %H:%M} UTC by `scripts/check_stories.py` on "
        f'workspace "{args.workspace}": user stories for the {len(drafts)} newest PRD drafts, '
        "written by the local model with prompt CP-06/stories (IMP-71).",
        "",
        "Checked again by the script: every story cites a record, every marker names a record in "
        "the PRD's evidence, no number outside the PRD's facts and requirements, every part of the story and of "
        "each Given/When/Then filled. Overlap = share of the story's goal and benefit words found "
        "in the records it cites; a hint for the reviewer, not a verdict.",
        "",
        "| PRD | Result | Time | Stories | Criteria | Stories citing a record | Markers valid "
        "| Numbers not in facts or requirements | Complete | Mean overlap | Flags |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        doc = r["doc"]
        if not r["saved"]:
            lines.append(
                f"| {doc['title']} | not saved ({doc['stories_status']}) | {r['seconds']:.0f} s "
                "| - | - | - | - | - | - | - | - |"
            )
            continue
        invented = ", ".join(r["invented"]) or "none"
        lines.append(
            f"| {doc['title']} | saved | {r['seconds']:.0f} s | {r['stories']} | {r['criteria']} "
            f"| {r['cited']} of {r['stories']} | {r['valid_markers']} of {r['markers']} "
            f"| {invented} | {r['complete']} of {r['stories']} | {r['mean_overlap']:.2f} "
            f"| {r['flags']} |"
        )
    saved = [r for r in results if r["saved"]]
    if saved:
        first = saved[0]["doc"]
        lines += ["", f"## First PRD's stories, as written: {first['title']}", ""]
        for n, s in enumerate(first["stories"], start=1):
            cites = " ".join(f"[{e}]" for e in s["evidence"])
            lines += [
                f"{n}. As a {s['as_a']}, I want to {s['i_want']}, so that I can {s['so_that']}. {cites}",
                *(
                    f"   - Given {c['given']}, when {c['when']}, then {c['then']}."
                    for c in s["criteria"]
                ),
            ]
    text = "\n".join(lines).rstrip() + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(f"-> {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
