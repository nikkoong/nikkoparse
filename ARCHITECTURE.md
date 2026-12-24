# Architecture

One Flask process on `127.0.0.1` serves a single page and a JSON API. There is no database: projects are JSON files.

```
browser (static/js)  ──JSON──▶  api/  ──▶  core/  ──▶  ~/Documents/NikkoParse_Data
                                             └──▶  lit (LiteParse), one process per PDF
```

`core/` knows nothing about Flask. `api/` only checks requests and calls `core/`.

## On disk

```
NikkoParse_Data/projects/<id>/
  project.json          name, layouts, files, fields ("schema")
  raw/<name>.json       what LiteParse read, with the text of each page
  pdfs/<name>.pdf       a copy of the PDF, unless the project keeps none
  pages/<name>/<n>.png  pictures of the pages, in place of a PDF with a password
  project.v<n>.json     the file as version n left it, if it was converted
```

A field looks like this:

```json
{
  "field_id": "total_amount_due",
  "label": "Total Amount Due",
  "value_type": "money",
  "regex_patterns": [
    { "type": "label", "pattern": "...", "layout": "l1" },
    { "type": "column", "pattern": "Total", "layout": "l1", "edge": "right", "at": 309.2, "from": 40.0 }
  ],
  "examples": [{ "file": "jan.pdf", "value": "$141.01", "position": 812 }],
  "manual_values": { "feb.pdf": "$228.76" },
  "checked": { "mar.pdf": "$2.00" }
}
```

- Results are never stored. `extractor.read_results` works them out from the text each time, so they cannot fall out of step with the fields. 300 documents take a fraction of a second.
- `storage.editing()` is the only way to change a project. It holds a lock, and saves only if nothing went wrong. Files are written whole or not at all.
- A `project.json` that cannot be read is reported and left alone. It is never treated as empty.

## Reading a PDF

`liteparse.parse_pdf` first asks for the text already in the PDF, which is quick and works offline. If any page has none, it runs again with OCR. If OCR fails but some pages had text, that text is kept. A failed file stays in the list with the reason, and can be tried again.

## Layouts

`layouts.group` puts documents that share their fixed wording into one layout, as they are added. A document that is placed stays unless the user moves it (`core/arrange.py`). Patterns belong to a layout. Those with no layout were typed by the user, or come from an older version and serve a layout until it has its own.

## Where things are on the page

`geometry.read_words` ties each word of the text to its box on the page. `columns.Page` arranges the words as rows of cells, taking out the tilt of a crooked scan.

## Finding a value

For each document, `extractor.read_cell` takes the first of these that exists:

1. what the user typed (`manual_values`)
2. what they selected in this document (`examples`)
3. what the patterns of its layout find

A layout may have patterns by words and a column rule. They check each other: if they disagree, the one the examples supported better is taken and the cell is flagged. `why` says what is doubtful: `several`, `fallback`, `disagree` or `scan`. A cell needs attention while it is missing or flagged and the user has not confirmed it, and `gaps` lists those cells. When a layout has no patterns, what other layouts' patterns find is offered as `guesses`, never used.

## Learning a pattern

`patterns.learn` gets one or more examples and the text of every document.

1. **Candidates.** From each example's surroundings it writes patterns of several kinds:

   | Kind | Built from |
   | --- | --- |
   | `label` | the words just before the value, or the heading over a single row |
   | `row` | the name at the start of the line, and which column the value is in |
   | `heading` | the column heading, and how far across the line the value is |
   | `shape` | the look of the value itself, such as `\d{5}-\d{5}-\d` |
   | `top` | its line, if it is near the top of the page |

2. **Trial.** Each candidate runs on up to 40 documents. It is dropped if it does not find the example. A shortened label or a shape is also dropped if it finds different values on one page: "Date" on its own would match any date.
3. **Choice.** The best has the most examples right, then the most documents matched, then the more specific kind. Up to two more are kept if they cover documents the first one misses.

A column rule (`columns.rules_for`) is added when the value has a name to its left on the line, or is alone under a heading. In a sentence there is none, as the place depends on the words before it. It names the row or heading and says where the value is relative to it. A second rule is kept if the first does not get every example right.

Patterns typed by the user have the type `custom`. They stay when a field learns from a new example, and are tried first.

If a column rule gets every example right, patterns by words that get one wrong are dropped.

Patterns run in the `regex` module, because it can stop one that takes too long.

## Safety

Documents are untrusted, and so are other websites open in the same browser.

- The server refuses host names other than `localhost` and `127.0.0.1`, which blocks DNS rebinding. Anything that changes data needs an `X-NikkoParse` header, which other sites cannot send.
- The page puts text in with `textContent`, never as HTML, and its Content Security Policy only allows its own scripts and styles.
- Project ids and filenames are checked before they become paths.
- Exports put a `'` before cells that a spreadsheet would run as a formula.

## The page

`main.js` shows the home page or a project, depending on the address. `project.js` keeps the state; every change goes to the server, and then everything is fetched and drawn again. In the background, an open document is left alone.

- `table.js` draws the table, with `grid.js` for the arrow keys and `sort.js` for the order.
- `viewer.js` draws one document: its pages (`page.js`) or its text. Each page is a picture with an SVG over it whose units are the page's points, so the words from `geometry` are drawn and clicked where they were printed. `inspector.js` lists its values.
- `fill.js` goes through `gaps`, one question at a time. An answer is saved as an example, a typed value or a check, and the first gap that is left is asked next.
- `sidebar.js` and `layouts.js` list the documents under their layouts, and `adding.js` sends new PDFs.

`dom.js` has the element builder, dialogs and messages. `theme.js` runs before the first paint so that the light or dark choice does not flash.
