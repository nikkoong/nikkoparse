/** Putting rows in the order of a column: numbers and dates by value, blanks last. */

const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const DIGIT_DATE = /(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)/g;

/** 1,234.56 and 1.234,56 alike, with a minus, brackets or CR for less than nothing. */
function number(value) {
  const match = /\d{1,3}(?:[,.'’]\d{3})+(?:[.,]\d{1,2})?(?!\d)|\d+(?:[.,]\d{1,6})?/.exec(value);
  if (!match) return null;
  let digits = match[0].replace(/['’]/g, '');
  const comma = digits.lastIndexOf(',');
  const dot = digits.lastIndexOf('.');
  let decimal = '';
  if (comma >= 0 && dot >= 0) decimal = comma > dot ? ',' : '.';
  else if (comma >= 0) decimal = digits.length - comma - 1 !== 3 ? ',' : '';
  else if (digits.split('.').length === 2) decimal = '.';
  const at = decimal ? digits.lastIndexOf(decimal) : digits.length;
  const amount = Number(`${digits.slice(0, at).replace(/[.,]/g, '')}.${digits.slice(at + 1) || 0}`);
  const before = value.slice(0, match.index);
  const after = value.slice(match.index + match[0].length);
  return /[-(]/.test(before) || /^\s?(-|CR\b)/i.test(after) ? -amount : amount;
}

/** Whether 03/04/2026 puts the day first, judging by the others written with the same mark. */
const dayFirst = (values) => values.some((v) => [...v.matchAll(DIGIT_DATE)]
  .some(([text, a, b]) => !text.includes('.') && a > 12 && b <= 12));

const stamp = (year, month, day) => (year < 100 ? year + (year < 70 ? 2000 : 1900) : year) * 10000 + month * 100 + day;

/** The first date in a value, as a number that sorts. */
function date(value, days) {
  let m = /(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/.exec(value);
  if (m) return stamp(+m[1], +m[2], +m[3]);
  m = new RegExp(DIGIT_DATE.source).exec(value);
  if (m) {
    // 19/10 and 10/19 say which is the day, and dots put it first
    const [a, b] = [+m[1], +m[2]];
    const first = a > 12 || (b <= 12 && (m[0].includes('.') || days));
    return first ? stamp(+m[3], b, a) : stamp(+m[3], a, b);
  }
  const word = `(${MONTHS.join('|')})[a-z]*\\.?`;
  m = new RegExp(`${word}\\s+(\\d{1,2})(?:st|nd|rd|th)?,?\\s+(\\d{4})`, 'i').exec(value);
  if (m) return stamp(+m[3], MONTHS.indexOf(m[1].toLowerCase()) + 1, +m[2]);
  m = new RegExp(`(\\d{1,2})(?:st|nd|rd|th)?[\\s-]+${word}[\\s-]+(\\d{4}|\\d{2})`, 'i').exec(value);
  return m ? stamp(+m[3], MONTHS.indexOf(m[2].toLowerCase()) + 1, +m[1]) : null;
}

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

/**
 * The rows in order. `sort` is {column, direction}: a field id or "filename",
 * and 1 or -1. Values that cannot be read as their type, then blanks, go last
 * either way.
 */
export function sortRows(rows, fields, sort) {
  if (!sort) return rows;
  const field = fields.find((f) => f.field_id === sort.column);
  const valueOf = (row) => (field ? row.cells[field.field_id].value : row.filename) || '';
  const days = field && dayFirst(rows.map(valueOf));
  const type = field?.value_type;
  const read = (text) => {
    if (type === 'money' || type === 'number' || type === 'percent') return number(text);
    if (type === 'date' || type === 'date_range') return date(text, days);
    return text;
  };
  const keyed = rows.map((row) => {
    const text = valueOf(row);
    const value = text ? read(text) : null;
    return { row, text, value, rank: !text ? 2 : value === null ? 1 : 0 };
  });
  const compare = (a, b) => (typeof a.value === 'number' ? a.value - b.value : collator.compare(a.text, b.text));
  return keyed.sort((a, b) => a.rank - b.rank || compare(a, b) * sort.direction).map((one) => one.row);
}
