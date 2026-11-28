import { LogOut } from "lucide-react";
import { useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { useMe, useSignOut } from "@/features/auth/queries";

/** The signed-in user and sign-out (FR-AUTH-03: the session ends immediately). */
export function UserMenu() {
  const me = useMe();
  const signOut = useSignOut();
  const navigate = useNavigate();
  const user = me.data?.user;
  if (!user) return null;
  const name = user.display_name ?? user.email;
  const initials =
    name
      .split(/[\s@.]+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase())
      .join("") || "?";
  return (
    <div className="ml-1 flex items-center gap-1 border-l pl-3">
      <span
        aria-hidden
        className="flex size-7 items-center justify-center rounded-full bg-accent text-caption font-semibold text-accent-foreground"
      >
        {initials}
      </span>
      <span className="hidden max-w-[12rem] truncate text-small font-medium lg:inline">{name}</span>
      <Button
        variant="ghost"
        size="icon"
        aria-label="Sign out"
        title="Sign out"
        disabled={signOut.isPending}
        onClick={() => {
          signOut.mutate(undefined, {
            onSettled: () => void navigate("/sign-in", { replace: true }),
          });
        }}
      >
        <LogOut />
      </Button>
    </div>
  );
}
