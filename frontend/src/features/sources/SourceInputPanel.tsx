import { FileUp } from "lucide-react";
import { useId, useState, type DragEvent } from "react";

import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import { sourceTypes } from "@/features/sources/fields";
import {
  ACCEPTED_EXTENSIONS,
  ACCEPTED_FILES,
  MAX_UPLOAD_BYTES,
  formatBytes,
} from "@/features/sources/format";
import type { SourceInput } from "@/lib/api/endpoints";
import type { SourceType } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const MAX_PASTED_CHARS = 1_000_000;

interface Props {
  sourceType: SourceType;
  onSourceTypeChange: (value: SourceType) => void;
  onInput: (input: SourceInput) => void;
  onLocalError: (message: string | null) => void;
  busy: boolean;
}

/** Step 1 (UI-02): what kind of feedback, and where it comes from. */
export function SourceInputPanel({
  sourceType,
  onSourceTypeChange,
  onInput,
  onLocalError,
  busy,
}: Props) {
  const fileId = useId();
  const typeId = useId();
  const textId = useId();
  const [mode, setMode] = useState<"file" | "text">("file");
  const [text, setText] = useState("");
  const [dragging, setDragging] = useState(false);

  const takeFile = (file: File | undefined) => {
    if (!file) return;
    const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!ACCEPTED_EXTENSIONS.includes(ext)) {
      onLocalError(`${file.name} isn't a CSV, JSON, JSON Lines or text file.`);
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      onLocalError(`${file.name} is ${formatBytes(file.size)}. Files can be up to 20 MB.`);
      return;
    }
    onLocalError(null);
    onInput({ kind: "file", file });
  };

  const onDrop = (event: DragEvent<HTMLLabelElement>) => {
    event.preventDefault();
    setDragging(false);
    takeFile(event.dataTransfer.files[0]);
  };

  return (
    <Panel aria-labelledby="source-heading">
      <PanelHeader
        id="source-heading"
        title="Choose feedback"
        description="Pick the kind of feedback, then upload a file or paste text."
      />
      <div className="space-y-5 px-6 py-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="w-full sm:w-72">
            <label htmlFor={typeId} className="mb-1.5 block text-small font-medium">
              Type of feedback
            </label>
            <NativeSelect
              id={typeId}
              value={sourceType}
              disabled={busy}
              onChange={(e) => {
                onSourceTypeChange(e.target.value as SourceType);
              }}
            >
              {sourceTypes.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </NativeSelect>
            <p className="mt-1 text-caption text-muted-foreground">
              {sourceTypes.find((t) => t.value === sourceType)?.hint}
            </p>
          </div>
          <div
            role="radiogroup"
            aria-label="How to add feedback"
            className="mb-5 inline-flex rounded-lg bg-muted p-1"
          >
            {(["file", "text"] as const).map((value) => (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={mode === value}
                onClick={() => {
                  setMode(value);
                }}
                className={cn(
                  "rounded-md px-3 py-1.5 text-small font-medium transition-colors duration-150",
                  mode === value
                    ? "bg-card text-foreground ring-1 ring-hairline"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {value === "file" ? "Upload a file" : "Paste text"}
              </button>
            ))}
          </div>
        </div>

        {mode === "file" ? (
          <>
            <label
              htmlFor={fileId}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => {
                setDragging(false);
              }}
              onDrop={onDrop}
              className={cn(
                "flex cursor-pointer flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-input bg-mist/60 px-6 py-10 text-center transition-colors duration-150 has-[+input:focus-visible]:outline-2 has-[+input:focus-visible]:outline-offset-2 has-[+input:focus-visible]:outline-ring",
                dragging
                  ? "border-primary bg-accent"
                  : "hover:border-primary/60 hover:bg-accent/40",
                busy && "pointer-events-none opacity-70",
              )}
            >
              <span className="flex size-11 items-center justify-center rounded-full bg-accent text-accent-foreground">
                <FileUp className="size-5" aria-hidden />
              </span>
              <span className="text-heading font-medium">
                {busy ? "Reading…" : "Drop a file here or choose one"}
              </span>
              <span className="text-small text-muted-foreground">
                CSV with a header row, a JSON array of records, JSON Lines (one record per line), or
                a text transcript. Up to 20 MB.
              </span>
              <span className="sr-only">Choose a file</span>
            </label>
            <input
              id={fileId}
              type="file"
              accept={ACCEPTED_FILES}
              className="sr-only"
              disabled={busy}
              onChange={(event) => {
                takeFile(event.target.files?.[0]);
                event.target.value = "";
              }}
            />
          </>
        ) : (
          <div className="space-y-3">
            <label htmlFor={textId} className="sr-only">
              Pasted feedback
            </label>
            <Textarea
              id={textId}
              value={text}
              maxLength={MAX_PASTED_CHARS}
              placeholder={
                "Paste feedback or a call transcript.\nSeparate items with a blank line, or use “Name: …” for speakers."
              }
              onChange={(e) => {
                setText(e.target.value);
              }}
              disabled={busy}
            />
            <div className="flex items-center justify-between gap-3">
              <span className="tabular text-caption text-muted-foreground">
                {text.length.toLocaleString()} / {MAX_PASTED_CHARS.toLocaleString()} characters
              </span>
              <Button
                size="sm"
                disabled={busy || text.trim() === ""}
                onClick={() => {
                  onLocalError(null);
                  onInput({ kind: "text", text });
                }}
              >
                Preview text
              </Button>
            </div>
          </div>
        )}
      </div>
    </Panel>
  );
}
