# Checked document extraction

Reads invoices and receipts, checks every number in code, and flags what does not add up, so a person only looks at the documents that need it. Output is a table, a CSV file and an Excel file with the flagged cells coloured and the reason written next to them.

**Status: work in progress (started December 2026).** What exists today:

- the field list read from each document (`src/checked_extraction/schema.py`): lines, sections with their own subtotals, any number of taxes, discounts, extra charges, deposit and balance due
- the checks, in plain code, with no AI model involved (`checks.py`)
- the Excel and CSV output (`export.py`), with the rule for showing amounts (`rounding.py`): an amount is shown as printed unless it has more than two decimals; whole numbers only on request; every rounded amount is listed next to its printed value
- a maker of sample documents for invented businesses, with and without a mistake put in on purpose (`samples.py`): one or several taxes, tax rates per line, sections, discounts, delivery charges, deposits, credit notes, two-page invoices
- automatic tests for all of the above (`tests/`)

Not built yet: the reading step that uses an AI model, the web app, and the measured results. No accuracy figure is claimed until the results table is published here.

## Run the tests

```
pip install -e ".[dev]"
pytest
```

## Licence

MIT. Every business, person and number in the sample documents is invented.
