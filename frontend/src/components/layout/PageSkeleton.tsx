import { Skeleton } from "@/components/ui/skeleton";

/** Shown inside the shell while a page's code loads: a page title, its intro and a panel. */
export function PageSkeleton() {
  return (
    <div className="space-y-8" aria-label="Loading the page" aria-busy="true">
      <div className="max-w-2xl space-y-3">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-5 w-full" />
      </div>
      <Skeleton className="h-[124px] w-full rounded-xl" />
      <Skeleton className="h-72 w-full rounded-xl" />
    </div>
  );
}

/** Shown while a public page's code loads: the rail panel and the form column, empty. */
export function AuthSkeleton() {
  return (
    <div
      className="grid min-h-svh lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]"
      aria-label="Loading the page"
      aria-busy="true"
    >
      <div className="hidden bg-rail lg:block dark:bg-mist" />
      <div className="flex justify-center bg-mist px-6 pt-[18vh]">
        <div className="w-full max-w-sm space-y-4">
          <Skeleton className="h-10 w-56" />
          <Skeleton className="h-[46px] w-full" />
          <Skeleton className="h-[46px] w-full" />
          <Skeleton className="h-12 w-full" />
        </div>
      </div>
    </div>
  );
}
