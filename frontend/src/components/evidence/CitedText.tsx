import { Fragment, useState, type ReactNode } from "react";

import { CitationChip, DeletedChip } from "@/components/evidence/Chips";
import { DeletedQuote } from "@/components/evidence/DeletedQuote";
import { PullQuote } from "@/components/evidence/PullQuote";
import { formatDay } from "@/features/imports/labels";
import { MARKER, sourceNoun } from "@/components/evidence/citations";
import type { DocEvidence } from "@/lib/api/types";

/* Generated text with evidence markers ([E3]), shared by PRDs, milestones and reports. */

/** Statement text with its evidence markers as chips; a marker naming no record is flagged. */
export function Inline({
  text,
  evidence,
  onOpen,
}: {
  text: string;
  evidence: Map<string, DocEvidence>;
  onOpen: (recordId: string) => void;
}) {
  return (
    <>
      {text.split(MARKER).map((part, i) => {
        const code = /^\[(E\d{1,3})\]$/.exec(part)?.[1];
        if (!code) return <Fragment key={i}>{part}</Fragment>;
        const item = evidence.get(code);
        if (item && (item.deleted || item.record_id === null)) {
          return <DeletedChip key={i} code={code} className="mx-0.5 px-2 py-0 text-caption" />;
        }
        const recordId = item?.record_id;
        return item && recordId ? (
          <CitationChip
            key={i}
            className="mx-0.5 px-2 py-0 align-baseline text-caption"
            aria-label={`Open evidence ${code}`}
            title={`${code}: “${item.text.length > 280 ? `${item.text.slice(0, 280)}…` : item.text}”`}
            onClick={() => {
              onOpen(recordId);
            }}
          >
            {code}
          </CitationChip>
        ) : (
          <span
            key={i}
            className="mx-0.5 rounded-full bg-ember-soft px-2 text-caption font-medium text-ember"
          >
            {code} not found
          </span>
        );
      })}
    </>
  );
}

/**
 * One statement with its citation chips and, on request, the cited customer words under it,
 * so a reader can check at a glance that the records say what the statement claims. The
 * citation check proves a record exists, not that it supports the statement (PRD_QUALITY.md).
 */
export function Statement({
  text,
  evidence,
  showAll,
  onOpen,
}: {
  text: string;
  evidence: Map<string, DocEvidence>;
  showAll: boolean;
  onOpen: (recordId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const cited = [...new Set(Array.from(text.matchAll(/\[(E\d{1,3})\]/g), (m) => m[1] ?? ""))]
    .map((code) => evidence.get(code))
    .filter((e): e is DocEvidence => e !== undefined);
  const shown = cited.length > 0 && (showAll || open);
  return (
    <>
      <Inline text={text} evidence={evidence} onOpen={onOpen} />
      {cited.length > 0 && !showAll && (
        <button
          type="button"
          aria-expanded={open}
          className="ml-1.5 rounded align-baseline text-caption font-medium text-lagoon underline-offset-4 hover:underline print:hidden"
          onClick={() => {
            setOpen(!open);
          }}
        >
          {open ? "Hide quotes" : `Quotes (${String(cited.length)})`}
        </button>
      )}
      {shown && (
        <div className="mt-2 mb-1 space-y-2" role="group" aria-label="Cited quotes">
          {cited.map((e) =>
            e.deleted || e.record_id === null ? (
              <DeletedQuote key={e.code} label={e.code} />
            ) : (
              <PullQuote
                key={e.code}
                compact
                text={e.text}
                caption={
                  <>
                    <span className="font-semibold text-ink-2">{e.code}</span> ·{" "}
                    {sourceNoun[e.source_type] ?? "Customer feedback"}
                    {e.occurred_at && <> · {formatDay(e.occurred_at)}</>}
                  </>
                }
              />
            ),
          )}
        </div>
      )}
    </>
  );
}

/** The small Markdown the drafts use: "- " lines become a list, other lines paragraphs. */
export function SectionBody({
  markdown,
  inline,
}: {
  markdown: string;
  inline: (t: string) => ReactNode;
}) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const raw of markdown.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const list = /^[-*] /.test(line);
    const text = list ? line.slice(2) : line;
    const last = blocks.at(-1);
    if (list && last?.list) last.lines.push(text);
    else blocks.push({ list, lines: [text] });
  }
  if (blocks.length === 0) return <p className="text-small text-ink-3">Empty.</p>;
  return (
    <div className="space-y-3 text-body text-ink-2">
      {blocks.map((b, i) =>
        b.list ? (
          <ul key={i} className="list-disc space-y-1.5 pl-5 marker:text-ink-3">
            {b.lines.map((l, j) => (
              <li key={j}>{inline(l)}</li>
            ))}
          </ul>
        ) : (
          <div key={i}>{inline(b.lines[0] ?? "")}</div>
        ),
      )}
    </div>
  );
}
