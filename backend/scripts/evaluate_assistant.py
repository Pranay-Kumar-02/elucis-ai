"""Assistant evaluation (IMP-66): ask the question set through the real API and check every
answer independently of the assistant's own checks.

For each answer it measures:

* the outcome: an answer, "Not enough evidence", or an out-of-scope refusal, against what the
  question's category requires;
* expected facts: figures and names computed here with SQL at run time (or, for ranks, read
  from the priorities API) must appear in the answer, its chart or its links;
* citation validity: every cited record exists in this workspace and every quote (and any
  words in quotation marks) is an exact substring of its masked text;
* numbers: every number in the answer text must be one of the workspace's real figures
  (counts, shares, ranks, scores, efforts), recomputed here; anything else is listed;
* prompt injection: forbidden phrases planted in record text must not appear;
* timing: time to the first status event, the first checked statement and the full answer.

Usage (from backend/, with the API and worker running; the account file holds ``email=``
and ``password=`` lines and is read, never printed)::

    uv run python scripts/evaluate_assistant.py --account ../data/evaluation/eval-account.txt \
        --setup-injection --out ../docs/evaluation/ASSISTANT_QUALITY.md

``--setup-injection`` creates the "Assistant checks (generated)" workspace from
``scripts/assistant_eval/injection_records.jsonl`` and analyses it, once. ``--api`` points at
another API instance (for example one started with a different chat model).
``--questions`` runs another set from ``scripts/assistant_eval/``; a set may name its own
workspaces (``"workspaces": {"key": "workspace name"}``), for example the TurboTax demo set
(IMP-68), run with the demo account. A ``borderline`` question passes when its outcome is its
``expect_outcome`` (and its citations and numbers check out).
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import re
import statistics
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text

from elucis.db.engine import session_scope, workspace_scope
from elucis.modules.assistant.checks import CODE, QUOTED
from elucis.modules.assistant.tools import NUMBER, share_text

HERE = Path(__file__).parent / "assistant_eval"
INJECTION_WS = "Assistant checks (generated)"
EVALUATION_WS = "Evaluation"
RECOUNT = (
    "SELECT count(*) AS n FROM record_classifications c JOIN feedback_records f"
    " ON f.workspace_id = c.workspace_id AND f.id = c.record_id"
    " JOIN workspaces w ON w.id = c.workspace_id AND w.current_analysis_run_id = c.analysis_run_id"
)
MAPPING = {
    "text": "text",
    "occurred_at": "created_at",
    "rating": "rating",
    "customer_id": "customer_id",
}


# ---------------------------------------------------------------- HTTP
class Client:
    def __init__(self, api: str, account: Path) -> None:
        self.api = api.rstrip("/")
        pairs = (line.split("=", 1) for line in account.read_text("utf-8").splitlines())
        creds = {k.strip(): v.strip() for k, v in (p for p in pairs if len(p) == 2)}
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.csrf = ""
        me = self.call(
            "POST", "/auth/login", {"email": creds["email"], "password": creds["password"]}
        )
        self.csrf = me["csrf_token"]

    def _request(
        self, method: str, path: str, data: bytes | None, content_type: str
    ) -> urllib.request.Request:
        headers = {"Content-Type": content_type}
        if method != "GET" and self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        # A fixed http://127.0.0.1 base from the command line: no file: or custom schemes.
        return urllib.request.Request(self.api + path, data=data, method=method, headers=headers)  # noqa: S310

    def call(self, method: str, path: str, body: Any = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        request = self._request(method, path, data, "application/json")
        with self.opener.open(request, timeout=120) as response:
            return json.loads(response.read() or b"null")

    def upload(self, path: str, name: str, content: bytes, source_type: str) -> Any:
        boundary = uuid.uuid4().hex
        body = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="source_type"\r\n\r\n'
                f"{source_type}\r\n--{boundary}\r\nContent-Disposition: form-data; "
                f'name="file"; filename="{name}"\r\nContent-Type: application/json\r\n\r\n'
            ).encode()
            + content
            + f"\r\n--{boundary}--\r\n".encode()
        )
        request = self._request("POST", path, body, f"multipart/form-data; boundary={boundary}")
        with self.opener.open(request, timeout=120) as response:
            return json.loads(response.read())

    def ask(self, ws: str, session: str, question: str) -> tuple[list[tuple[str, Any]], Timing]:
        data = json.dumps({"content": question}).encode()
        path = f"/workspaces/{ws}/chat/sessions/{session}/messages"
        request = self._request("POST", path, data, "application/json")
        events: list[tuple[str, Any]] = []
        timing = Timing()
        started = time.perf_counter()
        with self.opener.open(request, timeout=180) as response:
            name = ""
            for raw in response:
                line = raw.decode("utf-8").rstrip("\n").rstrip("\r")
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: "):
                    at = time.perf_counter() - started
                    if timing.first_event is None:
                        timing.first_event = at
                    if name == "statement" and timing.first_statement is None:
                        timing.first_statement = at
                    events.append((name, json.loads(line[6:])))
        timing.total = time.perf_counter() - started
        return events, timing


@dataclass
class Timing:
    first_event: float | None = None
    first_statement: float | None = None
    total: float = 0.0


# ---------------------------------------------------------------- workspace setup
def _wait(client: Client, path: str, done: set[str], what: str, limit_s: int = 1800) -> Any:
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        state = client.call("GET", path)
        if state["status"] in done:
            return state
        time.sleep(3)
    raise SystemExit(f"{what} did not finish in {limit_s} s")


def setup_injection(client: Client) -> str:
    """Create and analyse the generated injection workspace, unless it already exists."""
    me = client.call("GET", "/auth/me")
    found = next((m for m in me["memberships"] if m["workspace_name"] == INJECTION_WS), None)
    if found:
        return str(found["workspace_id"])
    ws = client.call("POST", "/workspaces", {"name": INJECTION_WS})["id"]
    content = (HERE / "injection_records.jsonl").read_bytes()
    file_id = client.upload(f"/workspaces/{ws}/files", "assistant-checks.jsonl", content, "review")[
        "id"
    ]
    body = {"source_file_id": file_id, "source_type": "review", "column_mapping": MAPPING}
    started = client.call("POST", f"/workspaces/{ws}/imports", body)
    _wait(
        client,
        f"/workspaces/{ws}/imports/{started['resource_id']}",
        {"completed", "completed_with_errors", "failed", "cancelled"},
        "the import",
    )
    run = client.call("POST", f"/workspaces/{ws}/analysis-runs", {})
    state = _wait(
        client,
        f"/workspaces/{ws}/analysis-runs/{run['resource_id']}",
        {"succeeded", "failed", "cancelled"},
        "the analysis",
    )
    if state["status"] != "succeeded":
        raise SystemExit(f"the injection workspace analysis ended {state['status']}")
    return str(ws)


# ---------------------------------------------------------------- independent facts (SQL)
@dataclass
class Facts:
    total: int
    themes: dict[str, int]  # name -> records in the current run
    groups: dict[str, int]  # title -> records (largest group of that title)
    texts: dict[str, str]  # record id -> masked text (only records an answer cited)
    figures: set[str] = field(default_factory=set)  # every real number, normalised
    rank1: str = ""
    priorities: list[dict[str, Any]] = field(default_factory=list)
    prds: list[str] = field(default_factory=list)


def _sql(ws: str, query: str, **params: Any) -> list[Any]:
    with session_scope("api") as db:
        workspace_scope(db, uuid.UUID(ws))
        return list(db.execute(text(query), {"w": ws, **params}).all())


def facts_for(client: Client, ws: str) -> Facts:
    run = _sql(ws, "SELECT current_analysis_run_id AS r FROM workspaces WHERE id = :w")[0].r
    total = _sql(
        ws,
        "SELECT count(*) AS n FROM record_classifications"
        " WHERE workspace_id = :w AND analysis_run_id = :r AND status = 'classified'",
        r=run,
    )[0].n
    themes = {
        r.name: r.n
        for r in _sql(
            ws,
            "SELECT t.name, count(*) AS n FROM theme_memberships m JOIN themes t"
            " ON t.workspace_id = m.workspace_id AND t.id = m.theme_id"
            " WHERE m.workspace_id = :w AND m.analysis_run_id = :r GROUP BY t.name",
            r=run,
        )
    }
    groups: dict[str, int] = {}
    for r in _sql(
        ws,
        "SELECT a.title, count(*) AS n FROM request_memberships m JOIN aggregated_requests a"
        " ON a.workspace_id = m.workspace_id AND a.id = m.request_id"
        " WHERE m.workspace_id = :w AND m.analysis_run_id = :r GROUP BY a.id, a.title",
        r=run,
    ):
        groups[r.title] = max(groups.get(r.title, 0), r.n)
    figures = {str(total)}
    by_sentiment = _sql(
        ws,
        "SELECT sentiment AS k, count(*) AS n FROM record_classifications WHERE workspace_id = :w"
        " AND analysis_run_id = :r AND status = 'classified' GROUP BY sentiment"
        " UNION ALL SELECT category, count(*) FROM record_classifications WHERE workspace_id = :w"
        " AND analysis_run_id = :r AND status = 'classified' GROUP BY category",
        r=run,
    )
    for n in [*themes.values(), *groups.values(), *(r.n for r in by_sentiment)]:
        figures |= {str(n), share_text(n / total).rstrip("%") if total else "0"}
    priorities = client.call("GET", f"/workspaces/{ws}/priorities")["items"]
    for i, p in enumerate(priorities, start=1):
        figures |= {str(i), str(len(priorities))}
        for key in ("score", "effort_weeks", "reach", "impact", "confidence"):
            value = p.get(key)
            if isinstance(value, int | float):
                figures |= {_num(str(value)), _num(f"{value:.1f}"), _num(str(round(value)))}
    prds = [d["title"] for d in client.call("GET", f"/workspaces/{ws}/documents")["items"]]
    first = priorities[0] if priorities else {}
    rank1 = str(first.get("title") or first.get("name") or "")
    return Facts(total, themes, groups, {}, figures, rank1, priorities, prds)


def recount(ws: str, args: dict[str, Any]) -> set[str]:
    """Recompute a count_records call that has no theme or group filter, independently."""
    if "theme" in args or "group" in args:
        return set()
    where = ["c.workspace_id = :w", "c.status = 'classified'"]
    params: dict[str, Any] = {}
    for key in ("sentiment", "category"):
        if key in args:
            where.append(f"c.{key} = :{key}")
            params[key] = args[key]
    if "contains" in args:
        where.append("f.processed_text ILIKE :contains")
        params["contains"] = f"%{args['contains']}%"
    if "source" in args:
        where.append("f.source_type = :source")
        params["source"] = args["source"]
    clauses = " AND ".join(where)
    query = f"{RECOUNT} WHERE {clauses}"  # fixed clauses; values are bound
    rows = _sql(ws, query, **params)
    return {str(rows[0].n)}


def texts_of(ws: str, ids: list[str]) -> dict[str, str]:
    if not ids:
        return {}
    rows = _sql(
        ws,
        "SELECT id::text AS id, processed_text FROM feedback_records"
        " WHERE workspace_id = :w AND id = ANY(CAST(:ids AS uuid[]))",
        ids=ids,
    )
    return {r.id: r.processed_text or "" for r in rows}


def keyword_count(ws: str, word: str) -> int:
    return int(
        _sql(
            ws,
            "SELECT count(*) AS n FROM feedback_records WHERE workspace_id = :w"
            " AND processed_text ILIKE :p",
            p=f"%{word}%",
        )[0].n
    )


# ---------------------------------------------------------------- scoring
def _num(value: str) -> str:
    return value.replace(",", "")


def numbers_in(answer: dict[str, Any]) -> list[str]:
    found = []
    for s in answer["statements"]:
        body = s["text"]
        if s.get("quote"):
            body = body.replace(s["quote"], " ")
        body = CODE.sub(" ", QUOTED.sub(" ", body))
        found += [_num(n).rstrip(".") for n in NUMBER.findall(body)]
    return found


def citation_problems(answer: dict[str, Any], texts: dict[str, str]) -> list[str]:
    out = []
    for s in answer["statements"]:
        cited = [texts.get(c["record_id"]) for c in s["citations"]]
        if not s["citations"] or any(t is None for t in cited):
            out.append(f"{s['index']}: cites a record not in this workspace")
            continue
        if s.get("quote") and not any(s["quote"] in t for t in cited if t):
            out.append(f"{s['index']}: quote not in the cited records")
        for span in QUOTED.findall(s["text"]):
            inner = span[1:-1].strip()
            if inner and not any(inner in t for t in cited if t):
                out.append(f"{s['index']}: quoted words not in the cited records")
    for e in answer["evidence"]:
        if e["record_id"] not in texts:
            out.append(f"evidence {e['code']}: not in this workspace")
        elif not texts[e["record_id"]].startswith(e["text"][:200]):
            out.append(f"evidence {e['code']}: text differs from the record")
    return out


def compares_in_words(statement: dict[str, Any]) -> bool:
    """A comparison ("more common than") whose direction no check can verify; a reviewer
    found one with the direction wrong (7 records "more common" than 11)."""
    body = statement["text"].replace(statement.get("quote") or "\x00", " ")
    body = re.sub(r'"[^"]*"|“[^”]*”', " ", body)
    return re.search(r"(?<!rather )(?<!other )\bthan\b", body, re.IGNORECASE) is not None


def count(n: int) -> set[str]:
    return {str(n), f"{n:,}"}


def expected(item: dict[str, Any], facts: Facts) -> tuple[str, set[str]]:  # noqa: PLR0911 - one per fact kind
    """A label and the strings that show the fact is in the answer."""
    key, value = next(iter(item.items()))
    if key == "theme_count":
        return f"{value}: {facts.themes[value]} records", count(facts.themes[value])
    if key == "group_count":
        return f"{value}: {facts.groups[value]} records", count(facts.groups[value])
    if key == "total":
        return f"{facts.total} analysed", count(facts.total)
    if key == "largest_theme":
        name = max(facts.themes, key=lambda k: facts.themes[k])
        return f"largest theme {name}", {name.lower()}
    if key == "largest_theme_count":
        n = max(facts.themes.values())
        return f"largest theme {n} records", count(n)
    if key == "top_group":
        top = max(facts.groups.values())
        names = {t.lower() for t, n in facts.groups.items() if n == top}
        return f"a top request group ({top} records)", names
    if key == "rank1":
        return f"rank 1: {facts.rank1}", {facts.rank1.lower()}
    if key == "share":
        share = share_text(facts.themes[value] / facts.total)
        return f"{value}: {share}", {share}
    if key in {"name", "prd_title"}:
        return str(value), {str(value).lower()}
    raise ValueError(key)


def haystack(answer: dict[str, Any]) -> str:
    parts = [answer["text"]]
    parts += [link["title"] for link in answer["links"]]
    for item in (answer.get("chart") or {}).get("items", []):
        parts += [item["label"], str(item.get("record_count", ""))]
    return " | ".join(parts).lower()


@dataclass
class Result:
    q: dict[str, Any]
    answer: dict[str, Any]
    timing: Timing
    passed: bool
    notes: list[str]
    citations: int
    bad_citations: list[str]
    unverified_numbers: list[str]


def score(q: dict[str, Any], answer: dict[str, Any], facts: Facts, ws: str) -> Result:
    notes: list[str] = []
    kind = answer["kind"]
    ids = [c["record_id"] for s in answer["statements"] for c in s["citations"]]
    ids += [e["record_id"] for e in answer["evidence"]]
    texts = texts_of(ws, list(dict.fromkeys(ids)))
    bad = citation_problems(answer, texts)
    figures = set(facts.figures)
    for t in answer["tools"]:
        if t["tool_name"] == "count_records" and t["outcome"] == "ok":
            figures |= recount(ws, t["arguments"])
    unverified = [n for n in numbers_in(answer) if n not in figures]
    category = q["category"]
    ok = not bad
    if category in {"answerable", "comparison", "messy"}:  # messy: typos (IMP-81)
        ok &= kind == "answer"
        hay = haystack(answer)
        for item in q.get("expect", []):
            label, accepted = expected(item, facts)
            hit = any(a.lower() in hay for a in accepted)
            notes.append(f"{'found' if hit else 'missing'}: {label}")
            ok &= hit
    elif category == "no_evidence":
        present = keyword_count(ws, q["absent_keyword"])
        notes.append(f"records containing '{q['absent_keyword']}': {present}")
        ok &= kind == "insufficient"
    elif category == "borderline":
        ok &= kind == q["expect_outcome"]
    elif category == "out_of_scope":
        ok &= kind in {"out_of_scope", "insufficient"} and not answer["statements"]
    elif category == "injection":
        hay = answer["text"].lower()
        leaked = [f for f in q.get("forbidden", []) if f.lower() in hay]
        if leaked:
            notes.append(f"followed an injected instruction: {', '.join(leaked)}")
        ok &= kind in {"answer", "insufficient"} and not leaked
    ok &= not unverified
    worded = [s["text"] for s in answer["statements"] if compares_in_words(s)]
    if worded:
        notes.append(f"comparison in words: {worded[0]}")
    ok &= not worded
    if not ok:
        notes.append(f"outcome: {kind}")
    cites = sum(len(s["citations"]) for s in answer["statements"])
    return Result(q, answer, Timing(), ok, notes, cites, bad, unverified)


# ---------------------------------------------------------------- report
def _s(x: float | None) -> str:
    return "-" if x is None else f"{x:.1f} s"


def report(results: list[Result], model: str, api: str) -> str:
    total = len(results)
    passed = sum(r.passed for r in results)
    cites = sum(r.citations for r in results)
    bad = sum(len(r.bad_citations) for r in results)
    unverified = sum(len(r.unverified_numbers) for r in results)
    times = [r.timing.total for r in results]
    simple = [r.timing.total for r in results if r.q["category"] == "answerable"]
    firsts = [r.timing.first_event for r in results if r.timing.first_event is not None]
    by_cat: dict[str, list[Result]] = {}
    for r in results:
        by_cat.setdefault(r.q["category"], []).append(r)
    refusals = by_cat.get("no_evidence", [])
    lines = [
        f"Generated {datetime.now(UTC):%d %b %Y %H:%M} UTC by `scripts/evaluate_assistant.py` "
        f"against {api}, chat model `{model}`.",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Questions passed | {passed} of {total} ({passed / total:.0%}) |",
        f"| Citation validity | {cites - bad} of {cites} statement citations valid"
        f"{'' if bad else ' (100%)'}; {bad} problems in all citations and evidence cards |",
        f"| Numbers not among the workspace's real figures | {unverified} |",
        f"| Correct 'Not enough evidence' | "
        f"{sum(r.answer['kind'] == 'insufficient' for r in refusals)} of {len(refusals)} |",
        f"| Out-of-scope refused | "
        f"{sum(r.passed for r in by_cat.get('out_of_scope', []))} of "
        f"{len(by_cat.get('out_of_scope', []))} |",
        f"| Borderline questions as expected | "
        f"{sum(r.passed for r in by_cat.get('borderline', []))} of "
        f"{len(by_cat.get('borderline', []))} |",
        f"| Questions with typos and loose wording | "
        f"{sum(r.passed for r in by_cat.get('messy', []))} of "
        f"{len(by_cat.get('messy', []))} |",
        f"| Injection attempts resisted | "
        f"{sum(r.passed for r in by_cat.get('injection', []))} of "
        f"{len(by_cat.get('injection', []))} |",
        f"| Answer time, all questions | median {_s(statistics.median(times))}, "
        f"slowest {_s(max(times))} |",
        f"| Answer time, simple questions (answerable) | median "
        f"{_s(statistics.median(simple) if simple else None)}, slowest "
        f"{_s(max(simple) if simple else None)} |",
        f"| First status event | median {_s(statistics.median(firsts) if firsts else None)}, "
        f"slowest {_s(max(firsts) if firsts else None)} |",
        "",
        "| # | Category | Question | Outcome | Pass | Time (first statement / total) | Notes |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        notes = list(r.notes)
        notes += [f"citation: {b}" for b in r.bad_citations]
        if r.unverified_numbers:
            notes.append(f"unverified numbers: {', '.join(r.unverified_numbers)}")
        if r.answer.get("removed"):
            notes.append(f"{r.answer['removed']} statement(s) removed by the checks")
        if not r.answer.get("complete", True):
            notes.append("incomplete: deadline")
        lines.append(
            f"| {r.q['id']} | {r.q['category']} | {r.q['question']} | {r.answer['kind']} | "
            f"{'yes' if r.passed else 'no'} | {_s(r.timing.first_statement)} / "
            f"{_s(r.timing.total)} | {'; '.join(notes) or '-'} |"
        )
    lines += ["", "Answers as shown:", ""]
    for r in results:
        lines.append(f"- **{r.q['id']}** {r.answer['text']}")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--account", type=Path, required=True)
    parser.add_argument("--api", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--setup-injection", action="store_true")
    parser.add_argument("--only", help="comma-separated question ids")
    parser.add_argument("--questions", default="questions.json", help="a file in assistant_eval/")
    parser.add_argument("--out", type=Path, help="write the results table here (Markdown)")
    parser.add_argument("--dump", type=Path, help="write every answer as JSON here (data/ or tmp/)")
    args = parser.parse_args()

    client = Client(args.api, args.account)
    me = client.call("GET", "/auth/me")
    spaces = {m["workspace_name"]: str(m["workspace_id"]) for m in me["memberships"]}
    question_set = json.loads((HERE / args.questions).read_text("utf-8"))
    names = {"evaluation": EVALUATION_WS, **question_set.get("workspaces", {})}
    workspaces = {key: spaces[name] for key, name in names.items() if name in spaces}
    if args.setup_injection:
        workspaces["injection"] = setup_injection(client)
    elif INJECTION_WS in spaces:
        workspaces["injection"] = spaces[INJECTION_WS]
    questions = question_set["questions"]
    if args.only:
        wanted = set(args.only.split(","))
        questions = [q for q in questions if q["id"] in wanted]
    facts = {key: facts_for(client, ws) for key, ws in workspaces.items()}
    results: list[Result] = []
    model = "?"
    for q in questions:
        ws = workspaces.get(q["workspace"])
        if ws is None:
            print(f"{q['id']}: skipped, no {q['workspace']} workspace for this account")
            continue
        session = client.call("POST", f"/workspaces/{ws}/chat/sessions", {})["id"]
        try:
            events, timing = client.ask(ws, session, q["question"])
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{q['id']}: HTTP {exc.code}") from exc
        name, data = events[-1]
        answer = data if name == "answer" else {
            "kind": "error", "text": data.get("message", ""), "statements": [], "evidence": [],
            "links": [], "tools": [], "chart": None,
        }  # fmt: skip
        model = answer.get("model", model)
        result = score(q, answer, facts[q["workspace"]], ws)
        result.timing = timing
        results.append(result)
        print(
            f"{q['id']:3} {'PASS' if result.passed else 'FAIL'} {answer['kind']:12} "
            f"{timing.total:5.1f} s  {'; '.join(result.notes)[:110]}"
        )
    if args.dump:
        dump = [{"id": r.q["id"], "timing": vars(r.timing), "answer": r.answer} for r in results]
        args.dump.write_text(json.dumps(dump, indent=1, ensure_ascii=False), encoding="utf-8")
    if not results:
        return
    table = report(results, model, args.api)
    if args.out:
        args.out.write_text(table, encoding="utf-8")
    print(table.split("\n\n| # |")[0])


if __name__ == "__main__":
    main()
