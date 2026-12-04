# Checked document extraction

Reads invoices and receipts, checks every number in code, and flags what does not add up, so a person only looks at the documents that need it. Output is a table, a CSV file and an Excel file with the flagged cells coloured and the reason written next to them.

**Status: work in progress (started December 2026).** What exists today:

- the field list read from each document (`src/checked_extraction/schema.py`): lines, sections with their own subtotals, any number of taxes, discounts, extra charges, deposit and balance due
- the checks, in plain code, with no AI model involved (`checks.py`)
- the Excel and CSV output (`export.py`), with the rule for showing amounts (`rounding.py`): an amount is shown as printed unless it has more than two decimals; whole numbers only on request; every rounded amount is listed next to its printed value
- a maker of sample documents for invented businesses, with and without a mistake put in on purpose (`samples.py`): one or several taxes, tax rates per line, sections, discounts, delivery charges, deposits, credit notes, two-page invoices
- the reading step (`reader.py`): one request per document to Google's Gemini 3.5 Flash-Lite, which copies what is printed as text; turning that text into exact numbers is done in code (`amounts.py`)
- running a whole folder (`run.py`, `python -m checked_extraction read <folder>`): each reading is saved as it is done, so a stopped run carries on where it left off
- a report that compares what was read with the known right answers of the sample documents (`compare.py`)
- automatic tests for all of the above (`tests/`); the tests use a stand-in for the AI model, so they need no key and no internet

Not built yet: the second look at fields that fail a check, the web app, harder sample documents (scans, photos), and the measured results. The reading step has been tested with a stand-in for the model; its first runs against the real model are in progress. No accuracy figure is claimed until the results table is published here.

## Run it

You need your own Gemini key (free at aistudio.google.com). Put one line in a file named `.env` in this folder: `GEMINI_API_KEY=your key`. The file is in `.gitignore` and never leaves your computer.

```
pip install -e ".[dev]"
python -m checked_extraction read samples_out
```

On the free tier Google may review what is sent to the model, so send only documents that are not confidential.

## Run the tests

```
pip install -e ".[dev]"
pytest
```

## Licence

MIT. Every business, person and number in the sample documents is invented.
