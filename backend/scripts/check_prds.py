"""PRD quality check (IMP-51): generate drafts for the top priority items of a workspace through
the public API, then measure what can be measured without a judge model.

Per draft: whether it was written, the time it took, how many problem and evidence statements
it has, whether every marker names a pack record, the citation flags, and a crude support
signal: the share of each statement's content words that appear in the records it cites
(0 = the cited records share no content word with the statement). The overlap is a hint for
a human reviewer, not a verdict; read the drafts too.

Usage (from backend/, with the API and worker running)::

    uv run python scripts/check_prds.py --account ../data/evaluation/eval-account.txt \
        --workspace Evaluation --top 3 --out ../docs/evaluation/PRD_QUALITY.md

The account file holds ``email=`` and ``password=`` lines; it is read, never printed.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import re
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

API = "http://127.0.0.1:8000/api/v1"
MARKER = re.compile(r"\[(E\d{1,3})\]")
WORD = re.compile(r"[a-z]{4,}")
STOP = frozenset(
    [
        "that",
        "this",
        "with",
        "from",
        "they",
        "have",
        "when",
        "were",
        "their",
        "them",
        "what",
        "about",
        "which",
        "there",
        "would",
        "could",
        "should",
        "into",
        "than",
        "then",
        "some",
        "more",
        "most",
        "also",
        "very",
        "only",
        "does",
        "doesn",
        "customers",
        "customer",
        "users",
        "user",
        "report",
        "reports",
        "reported",
        "says",
        "said",
    ]
)


class Client:
    def __init__(self, account: Path) -> None:
        pairs = (line.split("=", 1) for line in account.read_text("utf-8").splitlines())
        creds = {k.strip(): v.strip() for k, v in (p for p in pairs if len(p) == 2)}
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        me = self.call(
            "POST", "/auth/login", {"email": creds["email"], "password": creds["password"]}
        )
        self.csrf = me["csrf_token"]
        self.memberships = me["memberships"]

    def call(self, method: str, path: str, body: Any = None) -> Any:
        headers = {"Content-Type": "application/json"}
        if method != "GET" and getattr(self, "csrf", None):
            headers["X-CSRF-Token"] = self.csrf
        data = json.dumps(body).encode() if body is not None else None
        # A fixed http://127.0.0.1 base: no file: or custom schemes reach urlopen.
        request = urllib.request.Request(API + path, data=data, method=method, headers=headers)  # noqa: S310
        with self.opener.open(request, timeout=120) as response:
            return json.loads(response.read() or b"null")


def words(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if w not in STOP}


def statements(doc: dict[str, Any]) -> list[tuple[str, list[str]]]:
    out = []
    for section in doc["sections"]:
        if section["key"] not in ("problem", "evidence"):
            continue
        for line in section["markdown"].splitlines():
            text = line.strip().lstrip("-").strip()
            if text:
                out.append((MARKER.sub("", text).strip(), MARKER.findall(text)))
    return out


def measure(doc: dict[str, Any]) -> dict[str, Any]:
    pack = {e["code"]: e["text"] for e in doc["evidence"]}
    rows = statements(doc)
    overlaps = []
    for text, codes in rows:
        mine = words(text)
        cited = set().union(*(words(pack.get(c, "")) for c in codes)) if codes else set()
        overlaps.append(len(mine & cited) / len(mine) if mine else 0.0)
    markers = [c for _, codes in rows for c in codes]
    return {
        "statements": len(rows),
        "markers": len(markers),
        "valid_markers": sum(c in pack for c in markers),
        "flags": len(doc["issues_list"]),
        "mean_overlap": sum(overlaps) / len(overlaps) if overlaps else 0.0,
        "no_overlap": sum(o == 0 for o in overlaps),
        "filled_sections": sum(bool(s["markdown"].strip()) for s in doc["sections"]),
    }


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
    items = client.call("GET", f"/workspaces/{ws}/priorities")["items"][: args.top]
    results = []
    for item in items:
        started = time.monotonic()
        ref = client.call("POST", f"/workspaces/{ws}/priorities/{item['kind']}/{item['id']}/prd")
        doc_id = ref["resource_id"]
        while True:
            doc = client.call("GET", f"/workspaces/{ws}/documents/{doc_id}")
            if doc["status"] != "generating":
                break
            time.sleep(3)
        seconds = time.monotonic() - started
        result = {"item": item, "doc": doc, "seconds": seconds}
        if doc["status"] == "draft":
            result |= measure(doc)
        results.append(result)
        print(
            f"{item['rank']}. {item['title'][:50]}: {doc['status']} in {seconds:.0f} s", flush=True
        )

    lines = [
        "# PRD quality check (indicative)",
        "",
        f"Generated {datetime.now(UTC):%d %b %Y %H:%M} UTC by `scripts/check_prds.py` on workspace "
        f'"{args.workspace}": one draft for each of the top {len(items)} priority items, written '
        "by the local model with prompt CP-06 (IMP-51).",
        "",
        "Overlap = share of a statement's content words found in the records it cites; a hint "
        "for the reviewer, not a verdict. Every marker is checked against the evidence pack.",
        "",
        "| Rank | Item | Result | Time | Statements | Markers valid | Flags | Mean overlap | "
        "Statements with no overlap | Sections filled |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        item, doc = r["item"], r["doc"]
        if doc["status"] != "draft":
            lines.append(
                f"| {item['rank']} | {item['title']} | {doc['status']} | {r['seconds']:.0f} s "
                "| - | - | - | - | - | - |"
            )
            continue
        lines.append(
            f"| {item['rank']} | {item['title']} | draft | {r['seconds']:.0f} s | {r['statements']} "
            f"| {r['valid_markers']} of {r['markers']} | {r['flags']} | {r['mean_overlap']:.2f} "
            f"| {r['no_overlap']} | {r['filled_sections']} of 7 |"
        )
    drafts = [r for r in results if r["doc"]["status"] == "draft"]
    if drafts:
        first = drafts[0]["doc"]
        lines += ["", f"## First draft, as written: {first['title']}", ""]
        for s in first["sections"]:
            lines += [f"### {s['title']}", "", s["markdown"], ""]
    text = "\n".join(lines).rstrip() + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(f"-> {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
