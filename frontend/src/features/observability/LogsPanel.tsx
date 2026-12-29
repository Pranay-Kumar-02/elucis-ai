import { useId, useState, type SubmitEvent } from "react";

import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Panel, PanelBody, PanelHeader } from "@/components/layout/Panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useLogs } from "@/features/observability/queries";
import type { LogLineOut } from "@/lib/api/types";

const ROUTES_SHOWN = 8;
const levelTone: Record<string, "destructive" | "warning" | "outline"> = {
  critical: "destructive",
  error: "destructive",
  warning: "warning",
};

function fields(line: LogLineOut): string {
  return Object.entries(line.fields)
    .map(([k, v]) => `${k}=${String(v)}`)
    .join(" ");
}

/** Recent log lines of this workspace, from the API's memory, with per-route timings. */
export function LogsPanel({ ws }: { ws: string }) {
  const [level, setLevel] = useState<"info" | "warning">("info");
  const [requestId, setRequestId] = useState("");
  const [draft, setDraft] = useState("");
  const logs = useLogs(ws, level, requestId);
  const levelId = useId();
  const requestInputId = useId();

  const filterBy = (id: string) => {
    setDraft(id);
    setRequestId(id);
  };
  const submit = (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    setRequestId(draft.trim());
  };

  return (
    <Panel aria-labelledby="obs-logs">
      <PanelHeader
        id="obs-logs"
        title="Logs"
        description={
          logs.data
            ? `This workspace's lines kept by the API since ${new Date(logs.data.since).toLocaleString()} (the last ${logs.data.capacity.toLocaleString()} lines of all workspaces). Worker failures are listed under Errors.`
            : "This workspace's recent log lines, with their request IDs."
        }
      />
      <PanelBody className="space-y-4">
        <form className="flex flex-wrap items-end gap-3" onSubmit={submit}>
          <div className="space-y-1.5">
            <Label htmlFor={levelId}>Level</Label>
            <NativeSelect
              id={levelId}
              className="h-9 w-auto"
              value={level}
              onChange={(e) => {
                setLevel(e.target.value === "warning" ? "warning" : "info");
              }}
            >
              <option value="info">All lines</option>
              <option value="warning">Warnings and errors</option>
            </NativeSelect>
          </div>
          <div className="min-w-0 flex-1 basis-56 space-y-1.5">
            <Label htmlFor={requestInputId}>Request ID</Label>
            <Input
              id={requestInputId}
              className="h-9 font-mono"
              value={draft}
              placeholder="Every request"
              onChange={(e) => {
                setDraft(e.target.value);
              }}
            />
          </div>
          <Button type="submit" variant="outline" size="sm" className="h-9">
            Filter
          </Button>
          {requestId && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-9"
              onClick={() => {
                filterBy("");
              }}
            >
              Clear
            </Button>
          )}
        </form>
        {logs.isPending && <Skeleton className="h-40 w-full" aria-label="Loading the logs" />}
        {logs.isError && (
          <ErrorAlert
            error={logs.error}
            title="The logs could not load"
            onRetry={() => void logs.refetch()}
          />
        )}
        {logs.data?.lines.length === 0 && (
          <EmptyState
            compact
            title="No lines"
            description={
              requestId
                ? "No kept line has this request ID."
                : level === "warning"
                  ? "No warnings or errors since the API started."
                  : "No lines for this workspace since the API started."
            }
          />
        )}
        {logs.data && logs.data.lines.length > 0 && (
          <div className="max-h-[28rem] overflow-auto rounded-lg border">
            <Table aria-label="Log lines, newest first">
              <TableHeader>
                <TableRow>
                  <TableHead>Time</TableHead>
                  <TableHead>Level</TableHead>
                  <TableHead>Message</TableHead>
                  <TableHead>Request</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {logs.data.lines.map((line, i) => (
                  <TableRow key={`${line.ts}-${String(i)}`}>
                    <TableCell className="whitespace-nowrap tabular-nums">
                      {new Date(line.ts).toLocaleTimeString()}
                    </TableCell>
                    <TableCell>
                      <Badge variant={levelTone[line.level] ?? "outline"}>{line.level}</Badge>
                    </TableCell>
                    <TableCell className="min-w-64 font-mono text-small break-all">
                      {line.message}
                      {Object.keys(line.fields).length > 0 && (
                        <span className="block text-ink-3">{fields(line)}</span>
                      )}
                    </TableCell>
                    <TableCell>
                      {line.request_id ? (
                        <button
                          type="button"
                          className="font-mono text-small text-accent-text underline-offset-2 hover:underline"
                          // The name starts with the visible text (speech input says what it sees);
                          // the full ID is in the tooltip.
                          aria-label={`${line.request_id.slice(-8)}: show only this request`}
                          title={`Show only request ${line.request_id}`}
                          onClick={() => {
                            filterBy(line.request_id ?? "");
                          }}
                        >
                          {line.request_id.slice(-8)}
                        </button>
                      ) : (
                        <span className="text-ink-3">{line.job_id ? "job" : "–"}</span>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
        {logs.data && logs.data.routes.length > 0 && !requestId && (
          <div className="overflow-x-auto">
            <h3 className="mb-2 font-semibold">Busiest requests</h3>
            <Table aria-label="Request timings by route">
              <TableHeader>
                <TableRow>
                  <TableHead>Route</TableHead>
                  <TableHead className="text-right">Requests</TableHead>
                  <TableHead className="text-right">Server errors</TableHead>
                  <TableHead className="text-right">Median</TableHead>
                  <TableHead className="text-right">95th percentile</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {logs.data.routes.slice(0, ROUTES_SHOWN).map((r) => (
                  <TableRow key={r.route}>
                    <TableCell className="font-mono text-small break-all">{r.route}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {r.requests.toLocaleString()}
                    </TableCell>
                    <TableCell
                      className={
                        r.errors
                          ? "text-right text-destructive tabular-nums"
                          : "text-right tabular-nums"
                      }
                    >
                      {r.errors.toLocaleString()}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{r.p50_ms ?? "–"} ms</TableCell>
                    <TableCell className="text-right tabular-nums">{r.p95_ms ?? "–"} ms</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </PanelBody>
    </Panel>
  );
}
