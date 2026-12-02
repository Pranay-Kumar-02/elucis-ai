import { Fragment } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { useSourceAdapters } from "@/features/sources/queries";

/** Plain-language descriptions; the API returns technical connector details. */
const descriptions: Record<string, string> = {
  file: "CSV, JSON, JSON Lines or text exports from any tool",
  google_play: "Reviews from your Play Console",
  app_store: "Reviews from App Store Connect",
  zendesk: "Support tickets and conversations",
  mixpanel: "Product usage events",
  amplitude: "Product usage events",
  ms_graph_transcripts: "Customer call transcripts",
};

/** Data sources: file import works today; connectors are planned and say so, in one line. */
export function SourceList() {
  const { data, isPending, isError } = useSourceAdapters();
  if (isPending) return <Skeleton className="h-5 w-96" />;
  if (isError) return null;
  const planned = data.filter((s) => s.status !== "implemented");
  if (planned.length === 0) return null;
  return (
    <section aria-labelledby="sources-heading" className="text-small text-muted-foreground">
      <h2 id="sources-heading" className="sr-only">
        Sources
      </h2>
      <p>
        <span className="font-medium text-foreground">Connectors coming next:</span>{" "}
        {planned.map((s, i) => (
          <Fragment key={s.kind}>
            <span title={descriptions[s.kind]}>{s.label}</span>
            {i < planned.length - 1 ? ", " : "."}
          </Fragment>
        ))}{" "}
        Until then, export from the tool and upload the file here.
      </p>
    </section>
  );
}
