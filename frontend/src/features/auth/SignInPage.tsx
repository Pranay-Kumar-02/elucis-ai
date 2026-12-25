import { useId, useRef, useState, type SubmitEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";

import { ErrorAlert } from "@/components/layout/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { product } from "@/config/product";
import { AuthLayout } from "@/features/auth/AuthLayout";
import { retryAfterMinutes, safeNext, useMe, useSignIn } from "@/features/auth/queries";
import { emailProblem } from "@/features/auth/validation";

export function SignInPage() {
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const navigate = useNavigate();
  const me = useMe();
  const signIn = useSignIn();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // Fields are checked when the form is submitted, so the button is always ready to press.
  const [checked, setChecked] = useState(false);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const id = useId();

  if (me.isSuccess) return <Navigate to={next} replace />;

  const emailIssue = checked ? emailProblem(email) : null;
  const passwordIssue = checked && !password ? "Enter your password." : null;
  const onSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setChecked(true);
    if (emailProblem(email)) {
      emailRef.current?.focus();
      return;
    }
    if (!password) {
      passwordRef.current?.focus();
      return;
    }
    signIn.mutate({ email, password }, { onSuccess: () => void navigate(next, { replace: true }) });
  };
  const minutes = retryAfterMinutes(signIn.error);

  return (
    <AuthLayout
      heading={`Sign in to ${product.shortName}`}
      documentTitle="Sign in"
      description="Your workspaces are where you left them."
    >
      <form className="space-y-4" onSubmit={onSubmit} noValidate>
        {signIn.isError &&
          (minutes ? (
            <ErrorAlert
              error={signIn.error}
              title="Too many attempts"
              hint={`Sign-in is paused for ${minutes} minute${minutes === 1 ? "" : "s"} to protect this account.`}
            />
          ) : (
            <ErrorAlert error={signIn.error} title="Sign-in failed" />
          ))}
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-email`}>Email</Label>
          <Input
            ref={emailRef}
            id={`${id}-email`}
            type="email"
            autoComplete="email"
            required
            aria-invalid={Boolean(emailIssue) || undefined}
            aria-describedby={emailIssue ? `${id}-email-issue` : undefined}
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
            }}
          />
          {emailIssue && (
            <p id={`${id}-email-issue`} className="text-small text-destructive">
              {emailIssue}
            </p>
          )}
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-password`}>Password</Label>
          <Input
            ref={passwordRef}
            id={`${id}-password`}
            type="password"
            autoComplete="current-password"
            required
            aria-invalid={Boolean(passwordIssue) || undefined}
            aria-describedby={passwordIssue ? `${id}-password-issue` : undefined}
            value={password}
            onChange={(e) => {
              setPassword(e.target.value);
            }}
          />
          {passwordIssue && (
            <p id={`${id}-password-issue`} className="text-small text-destructive">
              {passwordIssue}
            </p>
          )}
        </div>
        <Button
          type="submit"
          variant="accent"
          size="lg"
          className="w-full rounded-full"
          disabled={signIn.isPending}
        >
          {signIn.isPending ? "Signing in…" : "Sign in"}
        </Button>
        <p className="text-center text-small text-muted-foreground">
          New here?{" "}
          <Link
            to={`/register${next === "/" ? "" : `?next=${encodeURIComponent(next)}`}`}
            className="font-medium text-accent-text hover:underline"
          >
            Create an account
          </Link>
        </p>
      </form>
    </AuthLayout>
  );
}
