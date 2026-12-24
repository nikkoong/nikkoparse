/**
 * The pages of a document as pictures, with its values outlined on them.
 *
 * Each page has an <svg> over it whose viewBox is the page size in points, so
 * the words of the text can be drawn and hit where they were printed. Offsets
 * here are Python offsets, as the server sends them.
 */

import { el } from './dom.js';

const SVG = 'http://www.w3.org/2000/svg';
const HOLD = 450; // ms a finger rests before it selects instead of scrolling
const SLIP = 6; // px a pointer may move and still count as a click
const REACH = { mouse: 4, touch: 22 }; // px from a word that still takes it

function svgEl(tag, attributes, title) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (title) node.append(Object.assign(document.createElementNS(SVG, 'title'), { textContent: title }));
  return node;
}

const toWord = ([start, end, page, x0, y0, x1, y1, group]) => ({ start, end, page, x0, y0, x1, y1, group });
const middle = (w) => (w.y0 + w.y1) / 2;
const level = (a, b) => Math.abs(middle(a) - middle(b)) <= Math.min(a.y1 - a.y0, b.y1 - b.y0) / 2;

/** The words on the same visual line, from left to right, following a tilted scan. */
function lineOf(words, word) {
  const across = [...words].sort((a, b) => a.x0 - b.x0);
  const here = across.indexOf(word);
  const line = [word];
  for (const side of [across.slice(here + 1), across.slice(0, here).reverse()]) {
    let last = word;
    for (const w of side) {
      if (!level(w, last)) continue;
      line.push(w);
      last = w;
    }
  }
  return line.sort((a, b) => a.x0 - b.x0);
}

/** The word at a point, or the nearest one within reach. */
function nearest(words, x, y, reach) {
  let best = null;
  let least = reach;
  for (const w of words) {
    const away = Math.hypot(Math.max(w.x0 - x, 0, x - w.x1), Math.max(w.y0 - y, 0, y - w.y1));
    if (away < least || (away === 0 && !best)) [best, least] = [w, away];
  }
  return best;
}

/**
 * What a drag from one word to a place across its line takes. Words with digits
 * bring their whole group, so that a number or date is never cut short.
 */
function dragged(words, anchor, x) {
  const line = lineOf(words, anchor);
  const off = (w) => Math.max(w.x0 - x, 0, x - w.x1);
  const focus = line.reduce((a, b) => (off(b) < off(a) ? b : a));
  const [from, to] = [line.indexOf(anchor), line.indexOf(focus)].sort((a, b) => a - b);
  return line.slice(from, to + 1);
}

/**
 * One box per printed line around a span of the text, trimmed where it ends
 * inside a word. Widths are estimates, so a single character is not cut off.
 */
function boxes(words, start, end) {
  const out = [];
  for (const w of words) {
    if (w.start >= end || w.end <= start) continue;
    const each = (w.x1 - w.x0) / (w.end - w.start);
    const cut = (n) => (n > 1 ? n * each : 0);
    const x0 = w.x0 + cut(start - w.start);
    const x1 = w.x1 - cut(w.end - end);
    const box = out.find((b) => b.page === w.page && level(b, w));
    if (box) {
      Object.assign(box, {
        x0: Math.min(box.x0, x0), x1: Math.max(box.x1, x1), y0: Math.min(box.y0, w.y0), y1: Math.max(box.y1, w.y1),
      });
    } else out.push({ page: w.page, x0, y0: w.y0, x1, y1: w.y1 });
  }
  return out;
}

const rect = (b, kind, title, attributes = {}) => svgEl('rect', {
  x: b.x0 - 2, y: b.y0 - 1, width: b.x1 - b.x0 + 4, height: b.y1 - b.y0 + 2, rx: 2, class: kind, ...attributes,
}, title);

/**
 * Build the pages. `onPick(start, end)` is called when the user takes a value,
 * and `src(number)` gives the address of a page's picture.
 */
export function pageView(info, { label, src, onPick }) {
  const words = info.words.map(toWord);
  const groups = new Map();
  for (const w of words) {
    if (!groups.has(w.group)) groups.set(w.group, []);
    groups.get(w.group).push(w);
  }
  const span = (list) => [Math.min(...list.map((w) => w.start)), Math.max(...list.map((w) => w.end))];
  const whole = (list) => list.flatMap((w) => {
    const group = groups.get(w.group);
    return group.some((other) => /\d/.test(other.text)) ? group : [w];
  });

  const leaves = new Map(); // page number -> its svg
  const paint = (list, kind) => {
    for (const svg of leaves.values()) svg.querySelectorAll(`.${kind}`).forEach((node) => node.remove());
    if (!list.length) return;
    for (const b of boxes(words, ...span(list))) leaves.get(b.page).append(rect(b, kind));
  };

  const leaf = ({ number, width, height }) => {
    const svg = svgEl('svg', { viewBox: `0 0 ${width} ${height}`, 'aria-hidden': 'true' });
    leaves.set(number, svg);
    const node = el('div', { class: 'leaf' },
      el('img', {
        src: src(number), alt: `Page ${number} of ${label}`, loading: 'lazy', draggable: 'false',
        width: Math.round(width * 2), height: Math.round(height * 2),
        onerror: () => node.classList.add('gone'),
      }),
      svg,
      el('p', { class: 'muted pad' }, 'There is no picture of this page. Choose Text to see what is on it.'));
    watch(svg, words.filter((w) => w.page === number), width);
    return node;
  };

  /** Clicks, drags and taps on one page. */
  function watch(svg, here, width) {
    let pointer = 'mouse';
    let press = null; // { x, y, anchor, list, moved, timer }

    const point = (at) => {
      const box = svg.getBoundingClientRect();
      const scale = box.width / width; // px for each point
      return { x: (at.clientX - box.left) / scale, y: (at.clientY - box.top) / scale, scale };
    };
    const under = (at, kind) => {
      const { x, y, scale } = point(at);
      // Pinching makes everything larger, so a finger needs less help
      return nearest(here, x, y, REACH[kind] / scale / (window.visualViewport?.scale || 1));
    };
    const groupAt = (at, kind) => {
      const word = under(at, kind);
      return word ? groups.get(word.group) : [];
    };
    const start = (at, kind) => {
      press = { x: at.clientX, y: at.clientY, anchor: under(at, kind), list: groupAt(at, kind), moved: false };
    };
    const extend = (at) => {
      press.moved ||= Math.hypot(at.clientX - press.x, at.clientY - press.y) > SLIP;
      if (!press.moved) return;
      press.list = whole(dragged(here, press.anchor, point(at).x));
      paint(press.list, 'picked');
    };
    const take = (list) => {
      paint(list, 'picked');
      if (list.length) onPick(...span(list));
    };
    const drop = () => {
      clearTimeout(press?.timer);
      press = null;
    };

    svg.addEventListener('pointerdown', (e) => {
      pointer = e.pointerType;
      if (pointer !== 'mouse' || e.button !== 0) return;
      start(e, 'mouse');
      if (!press.anchor) press = null;
      else svg.setPointerCapture(e.pointerId);
    });
    svg.addEventListener('pointermove', (e) => {
      if (e.pointerType !== 'mouse') return;
      if (press) {
        extend(e);
        return;
      }
      const list = groupAt(e, 'mouse');
      paint(list, 'hover');
      svg.classList.toggle('over', list.length > 0);
    });
    svg.addEventListener('pointerleave', () => paint([], 'hover'));
    svg.addEventListener('pointerup', (e) => {
      if (e.pointerType !== 'mouse' || !press) return;
      take(press.list);
      drop();
    });
    svg.addEventListener('pointercancel', (e) => {
      if (e.pointerType === 'mouse') drop();
    });

    // A finger scrolls as usual. Resting it first makes it select.
    svg.addEventListener('touchstart', (e) => {
      drop();
      if (e.touches.length > 1) return;
      start(e.touches[0], 'touch');
      const held = press;
      if (!held.anchor) return;
      held.timer = setTimeout(() => {
        held.holding = true;
        paint(held.list, 'picked');
      }, HOLD);
    }, { passive: true });
    svg.addEventListener('touchmove', (e) => {
      if (!press) return;
      const touch = e.touches[0];
      if (press.holding) {
        e.preventDefault();
        extend(touch);
      } else if (Math.hypot(touch.clientX - press.x, touch.clientY - press.y) > SLIP) drop();
    }, { passive: false });
    svg.addEventListener('touchend', (e) => {
      if (press?.holding) {
        e.preventDefault(); // no click after this
        take(press.list);
      }
      drop();
    });
    svg.addEventListener('touchcancel', () => {
      if (press?.holding) paint([], 'picked');
      drop();
    });
    svg.addEventListener('click', (e) => {
      if (pointer === 'mouse') return;
      const list = groupAt(e, 'touch');
      if (list.length) take(list);
    });
    svg.addEventListener('contextmenu', (e) => {
      if (pointer !== 'mouse') e.preventDefault();
    });
  }

  for (const w of words) w.text = info.text.slice(info.toJs(w.start), info.toJs(w.end));
  const box = el('div', { class: 'pages view-box', tabindex: '0', role: 'region', 'aria-label': `Pages of ${label}` },
    info.pages.map(leaf));

  return {
    box,
    /** Draw the found values: [{field, label, start, end, guess}], the current one on top. */
    outline(marks, current) {
      for (const svg of leaves.values()) svg.querySelectorAll('.found').forEach((node) => node.remove());
      for (const mark of [...marks].sort((a, b) => (a.field === current) - (b.field === current))) {
        for (const b of boxes(words, mark.start, mark.end)) {
          const kind = mark.guess ? 'guess' : mark.field === current ? 'found current' : 'found';
          leaves.get(b.page).append(rect(b, kind, mark.label, { 'data-field': mark.field }));
        }
      }
    },
    clear: () => paint([], 'picked'),
  };
}
