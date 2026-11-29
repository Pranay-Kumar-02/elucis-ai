import { AlertTriangle, CheckCircle2, Circle } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { PageHeader } from "@/components/layout/PageHeader";
import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { product } from "@/config/product";
import { AnalysisPanel } from "@/features/analysis/AnalysisPanel";
import { isActive, useAnalysisStatus } from "@/features/analysis/queries";
import { InsightsView } from "@/features/insights/InsightsView";
import { useHealth } from "@/features/system/queries";
import { aiPausedReason } from "@/features/system/status";
import { useActiveWorkspace } from "@/features/workspaces/active";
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
    <li className={cn("flex gap-4 px-6 py-5", step.state === "current" && "bg-surface")}>
      <Icon
        className={cn(
          "mt-0.5 size-5 shrink-0",
          step.state === "done" && "text-success",
          step.state === "current" && "text-primary",
          step.state === "later" && "text-muted-foreground/60",
        )}
        aria-label={
          step.state === "done" ? "Done" : step.state === "current" ? "Next step" : "Later"
        }
      />
      <div className="min-w-0 flex-1 space-y-3">
        <div>
          <p
            className={cn(
              "font-medium",
              step.state === "later" && "text-muted-foreground",
              step.state === "done" && "text-muted-foreground",
            )}
          >
            <span className="tabular mr-2 text-muted-foreground">{index + 1}.</span>
            {step.title}
          </p>
          <p className="mt-0.5 text-small text-muted-foreground">{step.detail}</p>
        </div>
        {step.action}
      </div>
    </li>
  );
}

/**
 * Dashboard (UI-11). With a successful analysis it is the Insights page; before that it is
 * the empty state D12 §4 asks for: three steps to the first insights, each with its next
 * action. Service problems are one alert, not steps a user cannot act on. Every status shown
 * comes from the live API.
 */
export function DashboardPage() {
  const health = useHealth();
  const db = health.data?.checks["database"];
  const dbReady = db?.status === "ok";
  const aiReason = aiPausedReason(health.data?.checks["model_runtime"]);
  const { active } = useActiveWorkspace();
  const analysis = useAnalysisStatus(dbReady ? active?.workspace_id : undefined);
  const currentRun = analysis.data?.current_run;

  if (active && currentRun) {
    return (
      <>
        <PageHeader
          title="Insights"
          description="What your customers raise most, with the feedback behind every figure."
        />
        <div className="space-y-8">
          <AnalysisPanel membership={active} />
          <InsightsView ws={active.workspace_id} rerunning={isActive(analysis.data?.latest_run)} />
        </div>
      </>
    );
  }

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
        : "Upload app reviews, support tickets or interview notes as CSV, JSON or text. Personal data is masked on import.",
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
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title={`Welcome to ${product.name}`}
        description="Import customer feedback to see the pain points, trends and requests worth building next. Every figure links back to the feedback behind it."
      />
      <div className="space-y-6">
        {problem && (
          <Alert variant={health.isError ? "destructive" : "attention"}>
            <AlertTriangle aria-hidden />
            <AlertTitle>{problem.title}</AlertTitle>
            <AlertDescription>
              <p>{problem.text}</p>
              <Link
                to="/settings/system"
                className="font-medium text-primary underline-offset-4 hover:underline"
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
                  <span className="tabular text-small text-muted-foreground">
                    {done} of {steps.length} complete
                  </span>
                  <span className="hidden h-1.5 w-24 overflow-hidden rounded-full bg-muted sm:block">
                    <span
                      className="block h-full rounded-full bg-primary transition-[width] duration-500"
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
    </div>
  );
}
