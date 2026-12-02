import { AlertTriangle } from "lucide-react";

import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatBytes } from "@/features/sources/format";
import type { FilePreviewOut } from "@/lib/api/types";

const formatNames = { csv: "CSV", json: "JSON", jsonl: "JSON Lines", txt: "Text" } as const;

function describeDelimiter(value: string | null): string | null {
  if (value === null) return null;
  if (value === "\t") return "Tab";
  return { ",": "Comma", ";": "Semicolon", "|": "Pipe" }[value] ?? `"${value}"`;
}

export function WarningList({ warnings, title }: { warnings: string[]; title?: string }) {
  if (warnings.length === 0) return null;
  return (
    <Alert>
      <AlertTriangle className="text-evidence-foreground" aria-hidden />
      <AlertTitle>
        {title ??
          (warnings.length === 1 ? "1 thing to check" : `${warnings.length} things to check`)}
      </AlertTitle>
      <AlertDescription>
        <ul className="list-disc pl-4">
          {warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}

/** Step 2: what the reader found in the file and its first rows. */
export function PreviewCard({ result }: { result: FilePreviewOut }) {
  const facts: [string, string | null][] = [
    ["Format", formatNames[result.detected_format]],
    ["Encoding", result.detected_encoding.toUpperCase()],
    ["Delimiter", describeDelimiter(result.csv_delimiter)],
    [
      "Layout",
      result.transcript_mode === "speaker_turns"
        ? "Speaker turns"
        : result.transcript_mode === "paragraphs"
          ? "Paragraphs"
          : null,
    ],
    [result.detected_format === "txt" ? "Segments" : "Rows", result.total_rows.toLocaleString()],
    ["Columns", String(result.columns.length)],
    ["Size", formatBytes(result.size_bytes)],
  ];
  const title = result.input === "pasted_text" ? "Pasted text" : result.original_filename;
  const shown = facts.filter((f): f is [string, string] => f[1] !== null);
  return (
    <Panel aria-labelledby="preview-heading">
      <PanelHeader
        id="preview-heading"
        title={<span className="block truncate">{title}</span>}
        description={`Showing the first ${String(result.preview_rows.length)} of ${result.total_rows.toLocaleString()} ${result.detected_format === "txt" ? "segments" : "rows"}`}
      />
      <dl className="flex flex-wrap gap-x-8 gap-y-2 px-6 py-4">
        {shown.map(([label, value]) => (
          <div key={label} className="flex items-baseline gap-2">
            <dt className="text-caption text-muted-foreground">{label}</dt>
            <dd className="text-small font-medium">{value}</dd>
          </div>
        ))}
      </dl>
      {result.warnings.length > 0 && (
        <div className="px-6 pb-4">
          <WarningList warnings={result.warnings} />
        </div>
      )}
      <div className="max-h-[20rem] overflow-auto border-t">
        <Table>
          <TableHeader className="sticky top-0 z-10 bg-card">
            <TableRow className="hover:bg-transparent">
              <TableHead className="w-12 text-right text-muted-foreground">#</TableHead>
              {result.columns.map((c) => (
                <TableHead key={c}>{c}</TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {result.preview_rows.map((row, i) => (
              <TableRow key={i}>
                <TableCell className="tabular text-right text-muted-foreground">{i + 1}</TableCell>
                {row.map((cell, j) => (
                  <TableCell key={j} className="max-w-80 break-words whitespace-pre-wrap">
                    {cell === "" ? <span className="text-muted-foreground/60">empty</span> : cell}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </Panel>
  );
}
