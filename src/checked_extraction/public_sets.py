"""Public test collections: FATURA (invoices) and CORD (receipts).

Two jobs, both in plain code with no AI model:

prepare: take 100 documents out of a downloaded collection, write them as
picture files into a folder, and write answers.json next to them with the
right answers the collection gives, turned into plain values.

score: after the tool has read that folder, count how many of those answers
the tool has right, and write a report.

The collections give answers for some fields only, so a field is counted
only on documents where the collection has an answer for it. Which fields
count as main fields was ruled by Rash in QnA 13 (8 Dec 2026):
  FATURA  main: invoice number, invoice date, due date, total, supplier name
          other: subtotal, tax, discount
  CORD    main: total, subtotal, tax, and for each line its price and quantity
          other: the name of each line
The bar (at least 90% of main fields) is counted on the pictures the tool
gave values for; the pictures it turned away are counted next to it.

FATURA: Limam, Dhiaf, Kessentini, Digital Research Center of Sfax,
zenodo.org/records/10371464, licence CC BY 4.0.
CORD: Park et al., NAVER CLOVA, huggingface.co/datasets/naver-clova-ix/cord-v2,
licence CC BY 4.0.
"""

from __future__ import annotations

import io
import json
import random
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

from .export import Result
from .reader import DailyLimitReached, ReadingFailed
from .schema import ExtractedDocument

ANSWERS = "answers.json"
BAR = Decimal("90")                    # percent of main fields, on each collection (QnA 08 Q3)
BIG_PICTURE = 4 * 1024 * 1024          # a picture file larger than this is saved again as a JPEG

CREDIT = {
    "FATURA": "FATURA: M. Limam, M. Dhiaf, Y. Kessentini, Digital Research Center of Sfax. "
              "zenodo.org/records/10371464. Licence CC BY 4.0.",
    "CORD": "CORD: S. Park and others, NAVER CLOVA. huggingface.co/datasets/naver-clova-ix/cord-v2. "
            "Licence CC BY 4.0.",
}
MAIN = {
    "FATURA": ["number", "issue_date", "due_date", "total", "supplier_name"],
    "CORD": ["total", "subtotal", "tax", "line price", "line quantity"],
}
OTHER = {
    "FATURA": ["subtotal", "tax", "discount"],
    "CORD": ["line name"],
}
WORDS = {
    "number": "Invoice number", "issue_date": "Invoice date", "due_date": "Due date", "total": "Total",
    "supplier_name": "Supplier's name", "subtotal": "Subtotal", "tax": "Tax amount", "discount": "Discount amount",
    "line price": "Line: price", "line quantity": "Line: quantity", "line name": "Line: name of the item",
}


# ----------------------------------------------------------------------------------------------
# Turning what the collections print into plain values
# ----------------------------------------------------------------------------------------------

def _after_colon(text: str) -> str:
    return text.rsplit(":", 1)[-1] if ":" in text else text


def plain_amount(text) -> Optional[Decimal]:
    """An amount printed the English way: 'TOTAL : 1,441.14 EUR' -> 1441.14. None when there is no number."""
    found = re.findall(r"\d[\d,]*(?:\.\d+)?", _after_colon(str(text)))
    if not found:
        return None
    try:
        return Decimal(found[-1].replace(",", ""))
    except InvalidOperation:
        return None


def rupiah(text) -> Optional[Decimal]:
    """An amount as Indonesian receipts print it, as a plain number.

    '60.000' -> 60000; '24,000' -> 24000; 'Rp 165000.00' -> 165000; '48982.68' -> 48982.68; '@880' -> 880.
    A dot or comma followed by exactly three digits separates thousands; one followed by one or two
    digits at the end is the decimal mark. None when there is no number.
    """
    if text is None:
        return None
    raw = str(text)
    negative = "-" in raw or ("(" in raw and ")" in raw)
    found = re.findall(r"\d[\d.,]*\d|\d", raw)
    if not found:
        return None
    body = max(found, key=len)
    decimals = ""
    tail = re.search(r"[.,](\d{1,2})$", body)
    if tail:
        decimals, body = tail.group(1), body[:tail.start()]
    if re.search(r"[.,](?!\d{3}(?:[.,]|$))", body):        # a separator not followed by three digits: not a plain amount
        return None
    try:
        value = Decimal(re.sub(r"[.,]", "", body) + ("." + decimals if decimals else ""))
    except InvalidOperation:
        return None
    return -value if negative and value else value


def count_of(text) -> Optional[Decimal]:
    """A quantity as receipts print it: '1X', 'x1', '2', '1.00' -> a number."""
    found = re.search(r"\d+(?:[.,]\d+)?", str(text))
    if not found:
        return None
    try:
        return Decimal(found.group(0).replace(",", "."))
    except InvalidOperation:
        return None


def day_of(text) -> Optional[date]:
    """'Invoice Date: 05-Nov-2020' -> 2020-11-05."""
    found = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", str(text))
    if not found:
        return None
    try:
        return datetime.strptime("-".join(found.groups()), "%d-%b-%Y").date()
    except ValueError:
        return None


NUMBER_LABELS = ("invoice number", "invoice #", "invoice id")


def number_of(text) -> Optional[str]:
    """'INVOICE # INV/30-14/832' -> 'INV/30-14/832'. None when the label is not one of the known three."""
    t = " ".join(str(text).split())
    for label in NUMBER_LABELS:
        if t.lower().startswith(label):
            return t[len(label):].strip() or None
    return None


def _squash(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _words(text) -> str:
    return " ".join(str(text or "").casefold().split()).strip(" .,;:")


# ----------------------------------------------------------------------------------------------
# prepare
# ----------------------------------------------------------------------------------------------

def _text(entry) -> Optional[str]:
    return entry.get("text") if isinstance(entry, dict) and entry.get("text") else None


def fatura_answers(annotation: dict) -> dict:
    """One FATURA annotation (Original_Format) as plain values. A field the collection does not give is left out."""
    out: dict = {}
    values = {
        "number": number_of(_text(annotation.get("NUMBER")) or ""),
        "issue_date": day_of(_text(annotation.get("DATE")) or ""),
        "due_date": day_of(_text(annotation.get("DUE_DATE")) or ""),
        "total": plain_amount(_text(annotation.get("TOTAL")) or ""),
        "supplier_name": " ".join((_text(annotation.get("SELLER_NAME")) or "").split()) or None,
        "subtotal": plain_amount(_text(annotation.get("SUB_TOTAL")) or ""),
        "tax": plain_amount(_text(annotation.get("TAX")) or ""),
        "discount": plain_amount(_text(annotation.get("DISCOUNT")) or ""),
    }
    for name, value in values.items():
        if value is not None:
            out[name] = value.isoformat() if isinstance(value, date) else str(value)
    total_text = _text(annotation.get("TOTAL"))
    if total_text:
        out["total_printed_as"] = " ".join(total_text.split(":")[0].split())
    return out


def prepare_fatura(archive: Path | str, out_dir: Path | str, per_layout: int = 2, seed: int = 7127) -> int:
    """Write per_layout pictures of each of the 50 layouts, and answers.json. Returns how many pictures."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    documents = {}
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        root = next(n for n in names if n.endswith("/images/")).rsplit("images/", 1)[0]
        layouts = sorted({int(m.group(1)) for n in names if (m := re.search(r"/images/Template(\d+)_Instance\d+\.jpg$", n))})
        for layout in layouts:
            instances = sorted(int(m.group(1)) for n in names
                               if (m := re.search(rf"/images/Template{layout}_Instance(\d+)\.jpg$", n)))
            for instance in sorted(rng.sample(instances, per_layout)):
                stem = f"Template{layout}_Instance{instance}"
                (out_dir / f"{stem}.jpg").write_bytes(z.read(f"{root}images/{stem}.jpg"))
                annotation = json.loads(z.read(f"{root}Annotations/Original_Format/{stem}.json"))
                documents[f"{stem}.jpg"] = fatura_answers(annotation)
    _write_answers(out_dir, "FATURA", documents,
                   f"{per_layout} pictures from each of {len(layouts)} layouts, picked with random seed {seed}")
    return len(documents)


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _first_amount(value) -> Optional[str]:
    """CORD gives one text or a list of texts; the first that is an amount is the answer."""
    for text in _as_list(value):
        if isinstance(text, str) and rupiah(text) is not None:
            return text
    return None


def cord_answers(parse: dict) -> dict:
    """One CORD answer (gt_parse) as plain values: the texts as printed, kept as text."""
    out: dict = {}
    total = _first_amount((parse.get("total") or {}).get("total_price"))
    subtotal = _first_amount((parse.get("sub_total") or {}).get("subtotal_price"))
    tax = _first_amount((parse.get("sub_total") or {}).get("tax_price"))
    for name, value in (("total", total), ("subtotal", subtotal), ("tax", tax)):
        if value is not None:
            out[name] = value
    lines = []
    for item in _as_list(parse.get("menu")):
        if not isinstance(item, dict):
            continue
        price = _first_amount(item.get("price"))
        if price is None:
            continue                                    # a row with no price of its own is not counted
        line = {"price": price}
        names = [n for n in _as_list(item.get("nm")) if isinstance(n, str)]
        if names:
            line["name"] = " ".join(" ".join(names).split())
        counts = [c for c in _as_list(item.get("cnt")) if isinstance(c, str) and count_of(c) is not None]
        if counts:
            line["quantity"] = counts[0]
        lines.append(line)
    if lines:
        out["lines"] = lines
    return out


def prepare_cord(table: Path | str, out_dir: Path | str) -> int:
    """Write the pictures of CORD's test part as files, and answers.json. Returns how many pictures."""
    try:
        import pyarrow.parquet as pq       # comes with Streamlit; only this step needs it
    except ImportError as error:           # pragma: no cover
        raise ReadingFailed("This step needs the package pyarrow. Install the demo packages first: "
                            'pip install -e ".[dev,demo]"') from error
    from PIL import Image

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    documents, n = {}, 0
    source = pq.ParquetFile(str(table))
    for batch in source.iter_batches(batch_size=5):
        for row in batch.to_pylist():
            raw = row["image"]["bytes"]
            parse = json.loads(row["ground_truth"])["gt_parse"]
            saved_again = len(raw) > BIG_PICTURE
            if saved_again:                             # too large to send in one request: same size, saved as JPEG
                picture = Image.open(io.BytesIO(raw)).convert("RGB")
                name = f"cord_test_{n:03d}.jpg"
                picture.save(out_dir / name, "JPEG", quality=95)
            else:
                kind = "png" if raw[:4] == b"\x89PNG" else "jpg"
                name = f"cord_test_{n:03d}.{kind}"
                (out_dir / name).write_bytes(raw)
            answers = cord_answers(parse)
            if saved_again:
                answers["saved_again_as_jpeg"] = True
            documents[name] = answers
            n += 1
    _write_answers(out_dir, "CORD", documents, "the whole test part of the collection, in its own order")
    return n


def _write_answers(out_dir: Path, collection: str, documents: dict, how: str) -> None:
    content = {"collection": collection, "credit": CREDIT[collection], "picked": how, "documents": documents}
    (out_dir / ANSWERS).write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")


# ----------------------------------------------------------------------------------------------
# score
# ----------------------------------------------------------------------------------------------

@dataclass
class Miss:
    file: str
    field: str
    answer: str
    read: str


@dataclass
class Tally:
    """right / compared for each field. For CORD, 'shown' counts values that also have the right size."""

    right: dict = field(default_factory=dict)
    compared: dict = field(default_factory=dict)
    shown: dict = field(default_factory=dict)
    misses: list = field(default_factory=list)

    def add(self, name: str, ok: bool, file: str, answer, read, shown: Optional[bool] = None) -> None:
        self.compared[name] = self.compared.get(name, 0) + 1
        self.right[name] = self.right.get(name, 0) + (1 if ok else 0)
        if shown is not None:
            self.shown[name] = self.shown.get(name, 0) + (1 if shown else 0)
        if not ok:
            self.misses.append(Miss(file, name, str(answer), "nothing" if read is None else str(read)))

    def total(self, names: list[str], which: str = "right") -> tuple[int, int]:
        counts = getattr(self, which)
        return sum(counts.get(n, 0) for n in names), sum(self.compared.get(n, 0) for n in names)


def _same_number(a: Optional[Decimal], b: Optional[Decimal]) -> bool:
    return a is not None and b is not None and a == b


def score_fatura(file: str, answers: dict, doc: ExtractedDocument, tally: Tally) -> None:
    if "number" in answers:
        tally.add("number", _squash(doc.document_number) == _squash(answers["number"]), file,
                  answers["number"], doc.document_number)
    for name, read in (("issue_date", doc.issue_date), ("due_date", doc.due_date)):
        if name in answers:
            tally.add(name, read is not None and read.isoformat() == answers[name], file, answers[name], read)
    if "total" in answers:
        tally.add("total", _same_number(doc.total, Decimal(answers["total"])), file, answers["total"], doc.total)
    if "supplier_name" in answers:
        tally.add("supplier_name", _words(doc.supplier_name) == _words(answers["supplier_name"]), file,
                  answers["supplier_name"], doc.supplier_name)
    if "subtotal" in answers:
        tally.add("subtotal", _same_number(doc.subtotal, Decimal(answers["subtotal"])), file,
                  answers["subtotal"], doc.subtotal)
    if "tax" in answers:
        amounts = [t.amount for t in doc.taxes if t.amount is not None]
        tally.add("tax", any(a == Decimal(answers["tax"]) for a in amounts), file, answers["tax"],
                  ", ".join(str(a) for a in amounts) or None)
    if "discount" in answers:
        amounts = [abs(d.amount) for d in doc.discounts if d.amount is not None]
        tally.add("discount", any(a == Decimal(answers["discount"]) for a in amounts), file, answers["discount"],
                  ", ".join(str(a) for a in amounts) or None)


def _digits_and_size(answer_text: str, read: Optional[Decimal]) -> tuple[bool, bool]:
    """(the same digits were read, the tool also shows the right size).

    The tool reads '60.000' as sixty; the receipt means sixty thousand. The digits are right, the size is not.
    """
    answer = rupiah(answer_text)
    if read is None or answer is None:
        return False, False
    return rupiah(str(read)) == answer or read == answer, read == answer


def score_cord(file: str, answers: dict, doc: ExtractedDocument, tally: Tally) -> None:
    for name, read in (("total", doc.total), ("subtotal", doc.subtotal)):
        if name in answers:
            ok, size = _digits_and_size(answers[name], read)
            tally.add(name, ok, file, answers[name], read, shown=size)
    if "tax" in answers:
        amounts = [t.amount for t in doc.taxes if t.amount is not None]
        pairs = [_digits_and_size(answers["tax"], a) for a in amounts]
        tally.add("tax", any(ok for ok, _ in pairs), file, answers["tax"],
                  ", ".join(str(a) for a in amounts) or None, shown=any(size for _, size in pairs))
    free = list(doc.line_items)
    for line in answers.get("lines", []):
        candidates = [item for item in free if _digits_and_size(line["price"], item.amount)[0]]
        named = [item for item in candidates if _words(item.description) == _words(line.get("name"))]
        match = (named or candidates or [None])[0]
        if match is not None:
            free.remove(match)
        label = line.get("name") or line["price"]
        size = _digits_and_size(line["price"], match.amount)[1] if match is not None else False
        tally.add("line price", match is not None, file, f"{label}: {line['price']}",
                  match.amount if match is not None else None, shown=size)
        if "quantity" in line:
            read = match.quantity if match is not None else None
            tally.add("line quantity", _same_number(read, count_of(line["quantity"])), file,
                      f"{label}: {line['quantity']}", read)
        if "name" in line:
            read = match.description if match is not None else None
            tally.add("line name", match is not None and _words(read) == _words(line["name"]), file, line["name"], read)


SCORERS = {"FATURA": score_fatura, "CORD": score_cord}


def _share(right: int, compared: int) -> str:
    """Percent with one decimal, cut off and never rounded up."""
    if not compared:
        return "no answers given"
    tenths = right * 1000 // compared                    # whole tenths of a percent, cut off
    return f"{right} of {compared} ({tenths // 10}.{tenths % 10}%)"


def load_answers(folder: Path | str) -> dict:
    return json.loads((Path(folder) / ANSWERS).read_text(encoding="utf-8"))


def report(results: list[Result], answers: dict, waiting: int = 0) -> str:
    """The report of one public collection, as text. Numbers only; nothing here changes a result."""
    collection = answers["collection"]
    scorer, main, other = SCORERS[collection], MAIN[collection], OTHER[collection]
    documents = answers["documents"]
    given = [r for r in results if not r.turned_away and not _not_read(r)]
    away = [r for r in results if r.turned_away]
    failed = [r for r in results if _not_read(r)]
    tally, tally_away = Tally(), Tally()
    for r in given:
        if r.file_name in documents:
            scorer(r.file_name, documents[r.file_name], r.document, tally)
    for r in away:
        if r.file_name in documents:
            scorer(r.file_name, documents[r.file_name], r.document, tally_away)

    lines = [f"PUBLIC TEST SET REPORT: {collection}", answers["credit"], f"Pictures: {answers['picked']}.", ""]
    if waiting:
        lines += [f"NOT FINISHED: {waiting} pictures are still waiting to be read. The numbers below cover only the "
                  f"pictures read so far.", ""]
    ok = sum(1 for r in given if not r.flags)
    soft = sum(1 for r in given if any(f.code == "soft_picture" for f in r.flags))
    lines += [
        f"Pictures read: {len(results)} of {len(documents)}",
        f"  given values: {len(given)} ({ok} marked OK, {len(given) - ok} marked Check; "
        f"{soft} of them carry the soft-picture mark)",
        f"  turned away (Better picture needed): {len(away)}",
        f"  could not be read: {len(failed)}",
        "",
        "MAIN FIELDS, on the pictures that were given values (a field is counted only where the collection has an answer)",
    ]
    two = collection == "CORD"
    for name in main:
        lines.append(f"  {WORDS[name]}: {_share(tally.right.get(name, 0), tally.compared.get(name, 0))}"
                     + (_size_note(tally, name) if two else ""))
    right, compared = tally.total(main)
    lines.append(f"  ALL MAIN FIELDS: {_share(right, compared)}")
    lines.append(f"  Bar: at least {BAR}%. {_bar(right, compared)}")
    if two:
        size_right = sum(tally.shown[n] if n in tally.shown else tally.right.get(n, 0) for n in main)
        lines += [
            "",
            "  The same count when an amount must also have the right SIZE as the tool shows it. Indonesian",
            "  receipts print sixty thousand as 60.000; this version reads English-style numbers and takes that",
            "  as sixty. The digits are read right, the size is a thousand times too small.",
            f"  ALL MAIN FIELDS, right size too: {_share(size_right, compared)}. {_bar(size_right, compared)}",
        ]
    lines += ["", "OTHER FIELDS, same pictures"]
    for name in other:
        lines.append(f"  {WORDS[name]}: {_share(tally.right.get(name, 0), tally.compared.get(name, 0))}")
    if collection == "FATURA":
        elsewhere = sum(1 for r in given if r.file_name in documents
                        and documents[r.file_name].get("total_printed_as", "TOTAL").upper() != "TOTAL")
        lines += ["", f"Note: on {elsewhere} of these invoices the collection's total is printed under the label "
                      f"BALANCE DUE. The total counts as right only when the tool has it in its Total field.",
                  "Note: the amounts in this collection are made up at random and mostly do not add up, so most of "
                  "these invoices are marked Check. That is the checks working, not a false alarm."]
    if away:
        right_away, compared_away = tally_away.total(main)
        lines += ["", "FOR INFORMATION ONLY: the pictures that were turned away. Their values are not given to the user.",
                  f"  Main fields the usual reader had right on them: {_share(right_away, compared_away)}"]
    lines += ["", f"Every difference on the pictures that were given values ({len(tally.misses)}):  "
                  f"file | field | the collection's answer | read"]
    lines += [f"  {m.file} | {WORDS.get(m.field, m.field)} | {m.answer} | {m.read}" for m in tally.misses] or ["  none"]
    lines += ["", "Turned away, and why:"]
    lines += [f"  {r.file_name}: {r.flags[0].reason}" for r in away] or ["  none"]
    if failed:
        lines += ["", "Could not be read:"] + [f"  {r.file_name}: {r.flags[0].reason}" for r in failed]
    return "\n".join(lines) + "\n"


def _not_read(result: Result) -> bool:
    return any(f.code == "not_read" for f in result.flags)


def _size_note(tally: Tally, name: str) -> str:
    if name not in tally.shown:
        return ""
    return f"; right size too: {tally.shown[name]}"


def _bar(right: int, compared: int) -> str:
    if not compared:
        return "Nothing to compare."
    return "MET." if Decimal(right) * 100 >= BAR * compared else "MISSED."


class _SavedOnly:
    """Stands where a reader would: only readings saved earlier are used, nothing is sent."""

    def read(self, path):
        raise DailyLimitReached("not read yet")


def score_folder(source: Path | str, out_dir: Path | str) -> tuple[str, int]:
    """Count again from the saved readings, sending nothing. Returns the report and how many pictures still wait."""
    from .run import run

    results, waiting = run(source, out_dir, reader=_SavedOnly(), second=_SavedOnly(), say=lambda line: None,
                           read_twice=True)
    return report(results, load_answers(source), waiting=len(waiting)), len(waiting)
