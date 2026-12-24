# AGENTS.md

nikkoParse is a local Flask app that pulls values out of similar PDFs. Read [ARCHITECTURE.md](ARCHITECTURE.md) first.

## Commands

```bash
./setup.sh                                   # LiteParse into node_modules/, Python packages into .venv/
./start.sh                                   # http://localhost:5001
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest                   # everything
.venv/bin/python -m pytest tests/test_patterns.py -k label
.venv/bin/python -m bench --digital          # how often values are found, on made-up documents
```

To try something without touching real projects, set `NIKKOPARSE_DATA` to another folder.

## Rules

- **Never commit real documents or anything from them.** `.gitignore` blocks PDFs outside `samples/`. Tests, docs and screenshots use the made-up samples and `tests/payslips.py`.
- Never log document text.
- Python 3.9 has to work: start each module with `from __future__ import annotations`, and do not use `match`.
- `core/` must not import Flask. `api/` should stay thin.
- Change projects only inside `storage.editing()`.
- After a change to how values are found, run `python -m bench` before and after. A wrong value with no flag is worse than a blank one. Do not write code that knows the benchmark's wording.
- Patterns belong to a layout. Never use one layout's patterns to fill in another's values: offer them as `guesses`.
- Run patterns only through `patterns.find_all`, which limits their time, and check ones from outside with `check_pattern`.
- Raise `NikkoParseError` or a subclass for anything the user can act on. Its message is shown as it is, so write a plain sentence.
- In JavaScript, build elements with `el()` from `dom.js`. No `innerHTML`, inline handlers or inline styles: the Content Security Policy blocks the last two.
- No build step and no JavaScript dependencies.
- Changing the shape of `project.json` means raising `version` and extending `core/migrate.py`, with a test.
- LiteParse's version is pinned in `setup.sh`. Its options change between versions, so run the tests after raising it.

## Style

- Type hints everywhere, f-strings, `Path` for files, specific exceptions, `logging` rather than `print`.
- Google-style docstrings. One line is enough when the signature says the rest.
- Imports in three groups: standard library, packages, this project.
- API addresses in kebab-case, JSON keys in snake_case.
- Tests in `tests/test_*.py`, in `Test...` classes.
- Colours come from the variables at the top of `app.css`. There are light and dark sets, and the dark one is written twice: change both.
- Controls are at least 40px tall on touch screens, and text fields use 16px text there.
