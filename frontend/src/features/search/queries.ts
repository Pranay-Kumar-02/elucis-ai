import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/endpoints";

export const searchKeys = {
  results: (ws: string, q: string) => ["search", ws, q] as const,
};

/** Global search (IMP-88); runs only for a query with a letter or digit. */
export function useSearch(ws: string | undefined, q: string) {
  const query = q.trim();
  return useQuery({
    queryKey: searchKeys.results(ws ?? "none", query),
    queryFn: ({ signal }) => api.search(ws ?? "", query, signal),
    enabled: Boolean(ws) && /[\p{L}\p{N}]/u.test(query),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
}
