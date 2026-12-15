import { useId, useState, type SubmitEvent } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { formatDay } from "@/features/imports/labels";
import { useMetrics } from "@/features/metrics/queries";
import { useSetScoring } from "@/features/priorities/queries";
import type { ScoringFramework, ScoringOut, ScoringWeights } from "@/lib/api/types";

const FRAMEWORKS: { value: ScoringFramework; label: string; hint: string }[] = [
  { value: "rice", label: "RICE", hint: "Reach × Impact × Confidence ÷ Effort" },
  { value: "ice", label: "ICE", hint: "Impact × Confidence × Ease, each 1 to 10" },
  { value: "value_effort", label: "Value vs Effort", hint: "Value (Reach × Impact) ÷ Effort" },
  {
    value: "weighted",
    label: "Weighted",
    hint: "Weighted average of Reach, Impact, Confidence and Ease, out of 100",
  },
];
const DEFAULT_WEIGHTS: ScoringWeights = { reach: 3, impact: 3, confidence: 2, ease: 2 };
const WEIGHT_NAMES = ["reach", "impact", "confidence", "ease"] as const;
const WEIGHT_LABELS: Record<(typeof WEIGHT_NAMES)[number], string> = {
  reach: "Reach weight",
  impact: "Impact weight",
  confidence: "Confidence weight",
  ease: "Ease weight",
};

/** Whether one weight on its own is not a number from 0 to 10 (only that field is marked). */
function weightBad(text: string | undefined): boolean {
  const v = Number(text);
  return text?.trim() === "" || Number.isNaN(v) || v < 0 || v > 10;
}

function weightsProblem(texts: Record<string, string>): string | null {
  const values = WEIGHT_NAMES.map((k) => Number(texts[k]));
  if (WEIGHT_NAMES.some((k) => texts[k]?.trim() === "") || values.some((v) => Number.isNaN(v))) {
    return "Enter a number for every weight.";
  }
  if (values.some((v) => v < 0 || v > 10)) return "Each weight is between 0 and 10.";
  if (values.every((v) => v === 0)) return "At least one weight must be above 0.";
  return null;
}

const allZero = (texts: Record<string, string>) =>
  WEIGHT_NAMES.every((k) => Number(texts[k]) === 0);

function ScoringForm({
  ws,
  scoring,
  onDone,
}: {
  ws: string;
  scoring: ScoringOut;
  onDone: (moves: Record<string, number>) => void;
}) {
  const id = useId();
  const save = useSetScoring(ws);
  const [framework, setFramework] = useState<ScoringFramework>(scoring.framework);
  const start = scoring.weights ?? DEFAULT_WEIGHTS;
  const [texts, setTexts] = useState<Record<string, string>>(() =>
    Object.fromEntries(WEIGHT_NAMES.map((k) => [k, String(start[k])])),
  );
  const [problem, setProblem] = useState<string | null>(null);
  const [usage, setUsage] = useState(scoring.usage_reach_metric_id ?? "");
  const metrics = useMetrics(ws);
  const hint = FRAMEWORKS.find((f) => f.value === framework)?.hint;
  const usageReach = { usage_reach_metric_id: usage || null };

  function submit(e: SubmitEvent<HTMLFormElement>) {
    e.preventDefault();
    if (framework !== "weighted") {
      save.mutate({ framework, ...usageReach }, { onSuccess: onDone });
      return;
    }
    const found = weightsProblem(texts);
    setProblem(found);
    if (found) return;
    const weights = Object.fromEntries(
      WEIGHT_NAMES.map((k) => [k, Number(texts[k])]),
    ) as unknown as ScoringWeights;
    save.mutate({ framework, weights, ...usageReach }, { onSuccess: onDone });
  }

  return (
    <form className="mt-4 space-y-4" onSubmit={submit} noValidate>
      <div className="max-w-sm space-y-1.5">
        <Label htmlFor={`${id}-framework`}>Framework</Label>
        <NativeSelect
          id={`${id}-framework`}
          value={framework}
          aria-describedby={`${id}-hint`}
          onChange={(e) => {
            setFramework(e.target.value as ScoringFramework);
            setProblem(null);
          }}
        >
          {FRAMEWORKS.map((f) => (
            <option key={f.value} value={f.value}>
              {f.label}
            </option>
          ))}
        </NativeSelect>
        <p id={`${id}-hint`} className="text-small text-ink-3">
          {hint}
        </p>
      </div>
      <div className="max-w-sm space-y-1.5">
        <Label htmlFor={`${id}-usage`}>Usage reach (optional)</Label>
        <NativeSelect
          id={`${id}-usage`}
          value={usage}
          aria-describedby={`${id}-usage-hint`}
          onChange={(e) => {
            setUsage(e.target.value);
          }}
        >
          <option value="">Off: Reach counts records (default)</option>
          {(metrics.data?.items ?? []).map((m) => (
            <option key={m.id} value={m.id}>
              Use linked {m.name}
            </option>
          ))}
        </NativeSelect>
        <p id={`${id}-usage-hint`} className="text-small text-ink-3">
          When on, an item linked to this metric takes its latest value as Reach. Items without a
          link keep counting records, a different unit, and say so.
        </p>
      </div>
      {framework === "weighted" && (
        <fieldset className="space-y-2">
          <legend className="text-small font-medium text-ink-2">
            Weights, 0 to 10. Reach is scored against the largest item, Ease from Effort.
          </legend>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {WEIGHT_NAMES.map((k) => (
              <div key={k} className="space-y-1.5">
                <Label htmlFor={`${id}-${k}`}>{WEIGHT_LABELS[k]}</Label>
                <Input
                  id={`${id}-${k}`}
                  type="number"
                  inputMode="decimal"
                  step="0.5"
                  min="0"
                  max="10"
                  value={texts[k]}
                  aria-invalid={
                    problem && (weightBad(texts[k]) || allZero(texts)) ? true : undefined
                  }
                  aria-describedby={problem ? `${id}-problem` : undefined}
                  onChange={(e) => {
                    setTexts((t) => ({ ...t, [k]: e.target.value }));
                  }}
                />
              </div>
            ))}
          </div>
          {problem && (
            <p id={`${id}-problem`} className="text-small text-destructive">
              {problem}
            </p>
          )}
        </fieldset>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save framework"}
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={save.isPending}
          onClick={() => {
            onDone({});
          }}
        >
          Cancel
        </Button>
      </div>
      {save.isError && <ErrorAlert error={save.error} title="The framework was not saved" />}
    </form>
  );
}

/** The workspace's prioritisation framework; Owners change it (IMP-72). */
export function ScoringPanel({
  ws,
  scoring,
  canChange,
  onMoved,
}: {
  ws: string;
  scoring: ScoringOut;
  canChange: boolean;
  onMoved: (moves: Record<string, number>) => void;
}) {
  const [editing, setEditing] = useState(false);
  return (
    <section aria-labelledby="scoring-heading" className="rounded-xl border bg-card px-5 py-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2 id="scoring-heading" className="text-body font-semibold">
            Scoring framework: {scoring.name}
          </h2>
          <p className="text-small text-ink-2">{scoring.formula}</p>
          {scoring.usage_reach_metric_name && (
            <p className="text-small font-medium text-ink-2">
              Usage reach on: linked items take their latest {scoring.usage_reach_metric_name} as
              Reach; the others count records.
            </p>
          )}
          {scoring.weights && (
            <p className="text-small text-ink-3">
              Weights: reach {scoring.weights.reach}, impact {scoring.weights.impact}, confidence{" "}
              {scoring.weights.confidence}, ease {scoring.weights.ease}
            </p>
          )}
          <p className="text-caption text-ink-3">
            {scoring.changed_at
              ? `Chosen ${formatDay(scoring.changed_at)} by an Owner.`
              : "The default until an Owner chooses another."}
            {!canChange && " Owners can change the framework."}
          </p>
        </div>
        {canChange && !editing && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setEditing(true);
            }}
          >
            Change framework
          </Button>
        )}
      </div>
      {canChange && editing && (
        <ScoringForm
          ws={ws}
          scoring={scoring}
          onDone={(moves) => {
            setEditing(false);
            onMoved(moves);
          }}
        />
      )}
    </section>
  );
}
