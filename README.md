# Checked document extraction

Reads invoices and receipts, checks every number in code, and flags what does not add up, so a person only looks at the documents that need it. Output is a table, a CSV file and an Excel file with the flagged cells coloured and the reason written next to them.

**Status: work in progress (started December 2026).** What exists today:

- the field list read from each document (`src/checked_extraction/schema.py`): lines, sections with their own subtotals, any number of taxes, discounts, extra charges, deposit and balance due
- the checks, in plain code, with no AI model involved (`checks.py`): the sums; for a PDF with text inside, every number, the supplier, the document number and the dates must be written in that text; where a document prints its payment terms as a number of days ("Net 30"), the document date plus those days must give the due date (this checks the days between the two dates, not the dates themselves)
- the Excel and CSV output (`export.py`): the first sheet starts with one line that counts the results, and pictures that were turned away are listed on a sheet of their own with one sentence each; with the rule for showing amounts (`rounding.py`): an amount is shown as printed unless it has more than two decimals; whole numbers only on request; every rounded amount is listed next to its printed value
- a maker of sample documents for invented businesses, with and without a mistake put in on purpose (`samples.py`): one or several taxes, tax rates per line, sections, discounts, delivery charges, deposits, credit notes, two-page invoices; and the same documents as scans and phone photos at three levels of quality, from ordinary to unreadable, or as a "ladder" of pictures at chosen softness values
- the reading step (`reader.py`): one request per reading to Google's Gemini 3.5 Flash-Lite, which copies what is printed as text; turning that text into exact numbers is done in code (`amounts.py`)
- running a whole folder (`run.py`, `python -m checked_extraction read <folder>`): each reading is saved as it is done, so a stopped run carries on where it left off
- two readers for scans and photos (`crosscheck.py`): a picture has no text inside to check numbers against, and a model may fill in values on a page it cannot read, so every picture is read by two different models; a field where they differ is flagged with both values, and a picture on which they agree in fewer than 90% of the filled-in fields is turned away with the status "Better picture needed" and no values; the usual model also reads each picture twice, and a field on which its own two readings differ is flagged
- a picture-quality measure in code (`picture.py`): for every scan and photo, how wide the blurred edge of a letter is as a share of the letter's height. Two models can agree on a value and both be wrong when the blur has removed the difference between a 6 and an 8; no reader can get that back, so the picture itself is measured. Above the first line (20%) the invoice or receipt number is marked on that document, with one sentence asking to compare it with the picture; above the second (22%) the picture is turned away. How the lines were set is described below
- a demo screen (`app.py`, `demo.py`): six example documents with the readings the real models gave for them, and a place to try a few documents of your own within a daily allowance
- a report that compares what was read with the known right answers of the sample documents (`compare.py`), including how many documents were marked OK although a value was read wrongly
- automatic tests for all of the above (`tests/`); the tests use a stand-in for the AI model, so they need no key and no internet

Not built yet: the public link to the demo, and the measured results on public test sets.

Runs against the real models (December 2026) used only this project's own invented samples: 14 documents as clean PDFs, the same 14 as scans and phone photos at three levels of quality, and 14 more as 84 pictures at six steps of blur. On clean PDFs and ordinary pictures every amount, quantity, date, name and document number was read as printed, and all 7 mistakes put in on purpose were flagged. On pictures too poor for a person to read, both models returned made-up values that add up, and the adding-up checks alone passed some of them; with two readers compared, all 14 such pictures were turned away. Two readers can also agree and be wrong: on two soft pictures (blur 20.6% and 20.9%) both models misread an invoice number in the same way in every reading, and reading again did not help. That is what the picture-quality measure is for. Over 112 pictures and 476 saved readings, no document number or date was misread at a blur of up to 20%; between 20% and 22% those two invoice numbers were; above 22%, 14 of 29 pictures had a misread number or date. With the lines at 20% and 22%, no result marked OK was wrong in any of these runs. Tried and removed: asking the models to name the values they could not make out (they named almost none, and never the misread ones).

Known limits. Every one of these pictures was made by this project's own program, and the first misread number sits only just above the 20% line. A value that both readers misread in the same way on a picture that measures as clear can still pass. On a soft picture only the invoice or receipt number is marked; the dates on soft pictures were read right in these runs, but no check confirms them: the payment-terms check confirms the number of days between two dates, not the dates themselves. These samples are few and easier than real documents. No accuracy figure is claimed until the results table on public test sets is published here.

## Run it

You need your own Gemini key (free at aistudio.google.com). Put one line in a file named `.env` in this folder: `GEMINI_API_KEY=your key`. The file is in `.gitignore` and never leaves your computer.

```
pip install -e ".[dev]"
python -m checked_extraction read samples_out
```

PDF files with text inside take one request each. Scans and photos take three: two to Gemini 3.5 Flash-Lite and one to Gemini 3.1 Flash-Lite. Add `--read-once` to make it two.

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
