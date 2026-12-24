/** Places in the text of a document. */

/** Python counts characters; JavaScript counts some, such as emoji, twice. */
export function converter(text) {
  const units = [0];
  for (const ch of text) units.push(units[units.length - 1] + ch.length);
  if (units.length === text.length + 1) return { toJs: (i) => i, toPython: (i) => i };
  return { toJs: (i) => units[i], toPython: (i) => units.indexOf(i) };
}

/** Leave out what is not part of a value: punctuation after it, and the # of "#5307". */
export function trimmed(text, start, end) {
  while (end > start && /[,.;:]/.test(text[end - 1])) end -= 1;
  if (/#\d/.test(text.slice(start, start + 2))) start += 1;
  return [start, end];
}

/** Grow a selection to whole words, so a slip of the mouse does not cut a number short. */
export function wholeWords(text, start, end) {
  while (start < end && /\s/.test(text[start])) start += 1;
  while (end > start && /\s/.test(text[end - 1])) end -= 1;
  while (start > 0 && start < end && /[^\s:]/.test(text[start - 1]) && text[start] !== ':') start -= 1;
  while (end < text.length && end > start && /\S/.test(text[end])) end += 1;
  return trimmed(text, start, end);
}

/**
 * Where a value is written in a text, however widely it is spaced:
 * [{value, position, start, end, line}], the position as Python counts it.
 */
export function occurrences(text, value) {
  const words = value.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+');
  if (!words) return [];
  const pattern = new RegExp(`(?<![\\p{L}\\p{N}]|\\p{N}[.,])${words}(?![\\p{L}\\p{N}]|[.,]\\p{N})`, 'giu');
  const { toPython } = converter(text);
  return [...text.matchAll(pattern)].map((match) => {
    const [start, end] = wholeWords(text, match.index, match.index + match[0].length);
    const from = text.lastIndexOf('\n', start) + 1;
    const to = text.indexOf('\n', start);
    const line = text.slice(from, to < 0 ? text.length : to).trim().replace(/\s+/g, ' ');
    return { value: text.slice(start, end), position: toPython(start), start, end, line };
  });
}
