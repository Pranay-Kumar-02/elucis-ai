import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Circle,
  Cloud,
  Cpu,
  EyeOff,
  Lock,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import { FactChip, PainBadge } from "@/components/evidence/Chips";
import { PageHeader } from "@/components/layout/PageHeader";
import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Stat, StatRow } from "@/components/layout/Stat";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { product } from "@/config/product";
import { AnalysisPanel } from "@/features/analysis/AnalysisPanel";
import { isActive, useAnalysisStatus } from "@/features/analysis/queries";
import { PipelineStrip } from "@/features/dashboard/PipelineStrip";
import { formatWhen, statusLabels } from "@/features/imports/labels";
import { useImports } from "@/features/imports/queries";
import { percent } from "@/features/insights/format";
import { buildHeadline } from "@/features/insights/headline";
import { OpenRecordContext } from "@/features/insights/openRecord";
import { useInsights } from "@/features/insights/queries";
import { byReach } from "@/features/insights/rank";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { RunChanges } from "@/features/insights/RunChanges";
import { EvidenceQuote } from "@/features/insights/ThemeExplorer";
import { useHealth, useModelRuntimeHealth } from "@/features/system/queries";
import { aiPausedReason } from "@/features/system/status";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { useWorkspace } from "@/features/workspaces/queries";
import type { ImportOut, InsightsOut, MembershipOut, RunOut } from "@/lib/api/types";
import { cn } from "@/lib/utils";

type StepState = "done" | "current" | "later";

interface Step {
  title: string;
  detail: string;
  state: StepState;
  action?: ReactNode;
}

function StepRow({ step, index }: { step: Step; index: number }) {
  const Icon = step.state === "done" ? CheckCircle2 : Circle;
  return (
    <li className={cn("flex gap-4 px-6 py-5", step.state === "current" && "bg-surface-2")}>
      <Icon
        className={cn(
          "mt-0.5 size-5 shrink-0",
          step.state === "done" && "text-success",
          step.state === "current" && "text-accent-text",
          step.state === "later" && "text-ink-3/60",
        )}
        aria-label={
          step.state === "done" ? "Done" : step.state === "current" ? "Next step" : "Later"
        }
      />
      <div className="min-w-0 flex-1 space-y-3">
        <div>
          <p className={cn("font-medium", step.state !== "current" && "text-ink-3")}>
            <span className="mr-2 text-ink-3">{index + 1}.</span>
            {step.title}
          </p>
          <p className="mt-0.5 text-small text-ink-3">{step.detail}</p>
        </div>
        {step.action}
      </div>
    </li>
  );
}

/** The privacy promises that hold for this workspace, each read from live settings. */
function PrivateByDesign({ ws }: { ws: string | undefined }) {
  const model = useModelRuntimeHealth();
  const workspace = useWorkspace(ws);
  const [chat] = Object.keys(model.data?.models ?? {});
  const backup = workspace.data?.gemini_fallback;
  const items = [
    {
      icon: Cpu,
      title: "Models run locally",
      text: chat
        ? `Analysis uses ${chat} through Ollama, not a cloud service.`
        : "Analysis uses models through Ollama, not a cloud service.",
    },
    {
      icon: EyeOff,
      title: "Personal data masked on import",
      text: "Names, emails, phone numbers and other personal details are replaced before analysis.",
    },
    {
      icon: Cloud,
      title:
        backup === undefined
          ? "Cloud backup"
          : backup
            ? "Cloud backup is on"
            : "Cloud backup is off",
      text:
        backup === undefined
          ? "Off unless an Owner turns it on in settings."
          : backup
            ? "Masked text may go to Gemini, only when the local model fails."
            : "Nothing leaves this machine. An Owner can change this in settings.",
    },
  ];
  return (
    <section aria-labelledby="private-heading" className="rounded-xl border bg-card p-6">
      <div className="flex items-center gap-2">
        <Lock className="size-4 text-success" aria-hidden />
        <h2 id="private-heading" className="text-heading font-semibold">
          Private by design
        </h2>
      </div>
      <ul className="mt-5 space-y-4">
        {items.map(({ icon: Icon, title, text }) => (
          <li key={title} className="flex gap-3">
            <Icon className="mt-0.5 size-4 shrink-0 text-ink-2" aria-hidden />
            <div>
              <p className="text-small font-medium">{title}</p>
              <p className="text-small text-ink-2">{text}</p>
            </div>
          </li>
        ))}
      </ul>
      <Link
        to="/settings/general"
        className="mt-5 inline-flex items-center gap-1 text-small font-medium text-accent-text underline-offset-4 hover:underline"
      >
        Privacy settings
        <ArrowRight className="size-3.5" aria-hidden />
      </Link>
    </section>
  );
}

/** The finding that matters most: the loudest pain point beside a customer's own words. */
function Hero({ data }: { data: InsightsOut }) {
  const { subject, detail } = buildHeadline(data, byReach(data.themes));
  if (!subject) return null;
  const quote = subject.evidence.find((e) => e.cited) ?? subject.evidence[0];
  return (
    <section
      aria-label="Headline"
      className={cn(
        "grid animate-rise grid-cols-[minmax(0,1fr)] overflow-hidden rounded-2xl border bg-card",
        quote && "lg:grid-cols-2",
      )}
    >
      <div className="flex flex-col items-start gap-4 p-6 sm:p-9">
        {subject.pain_point ? (
          <PainBadge>Loudest pain point</PainBadge>
        ) : (
          <FactChip>Most raised theme</FactChip>
        )}
        <h2 className="text-title leading-[1.15] font-semibold tracking-[-0.025em] text-balance sm:text-[2.125rem]">
          {subject.name}
        </h2>
        <p className="text-section font-normal text-ink-2">{detail}</p>
        <Link
          to="/insights"
          className="inline-flex items-center gap-1.5 text-body font-medium text-accent-text underline-offset-4 hover:underline"
        >
          See the evidence
          <ArrowRight className="size-4" aria-hidden />
        </Link>
      </div>
      {quote && (
        <div className="flex flex-col justify-center border-t bg-surface-2 p-6 sm:p-9 lg:border-t-0 lg:border-l">
          <EvidenceQuote item={quote} clamp bare />
        </div>
      )}
    </section>
  );
}

function KeyFigures({ data, imports }: { data: InsightsOut; imports: ImportOut[] }) {
  const asks = data.requests.reduce((n, r) => n + r.record_count, 0);
  const masked = imports
    .flatMap((i) => Object.values(i.report?.pii_masked ?? {}))
    .reduce((a, b) => a + b, 0);
  return (
    <StatRow>
      <Stat label="Feedback analysed" value={data.records_analysed.toLocaleString()} />
      <Stat
        label="Pain points"
        value={data.pain_points.toLocaleString()}
        tone={data.pain_points > 0 ? "attention" : "default"}
      />
      <Stat label="Themes" value={data.themes.length.toLocaleString()} />
      <Stat
        label="Request groups"
        value={data.requests.length.toLocaleString()}
        hint={`${asks.toLocaleString()} ${asks === 1 ? "ask" : "asks"}`}
      />
      <Stat label="Personal details masked" value={masked.toLocaleString()} />
    </StatRow>
  );
}

function TopPainPoints({ data }: { data: InsightsOut }) {
  const pains = byReach(data.themes)
    .filter((t) => t.pain_point)
    .slice(0, 3);
  return (
    <Panel aria-labelledby="pains-heading">
      <PanelHeader
        id="pains-heading"
        title="Top pain points"
        actions={
          <Link
            to="/insights"
            className="text-small font-medium text-accent-text underline-offset-4 hover:underline"
          >
            All themes
          </Link>
        }
      />
      {pains.length === 0 ? (
        <p className="px-6 py-5 text-small text-ink-3">
          No theme in this analysis is mostly problems or negative feedback.
        </p>
      ) : (
        <ol className="divide-y">
          {pains.map((t, i) => {
            const quote = t.evidence.find((e) => e.cited) ?? t.evidence[0];
            return (
              <li key={t.id} className="flex gap-4 px-6 py-4">
                <span className="text-title leading-none font-semibold text-ink-3">{i + 1}</span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-ink">{t.name}</span>
                    <PainBadge />
                    <span className="ml-auto text-small text-ink-3">
                      {t.record_count.toLocaleString()} records · {percent(t.share)}
                    </span>
                  </div>
                  {quote && (
                    <p className="mt-1 truncate font-serif text-voice-sm text-ink-2">
                      “{quote.text}”
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {pains.length > 0 && pains.length < 3 && (
        <p className="border-t px-6 py-3 text-small text-ink-3">
          {pains.length === 1 ? "This is the only pain point" : "These are the only pain points"} in
          the analysis.
        </p>
      )}
    </Panel>
  );
}

interface Activity {
  when: string;
  title: string;
  detail: string;
  to?: string;
}

function activities(imports: ImportOut[], run: RunOut | null | undefined): Activity[] {
  const items: Activity[] = imports.map((i) => ({
    when: i.finished_at ?? i.created_at,
    title: `Imported ${i.original_filename ?? "pasted text"}`,
    detail: i.report
      ? `${statusLabels[i.status]} · ${i.report.imported.toLocaleString()} records`
      : statusLabels[i.status],
    to: `/imports/${i.id}`,
  }));
  if (run) {
    items.push({
      when: run.finished_at ?? run.created_at,
      title: isActive(run)
        ? "Analysis running"
        : run.status === "failed"
          ? "Analysis failed"
          : "Analysis finished",
      detail:
        run.report?.themes !== undefined
          ? `${String(run.report.themes)} themes · ${String(run.report.requests ?? 0)} request groups`
          : (run.error ?? "Themes, pain points and requests"),
    });
  }
  return items.sort((a, b) => b.when.localeCompare(a.when)).slice(0, 5);
}

function RecentActivity({
  imports,
  run,
}: {
  imports: ImportOut[];
  run: RunOut | null | undefined;
}) {
  const items = activities(imports, run);
  return (
    <Panel aria-labelledby="activity-heading">
      <PanelHeader id="activity-heading" title="Recent activity" />
      {items.length === 0 ? (
        <p className="px-6 py-5 text-small text-ink-3">Nothing has happened here yet.</p>
      ) : (
        <ul className="divide-y">
          {items.map((a) => (
            <li
              key={`${a.when}-${a.title}`}
              className="flex flex-wrap items-baseline gap-x-4 px-6 py-3"
            >
              <span className="min-w-0 flex-1">
                {a.to ? (
                  <Link to={a.to} className="font-medium text-ink hover:text-accent-text">
                    {a.title}
                  </Link>
                ) : (
                  <span className="font-medium text-ink">{a.title}</span>
                )}
                <span className="block text-small text-ink-3">{a.detail}</span>
              </span>
              <span className="text-small text-ink-3">{formatWhen(a.when)}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

/** The dashboard once an analysis exists: headline, key figures, pipeline, pain points, what changed since
 * the last analysis, activity. */
function Overview({ membership }: { membership: MembershipOut }) {
  const ws = membership.workspace_id;
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const analysis = useAnalysisStatus(ws);
  const insights = useInsights(ws, {});
  const imports = useImports(ws);
  const data = insights.data;
  const importItems = imports.data?.items ?? [];

  return (
    <OpenRecordContext.Provider value={setOpenRecord}>
      <RecordDrawer
        ws={ws}
        recordId={openRecord}
        onClose={() => {
          setOpenRecord(null);
        }}
      />
      <div className="space-y-6">
        <AnalysisPanel
          membership={membership}
          title="Dashboard"
          actions={
            <Button asChild variant="outline">
              <Link to="/imports">Import feedback</Link>
            </Button>
          }
        />
        {insights.isPending && <Skeleton className="h-72 w-full rounded-2xl" />}
        {data && <Hero data={data} />}
        {data && <KeyFigures data={data} imports={importItems} />}
        <PipelineStrip
          imports={importItems}
          data={data}
          current={analysis.data?.current_run}
          latest={analysis.data?.latest_run}
        />
        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            {data && <TopPainPoints data={data} />}
            {analysis.data?.current_run && (
              <RunChanges ws={ws} runId={analysis.data.current_run.id} />
            )}
            <RecentActivity imports={importItems} run={analysis.data?.latest_run} />
          </div>
          <PrivateByDesign ws={ws} />
        </div>
      </div>
    </OpenRecordContext.Provider>
  );
}

/**
 * Dashboard (UI-11). With a successful analysis it is the overview: headline, the pipeline
 * with real counts, the top pain points and recent activity. Before that it is the empty
 * state D12 §4 asks for: three steps to the first insights, each with its next action.
 * Service problems are one alert, not steps a user cannot act on. Every status shown
 * comes from the live API.
 */
export function DashboardPage() {
  const health = useHealth();
  const db = health.data?.checks["database"];
  const dbReady = db?.status === "ok";
  const aiReason = aiPausedReason(health.data?.checks["model_runtime"]);
  const { active } = useActiveWorkspace();
  const analysis = useAnalysisStatus(dbReady ? active?.workspace_id : undefined);
  // The overview's headline needs the unfiltered insights: fetch them beside the health and
  // status checks instead of after both (the overview reads the same cached query).
  useInsights(dbReady ? active?.workspace_id : undefined, {});
  const currentRun = analysis.data?.current_run;

  if (active && currentRun) return <Overview membership={active} />;

  const records = analysis.data?.analysable_records ?? 0;
  const imported = records > 0;
  const steps: Step[] = [
    {
      title: "Create a workspace",
      detail: active
        ? `You are working in “${active.workspace_name}”.`
        : "A workspace holds one product’s feedback and decisions. Invite your team to it.",
      state: active ? "done" : "current",
      ...(!active && {
        action: (
          <Button asChild size="sm">
            <Link to="/workspaces">Create a workspace</Link>
          </Button>
        ),
      }),
    },
    {
      title: "Import feedback",
      detail: imported
        ? `${records.toLocaleString()} records are ready to analyse.`
        : "Upload app reviews, support tickets or interview notes as CSV, JSON, JSON Lines or text. Personal data is masked on import.",
      state: !active ? "later" : imported ? "done" : "current",
      ...(active &&
        !imported && {
          action: (
            <Button asChild size="sm" disabled={!dbReady}>
              <Link to="/imports">Import feedback</Link>
            </Button>
          ),
        }),
    },
    {
      title: "Run the analysis",
      detail:
        "Finds themes, pain points and feature requests, and links each one to the feedback behind it.",
      state: active && imported ? "current" : "later",
      ...(active && imported && dbReady && { action: <AnalysisPanel membership={active} /> }),
    },
  ];
  const done = steps.filter((s) => s.state === "done").length;
  const problem = health.isError
    ? {
        title: "The server isn't responding",
        text: "Setup status can't be checked. Start the backend, then reload this page.",
      }
    : health.data && !dbReady
      ? {
          title: "Database not connected",
          text: "Feedback can't be imported until an administrator connects PostgreSQL.",
        }
      : aiReason
        ? { title: "AI features are paused", text: `${aiReason} Importing still works.` }
        : null;

  return (
    <>
      <PageHeader
        title={`Welcome to ${product.name}`}
        description="Import customer feedback to see the pain points, trends and requests worth building next. Every figure links back to the feedback behind it."
      />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {problem && (
            <Alert variant={health.isError ? "destructive" : "attention"}>
              <AlertTriangle aria-hidden />
              <AlertTitle>{problem.title}</AlertTitle>
              <AlertDescription>
                <p>{problem.text}</p>
                <Link
                  to="/settings/system"
                  className="font-medium text-accent-text underline-offset-4 hover:underline"
                >
                  View system status
                </Link>
              </AlertDescription>
            </Alert>
          )}
          <Panel aria-labelledby="setup-heading">
            <PanelHeader
              id="setup-heading"
              title="Get started"
              description="Three steps to your first insights."
              actions={
                health.data && (
                  <div className="flex items-center gap-3">
                    <span className="text-small text-ink-3">
                      {done} of {steps.length} complete
                    </span>
                    <span className="hidden h-1.5 w-24 overflow-hidden rounded-full bg-hover sm:block">
                      <span
                        className="block h-full rounded-full bg-accent transition-[width] duration-500"
                        style={{ width: `${String((done / steps.length) * 100)}%` }}
                      />
                    </span>
                  </div>
                )
              }
            />
            {health.isPending || (dbReady && active && analysis.isPending) ? (
              <div className="space-y-3 p-6" aria-label="Loading setup status">
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
              </div>
            ) : (
              <ol className="divide-y">
                {steps.map((step, index) => (
                  <StepRow key={step.title} step={step} index={index} />
                ))}
              </ol>
            )}
          </Panel>
        </div>
        <PrivateByDesign ws={active?.workspace_id} />
      </div>
    </>
  );
}
