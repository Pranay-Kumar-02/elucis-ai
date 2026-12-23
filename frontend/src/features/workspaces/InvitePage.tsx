import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { meKey, useMe } from "@/features/auth/queries";
import { formatDay } from "@/features/imports/labels";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { roleDescriptions, roleLabels } from "@/features/workspaces/roles";
import { api } from "@/lib/api/endpoints";

/**
 * An invitation link (IMP-84): `/invite#<token>`. The token stays in the fragment, so it is
 * never sent to a server as part of an address; the page posts it to the API instead.
 */
export function InvitePage() {
  const location = useLocation();
  const token = location.hash.replace(/^#/, "");
  const me = useMe();
  const client = useQueryClient();
  const navigate = useNavigate();
  const { select } = useActiveWorkspace();
  const preview = useQuery({
    queryKey: ["invitation", token],
    queryFn: () => api.previewInvitation(token),
    enabled: token.length > 0,
    retry: false,
  });
  const accept = useMutation({
    mutationFn: () => api.acceptInvitation(token),
    onSuccess: async (membership) => {
      await client.invalidateQueries({ queryKey: meKey });
      select(membership.workspace_id);
      void navigate("/", { replace: true });
    },
  });

  const header = <PageHeader title="Invitation" />;
  if (!token) {
    return (
      <>
        {header}
        <ErrorAlert
          error={new Error("This address has no invitation in it.")}
          title="The invitation link is incomplete"
          hint="Ask the Owner who invited you for the full link."
        />
      </>
    );
  }
  if (preview.isPending) {
    return (
      <>
        {header}
        <Skeleton className="h-40 w-full max-w-xl" aria-label="Loading the invitation" />
      </>
    );
  }
  if (preview.isError) {
    return (
      <>
        {header}
        <ErrorAlert error={preview.error} title="This invitation cannot be used" />
      </>
    );
  }
  const inv = preview.data;
  return (
    <>
      {header}
      <Card className="max-w-xl">
        <CardHeader>
          <CardTitle>Join {inv.workspace_name}</CardTitle>
          <CardDescription>
            {inv.invited_by ?? "An Owner"} invited you as {roleLabels[inv.role]}:{" "}
            {roleDescriptions[inv.role].toLowerCase()}. The link works until{" "}
            {formatDay(inv.expires_at)}.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {inv.email_matches ? (
            <Button
              disabled={accept.isPending}
              onClick={() => {
                accept.mutate();
              }}
            >
              {accept.isPending ? "Joining…" : `Join as ${roleLabels[inv.role]}`}
            </Button>
          ) : (
            <p className="text-small text-ink-2" role="status">
              This invitation is for {inv.email}, and you are signed in as {me.data?.user.email}.
              Sign out and sign in or register with {inv.email} to accept it.
            </p>
          )}
          {accept.isError && <ErrorAlert error={accept.error} title="Could not join" />}
        </CardContent>
      </Card>
    </>
  );
}
