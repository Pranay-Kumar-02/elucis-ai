import { Check, Minus } from "lucide-react";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { usePermissions } from "@/features/workspaces/queries";
import { roleLabels } from "@/features/workspaces/roles";
import type { Role } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const RANK: Record<Role, number> = { viewer: 1, editor: 2, owner: 3 };

/**
 * What each role may do (IMP-84). The rows come from the API, which reads them from the
 * routes' own role checks, so this is the matrix the server enforces.
 */
export function PermissionMatrix({ workspaceId }: { workspaceId: string }) {
  const matrix = usePermissions(workspaceId);
  return (
    <Card>
      <CardHeader>
        <CardTitle>What each role can do</CardTitle>
        <CardDescription>
          Enforced by the server on every request; your role is highlighted.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {matrix.isPending && <Skeleton className="h-48 w-full" aria-label="Loading permissions" />}
        {matrix.isError && (
          <ErrorAlert
            error={matrix.error}
            title="Could not load the permissions"
            onRetry={() => void matrix.refetch()}
          />
        )}
        {matrix.data && (
          <div className="overflow-x-auto">
            <Table aria-label="Permissions by role">
              <TableHeader>
                <TableRow>
                  <TableHead>Action</TableHead>
                  {matrix.data.roles.map((role) => (
                    <TableHead
                      key={role}
                      scope="col"
                      className={cn(
                        "w-24 text-center",
                        role === matrix.data.your_role && "bg-accent/10 text-ink",
                      )}
                    >
                      {roleLabels[role]}
                      {role === matrix.data.your_role && <span className="sr-only"> (you)</span>}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {matrix.data.rows.map((row) => (
                  <TableRow key={`${row.area}-${row.min_role}`}>
                    {/* a row header: scope belongs on <th>, styled like the other cells */}
                    <th scope="row" className="p-2 text-left align-top font-medium">
                      {row.label}
                    </th>
                    {matrix.data.roles.map((role) => {
                      const allowed = RANK[role] >= RANK[row.min_role];
                      return (
                        <TableCell
                          key={role}
                          className={cn(
                            "text-center",
                            role === matrix.data.your_role && "bg-accent/10",
                          )}
                        >
                          {allowed ? (
                            <>
                              <Check className="mx-auto size-4 text-success" aria-hidden />
                              <span className="sr-only">Allowed</span>
                            </>
                          ) : (
                            <>
                              <Minus className="mx-auto size-4 text-ink-3" aria-hidden />
                              <span className="sr-only">Not allowed</span>
                            </>
                          )}
                        </TableCell>
                      );
                    })}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
