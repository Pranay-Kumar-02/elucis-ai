/** A light check before the server's own: something@something, no spaces. */
export const looksLikeEmail = (value: string) => /^[^\s@]+@[^\s@]+$/.test(value.trim());

export function emailProblem(value: string): string | null {
  if (!value.trim()) return "Enter your email address.";
  return looksLikeEmail(value) ? null : "Enter an email address like name@company.com.";
}
