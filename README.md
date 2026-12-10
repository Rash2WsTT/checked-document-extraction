# Checked document extraction

**Your invoices and receipts in one spreadsheet, with every number checked.**

Send in your invoices and receipts: PDFs, scans or phone photos. You get back one Excel file and one CSV file (a plain spreadsheet file that any accounting program can import), with a row for each document: supplier, document number, dates, each line, taxes and totals.

Every number is then checked in plain code, not by the AI: each line must equal quantity times price, the lines must add up to the subtotal, each tax must match its rate, and everything must come to the total. A document whose numbers add up is marked OK. One that does not is marked Check, with one sentence saying what is wrong, so you only look at those.

Scans and photos get extra care, because a picture has no text inside to check against. Each one is read by two different AI models, and the tool measures how sharp the picture is. Where the two readers disagree, that value is marked. On a slightly soft picture, the invoice or receipt number is marked for you to compare with the picture. A picture too soft to trust gets no values at all, only a request for a sharper scan or photo. The tool would rather ask than guess.

What it is not:

- It does not replace your accountant or your accounting program. It prepares the data you put into them.
- It does not pay, approve, post or send anything.
- Version one reads typed invoices, receipts and credit notes in English. Not handwriting, not other languages, not quotes, purchase orders, bank statements or forms.

**Try it:** https://checked-document-extraction.streamlit.app (six example documents; a few uploads a day on Google's free service, so invented or public documents only).

**Status: work in progress (started December 2026).** What exists today:

- the field list read from each document (`src/checked_extraction/schema.py`): lines, sections with their own subtotals, any number of taxes, discounts, extra charges, deposit and balance due
- the checks, in plain code, with no AI model involved (`checks.py`): the sums; for a PDF with text inside, every number, the supplier, the document number and the dates must be written in that text; where a document prints its payment terms as a number of days ("Net 30"), the document date plus those days must give the due date (this checks the days between the two dates, not the dates themselves)
- the Excel and CSV output (`export.py`): the first sheet starts with one line that counts the results, and pictures that were turned away are listed on a sheet of their own with one sentence each; with the rule for showing amounts (`rounding.py`): an amount is shown as printed unless it has more than two decimals; whole numbers only on request; every rounded amount is listed next to its printed value
- a maker of sample documents for invented businesses, with and without a mistake put in on purpose (`samples.py`): one or several taxes, tax rates per line, sections, discounts, delivery charges, deposits, credit notes, two-page invoices; and the same documents as scans and phone photos at three levels of quality, from ordinary to unreadable, or as a "ladder" of pictures at chosen softness values
- the reading step (`reader.py`): one request per reading to Google's Gemini 3.5 Flash-Lite, which copies what is printed as text; turning that text into exact numbers is done in code (`amounts.py`)
- running a whole folder (`run.py`, `python -m checked_extraction read <folder>`): each reading is saved as it is done, so a stopped run carries on where it left off
- two readers for scans and photos (`crosscheck.py`): a picture has no text inside to check numbers against, and a model may fill in values on a page it cannot read, so every picture is read by two different models; a field where they differ is flagged with both values, and a picture on which they agree in fewer than 90% of the filled-in fields is turned away with the status "Better picture needed" and no values; the usual model also reads each picture twice, and a field on which its own two readings differ is flagged
- a picture-quality measure in code (`picture.py`): for every scan and photo, how wide the blurred edge of a letter is as a share of the letter's height. Two models can agree on a value and both be wrong when the blur has removed the difference between a 6 and an 8; no reader can get that back, so the picture itself is measured. Above the first line (20%) the invoice or receipt number is marked on that document, with one sentence asking to compare it with the picture; above the second (22%) the picture is turned away. How the lines were set is described below
- a demo screen (`app.py`, `demo.py`): six example documents with the readings the real models gave for them (two correct, two with a mistake on the document, one soft photo on which both models misread the receipt number, one photo nobody can read), and a place to try a few documents of your own within a daily allowance
- a report that compares what was read with the known right answers of the sample documents (`compare.py`), including how many documents were marked OK although a value was read wrongly
- the two public test collections (`public_sets.py`): `python -m checked_extraction prepare fatura` and `prepare cord` take 100 pictures and their right answers out of the downloaded collections, and after a reading the tool counts how many of those answers it has right, field by field, with the pictures it turned away counted next to them
- automatic tests for all of the above (`tests/`); the tests use a stand-in for the AI model, so they need no key and no internet

Not done yet: the measured results on the two public test collections (FATURA invoices and CORD receipts).

Own test set (8 December 2026): 120 new invented invoices and receipts as PDFs with text inside, 60 correct and 60 with one mistake put in on purpose, read once by the real model. Every value was read as printed (7,776 of 7,776). 59 of the 60 mistakes were flagged; the one that passed is a wrong tax amount on a receipt whose prices include the tax, which happens to match another accepted way of working out that tax. None of the 60 correct documents was flagged. The readings, the right answers and the report are in `results/own_set`.

Runs against the real models (December 2026) used only this project's own invented samples: 42 documents in all. 14 were read as clean PDFs and as scans and phone photos at three levels of quality, from ordinary to unreadable; the other 28 were read as 126 pictures at chosen steps of blur. On clean PDFs every value was read as printed. On ordinary pictures every amount, quantity, date, name and document number was read as printed; one description came back with its quantity line added, and the second reader flagged it. All 7 mistakes put in on purpose were flagged, on the PDFs and on the ordinary pictures. On pictures too poor for a person to read, both models returned made-up values that add up, and the adding-up checks alone passed some of them; with two readers compared, all 14 such pictures were turned away. Two readers can also agree and be wrong: on three soft pictures (blur 20.6%, 20.9% and 21.6%) both models misread an invoice or receipt number in the same way in every reading, and reading again did not help. That is what the picture-quality measure is for. Over 154 pictures and 644 saved readings, no document number or date was misread at a blur of up to 20% (80 pictures); between 20% and 22% (41 pictures) those three numbers were, and all three were marked; above 22% (33 pictures), 14 had a misread number or date, and all 33 were turned away. With the lines at 20% and 22%, no result marked OK was wrong in any of these runs. Tried and removed: asking the models to name the values they could not make out (they named almost none, and never the misread ones).

## Known limits

1. **Tested only on invented documents.** Every test document so far was made by this project's own program: 42 invoices and receipts, 14 of them read as PDFs, and 154 scans and photos made from the 42. Real documents vary more: layouts, stamps, folds, shadows. No accuracy figure is claimed until the results on public test sets are published here.
2. **A wrong value that still adds up can pass.** The checks catch numbers that do not add up. If a value is read wrong in a way that still adds up, and both AI readers read it wrong in the same way, on a picture that measures as clear, it is marked OK. In the 154 test pictures, no document number or date was misread up to a blur of 20%, and no wrong result was marked OK at any blur. The first number misread by both readers came just above that line, at 20.6%, which is why the mark starts at 20%.
3. **On pictures, names, descriptions and dates are compared, not confirmed.** On a PDF with text inside, the supplier, the document number and the dates must appear in that text. A picture has no such text, so a name, a description or a date is only compared between the two readers. Where a payment term is printed ("Net 30"), the tool checks the number of days between the two dates, not the dates themselves.
4. **On a soft picture, only the number is marked.** Between 20% and 22% blur, the tool marks the invoice or receipt number for you to compare with the picture. In the tests, dates on such pictures were read right every time, but nothing in the tool confirms them.
5. **Some good pictures are turned away.** Above 22% blur a picture is turned away even if it would have been read right, and so is a picture where the two readers agree on less than 90% of it. Of the 33 test pictures above 22%, 14 had a misread number or date; the other 19 were turned away too. The rule: better to ask for a new photo than to hand back a wrong number.
6. **Version one reads typed invoices, receipts and credit notes in English.** Not handwriting, not other languages, not other kinds of document. Invoices of up to two pages were tested as PDFs; invoices of several pages as scans or photos are not tested yet. The test documents use one set of labels; invoices that use other words for the same thing (for example "Amount due" for "Balance due") are not tested yet.
7. **Section headings can be taken for item lines.** On an invoice grouped under headings, the reader twice took a heading for an item line. The sums caught it both times, so the document was not marked OK.
8. **It depends on Google's models.** When Google retires a model, the tool must be switched and tested again. The second reader, Gemini 3.1 Flash-Lite, has an earliest retirement date of 7 May 2027.

The demo page adds one more: it uses Google's free service, so Google may review what is sent, and all visitors share a small daily allowance.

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

## Licence and credits

MIT. Every business, person and number in the sample documents is invented.

Public test data, used with credit under CC BY 4.0 and not stored in this repository: FATURA (M. Limam, M. Dhiaf, Y. Kessentini, Digital Research Center of Sfax, zenodo.org/records/10371464) and CORD (S. Park and others, NAVER CLOVA, huggingface.co/datasets/naver-clova-ix/cord-v2). The folder `results/` holds what the tool read in them and the answers taken from them.
