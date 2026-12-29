import { isRouteErrorResponse, Link, useRouteError } from "react-router";

import { Button } from "@/components/ui/button";

export function RouteError() {
  const error = useRouteError();
  const detail = isRouteErrorResponse(error) ? `${error.status} ${error.statusText}` : null;
  return (
    <div role="alert" className="mx-auto max-w-md px-4 py-20 text-center">
      <h1 className="heading-gradient text-title font-semibold tracking-[-0.015em]">
        This page couldn't be displayed
      </h1>
      <p className="mt-2 text-ink-2">
        Reload the page. If it happens again, note the time and what you clicked.
      </p>
      {detail && <p className="mt-2 text-small text-ink-3">{detail}</p>}
      <Button asChild variant="outline" className="mt-6">
        <Link to="/">Go to dashboard</Link>
      </Button>
    </div>
  );
}
