# Checked document extraction

**Your invoices and receipts in one spreadsheet, with every number checked.**

Send in your invoices and receipts: PDFs, scans or phone photos. You get back one Excel file and one CSV file (a plain spreadsheet file that any accounting program can import), with a row for each document: supplier, document number, dates, each line, taxes and totals.

Every number is then checked in plain code, not by the AI: each line must equal quantity times price, the lines must add up to the subtotal, each tax must match its rate, and everything must come to the total. A document whose numbers add up is marked OK. One that does not is marked Check, with one sentence saying what is wrong, so you only look at those.

Scans and photos get extra care, because a picture has no text inside to check against. Each one is read by two different AI models, and the tool measures how sharp the picture is. Where the two readers disagree, that value is marked. On a slightly soft picture, the invoice or receipt number is marked for you to compare with the picture. A picture too soft to trust gets no values at all, only a request for a sharper scan or photo. The tool would rather ask than guess.

What it is not:

- It does not replace your accountant or your accounting program. It prepares the data you put into them.
- It does not pay, approve, post or send anything.
- Version one reads typed invoices, receipts and credit notes in English. Not handwriting, not other languages, not quotes, purchase orders, bank statements or forms.

**Try it:** https://checked-document-extraction.streamlit.app (six example documents; a few uploads a day; Google may review what is uploaded there, so invented or public documents only). The live demo is not offered to visitors in the United Kingdom, the European Economic Area or Switzerland; the results published below show the same.

**Status: version one (December 2026).** What it was tested on is under Results; what it cannot do is under Known limits.

## How it works

![How it works: you send invoices and receipts, AI reads them and code checks every sum, and you see which ones to check](docs/how_it_works.png)

- the field list read from each document (`src/checked_extraction/schema.py`): lines, sections with their own subtotals, any number of taxes, discounts, extra charges, deposit and balance due
- the checks, in plain code, with no AI model involved (`checks.py`): the sums; for a PDF with text inside, every number, the supplier, the document number and the dates must be written in that text; where a document prints its payment terms as a number of days ("Net 30"), the document date plus those days must give the due date (this checks the days between the two dates, not the dates themselves)
- the Excel and CSV output (`export.py`): the first sheet starts with one line that counts the results, and pictures that were turned away are listed on a sheet of their own with one sentence each; with the rule for showing amounts (`rounding.py`): an amount is shown as printed unless it has more than two decimals; whole numbers only on request; every rounded amount is listed next to its printed value
- a maker of sample documents for invented businesses, with and without a mistake put in on purpose (`samples.py`): one or several taxes, tax rates per line, sections, discounts, delivery charges, deposits, credit notes, two-page invoices; and the same documents as scans and phone photos at three levels of quality, from ordinary to unreadable, or as a "ladder" of pictures at chosen softness values
- the reading step (`reader.py`): one request per reading to Google's Gemini 3.5 Flash-Lite, which copies what is printed as text; turning that text into exact numbers is done in code (`amounts.py`). When Google answers that a model is busy, the tool waits 15, 45 and then 90 seconds and says so on the screen; if the model still does not answer, that document is left for the next run
- running a whole folder (`run.py`, `python -m checked_extraction read <folder>`): each reading is saved as it is done, so a stopped run carries on where it left off
- two readers for scans and photos (`crosscheck.py`): a picture has no text inside to check numbers against, and a model may fill in values on a page it cannot read, so every picture is read by two different models; a field where they differ is flagged with both values, and a picture on which they agree in fewer than 90% of the filled-in fields is turned away with the status "Better picture needed" and no values; the usual model also reads each picture twice, and a field on which its own two readings differ is flagged
- a picture-quality measure in code (`picture.py`): for every scan and photo, how wide the blurred edge of a letter is as a share of the letter's height. Two models can agree on a value and both be wrong when the blur has removed the difference between a 6 and an 8; no reader can get that back, so the picture itself is measured. Above the first line (20%) the invoice or receipt number is marked on that document, with one sentence asking to compare it with the picture; above the second (22%) the picture is turned away. How the lines were set is described below
- a demo screen (`app.py`, `demo.py`): six example documents with the readings the real models gave for them (two correct, two with a mistake on the document, one soft photo on which both models misread the receipt number, one photo nobody can read), and a place to try a few documents of your own within a daily allowance; three settings turn the same screen into someone's own page (see Settings for your own page), and `own_page.py` with two Windows files installs and starts such a page on one's own computer
- a report that compares what was read with the known right answers of the sample documents (`compare.py`), including how many documents were marked OK although a value was read wrongly
- the two public test collections (`public_sets.py`): `python -m checked_extraction prepare fatura` and `prepare cord` take 100 pictures and their right answers out of the downloaded collections, and after a reading the tool counts how many of those answers it has right, field by field, with the pictures it turned away counted next to them
- automatic tests for all of the above (`tests/`); the tests use a stand-in for the AI model, so they need no key and no internet

## Results

Every number below is counted by the tool's own report from files stored in the folder `results/`; the readings behind each number are stored there too. Nothing is rounded up. The bars were set before the tests were run.

| Test | Documents | Result | Bar |
|---|---|---|---|
| Own test set: invented invoices and receipts, as PDFs with text inside (8 December 2026) | 120: 60 correct, 60 with one mistake put in on purpose | Values read as printed: 7,776 of 7,776. Mistakes caught: 59 of 60 (98.3%). Correct documents marked by mistake: 0 of 60. Marked OK although a value was read wrongly: 0 of 61. | Mistakes caught, at least 95%: met. Marked by mistake, at most 10%: met. |
| FATURA: a public collection of computer-made invoice pictures (9 December 2026) | 100: 2 from each of its 50 layouts | Given values: 84. Turned away: 16. Main fields right on the 84: 325 of 333 (97.5%). Invoice number 74 of 74, invoice date 83 of 83, due date 50 of 50, total 60 of 67, supplier's name 58 of 59. | Main fields, at least 90%: met. |
| CORD: a public collection of real receipt photos from Indonesia (9 to 23 December 2026) | 100: the whole test part of the collection | Given values: 30. Turned away: 70. Main fields on the 30, digits read right: 247 of 247 (100%). Total 29 of 29, subtotal 20 of 20, tax 16 of 16, line price 93 of 93, line quantity 89 of 89. With the amount also shown at its right size: 198 of 247 (80.1%). | Main fields, at least 90%: met for the digits, missed for the size. |
| Earlier runs on invented pictures (5 and 6 December 2026) | 154 scans and photos made from 42 invented documents, at chosen levels of blur | No result marked OK was wrong. Up to 20% blur (80 pictures) no document number or date was misread. Between 20% and 22% (41 pictures) three numbers were, and all three were marked. Above 22% all 33 pictures were turned away. | None. These runs were used to set the two blur lines, so they are not a test of them. |

How to read these numbers:

- **Main fields.** They were chosen before the runs. For FATURA: invoice number, invoice date, due date, total and supplier's name. For CORD: total, subtotal, tax, and each line's price and quantity. A field is counted only where the collection gives an answer for it, and only on pictures that were given values.
- **The 16 invoices turned away are sharp pictures.** On layouts the two AI readers had not met, they agreed on less than 90% of the fields, or the usual reader's two readings differed. The tool then asks for "a sharper scan or photo", which is the wrong advice for these. On those 16 the usual reader had 58 of 59 main fields right, so the cost of the rule here was good pictures turned away, not wrong values handed back.
- **The 7 invoice totals counted as wrong** were printed only under the words "Balance due". The amount was read right and put in the balance-due column; the Total cell stayed empty.
- **The 70 receipt photos turned away.** 47 measure above the blur line of 22%; the makers of the collection blurred shop names and other details on purpose, and the measure counts that as blur. The other 23 were turned away because the readers disagreed or the usual reader's two readings differed. On the 70 the usual reader had 400 of 415 main fields right.
- **Digits and size.** Indonesian receipts print sixty thousand as "60.000". Version one reads numbers the English way and takes that as 60. The digits were read right in 247 of 247 main fields; the amount is shown at its right size in 198. Quantities are not affected.
- **Two readers for every photo, in the end.** On 10 and 11 December Google's second model answered "currently experiencing high demand" for 34 of the 100 receipt photos. It was asked again on 23 December and answered, so all 100 were judged by two readers. With the second reader, 8 more photos were turned away than with one.
- **No public document was marked OK.** FATURA's amounts are made up at random and mostly do not add up, so the checks mark them, as they should. On the receipts the shop name or the date is blurred out in the collection: no date was found on 29 of the 30 and no shop name on 23. The public collections therefore measure the reading; the split between OK and Check is measured by the own test set (61 OK, 59 Check).
- **What a reading costs on Google's paid service**, worked out from the token counts Google reported for these runs and Google's list prices of 5 December 2026 (nothing was spent): about USD 2.20 for 1,000 one-page PDFs with text inside, and about USD 4.85 for 1,000 invoice pictures, each read three times. About half a US cent a picture.

## Known limits

1. **The tests are not your documents.** The own test set and the 154 pictures were made by this project's own program. FATURA's invoices are computer-made. CORD's receipts are real photos, but from one country. Real documents vary more: layouts, stamps, folds, shadows, handwriting on top. That is why every job starts with a test on the client's own documents.
2. **A wrong value that still adds up can pass.** The checks catch numbers that do not add up. If a value is read wrong in a way that still adds up, and both AI readers read it wrong in the same way, on a picture that measures as clear, it is marked OK. In the 154 test pictures, no document number or date was misread up to a blur of 20%, and no wrong result was marked OK at any blur. The first number misread by both readers came just above that line, at 20.6%, which is why the mark starts at 20%. In the own test set one planted mistake of 60 passed: a wrong tax amount on a receipt whose prices include the tax, which happened to match another accepted way of working out that tax.
3. **On pictures, names, descriptions and dates are compared, not confirmed.** On a PDF with text inside, the supplier, the document number and the dates must appear in that text. A picture has no such text, so a name, a description or a date is only compared between the two readers. Where a payment term is printed ("Net 30"), the tool checks the number of days between the two dates, not the dates themselves.
4. **On a soft picture, only the number is marked.** Between 20% and 22% blur, the tool marks the invoice or receipt number for you to compare with the picture. In the tests, dates on such pictures were read right every time, but nothing in the tool confirms them.
5. **Some good pictures are turned away.** Above 22% blur a picture is turned away even if it would have been read right, and so is a picture where the two readers agree on less than 90% of it. In the public tests, 16 of 100 sharp invoice pictures were turned away because the readers disagreed on layouts new to them, and the message there wrongly asks for a sharper picture. Of 100 real receipt photos, 70 were turned away, 47 of them above the blur line. The rule: better to ask again than to hand back a wrong number.
6. **Version one reads typed invoices, receipts and credit notes in English, with numbers written the English way (1,234.56).** Not handwriting, not other languages, not other kinds of document. The continental way of writing numbers is recognised when both marks are printed ("1.234,56") or a comma is followed by one or two digits ("12,50"), but this has not been tested on real documents. An amount printed with a point before three digits and nothing after it ("60.000" for sixty thousand, usual in Indonesia and common for whole amounts in continental Europe) is taken as 60. Invoices of up to two pages were tested as PDFs; invoices of several pages as scans or photos are not tested yet.
7. **A total printed only as "Balance due" lands in the balance-due column.** On 7 of 8 such public invoices the amount was read right, but the Total cell stayed empty. Other words for the same field are covered only as far as the 50 public layouts used them.
8. **Section headings can be taken for item lines.** On an invoice grouped under headings, the reader twice took a heading for an item line. The sums caught it both times, so the document was not marked OK.
9. **It depends on Google's models and on Google's allowance.** When Google retires a model, the tool must be switched and tested again; the second reader, Gemini 3.1 Flash-Lite, has an earliest retirement date of 7 May 2027. On 10 and 11 December 2026 that model answered "experiencing high demand" for hours; a picture read at such a time is marked Check, with the note that the second reader could not read it. The Google project behind the tests and the demo allows 500 requests a day for each model, every attempt counted: about 160 pictures a day.
10. **Google may review what is uploaded to the demo page.** So upload only invented or public documents. All visitors share 60 requests a day. The page goes to sleep after 12 hours without a visitor; the next visitor wakes it with one click.

## Other public projects

Other public projects also read invoices with an AI model and check them in code, for example InvoiceIQ (github.com/sampro14/invoiceiq) and invoice-extractor (github.com/alessandro-zanni/invoice-extractor), both read on 2 December 2026. This project puts three things first: a spreadsheet a shop owner can open (Excel and CSV, with the reason written next to every marked cell); whole folders in one run, which can stop and carry on; and results published with every reading behind them.

Why each part of the tool is built the way it is: see [BUILD_NOTES.md](BUILD_NOTES.md).

## Run it

You need your own Gemini key (from aistudio.google.com). Put one line in a file named `.env` in this folder: `GEMINI_API_KEY=your key`. The file is in `.gitignore` and never leaves your computer.

```
pip install -e ".[dev]"
python -m checked_extraction read samples_out
```

PDF files with text inside take one request each. Scans and photos take three: two to Gemini 3.5 Flash-Lite and one to Gemini 3.1 Flash-Lite. Add `--read-once` to make it two.

Unless your key is on Google's paid service, Google may review what is sent to the model, so send only documents that are not confidential.

## Run the demo on your own computer

```
pip install -e ".[demo]"
streamlit run app.py
```

The Examples tab needs no key and sends nothing. The folder `examples/` holds the six documents and, in `examples/reading/`, what the two models read in them in December 2026.

## Your own page, on your own Windows computer

The public demo's host does not allow a business to put real documents with personal details through it. So your own page is not hosted anywhere: it runs on your own computer, and your documents go from there straight to Google's AI service, on your own Gemini key.

1. Install Python 3.14 from python.org (3.12 and 3.13 fit too).
2. Download this repository (the green Code button, then Download ZIP) and unpack it.
3. Double-click `install_windows.bat`. It takes a few minutes and needs the internet. At the end Notepad opens the file `.env`: put your Gemini key in it, save and close.
4. Double-click `start_windows.bat`. The page opens in your browser, at an address that works on this computer only. To stop it, close the black window.

If something does not work, the file `own_page_report.txt` says what a helper needs to know; your key is never written into it. The install and every start write it, and `python own_page.py check` writes it at any time. On a Mac or on Linux the same program is run as `python own_page.py install` and `python own_page.py start`.

New in December 2026. Tested on Linux, and on one Windows 11 laptop with Python 3.14 (23 December 2026): there the install, the start and a reading of the six example documents worked as described. Other Windows computers and Macs have not been tried yet.

## Settings for your own page

With nothing set, the screen is the public demo. Three settings turn the same screen into your own page, on your own Gemini key. They are kept where the key is kept: with the two Windows files, as lines in the file `.env`; otherwise in the environment of the computer that runs the page, or in the secret settings of the service that hosts it. The numbers below are examples.

| Setting | What it does | If left out |
|---|---|---|
| `PAGE_KIND = "own"` | Takes away the "Demo only" warning and the lines about what Google may review, and puts the upload tab first. | `"demo"` |
| `PAGE_MAX_FILES = 20` | How many files can be uploaded in one go (1 to 50). | 5 |
| `PAGE_DAILY_REQUESTS = 300` | Where the page stops for the day. A PDF with text inside takes one request, a scan or photo three. | 60 |

The daily stop is a guard against a mistake, not a guarantee: the count starts again when the page restarts. More than five files in one go has been tested with a stand-in for the AI models only, not yet with the real ones.

## Run the tests

```
pip install -e ".[dev]"
pytest
```

## Licence and credits

MIT. Every business, person and number in the sample documents is invented.

Public test data, used with credit under CC BY 4.0 and not stored in this repository: FATURA (M. Limam, M. Dhiaf, Y. Kessentini, Digital Research Center of Sfax, zenodo.org/records/10371464) and CORD (S. Park and others, NAVER CLOVA, huggingface.co/datasets/naver-clova-ix/cord-v2). The folder `results/` holds what the tool read in them and the answers taken from them.
