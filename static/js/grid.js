/**
 * Arrow keys over a table, so that the whole of it is one stop for Tab.
 *
 * `cursor` is {row, column, item}: the place to come back to. It is kept by the
 * caller, so that drawing the table again does not lose it.
 */
export function gridKeys(table, cursor) {
  const rows = () => [...table.rows];
  const buttons = (row) => [...row.querySelectorAll('button')];
  const rowOf = (key) => rows().find((r) => (r.dataset.file ?? '') === key);

  const place = (target) => {
    for (const b of table.querySelectorAll('button')) b.tabIndex = b === target ? 0 : -1;
  };
  const remember = (b) => {
    const cell = b.closest('th, td');
    Object.assign(cursor, {
      row: cell.parentNode.dataset.file ?? '', column: cell.cellIndex, item: [...cell.querySelectorAll('button')].indexOf(b),
    });
    place(b);
  };
  /** The button in a row under a column, or the nearest before it. */
  const under = (row, column, item) => {
    for (let at = Math.min(column, row.cells.length - 1); at >= 0; at -= 1) {
      const found = row.cells[at].querySelectorAll('button');
      if (found.length) return found[Math.min(item, found.length - 1)];
    }
    return null;
  };

  table.addEventListener('focusin', (e) => {
    if (e.target.matches('button')) remember(e.target);
  });
  table.addEventListener('keydown', (e) => {
    const from = e.target.closest('button');
    if (!from || e.altKey || e.metaKey) return;
    const all = rows();
    const row = from.closest('tr');
    const line = buttons(row);
    const at = line.indexOf(from);
    const { column, item } = cursor;
    const down = (n) => (all[n] ? under(all[n], column, item) : null);
    let to = null;
    if (e.key === 'ArrowLeft') to = line[at - 1];
    else if (e.key === 'ArrowRight') to = line[at + 1];
    else if (e.key === 'ArrowUp') to = down(row.rowIndex - 1);
    else if (e.key === 'ArrowDown') to = down(row.rowIndex + 1);
    else if (e.key === 'Home') to = e.ctrlKey ? all[0].querySelector('button') : line[0];
    else if (e.key === 'End') to = e.ctrlKey ? buttons(all[all.length - 1]).pop() : line[line.length - 1];
    else return;
    e.preventDefault();
    if (!to) return;
    to.focus({ preventScroll: true });
    to.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  });

  /** Call after the rows change. */
  return () => {
    const row = rowOf(cursor.row) || table.rows[0];
    place(under(row, cursor.column, cursor.item));
  };
}
