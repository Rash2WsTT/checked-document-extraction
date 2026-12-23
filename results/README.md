# Results

Every number in the results table of this project comes from a file in this folder. Nothing here is edited by hand.

- `own_set/`: 120 invented invoices and receipts made by this project's own program (60 correct, 60 with one mistake put in on purpose), read on 8 December 2026. `truth.json` holds the right answers, `readings/` what the model read in each document, `report.txt` the count, `usage.json` what Google reported for each request.
- `fatura_100/`: 100 invoices of the public collection FATURA, 2 from each of its 50 layouts (picked with random seed 7127).
- `cord_100/`: the 100 receipts of the test part of the public collection CORD.
  On 10 December 2026 all 100 photos were read by the usual model, but for 41 of them (`cord_test_058` to `cord_test_099`, without `085`) the second model answered "currently experiencing high demand" on every try, so those 41 were judged by one reader. The second model was asked again on 11 and 23 December 2026; on 23 December the last 34 second readings came through, so `second_readings/` now holds 100 files and `public_report.txt` is final. `second_readings/` shows the state: with 59 files the 41 are still missing and `public_report.txt` counts them as judged by one reader; with 100 files every photo was judged by two readers and the report is final.

For the two public collections, `answers.json` holds the right answers taken from the collection, `readings/`, `second_readings/` and `repeat_readings/` what the two models read, `picture_quality.json` the measured blur of each picture, and `public_report.txt` the count. The pictures themselves are not stored here; `python -m checked_extraction prepare fatura` and `prepare cord` take the same pictures out of the downloaded collections again.

Credits. FATURA: M. Limam, M. Dhiaf, Y. Kessentini, Digital Research Center of Sfax, zenodo.org/records/10371464, licence CC BY 4.0. CORD: S. Park and others, NAVER CLOVA, huggingface.co/datasets/naver-clova-ix/cord-v2, licence CC BY 4.0. The answers and readings stored here are derived from those collections and are shared under the same licence.
