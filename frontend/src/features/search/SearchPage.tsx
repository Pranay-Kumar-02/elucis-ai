import { FileText, Search } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";

import { PainBadge } from "@/components/evidence/Chips";
import { withHighlight } from "@/components/evidence/highlight";
import { EmptyState } from "@/components/layout/EmptyState";
import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Panel, PanelHeader } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/features/documents/PrdsPage";
import { formatDay } from "@/features/imports/labels";
import { RecordDrawer } from "@/features/insights/RecordDrawer";
import { useSearch } from "@/features/search/queries";
import { sourceTypes } from "@/features/sources/fields";
import { useActiveWorkspace } from "@/features/workspaces/active";
import type { DocStatus, SearchNameHit, SearchOut, SearchRecordHit } from "@/lib/api/types";

const DEBOUNCE_MS = 300;
const sourceLabel = (v: string) => sourceTypes.find((t) => t.value === v)?.label ?? v;

function NameRow({ hit, to, kind }: { hit: SearchNameHit; to: string; kind: string }) {
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-6 py-3">
      <span className="min-w-0 flex-1 basis-56">
        <Link
          to={to}
          className="font-medium text-ink underline-offset-4 hover:text-lagoon hover:underline"
        >
          {hit.title}
        </Link>
        {hit.matched_in === "details" && (
          <span className="ml-2 text-caption text-ink-3">
            matched in its{" "}
            {kind === "theme" ? "description" : kind === "request" ? "asks" : "source"}
          </span>
        )}
        {hit.match === "close" && (
          <span className="ml-2 text-caption text-ink-3">near spelling</span>
        )}
      </span>
      {hit.pain_point && <PainBadge />}
      {hit.status && <StatusChip status={hit.status as DocStatus} />}
      {hit.records !== null && (
        <span className="text-small text-ink-3 tabular-nums">
          {hit.records.toLocaleString()} records
        </span>
      )}
    </li>
  );
}

function NameSection({
  title,
  hits,
  link,
  kind,
}: {
  title: string;
  hits: SearchNameHit[];
  link: (id: string) => string;
  kind: string;
}) {
  if (hits.length === 0) return null;
  const id = `search-${kind}-heading`;
  return (
    <Panel aria-labelledby={id}>
      <PanelHeader id={id} title={title} />
      <ul className="divide-y">
        {hits.map((h) => (
          <NameRow key={h.id} hit={h} to={link(h.id)} kind={kind} />
        ))}
      </ul>
    </Panel>
  );
}

function RecordRow({
  hit,
  terms,
  onOpen,
}: {
  hit: SearchRecordHit;
  terms: string[];
  onOpen: (id: string) => void;
}) {
  const term = terms.find((t) => hit.snippet.toLowerCase().includes(t));
  return (
    <li className="space-y-2 px-6 py-4">
      <p className="font-serif text-voice-sm text-ink-2 [&_mark]:rounded-sm [&_mark]:bg-evidence-soft [&_mark]:px-0.5 [&_mark]:text-ink">
        {withHighlight(hit.snippet, term)}
      </p>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-small text-ink-3">
        <span>{sourceLabel(hit.source_type)}</span>
        <span>{hit.occurred_at ? formatDay(hit.occurred_at) : "No date"}</span>
        {hit.theme && (
          <Link
            to={`/themes?theme=${hit.theme.id}`}
            className="text-lagoon underline-offset-4 hover:underline"
          >
            {hit.theme.name}
          </Link>
        )}
        <Button
          size="sm"
          variant="ghost"
          className="ml-auto"
          onClick={() => {
            onOpen(hit.id);
          }}
        >
          Open record
        </Button>
      </div>
    </li>
  );
}

function Results({ data, onOpen }: { data: SearchOut; onOpen: (id: string) => void }) {
  const terms = (data.corrected ?? data.query).toLowerCase().split(/\s+/).filter(Boolean);
  const names = data.themes.length + data.requests.length + data.prds.length;
  if (names === 0 && data.records_total === 0) {
    return (
      <EmptyState
        icon={Search}
        title={`Nothing matches “${data.query}”`}
        description="Try fewer words, or another word for the same thing. Search reads themes, request groups, PRDs and the masked text of analysable records."
      />
    );
  }
  let note: ReactNode = null;
  if (data.corrected) {
    note = (
      <p className="border-b px-6 py-3 text-small text-ink-2">
        Searched records for <strong className="font-medium text-ink">“{data.corrected}”</strong>,
        the closest words in this workspace’s feedback.
      </p>
    );
  }
  return (
    <div className="space-y-6">
      <NameSection
        title="Themes"
        kind="theme"
        hits={data.themes}
        link={(id) => `/themes?theme=${id}`}
      />
      <NameSection
        title="Request groups"
        kind="request"
        hits={data.requests}
        link={(id) => `/requests?group=${id}`}
      />
      <NameSection title="PRDs" kind="prd" hits={data.prds} link={(id) => `/prds/${id}`} />
      <Panel aria-labelledby="search-records-heading">
        <PanelHeader
          id="search-records-heading"
          title="Records"
          description={
            data.records_total > data.records.length
              ? `${data.records_total.toLocaleString()} match; the ${data.records.length.toLocaleString()} newest are shown.`
              : `${data.records_total.toLocaleString()} ${data.records_total === 1 ? "matches" : "match"}.`
          }
        />
        {note}
        {data.records.length === 0 ? (
          <p className="px-6 py-5 text-small text-ink-3">No record holds every word.</p>
        ) : (
          <ul className="divide-y" aria-label="Matching records">
            {data.records.map((r) => (
              <RecordRow key={r.id} hit={r} terms={terms} onOpen={onOpen} />
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

/**
 * Global search (IMP-88): themes, request groups, PRDs and records of the active workspace,
 * with near spellings. The query lives in the URL (`/search?q=`), so a search can be shared
 * and the back button works.
 */
export function SearchPage() {
  const { active } = useActiveWorkspace();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [text, setText] = useState(q);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const ws = active?.workspace_id;
  const search = useSearch(ws, q);

  // A new search from the header or the back button replaces what is typed (adjusted while
  // rendering, not in an effect); the URL catching up with the typing changes nothing.
  const [seen, setSeen] = useState(q);
  if (q !== seen) {
    setSeen(q);
    if (q !== text.trim()) setText(q);
  }

  useEffect(() => {
    if (text.trim() === q.trim()) return;
    const timer = setTimeout(() => {
      setParams(text.trim() ? { q: text.trim() } : {}, { replace: true });
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text, q, setParams]);

  const hasQuery = /[\p{L}\p{N}]/u.test(q);

  return (
    <>
      {ws && (
        <RecordDrawer
          ws={ws}
          recordId={openRecord}
          onClose={() => {
            setOpenRecord(null);
          }}
        />
      )}
      <PageHeader
        title="Search"
        description={
          active
            ? `Themes, request groups, PRDs and records in ${active.workspace_name}. Near spellings count.`
            : "Choose a workspace to search."
        }
      />
      <form
        role="search"
        className="mb-6"
        onSubmit={(e) => {
          e.preventDefault();
          setParams(text.trim() ? { q: text.trim() } : {}, { replace: true });
        }}
      >
        <label htmlFor="search-page-input" className="sr-only">
          Search this workspace
        </label>
        <div className="relative max-w-2xl">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3"
            aria-hidden
          />
          <Input
            id="search-page-input"
            type="search"
            value={text}
            maxLength={200}
            autoFocus
            placeholder="Search, e.g. checkout freezes"
            className="pl-9"
            onChange={(e) => {
              setText(e.target.value);
            }}
          />
        </div>
      </form>
      <div aria-live="polite" aria-busy={search.isFetching}>
        {!hasQuery && (
          <EmptyState
            icon={FileText}
            title="Find anything in this workspace"
            description="Type a word or two. Misspellings are fine: “pasword” finds “password”."
          />
        )}
        {hasQuery && search.isPending && (
          <div className="space-y-4" aria-label="Searching">
            <Skeleton className="h-24 w-full rounded-xl" />
            <Skeleton className="h-48 w-full rounded-xl" />
          </div>
        )}
        {hasQuery && search.isError && (
          <ErrorAlert
            error={search.error}
            title="The search didn’t finish"
            onRetry={() => void search.refetch()}
          />
        )}
        {hasQuery && search.data && <Results data={search.data} onOpen={setOpenRecord} />}
      </div>
    </>
  );
}
