"""Support signal across generated outputs (output-quality pass, issue #59).

The product's own checks prove that every cited record exists and that numbers come from the
database. They do not prove that a record supports the statement citing it. This script
applies one crude, uniform signal to every cited statement of five outputs, read through the
public API: the share of the statement's content words that appear in the records it cites
(the same measure as ``check_prds.py``). A statement with no shared content word is listed
with its cited text, for a person to read. The overlap is a hint, not a verdict.

Outputs: the newest PRD drafts (problem and evidence statements, and user stories), the
newest roadmap's written milestone suggestions, the newest executive summary, and Assistant
answers from an ``evaluate_assistant.py --dump`` file.

Usage (from backend/, with the API running)::

    uv run python scripts/check_support.py --account ../data/evaluation/eval-account.txt \
        --workspace Evaluation --prds 3 --assistant ../tmp/quality/assistant.json \
        --out ../tmp/quality/support.md

The account file holds ``email=`` and ``password=`` lines; it is read, never printed.
"""

from __future__ import annotations

import argparse
import json
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from check_prds import MARKER, Client, words


@dataclass
class Output:
    name: str
    rows: list[tuple[str, list[str]]] = field(default_factory=list)  # statement, cited texts


def lines(markdown: str) -> list[tuple[str, list[str]]]:
    out = []
    for line in markdown.splitlines():
        text = line.strip().lstrip("-*").strip()
        if text:
            out.append((MARKER.sub("", text).strip(), MARKER.findall(text)))
    return out


def cited(rows: list[tuple[str, list[str]]], pack: dict[str, str]) -> list[tuple[str, list[str]]]:
    return [(t, [pack[c] for c in codes if c in pack]) for t, codes in rows if codes]


def _prds(client: Client, ws: str, limit: int, prd: Output, story: Output) -> None:
    docs = [d for d in client.call("GET", f"/workspaces/{ws}/documents")["items"]
            if d["status"] == "draft"][:limit]  # fmt: skip
    for d in docs:
        doc = client.call("GET", f"/workspaces/{ws}/documents/{d['id']}")
        pack = {e["code"]: e["text"] for e in doc["evidence"]}
        for s in doc["sections"]:
            if s["key"] in ("problem", "evidence"):
                prd.rows += cited(lines(s["markdown"]), pack)
        for st in doc["stories"]:
            text = f"As a {st['as_a']}, I want to {st['i_want']}, so that {st['so_that']}"
            story.rows += cited([(text, st["evidence"])], pack)


def _milestones(client: Client, ws: str, mile: Output) -> None:
    roadmaps = client.call("GET", f"/workspaces/{ws}/roadmaps")["items"]
    if not roadmaps:
        return
    out = client.call("GET", f"/workspaces/{ws}/roadmaps/{roadmaps[0]['id']}/milestones")
    for m in out["milestones"]:
        if m["status"] == "suggested" and m["written"]:
            pack = {e["code"]: e["text"] for e in m["evidence"]}
            mile.rows += cited(lines(m["goal"]) + lines(m["rationale"]), pack)


def _report(client: Client, ws: str, report: Output) -> None:
    drafts = [r for r in client.call("GET", f"/workspaces/{ws}/reports")["items"]
              if r["status"] == "draft"]  # fmt: skip
    if not drafts:
        return
    r = client.call("GET", f"/workspaces/{ws}/reports/{drafts[0]['id']}")
    pack = {e["code"]: e["text"] for e in r["evidence"]}
    for s in r["sections"]:
        if s["key"] != "open_questions":
            report.rows += cited(lines(s["markdown"]), pack)


def _assistant(path: Path, chat: Output) -> None:
    for item in json.loads(path.read_text("utf-8")):
        answer = item["answer"] or {}
        texts = {e["record_id"]: e["text"] for e in answer.get("evidence", [])}
        for s in answer.get("statements", []):
            found = [texts[c["record_id"]] for c in s["citations"] if c["record_id"] in texts]
            if found:
                chat.rows.append((s["text"], found))


def collect(client: Client, ws: str, prds: int, assistant: Path | None) -> list[Output]:
    outputs = [
        Output("PRDs (problem and evidence)"),
        Output("User stories"),
        Output("Milestone suggestions"),
        Output("Executive summary"),
        Output("Assistant answers"),
    ]
    prd, story, mile, report, chat = outputs
    _prds(client, ws, prds, prd, story)
    _milestones(client, ws, mile)
    _report(client, ws, report)
    if assistant:
        _assistant(assistant, chat)
    return outputs


def overlap(text: str, sources: list[str]) -> float:
    mine = words(text)
    theirs = set().union(*(words(t) for t in sources))
    return len(mine & theirs) / len(mine) if mine else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--account", type=Path, required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--prds", type=int, default=3)
    parser.add_argument("--assistant", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    client = Client(args.account)
    ws = next(
        m["workspace_id"] for m in client.memberships if m["workspace_name"] == args.workspace
    )
    outputs = collect(client, ws, args.prds, args.assistant)
    table = [
        "| Output | Cited statements | Median overlap | No shared content word |",
        "|---|---|---|---|",
    ]
    zero: list[str] = []
    for o in outputs:
        scores = [overlap(t, src) for t, src in o.rows]
        none = [(t, src) for (t, src), s in zip(o.rows, scores, strict=True) if s == 0]
        median = f"{statistics.median(scores):.2f}" if scores else "-"
        table.append(f"| {o.name} | {len(scores)} | {median} | {len(none)} |")
        zero += [
            f"- **{o.name}:** “{t}” cites: "
            + " / ".join(f"“{s[:160]}{'…' if len(s) > 160 else ''}”" for s in src)
            for t, src in none
        ]
        print(o.name, len(scores), median, len(none), flush=True)
    text = "\n".join(
        [
            *table,
            "",
            "Statements sharing no content word with their cited records:",
            "",
            *(zero or ["- none"]),
        ]
    )
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
