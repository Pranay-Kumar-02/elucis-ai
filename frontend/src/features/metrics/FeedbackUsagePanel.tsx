import { Link } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Skeleton } from "@/components/ui/skeleton";
import { LinkedMetric } from "@/features/metrics/UsageMetrics";
import { useConflicts } from "@/features/metrics/queries";
import { usePriorities } from "@/features/priorities/queries";

/**
 * Feedback beside behaviour on Insights (FR-ANA-05, FR-DSH-08; IMP-74): every priority item
 * with a linked metric, its usage trend, and any conflict with both signals named. Without
 * metric values it says that no behaviour data exists.
 */
export function FeedbackUsagePanel({ ws }: { ws: string }) {
  const conflicts = useConflicts(ws);
  const priorities = usePriorities(ws);
  const linked = (priorities.data?.items ?? []).filter((i) => i.metrics.length > 0);
  const count = conflicts.data?.items.length ?? 0;
  return (
    <Panel aria-labelledby="usage-heading">
      <PanelHeader
        id="usage-heading"
        title="Feedback and usage"
        description="Priority items with a linked product metric, and where the two disagree."
        actions={
          count > 0 && (
            <span className="text-small font-medium text-warning">
              {count} conflict{count === 1 ? "" : "s"}
            </span>
          )
        }
      />
      <div className="space-y-4 px-6 py-5">
        {(conflicts.isPending || priorities.isPending) && (
          <Skeleton className="h-16 w-full" aria-label="Loading usage" />
        )}
        {conflicts.isError && (
          <ErrorAlert
            error={conflicts.error}
            title="Usage could not load"
            onRetry={() => void conflicts.refetch()}
          />
        )}
        {conflicts.data && !conflicts.data.behaviour_data && (
          <p className="text-small text-ink-3">
            {conflicts.data.message}{" "}
            <Link to="/imports" className="text-accent-text underline underline-offset-2">
              Import metrics
            </Link>
          </p>
        )}
        {conflicts.data?.behaviour_data && linked.length === 0 && (
          <p className="text-small text-ink-3">
            {conflicts.data.message} Link a metric from an item on{" "}
            <Link to="/priorities" className="text-accent-text underline underline-offset-2">
              Priorities
            </Link>
            .
          </p>
        )}
        {conflicts.data?.behaviour_data &&
          linked.map((item) => (
            <div key={item.id} className="space-y-2">
              <p className="text-small font-medium">
                <Link
                  to={`/priorities?item=${item.id}`}
                  className="text-accent-text hover:underline"
                >
                  {item.title}
                </Link>{" "}
                <span className="font-normal text-ink-3">
                  · rank {item.rank} · {item.record_count.toLocaleString()} records
                </span>
              </p>
              <ul className="space-y-2">
                {item.metrics.map((m) => (
                  <LinkedMetric key={m.link_id} metric={m} />
                ))}
              </ul>
            </div>
          ))}
      </div>
    </Panel>
  );
}
