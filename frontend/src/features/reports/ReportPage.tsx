import { AlertTriangle, ArrowLeft, Download, Printer, Quote } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";

import { sourceNoun } from "@/components/evidence/citations";
import { SectionBody, Statement } from "@/components/evidence/CitedText";
import { DeletedQuote } from "@/components/evidence/DeletedQuote";
import { PullQuote } from "@/components/evidence/PullQuote";
import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { tokensText } from "@/components/usage/format";
import { ApprovalPanel } from "@/features/approvals/ApprovalPanel";
import { formatDay, formatWhen } from "@/features/imports/labels";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { useDecideReport, useReport } from "@/features/reports/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { api } from "@/lib/api/endpoints";
import type { ReportDetailOut, ReportLane, ReportSnapshot } from "@/lib/api/types";

const TREND: Record<string, string> = {
  up: "Rising",
  down: "Falling",
  flat: "Steady",
  undated: "No dates",
};
const DIRECTION: Record<string, string> = { up: "Rising", down: "Falling", flat: "Steady" };
const LANES: [ReportLane, string][] = [
  ["now", "Now"],
  ["next", "Next"],
  ["later", "Later"],
];
const num = new Intl.NumberFormat("en-GB");
const weeks = (n: number) => `${String(n)} person-week${n === 1 ? "" : "s"}`;

function Figures({ children, label }: { children: ReactNode; label: string }) {
  return (
    <div className="rounded-xl border bg-card px-3 py-1" role="group" aria-label={label}>
      <Table className="text-small">{children}</Table>
    </div>
  );
}

/** The figures of one section, straight from the snapshot the database gave. */
function SectionFigures({ section, snap }: { section: string; snap: ReportSnapshot }) {
  if (section === "pain_points" && snap.pain_points.length > 0) {
    return (
      <Figures label="Pain point figures">
        <TableHeader>
          <TableRow>
            <TableHead>Rank</TableHead>
            <TableHead>Pain point</TableHead>
            <TableHead className="text-right">Records</TableHead>
            <TableHead>Trend</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {snap.pain_points.map((p) => (
            <TableRow key={p.title}>
              <TableCell className="tabular-nums">{p.rank}</TableCell>
              <TableCell className="font-medium text-ink">{p.title}</TableCell>
              <TableCell className="text-right tabular-nums">{num.format(p.records)}</TableCell>
              <TableCell>{TREND[p.trend] ?? p.trend}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Figures>
    );
  }
  if (section === "feedback_usage") {
    if (snap.usage.linked.length === 0) {
      return (
        <p className="text-small text-ink-3">
          {snap.usage.message ??
            (snap.usage.behaviour_data
              ? "Usage data is imported, but no priority item is linked to a metric."
              : "No usage data has been imported, so feedback is not compared with usage.")}
        </p>
      );
    }
    return (
      <Figures label="Usage figures">
        <TableHeader>
          <TableRow>
            <TableHead>Item</TableHead>
            <TableHead>Metric</TableHead>
            <TableHead>Direction</TableHead>
            <TableHead>Conflict</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {snap.usage.linked.map((u) => (
            <TableRow key={`${u.title}-${u.metric}`}>
              <TableCell className="font-medium text-ink">{u.title}</TableCell>
              <TableCell>{u.metric}</TableCell>
              <TableCell>
                {DIRECTION[u.direction] ?? "Not enough values"}
                {u.change !== null &&
                  ` (${u.change > 0 ? "+" : ""}${(u.change * 100).toFixed(0)}%)`}
              </TableCell>
              <TableCell>{u.conflict ?? "None"}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Figures>
    );
  }
  if (section === "priorities" && snap.priorities.length > 0) {
    return (
      <Figures label="Priority figures">
        <TableHeader>
          <TableRow>
            <TableHead>Rank</TableHead>
            <TableHead>Item</TableHead>
            <TableHead className="text-right">{snap.framework} score</TableHead>
            <TableHead className="text-right">Effort</TableHead>
            <TableHead className="text-right">Records</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {snap.priorities.map((p) => (
            <TableRow key={p.title}>
              <TableCell className="tabular-nums">{p.rank}</TableCell>
              <TableCell>
                <span className="font-medium text-ink">{p.title}</span>{" "}
                <span className="text-ink-3">
                  ({p.kind === "theme" ? "pain point" : "request"})
                </span>
              </TableCell>
              <TableCell className="text-right tabular-nums">{p.score}</TableCell>
              <TableCell className="text-right whitespace-nowrap">{weeks(p.effort)}</TableCell>
              <TableCell className="text-right tabular-nums">{num.format(p.records)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Figures>
    );
  }
  if (section === "roadmap") {
    const road = snap.roadmap;
    if (!road) return <p className="text-small text-ink-3">No roadmap has been proposed yet.</p>;
    return (
      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-3">
          {LANES.map(([lane, name]) => (
            <div key={lane} className="rounded-xl border bg-card p-4">
              <p className="text-small font-semibold text-ink">
                {name}{" "}
                <span className="font-normal text-ink-3">· {weeks(road.lane_weeks[lane])}</span>
              </p>
              {road.lanes[lane].length === 0 ? (
                <p className="mt-2 text-small text-ink-3">Nothing</p>
              ) : (
                <ul className="mt-2 list-disc space-y-1 pl-5 text-small text-ink-2 marker:text-ink-3">
                  {road.lanes[lane].map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
        {road.milestones.length === 0 ? (
          <p className="text-small text-ink-3">No milestone accepted yet.</p>
        ) : (
          <ul className="space-y-1 text-small text-ink-2">
            {road.milestones.map((m) => (
              <li key={m.title}>
                <span className="font-medium text-ink">Milestone “{m.title}”</span> (
                {LANES.find(([l]) => l === m.lane)?.[1]}, {weeks(m.effort)}): {m.items.join("; ")}
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }
  return null;
}

function Reader({ ws, report }: { ws: string; report: ReportDetailOut }) {
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const evidence = new Map(report.evidence.map((e) => [e.code, e]));
  const inline = (t: string) => (
    <Statement text={t} evidence={evidence} showAll={showAll} onOpen={setOpenRecord} />
  );
  const snap = report.snapshot;
  const { active } = useActiveWorkspace();
  const canDecide = active?.role !== "viewer";
  const decide = useDecideReport(ws, report);
  const flags = report.issues_list.map((i) => ({
    id: i.id,
    text: `${report.sections.find((s) => s.key === i.section)?.title ?? i.section}: ${i.detail}`,
  }));
  return (
    <>
      <RecordDrawer
        ws={ws}
        recordId={openRecord}
        onClose={() => {
          setOpenRecord(null);
        }}
      />
      <article className="space-y-8" aria-labelledby="report-heading">
        <header className="space-y-3">
          <h1 id="report-heading" className="text-page font-semibold tracking-[-0.02em]">
            {report.title}
          </h1>
          <p className="text-small text-ink-3">
            Written {formatWhen(snap.generated_at)} by {report.model ?? "the local model"} (prompt
            CP-08 {report.prompt_version}) from masked customer feedback
            {snap.run_finished_at && <>, using the analysis of {formatDay(snap.run_finished_at)}</>}
            . {num.format(snap.item_count)} priority items ranked by {snap.framework}. Figures come
            from the database; check each statement against the records it cites.
            {report.tokens && ` Model tokens: ${tokensText(report.tokens)}.`}
          </p>
          <div className="flex flex-wrap gap-2 print:hidden">
            <Button
              variant="outline"
              size="sm"
              aria-pressed={showAll}
              onClick={() => {
                setShowAll(!showAll);
              }}
            >
              <Quote aria-hidden /> {showAll ? "Hide quotes" : "Show every quote"}
            </Button>
            <Button variant="outline" size="sm" asChild>
              <a href={api.reportExportUrl(ws, report.id)} download>
                <Download aria-hidden /> Export Markdown
              </a>
            </Button>
            <Button
              variant="outline"
              size="sm"
              title="Opens the print dialog; choose Save as PDF"
              onClick={() => {
                window.print();
              }}
            >
              <Printer aria-hidden /> Download PDF
            </Button>
          </div>
        </header>

        {report.issues_list.length > 0 ? (
          <section
            aria-labelledby="flags-heading"
            className="rounded-xl border border-ember/30 bg-ember-soft/50 p-4"
          >
            <h2
              id="flags-heading"
              className="flex items-center gap-2 text-body font-semibold text-ember"
            >
              <AlertTriangle className="size-4" aria-hidden />
              {report.issues_list.length} citation flag
              {report.issues_list.length === 1 ? "" : "s"}
            </h2>
            <ul className="mt-2 space-y-1 text-small text-ink-2">
              {flags.map((f) => (
                <li key={f.id}>{f.text}</li>
              ))}
            </ul>
          </section>
        ) : (
          <p className="text-small font-medium text-lagoon" role="status">
            Every statement except the open questions cites a record from the evidence below.
          </p>
        )}

        <ApprovalPanel
          status={report.status === "approved" ? "approved" : "draft"}
          last={report.last_decision}
          decisions={report.decisions}
          flags={flags}
          canDecide={canDecide && !report.last_decision}
          hint={
            canDecide && report.last_decision?.decision === "sent_back"
              ? "Generate a new report from Reports once the changes are made."
              : undefined
          }
          decide={decide}
        />

        {report.sections.map((s) => (
          <section
            key={s.key}
            aria-labelledby={`s-${s.key}`}
            className="break-inside-avoid-page space-y-3"
          >
            <h2 id={`s-${s.key}`} className="text-section font-semibold">
              {s.title}
            </h2>
            <SectionFigures section={s.key} snap={snap} />
            {s.markdown.trim() && <SectionBody markdown={s.markdown} inline={inline} />}
          </section>
        ))}

        <section aria-labelledby="evidence-heading" className="space-y-3">
          <h2 id="evidence-heading" className="text-section font-semibold">
            Evidence records
          </h2>
          <p className="text-small text-ink-3">
            The records the model was given, as it saw them (personal data masked).
          </p>
          {report.evidence.map((e) => {
            const recordId = e.record_id;
            if (e.deleted || recordId === null) return <DeletedQuote key={e.code} label={e.code} />;
            return (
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
                action={
                  <button
                    type="button"
                    className="rounded font-medium text-lagoon underline-offset-4 hover:underline print:hidden"
                    onClick={() => {
                      setOpenRecord(recordId);
                    }}
                  >
                    Open record E-{recordId.slice(0, 6)}
                  </button>
                }
              />
            );
          })}
        </section>
      </article>
    </>
  );
}

/** One report: writing state, the failed state, or the report to read and export. */
export function ReportPage() {
  const { reportId = "" } = useParams();
  const { active } = useActiveWorkspace();
  const ws = active?.workspace_id ?? "";
  const report = useReport(ws, reportId);
  const back = (
    <Link
      to="/reports"
      className="mb-6 inline-flex items-center gap-1 text-small text-ink-2 hover:text-ink print:hidden"
    >
      <ArrowLeft className="size-4" aria-hidden /> All reports
    </Link>
  );
  if (report.isPending) {
    return (
      <>
        {back}
        <Skeleton className="h-96 w-full rounded-xl" aria-label="Loading the report" />
      </>
    );
  }
  if (report.isError) {
    return (
      <>
        {back}
        <ErrorAlert
          error={report.error}
          title="The report could not load"
          onRetry={() => void report.refetch()}
        />
      </>
    );
  }
  const r = report.data;
  return (
    <div className="max-w-4xl print:max-w-none">
      {back}
      {r.status === "generating" ? (
        <div className="space-y-4 rounded-xl border bg-card p-6" role="status">
          <h1 className="text-title font-semibold">Writing the executive summary</h1>
          <p className="text-body text-ink-2">
            The figures are read from the database, then the local model writes the narrative and
            each statement is checked against its evidence. This usually takes under a minute; the
            page updates by itself.
          </p>
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      ) : r.status === "generation_failed" ? (
        <div className="rounded-xl border bg-card">
          <EmptyState
            title="This report was not written"
            description="None of the model's drafts passed the checks against your data, so none was saved. Try again from Reports; a new analysis can also help."
            action={
              <Button asChild>
                <Link to="/reports">Open Reports</Link>
              </Button>
            }
          />
        </div>
      ) : (
        <Reader ws={ws} report={r} />
      )}
    </div>
  );
}
