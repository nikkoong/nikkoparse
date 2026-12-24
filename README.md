# nikkoParse

**Turn a stack of similar PDFs into a table, without sending them anywhere.**

Bills, payslips and statements all put the same few values in the same few places. Add a pile of them, click a value in one, and nikkoParse finds it in the rest. Then check the table and export it for a spreadsheet.

It runs on your own computer, on macOS or Linux.

![Clicking an amount in a sample electricity bill, with the same amount found in the other two](docs/desktop.png)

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
2. **Pick the fields.** nikkoParse suggests the labelled values your documents share. For anything else, open a document and click the value on the page. nikkoParse learns the words around it and its place on the page, and shows what that finds in every document before you add it.
3. **Fill the gaps.** Documents from another company, or a redesigned bill, are put in a layout of their own. A value that has not been learned there is left blank. nikkoParse takes you to each one in turn, and one click fills every document with that layout.
4. **Check.** Every value in the table opens its place in the document. A dot marks the ones that could be wrong: several values fitted, only a second-best pattern matched, the two ways of finding it disagreed, or a scan was hard to read. Say that it looks right, type over it, or click the right one.
5. **Export** a CSV or JSON file, or copy the table. `$1,234.50` can become `1234.50`, and `January 14, 2026` can become `2026-01-14`.

![Eleven suggested fields for three sample bills, each with the value it found](docs/suggestions.png)

![Invoices from four companies, with a question about the one layout where the invoice date is not known yet](docs/gaps.png)

![The finished table, with the export window open over it, in dark mode](docs/export.png)

If a document defeats all this, you can write the regular expression yourself.

## Your data

- Documents are never uploaded. The server only answers on this computer, and refuses requests made by other websites.
- The text of your documents is kept in `~/Documents/NikkoParse_Data`, unencrypted. A project keeps a copy of each PDF there too, unless you turn that off. For a PDF with a password it keeps pictures of the pages instead. Set `NIKKOPARSE_DATA` to use another folder.
- LiteParse downloads language data for OCR the first time it meets a scan. Nothing else uses the internet after setup.

Projects from earlier versions are all converted the first time you start this one. Do not open them in an older nikkoParse after that. The old `project.json` is kept beside the new one as `project.v1.json` or `project.v2.json`.

## Limits

- Each layout needs its own example.
- Two arrangements that use exactly the same words may be taken for one layout. You can move a document to another layout yourself.
- Values inside the sentences of a letter are often missed when the wording around them changes.
- It reads values, not whole tables: one row per document.
- OCR makes mistakes, so check scans against the paper. It reads English unless you set `NIKKOPARSE_OCR_LANGUAGE` to another [Tesseract code](https://tesseract-ocr.github.io/tessdoc/Data-Files-in-different-versions.html), such as `fra`.
- Dates such as 03/04/2026 are left as they are unless another date in the column shows which part is the day.

## What is where

| Path | What it is |
| --- | --- |
| `app.py` | The web server and its safety checks |
| `api/` | Web addresses, one file for each kind of thing |
| `core/patterns.py`, `core/columns.py` | Learning to find a value, by the words around it and by its place |
| `core/layouts.py` | Which documents are laid out alike |
| `core/values.py` | What money, dates and numbers look like |
| `core/suggester.py` | Suggested fields |
| `core/storage.py`, `core/migrate.py` | Projects on disk, and those from older versions |
| `static/` | The page: plain HTML, CSS and JavaScript, with no build step |
| `samples/` | Three made-up electricity bills |
| `tests/` | Tests |
| `bench/` | A benchmark of made-up documents |

[ARCHITECTURE.md](ARCHITECTURE.md) explains how the parts fit together.

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
.venv/bin/python -m bench --digital
```

The benchmark draws 120 made-up documents, picks each value once, and counts how often the others come out right, blank or wrong. Without `--digital` it also reads 36 scans, which needs OCR.

## Credits

PDF reading is by [LiteParse](https://github.com/run-llama/liteparse), from LlamaIndex. The server uses [Flask](https://flask.palletsprojects.com) and the [regex](https://github.com/mrabarnett/mrab-regex) module.

[MIT licence](LICENSE).
