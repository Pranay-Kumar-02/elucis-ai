import { CheckCircle2 } from "lucide-react";
import type { ReactNode } from "react";

import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Stat, StatRow } from "@/components/layout/Stat";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { fieldLabels, issueLabels } from "@/features/sources/fields";
import { formatOccurredAt } from "@/features/sources/format";
import { WarningList } from "@/features/sources/PreviewCard";
import type { MappingField, ValidationReportOut } from "@/lib/api/types";

function Breakdown({ title, counts }: { title: string; counts: Record<string, number> }) {
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  if (entries.length === 0) return null;
  return (
    <div>
      <h3 className="mb-2 text-small font-medium">{title}</h3>
      <ul className="space-y-1 text-small">
        {entries.map(([code, count]) => (
          <li key={code} className="flex justify-between gap-4">
            <span>{issueLabels[code] ?? code}</span>
            <span className="tabular text-muted-foreground">{count.toLocaleString()}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Step 4: the result of applying the mapping and validation rules to every row. */
export function ValidationReport({
  report,
  action,
}: {
  report: ValidationReportOut;
  /** The "Start import" control, owned by the page (it knows the file and the role). */
  action?: ReactNode;
}) {
  const { summary } = report;
  const isMetrics = report.source_type === "metrics";
  const unit = isMetrics ? "rows" : report.file.detected_format === "txt" ? "segments" : "records";
  return (
    <Panel aria-labelledby="validation-heading">
      <PanelHeader
        id="validation-heading"
        title="Records checked"
        description={`Every ${unit.slice(0, -1)} was read with your column matches and checked against the import rules. Nothing is stored yet.`}
      />

      <div className="space-y-6 px-6 py-5">
        <StatRow>
          <Stat label="Received" value={summary.received.toLocaleString()} />
          <Stat
            label="Ready to import"
            value={summary.valid.toLocaleString()}
            tone={summary.valid > 0 ? "success" : "default"}
          />
          <Stat
            label="Rejected"
            value={summary.rejected.toLocaleString()}
            tone={summary.rejected > 0 ? "destructive" : "default"}
          />
        </StatRow>

        {Object.keys(summary.rejected_by_code).length > 0 ||
        Object.keys(summary.flags_by_code).length > 0 ? (
          <div className="grid gap-6 sm:grid-cols-2">
            <Breakdown title="Rejected because" counts={summary.rejected_by_code} />
            <Breakdown title="Kept, with a note" counts={summary.flags_by_code} />
          </div>
        ) : (
          <p className="flex items-center gap-2 text-small">
            {summary.valid > 0 ? (
              <>
                <CheckCircle2 className="size-4 text-success" aria-hidden />
                No problems found.
              </>
            ) : (
              `The file has no ${unit} to import.`
            )}
          </p>
        )}

        <WarningList warnings={report.warnings} />

        {report.errors.length > 0 && (
          <div>
            <h3 className="mb-2 text-small font-medium">
              Rejected rows{report.errors_truncated ? ` (first ${report.errors.length})` : ""}
            </h3>
            <div className="max-h-64 overflow-auto rounded-lg border">
              <Table>
                <TableHeader className="sticky top-0 bg-card">
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="w-20">Row</TableHead>
                    <TableHead className="w-40">Field</TableHead>
                    <TableHead>Reason</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {report.errors.map((e) => (
                    <TableRow key={`${e.row_number}-${e.segment_index}-${e.code}`}>
                      <TableCell className="tabular">{e.row_number}</TableCell>
                      <TableCell>
                        {e.field && e.field in fieldLabels
                          ? fieldLabels[e.field as MappingField]
                          : (e.field ?? "Whole row")}
                      </TableCell>
                      <TableCell>{e.message}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        )}

        {!isMetrics && report.sample_records.length > 0 && (
          <div>
            <h3 className="mb-2 text-small font-medium">How the first records will be stored</h3>
            <div className="max-h-80 overflow-auto rounded-lg border">
              <Table>
                <TableHeader className="sticky top-0 z-10 bg-card">
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="w-16">Row</TableHead>
                    <TableHead>Feedback</TableHead>
                    <TableHead className="w-44">Date</TableHead>
                    <TableHead className="w-32">Customer</TableHead>
                    <TableHead className="w-20">Rating</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {report.sample_records.map((r) => (
                    <TableRow key={`${r.row_number}-${r.segment_index}`}>
                      <TableCell className="tabular text-muted-foreground">
                        {r.row_number}
                        {r.segment_index > 0 || r.speaker ? `.${r.segment_index + 1}` : ""}
                      </TableCell>
                      <TableCell className="max-w-md">
                        {r.speaker && <span className="font-medium">{r.speaker}: </span>}
                        <span className="line-clamp-2">{r.raw_text}</span>
                      </TableCell>
                      <TableCell title={r.occurred_at_raw ?? undefined}>
                        {r.occurred_at ? (
                          formatOccurredAt(r.occurred_at, r.occurred_at_raw)
                        ) : (
                          <span className="text-muted-foreground">
                            {r.occurred_at_raw ? "Unreadable" : "—"}
                          </span>
                        )}
                      </TableCell>
                      <TableCell>
                        {r.customer_ref ?? <span className="text-muted-foreground">Unknown</span>}
                      </TableCell>
                      <TableCell className="tabular">
                        {r.rating_value !== null ? (
                          `${r.rating_value}${r.rating_out_of ? `/${r.rating_out_of}` : ""}`
                        ) : r.rating_raw ? (
                          <span className="text-muted-foreground">Invalid</span>
                        ) : (
                          "—"
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        )}

        {isMetrics && report.sample_metrics.length > 0 && (
          <div>
            <h3 className="mb-2 text-small font-medium">How the first rows will be stored</h3>
            <div className="overflow-auto rounded-lg border">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="w-16">Row</TableHead>
                    <TableHead>Metric</TableHead>
                    <TableHead>Date</TableHead>
                    <TableHead>Dimension</TableHead>
                    <TableHead className="text-right">Value</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {report.sample_metrics.map((m) => (
                    <TableRow key={m.row_number}>
                      <TableCell className="tabular text-muted-foreground">
                        {m.row_number}
                      </TableCell>
                      <TableCell>{m.metric_name}</TableCell>
                      <TableCell className="tabular">{m.observed_on}</TableCell>
                      <TableCell>
                        {m.dimension || <span className="text-muted-foreground">—</span>}
                      </TableCell>
                      <TableCell className="tabular text-right">
                        {m.value.toLocaleString()}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        )}
      </div>
      {action && (
        <div className="flex flex-wrap items-center justify-end gap-3 rounded-b-xl border-t bg-background px-6 py-3">
          {action}
        </div>
      )}
    </Panel>
  );
}
