import { useId, useState, type SubmitEvent } from "react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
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
import { useMe } from "@/features/auth/queries";
import { useActiveWorkspace } from "@/features/workspaces/active";
import { NoWorkspace } from "@/features/workspaces/NoWorkspace";
import { InvitationsCard, NewInviteLink } from "@/features/workspaces/Invitations";
import { PermissionMatrix } from "@/features/workspaces/PermissionMatrix";
import {
  useAddMember,
  useChangeRole,
  useCreateInvitation,
  useMembers,
  useRemoveMember,
  useSetMemberActive,
} from "@/features/workspaces/queries";
import { ApiError } from "@/lib/api/client";
import { ROLES, roleDescriptions, roleLabels } from "@/features/workspaces/roles";
import { SettingsTabs } from "@/features/workspaces/SettingsTabs";
import type { MemberOut, Role } from "@/lib/api/types";

function AddMemberForm({ workspaceId }: { workspaceId: string }) {
  const add = useAddMember(workspaceId);
  const invite = useCreateInvitation(workspaceId);
  const [email, setEmail] = useState("");
  // No account has this email (API-11 404): offer an invitation link instead (IMP-84).
  const noAccount = add.error instanceof ApiError && add.error.status === 404;
  const [role, setRole] = useState<Role>("viewer"); // SEC-21: new members are Viewers
  const id = useId();

  const onSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    invite.reset();
    add.mutate(
      { email: email.trim(), role },
      {
        onSuccess: () => {
          setEmail("");
          setRole("viewer");
        },
      },
    );
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Add a member</CardTitle>
        <CardDescription>
          Someone with an account is added at once; anyone else gets an invitation link.{" "}
          {roleDescriptions[role]}.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form className="flex flex-wrap items-end gap-3" onSubmit={onSubmit}>
          <div className="min-w-[16rem] flex-1 space-y-1.5">
            <Label htmlFor={`${id}-email`}>Email</Label>
            <Input
              id={`${id}-email`}
              type="email"
              required
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
              }}
            />
          </div>
          <div className="w-40 space-y-1.5">
            <Label htmlFor={`${id}-role`}>Role</Label>
            <NativeSelect
              id={`${id}-role`}
              value={role}
              onChange={(e) => {
                setRole(e.target.value as Role);
              }}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {roleLabels[r]}
                </option>
              ))}
            </NativeSelect>
          </div>
          <Button type="submit" disabled={add.isPending || !email.trim()}>
            {add.isPending ? "Adding…" : "Add member"}
          </Button>
        </form>
        {add.isError && !noAccount && (
          <div className="mt-4">
            <ErrorAlert error={add.error} title="The member was not added" />
          </div>
        )}
        {noAccount && !invite.data && (
          <div className="mt-4 flex flex-wrap items-center gap-3 rounded-lg border px-4 py-3">
            <p className="flex-1 text-small text-ink-2">
              No account uses {email.trim() || "this email"} yet. Create an invitation link and send
              it to them; it adds them as {roleLabels[role]} when they join with this email.
            </p>
            <Button
              variant="outline"
              disabled={invite.isPending}
              onClick={() => {
                invite.mutate({ email: email.trim(), role });
              }}
            >
              {invite.isPending ? "Creating…" : "Create invitation link"}
            </Button>
          </div>
        )}
        {invite.isError && (
          <div className="mt-4">
            <ErrorAlert error={invite.error} title="The invitation was not created" />
          </div>
        )}
        {invite.data && (
          <div className="mt-4">
            <NewInviteLink created={invite.data} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function MemberRow({
  member,
  workspaceId,
  manage,
  isSelf,
}: {
  member: MemberOut;
  workspaceId: string;
  manage: boolean;
  isSelf: boolean;
}) {
  const change = useChangeRole(workspaceId);
  const remove = useRemoveMember(workspaceId);
  const access = useSetMemberActive(workspaceId);
  const [confirming, setConfirming] = useState(false);
  const error = change.error ?? remove.error ?? access.error;
  const name = member.display_name ?? member.email;

  return (
    <TableRow>
      <TableCell>
        <p className="font-medium">
          {member.display_name ?? member.email}
          {isSelf && <span className="ml-2 text-caption text-muted-foreground">(you)</span>}
          {!member.active && (
            <Badge variant="secondary" className="ml-2">
              Deactivated
            </Badge>
          )}
        </p>
        {member.display_name && <p className="text-small text-muted-foreground">{member.email}</p>}
        {error && (
          <div className="mt-2">
            <ErrorAlert error={error} title="Change not saved" />
          </div>
        )}
      </TableCell>
      <TableCell className="w-44 min-w-32">
        {manage ? (
          <NativeSelect
            aria-label={`Role of ${member.email}`}
            value={member.role}
            disabled={change.isPending}
            onChange={(e) => {
              change.mutate({ userId: member.user_id, role: e.target.value as Role });
            }}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {roleLabels[r]}
              </option>
            ))}
          </NativeSelect>
        ) : (
          roleLabels[member.role]
        )}
        {manage && (
          <p role="status" className="mt-1 text-caption text-success">
            {change.isSuccess ? `Saved: ${roleLabels[member.role]}` : ""}
          </p>
        )}
      </TableCell>
      {manage && (
        <TableCell className="w-64 text-right whitespace-nowrap">
          {!isSelf && (
            <Button
              variant="ghost"
              size="sm"
              aria-label={`${member.active ? "Deactivate" : "Reactivate"} ${name}`}
              disabled={access.isPending}
              onClick={() => {
                access.mutate({ userId: member.user_id, active: !member.active });
              }}
            >
              {member.active ? "Deactivate" : "Reactivate"}
            </Button>
          )}
          <Button
            variant={confirming ? "destructive" : "ghost"}
            size="sm"
            className={
              confirming
                ? undefined
                : "text-destructive hover:bg-destructive/10 hover:text-destructive"
            }
            disabled={remove.isPending}
            onClick={() => {
              if (!confirming) {
                setConfirming(true);
                return;
              }
              remove.mutate(member.user_id, {
                onSettled: () => {
                  setConfirming(false);
                },
              });
            }}
          >
            {confirming ? "Confirm removal" : "Remove"}
          </Button>
        </TableCell>
      )}
    </TableRow>
  );
}

export function MembersPage() {
  const { active } = useActiveWorkspace();
  const me = useMe();
  const members = useMembers(active?.workspace_id);
  const isOwner = active?.role === "owner";

  return (
    <div className="max-w-4xl">
      <PageHeader title="Settings" description="Workspace profile, members and system status." />
      <SettingsTabs />
      {!active && <NoWorkspace />}
      {active && (
        <div className="space-y-6">
          {isOwner && <AddMemberForm workspaceId={active.workspace_id} />}
          {isOwner && <InvitationsCard workspaceId={active.workspace_id} />}
          <Card>
            <CardHeader>
              <CardTitle>Members of {active.workspace_name}</CardTitle>
              {!isOwner && (
                <CardDescription>
                  Only Owners can add members or change roles. Your role: {roleLabels[active.role]}.
                </CardDescription>
              )}
            </CardHeader>
            <CardContent>
              {members.isPending && <Skeleton className="h-24 w-full" />}
              {members.isError && (
                <ErrorAlert error={members.error} title="Could not load members" />
              )}
              {members.data && (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Member</TableHead>
                      <TableHead>Role</TableHead>
                      {isOwner && <TableHead className="sr-only">Actions</TableHead>}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {members.data.items.map((m) => (
                      <MemberRow
                        key={m.user_id}
                        member={m}
                        workspaceId={active.workspace_id}
                        manage={isOwner}
                        isSelf={m.user_id === me.data?.user.id}
                      />
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
          <PermissionMatrix workspaceId={active.workspace_id} />
        </div>
      )}
    </div>
  );
}
