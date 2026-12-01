import type { GroupStatsOut } from "@/lib/api/types";

/** Rank by known customers (reach), then by records (CR-18: unknown identities are not customers). */
export function byReach<T extends GroupStatsOut>(items: T[]): T[] {
  return [...items].sort(
    (a, b) => b.known_customers - a.known_customers || b.record_count - a.record_count,
  );
}

/** Reach: known customers when the data has identities, otherwise records (never invented). */
export const reach = (g: GroupStatsOut, identities: boolean) =>
  identities ? g.known_customers : g.record_count;
