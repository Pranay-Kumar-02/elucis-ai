import { Copy } from "lucide-react";
import { useState } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDay } from "@/features/imports/labels";
import { useInvitations, useRevokeInvitation } from "@/features/workspaces/queries";
import { roleLabels } from "@/features/workspaces/roles";
import type { InvitationCreatedOut, InvitationOut } from "@/lib/api/types";

function inviteLink(token: string): string {
  // The token rides in the fragment, which browsers never send to a server or its logs.
  return `${window.location.origin}/invite#${token}`;
}

/** The link of a new invitation: shown once, since only a hash of it is kept. */
export function NewInviteLink({ created }: { created: InvitationCreatedOut }) {
  const [copied, setCopied] = useState(false);
  const link = inviteLink(created.token);
  return (
    <div role="status" className="space-y-2 rounded-lg border border-lagoon/30 bg-lagoon/5 p-4">
      <p className="text-small text-ink">
        Invitation for <span className="font-medium">{created.invitation.email}</span> as{" "}
        {roleLabels[created.invitation.role]}. Send them this link; it works once, until{" "}
        {formatDay(created.invitation.expires_at)}, and is shown only now.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <code
          aria-label="Invitation link"
          className="min-w-0 flex-1 truncate rounded bg-card px-2 py-1.5 text-caption"
        >
          {link}
        </code>
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            void navigator.clipboard.writeText(link).then(() => {
              setCopied(true);
            });
          }}
        >
          <Copy aria-hidden />
          {copied ? "Copied" : "Copy link"}
        </Button>
      </div>
    </div>
  );
}

function Row({ workspaceId, item }: { workspaceId: string; item: InvitationOut }) {
  const revoke = useRevokeInvitation(workspaceId);
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3">
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{item.email}</p>
        <p className="text-small text-ink-3">
          {roleLabels[item.role]} · invited {formatDay(item.created_at)} ·{" "}
          {item.expired ? "expired" : `expires ${formatDay(item.expires_at)}`}
        </p>
        {revoke.isError && <ErrorAlert error={revoke.error} title="Not revoked" />}
      </div>
      {item.expired && <Badge variant="secondary">Expired</Badge>}
      <Button
        variant="ghost"
        size="sm"
        className="text-destructive hover:bg-destructive/10 hover:text-destructive"
        aria-label={`Revoke the invitation for ${item.email}`}
        disabled={revoke.isPending}
        onClick={() => {
          revoke.mutate(item.id);
        }}
      >
        {revoke.isPending ? "Revoking…" : "Revoke"}
      </Button>
    </li>
  );
}

/** Open invitations, for Owners (IMP-84). Hidden when there are none. */
export function InvitationsCard({ workspaceId }: { workspaceId: string }) {
  const list = useInvitations(workspaceId);
  if (list.isPending) return <Skeleton className="h-24 w-full" aria-label="Loading invitations" />;
  if (list.isError) {
    return <ErrorAlert error={list.error} title="Could not load the invitations" />;
  }
  if (list.data.length === 0) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Open invitations</CardTitle>
        <CardDescription>
          Each link adds the account with that email once. Revoke a link you no longer want used.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ul aria-label="Open invitations" className="divide-y">
          {list.data.map((item) => (
            <Row key={item.id} workspaceId={workspaceId} item={item} />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
