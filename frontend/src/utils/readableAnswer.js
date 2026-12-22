const LIST_OR_HEADING = /^\s*(?:[-*•+]|\d+[.)]|#{1,6}|\|)\s?/m
// A sentence ends at . ! or ? before a capital letter, but not after "TS." or "Q." style abbreviations.
const SENTENCE_END = /(?<=[^\s.]{3}[.!?])\s+(?=[\p{Lu}])/u

/**
 * Turn one long paragraph of instructions into a short list, one step per line.
 * The words stay exactly the same; answers that already have structure are left alone.
 */
export function readableAnswer(text) {
  const source = String(text || '')
  if (LIST_OR_HEADING.test(source)) return source
  return source.split(/\n{2,}/).map(paragraph => {
    if (paragraph.length < 220 || paragraph.includes('\n')) return paragraph
    const sentences = paragraph.split(SENTENCE_END).filter(Boolean)
    return sentences.length < 3 ? paragraph : sentences.map(sentence => `- ${sentence.trim()}`).join('\n')
  }).join('\n\n')
}
