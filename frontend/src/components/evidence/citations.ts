/** Evidence markers such as [E3] in generated text, and the source names shown with quotes. */
export const MARKER = /(\[E\d{1,3}\])/;
export const sourceNoun: Record<string, string> = {
  review: "Customer review",
  ticket: "Support ticket",
  feature_request: "Feature request",
  transcript: "Call note",
};
