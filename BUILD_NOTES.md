# BUILD_NOTES: why this tool is built the way it is

Version one, December 2026. These notes give each decision and its reason in plain words, in the order a client is likely to ask. The results are in the README under Results, and what the tool cannot do is there under Known limits.

## What the tool does

1. **The AI reads; ordinary code checks.** An AI model is good at reading a page and unreliable at arithmetic. So the model only copies what is printed, as text, and never adds, corrects or judges. Code turns the text into exact numbers and does every sum. Code that adds is right every time, and it can say which number does not fit.
2. **The model is told to copy mistakes too.** If it "fixed" a wrong total, the checks would have nothing to catch and the owner would never learn that the invoice was wrong.
3. **Three results only.** OK: the numbers add up. Check: something does not, with one sentence saying what. Better picture needed: the picture cannot be trusted, so no values are given at all.
4. **OK must mean the sums were really checked.** If nothing could be checked, or the reader names something this version cannot handle (a second currency, handwritten changes), the row is marked Check with that reason.

## The checks

5. **What is checked.** Each line (quantity times price), the lines against the subtotal, sections against their own subtotals, each tax against its rate, discounts and extra charges, the total, deposit and balance due, the order of the dates, and printed payment terms against the two dates.
6. **One cent of difference is accepted, two are marked.** Tax is often rounded on each line and again on the total, which can move the last cent.
7. **Tax inside the prices or added on top.** When the document does not say, both ways of working it out are accepted. Otherwise every shop receipt would be marked and the real mistakes buried. This tolerance is also where the one planted mistake of 60 slipped through.
8. **A PDF with text inside is checked against its own text.** Every number, the supplier, the document number and the dates must be found in the text stored in the file. That catches a value the model made up. A scan or a photo has no such text, which is why pictures get the protections in B3.
9. **Amounts are shown as printed.** An amount with two decimals or fewer is never rounded. One with more is shown to two decimals, and a separate sheet lists the printed value next to the shown one. The checks always use the printed values.
10. **Money is held as exact decimals.** Ordinary computer numbers make tiny errors (0.1 + 0.2 comes out as 0.30000000000000004). Exact decimals do not, so a difference of one cent is always real.

## Scans and photos: why two readers and a blur measure

11. **What the first runs on poor pictures showed (5 December 2026).** On a page nobody can read, the models returned values anyway, many of them made up, and made-up values add up. With the sums alone, 3 of 14 such pictures (usual model) and 5 of 14 (second model) were marked OK, all wrong. Sums do not protect against a page that was not really read.
12. **Two different models read every picture.** Their readings are compared field by field. Where they differ, the value is marked. Where they agree on less than 90% of the fields, the picture is turned away and gets no values. A second, different model makes different mistakes; the same model asked twice mostly repeats itself.
13. **Two readers can agree and both be wrong.** Blur can turn a 6 into an 8 for both. It happened on three soft pictures, and reading again did not help. No reader can get that back, so the picture itself is measured in code: how wide the blurred edge of a letter is, as a share of the letter's height.
14. **The two lines sit at 20% and 22%**, set from 154 pictures. Above 20% the invoice or receipt number is marked for a look. Above 22% the picture is turned away.
15. **Only that one number is marked, not whole columns.** A warning on every scan was considered and refused: a warning on everything is an excuse, not a protection. On soft pictures the number was the only value read wrongly without another check noticing.
16. **The usual model reads each picture twice.** A field on which its own two readings differ is marked. With the blur measure in, it changed no result on the invented pictures; it stays because it is the one protection that does not depend on that measure. It costs a third request for each picture.
17. **Tried and removed.** Asking the models to name what they could not make out: in 252 readings they did so once, and never on the numbers they had misread. Rules on the shape of document numbers: they caught 1 of 16 misread numbers, because a misread digit keeps the shape.

## How it was tested

18. **Our own test documents are made by a program.** So every number is known to be right, or wrong in exactly one known place. That is how mistakes caught and false alarms can be counted.
19. **Two public collections, so the proof is not only our own documents.** FATURA (invoice pictures in 50 layouts) and CORD (real receipt photos), both open to use with credit. A third, SROIE, was dropped: permission to use it could not be confirmed.
20. **The bars and the main fields were fixed before the runs**: main fields at least 90% right, planted mistakes caught at least 95%, correct documents marked by mistake at most 10%.
21. **Every number is counted by the program from saved files.** The readings are in the folder results/. One command counts them again and sends nothing to Google, so anyone can check the table.
22. **The receipt result is published with both counts**, digits and size, so that a reader sees both.

## The tools, and why these

23. **Gemini 3.5 Flash-Lite reads; Gemini 3.1 Flash-Lite is the second reader.** They are the models whose daily allowance in the Google project used here (500 requests each) is large enough to test with and to run a public demo. The larger models allow 20 a day.
24. **No agent framework.** The tool is a fixed sequence: take in, read, check, hand back. A framework would add parts to explain and nothing a buyer sees.
25. **The other parts, one line each.** pypdf reads the text inside a PDF; it was chosen over the better-known PyMuPDF because that one's licence would oblige anyone passing the tool on to publish their changes. openpyxl writes the Excel file. Streamlit shows the page and hosts the demo. pytest runs 154 automatic tests, which use a stand-in for the AI model and need no key and no internet.

## Keys, cost and privacy: what a client asks first

26. **What a key is.** A long password that lets a program use Google's AI on one Google account. It is kept in one file on the computer that runs the tool, or in the settings of the online page. It is never in the code and never on GitHub, and the program removes it from any error message.
27. **Which Google service.** On a key without billing, Google may review what is sent and use it to improve its products. On the paid service, Google's pricing page says, it does not. So real business documents belong on a paid key, and that key is the client's own. The seller never holds a client's key.
28. **What the paid service costs the client.** About USD 2.20 for 1,000 one-page PDFs with text inside, and about USD 4.85 for 1,000 pictures read three times: about half a US cent a picture. Worked out from our own runs. The client pays Google directly.
29. **Google is asked not to keep the request.** A setting on every request. It is separate from the question which Google service the key is on.

## When Google refuses or is busy

30. **Nothing is lost when a run stops.** Each reading is saved as soon as it is done. Starting the same command again carries on and spends no request twice.
31. **The tool keeps to Google's pace.** At most one request every 4.5 seconds, which stays under the limit of 15 a minute that Google sets for the project used here.
32. **A refusal ends the run cleanly.** When the day's allowance is used up, Google refuses. The tool waits 65 seconds twice, saying so, then stops with Google's own words on the screen. Until 10 December 2026 Google's own library did this waiting in silence, once for over half an hour; that is what stopped two of the test runs. The library is now given one attempt only, and the waiting is done by the tool.
33. **A busy model is waited for** (built on 11 December 2026). When Google answers that a model is busy, the tool waits 15, 45 and 90 seconds, says each wait on the screen, and tries again each time. If the model still does not answer, that document is left for the next run. Two refinements: after one document has used all three waits, the following documents wait only once, for 15 seconds, until the model answers again, so that a model that is down for an hour does not cost two and a half minutes for every document; and the 65-second wait of the note above is now also said on the screen.

## What it does not do

34. The ten limits in the README are the answer to "what can it not do". They are kept in one place, so they are not repeated here.

## The demo page and a client's own page

35. **One page, two uses** (built on 23 December 2026). The public demo and a client's own page are the same program. Three settings, kept next to the key and never in the code, say which of the two it is, how many files may be uploaded at a time, and where the page stops for the day. So a client's page is the tested program, not a second copy that could drift from it, and it cannot show the demo's warnings by mistake: the tests open the page both ways. A setting written wrongly stops the page with one sentence that names it.
36. **A client's page runs on the client's own computer** (decided on 23 December 2026). The service that hosts the public demo does not allow a business to process documents with personal details there, and no financial information at all. A page on the client's own computer needs no host: the documents go from that computer straight to Google on the client's own key, nothing can be put to sleep or removed, and the seller has no access at any time. The price: it works on one computer, on Windows in version one, and Python must be installed on it. A hosted page under the client's own Google account is the next step once orders ask for it.
37. **Two small Windows files, one program behind them.** The files a client double-clicks only find Python and hand over. Everything else (installing, the file for the key, starting the page for that computer only, a report for when something fails) is one Python program, so it is covered by the tests. The report never contains the key.
