/**
 * The patterns of a field, as the edit dialog shows them.
 *
 * Only patterns made of words are shown, one box for each layout that has some.
 * Column rules, which know a value by its place on the page, are kept as they
 * are. A box that was not touched leaves its patterns exactly as they were.
 */

import { el } from './dom.js';
import { several } from './layouts.js';

const words = (pattern) => pattern.type !== 'column';
const lines = (text) => text.split('\n').map((s) => s.trim()).filter(Boolean);

export function patternEditor(state, field, onInput) {
  const patterns = field.regex_patterns;
  const of = (layout) => patterns.filter((p) => (p.layout ?? null) === layout);
  const layouts = [null, ...state.layouts.map((one) => one.id)];
  const withWords = layouts.filter((layout) => of(layout).some(words));
  const shown = withWords.length ? withWords : [null];
  // With several layouts, a pattern typed for all of them needs somewhere to go
  if (several(state) && !shown.includes(null)) shown.unshift(null);
  const titled = several(state);
  const nameOf = (layout) => state.layouts.find((one) => one.id === layout)?.name ?? 'Every layout';

  const boxes = shown.map((layout) => {
    const start = of(layout).filter(words).map((p) => p.pattern).join('\n');
    const area = el('textarea', {
      rows: titled ? 2 : 4, spellcheck: 'false', class: 'code', value: start, oninput: onInput,
      'aria-label': titled ? `Patterns, ${nameOf(layout)}` : 'Patterns',
    });
    return { layout, start, area, node: titled ? el('label', {}, nameOf(layout), area) : area };
  });
  const placed = new Set(patterns.filter((p) => !words(p)).map((p) => p.layout)).size;

  /** The patterns of one layout after editing. */
  function rebuilt(box) {
    const was = of(box.layout);
    if (box.area.value === box.start) return was;
    // With one layout, a new pattern is left for every document
    const layout = several(state) ? box.layout : null;
    // A line left as it was keeps its kind, so later corrections can still improve it
    const typed = lines(box.area.value).map((pattern) =>
      was.find((old) => words(old) && old.pattern === pattern) ?? { type: 'custom', pattern, layout });
    const columns = was.filter((p) => !words(p));
    return was[0]?.type === 'column' ? [...columns, ...typed] : [...typed, ...columns];
  }

  return {
    nodes: [
      boxes.map((box) => box.node),
      placed > 0 && el('p', { class: 'muted' }, placed === 1 && !titled
        ? 'Also found by its place on the page.'
        : `Also found by its place in the table in ${placed} ${placed === 1 ? 'layout' : 'layouts'}.`),
    ],
    changed: () => boxes.some((box) => box.area.value !== box.start),
    built: () => [
      ...boxes.flatMap(rebuilt),
      // Layouts without a box keep what they have
      ...patterns.filter((p) => !shown.includes(p.layout ?? null)),
    ],
  };
}
