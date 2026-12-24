# nikkoParse

**Turn a stack of similar PDFs into a table, without sending them anywhere.**

Bills, payslips and statements all put the same few values in the same few places. Add a pile of them, select a value in one, and nikkoParse finds it in the rest. Then check the table and export it for a spreadsheet.

It runs on your own computer, on macOS or Linux.

![Selecting an amount in a sample electricity bill, with the same amount found in the other two](docs/desktop.png)

<img src="docs/phone.png" alt="The same in a narrow window, in dark mode" width="280">

## Run it

You need [Node.js](https://nodejs.org) and [Python](https://python.org) 3.9 or later.

```bash
git clone https://github.com/nikkoong/nikkoparse.git
cd nikkoparse
./setup.sh
./start.sh
```

It opens at <http://localhost:5001>. Choose **Try it with sample bills** to look around with three made-up PDFs.

`./start.sh --port 5002` uses another port. After pulling a new version, run `./setup.sh` again.

## How it works

1. **Add PDFs.** [LiteParse](https://github.com/run-llama/liteparse) reads the text and keeps its layout. Pages without text, such as scans, go through OCR.
2. **Pick the fields.** nikkoParse suggests the labelled values your documents share. For anything else, open a document and select the value. The words around it, and its place in its row or under its heading, become patterns, which are tried on every document before you add it. Documents that are laid out differently are told apart, and each layout learns on its own.
3. **Check.** Every value in the table opens its place in the document. A dot marks the ones that could be wrong: several values fitted, only a second-best pattern matched, the two ways of finding it disagreed, or a scan was hard to read. Type over a value to correct it, or select the right one so that the pattern improves.
4. **Export** a CSV or JSON file, or copy the table. `$1,234.50` can become `1234.50`, and `January 14, 2026` can become `2026-01-14`.

![Eleven suggested fields for three sample bills, each with the value it found](docs/suggestions.png)

![The finished table, with the export window open over it, in dark mode](docs/export.png)

If a document defeats all this, you can write the regular expression yourself.

## Your data

- Documents are never uploaded. The server only answers on this computer, and refuses requests made by other websites.
- The text of your documents is kept in `~/Documents/NikkoParse_Data`, unencrypted. A project keeps a copy of each PDF there too, unless you turn that off. For a PDF with a password it keeps pictures of the pages instead. Set `NIKKOPARSE_DATA` to use another folder.
- LiteParse downloads language data for OCR the first time it meets a scan. Nothing else uses the internet after setup.

Projects from earlier versions open as they are. The old `project.json` is kept beside the new one as `project.v1.json` or `project.v2.json`.

## Limits

- Mixed layouts need an example from each.
- It reads values, not whole tables: one row per document.
- OCR makes mistakes, so check scans against the paper. It reads English unless you set `NIKKOPARSE_OCR_LANGUAGE` to another [Tesseract code](https://tesseract-ocr.github.io/tessdoc/Data-Files-in-different-versions.html), such as `fra`.
- Dates such as 03/04/2026 are left as they are unless another date in the column shows which part is the day.

## What is where

| Path | What it is |
| --- | --- |
| `app.py` | The web server and its safety checks |
| `api/` | Web addresses, one file for each kind of thing |
| `core/patterns.py` | Learning a pattern from an example |
| `core/values.py` | What money, dates and numbers look like |
| `core/suggester.py` | Suggested fields |
| `core/storage.py`, `core/migrate.py` | Projects on disk, and version 1 projects |
| `static/` | The page: plain HTML, CSS and JavaScript, with no build step |
| `samples/` | Three made-up electricity bills |
| `tests/` | Tests |

[ARCHITECTURE.md](ARCHITECTURE.md) explains how the parts fit together.

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## Credits

PDF reading is by [LiteParse](https://github.com/run-llama/liteparse), from LlamaIndex. The server uses [Flask](https://flask.palletsprojects.com) and the [regex](https://github.com/mrabarnett/mrab-regex) module.

[MIT licence](LICENSE).
