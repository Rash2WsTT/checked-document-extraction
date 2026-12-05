# Checked document extraction

Reads invoices and receipts, checks every number in code, and flags what does not add up, so a person only looks at the documents that need it. Output is a table, a CSV file and an Excel file with the flagged cells coloured and the reason written next to them.

**Status: work in progress (started December 2026).** What exists today:

- the field list read from each document (`src/checked_extraction/schema.py`): lines, sections with their own subtotals, any number of taxes, discounts, extra charges, deposit and balance due
- the checks, in plain code, with no AI model involved (`checks.py`)
- the Excel and CSV output (`export.py`), with the rule for showing amounts (`rounding.py`): an amount is shown as printed unless it has more than two decimals; whole numbers only on request; every rounded amount is listed next to its printed value
- a maker of sample documents for invented businesses, with and without a mistake put in on purpose (`samples.py`): one or several taxes, tax rates per line, sections, discounts, delivery charges, deposits, credit notes, two-page invoices; and the same documents as scans and phone photos at three levels of quality, from ordinary to unreadable
- the reading step (`reader.py`): one request per document to Google's Gemini 3.5 Flash-Lite, which copies what is printed as text; turning that text into exact numbers is done in code (`amounts.py`)
- running a whole folder (`run.py`, `python -m checked_extraction read <folder>`): each reading is saved as it is done, so a stopped run carries on where it left off
- two readers for scans and photos (`crosscheck.py`): a picture has no text inside to check numbers against, and a model may fill in values on a page it cannot read, so every picture is read by two different models; a field where they differ is flagged with both values, and a picture on which they agree in fewer than 90% of the filled-in fields is turned away with the status "Better picture needed" and no values
- a demo screen (`app.py`, `demo.py`): six example documents with the readings the real models gave for them, and a place to try a few documents of your own within a daily allowance
- a report that compares what was read with the known right answers of the sample documents (`compare.py`), including how many documents were marked OK although a value was read wrongly
- automatic tests for all of the above (`tests/`); the tests use a stand-in for the AI model, so they need no key and no internet

Not built yet: the public link to the demo, and the measured results on public test sets.

First runs against the real models (December 2026) used this project's own 14 invented samples, as clean PDFs and as scans and phone photos at three levels of quality. On clean PDFs and ordinary pictures every amount, quantity, date, name and document number was read as printed, all 7 mistakes put in on purpose were flagged, and no correct document was flagged. On pictures too poor for a person to read, both models returned made-up values that add up, and the adding-up checks alone passed some of them; with two readers compared, all 14 such pictures were turned away. Known limit: a value that both readers misread in the same way can still pass. These samples are few and easier than real documents. No accuracy figure is claimed until the results table on public test sets is published here.

## Run it

You need your own Gemini key (free at aistudio.google.com). Put one line in a file named `.env` in this folder: `GEMINI_API_KEY=your key`. The file is in `.gitignore` and never leaves your computer.

```
pip install -e ".[dev]"
python -m checked_extraction read samples_out
```

PDF files with text inside take one request each. Scans and photos take two, one to each of two models (Gemini 3.5 Flash-Lite and Gemini 3.1 Flash-Lite).

On the free tier Google may review what is sent to the model, so send only documents that are not confidential.

## Run the demo on your own computer

```
pip install -e ".[demo]"
streamlit run app.py
```

The Examples tab needs no key and sends nothing. The folder `examples/` holds the six documents and, in `examples/reading/`, what the two models read in them in December 2026.

## Run the tests

```
pip install -e ".[dev]"
pytest
```

## Licence

MIT. Every business, person and number in the sample documents is invented.
