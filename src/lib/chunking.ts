// Mirrors sidecar/kitten_sidecar/chunking.py's split_sentences — used client-side purely for
// the chunk-preview strip (plan.md section 7: "shows where sentence splits land before
// committing to a long render"). Not the source of truth for how the sidecar actually chunks;
// if the two drift cosmetically the preview is still useful, just not byte-exact.
const SENTENCE_BOUNDARY = /(?<=[.!?])\s+/;

export function splitSentences(text: string): string[] {
  const stripped = text.trim();
  if (!stripped) return [];
  const sentences = stripped
    .split(SENTENCE_BOUNDARY)
    .map((s) => s.trim())
    .filter(Boolean);
  return sentences.length ? sentences : [stripped];
}
