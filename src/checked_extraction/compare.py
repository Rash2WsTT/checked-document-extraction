"""Comparing what was read with the known right answers (for test documents only).

For sample and test documents the right answers are known. This module counts,
field by field, how many were read correctly, and lists every difference.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .export import Result
from .schema import ExtractedDocument

HEADER_FIELDS = ["doc_type", "is_credit_note", "supplier_name", "document_number", "issue_date", "due_date",
                 "payment_terms", "currency", "subtotal", "rounding", "total", "tax_included", "amount_paid", "balance_due"]
LIST_FIELDS = {
    "line_items": ["section", "description", "quantity", "unit_price", "discount", "tax_rate", "amount"],
    "sections": ["name", "subtotal"],
    "discounts": ["label", "amount"],
    "charges": ["label", "amount"],
    "taxes": ["label", "rate", "amount", "withheld"],
}


@dataclass(frozen=True)
class Difference:
    file_name: str
    field: str
    printed: str
    read: str


def _same(a, b) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        squash = lambda s: re.sub(r"[\W_]+", " ", s).strip().casefold()
        return squash(a) == squash(b)
    return a == b


def compare(file_name: str, truth: ExtractedDocument, read: ExtractedDocument) -> tuple[dict[str, list[int]], list[Difference]]:
    """Returns, per field name, [right, compared], and the list of differences."""
    counts: dict[str, list[int]] = {}
    differences: list[Difference] = []

    def note(name, where, expected, got):
        tally = counts.setdefault(name, [0, 0])
        tally[1] += 1
        if _same(expected, got):
            tally[0] += 1
        else:
            differences.append(Difference(file_name, where, str(expected), str(got)))

    for name in HEADER_FIELDS:
        note(name, name, getattr(truth, name), getattr(read, name))
    for group, fields in LIST_FIELDS.items():
        expected, got = getattr(truth, group), getattr(read, group)
        note(f"{group} (how many)", f"{group} (how many)", len(expected), len(got))
        for i, (e, g) in enumerate(zip(expected, got), start=1):
            for f in fields:
                note(f"{group}.{f}", f"{group}[{i}].{f}", getattr(e, f), getattr(g, f))
    return counts, differences


def load_truth(path: Path | str) -> dict[str, tuple[ExtractedDocument, str | None]]:
    """truth.json as written by the sample maker: file name -> (right answers, planted mistake or None)."""
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    return {e["file"]: (ExtractedDocument.model_validate(e["document"]), e.get("planted")) for e in entries}


def report(results: list[Result], truth_path: Path | str) -> str:
    """A plain-text report: how much was read correctly, and what the checks did."""
    truth = load_truth(truth_path)
    totals: dict[str, list[int]] = {}
    differences: list[Difference] = []
    fully_right = compared_docs = 0
    marked_ok = turned_away = 0
    silent: list[str] = []                       # marked OK although a value was read wrongly
    clean = clean_flagged = planted = planted_flagged = 0
    for r in results:
        if r.file_name not in truth:
            continue
        expected, mistake = truth[r.file_name]
        counts, diffs = compare(r.file_name, expected, r.document)
        compared_docs += 1
        fully_right += not diffs
        differences += diffs
        turned_away += r.turned_away
        if not r.flags:
            marked_ok += 1
            if diffs:
                silent.append(r.file_name)
        for name, (right, seen) in counts.items():
            tally = totals.setdefault(name, [0, 0])
            tally[0] += right
            tally[1] += seen
        if mistake:
            planted += 1
            planted_flagged += bool(r.flags)
        else:
            clean += 1
            clean_flagged += bool(r.flags) and not r.turned_away

    right = sum(t[0] for t in totals.values())
    seen = sum(t[1] for t in totals.values())
    pct = lambda a, b: f"{100 * a / b:.1f}%" if b else "-"
    out = [
        "READING REPORT (sample documents with known right answers)",
        "",
        f"Documents compared: {compared_docs}",
        f"Documents with every field read correctly: {fully_right} of {compared_docs}",
        f"Fields read correctly: {right} of {seen} ({pct(right, seen)})",
        "",
        "What the checks did:",
        f"  Documents with a planted mistake that were marked Check or turned away: {planted_flagged} of {planted}",
        f"  Correct documents that were marked Check (false alarms): {clean_flagged} of {clean}",
        f"  Documents marked OK although a value was read wrongly (silent mistakes): {len(silent)} of {marked_ok} marked OK",
        f"  Pictures turned away as too poor to read (Better picture needed): {turned_away} of {compared_docs}",
        "",
        "By field (read correctly / compared):",
    ]
    out += [f"  {name}: {a} / {b}" for name, (a, b) in sorted(totals.items())]
    out += ["", f"Differences ({len(differences)}):  file | field | printed | read"]
    out += [f"  {d.file_name} | {d.field} | {d.printed} | {d.read}" for d in differences] or ["  none"]
    out += ["", f"Marked OK although a value was read wrongly ({len(silent)}):"] + ([f"  {name}" for name in silent] or ["  none"])
    flagged = [r for r in results if r.flags]
    out += ["", f"Documents marked Check ({len(flagged)}) and why:"]
    for r in flagged:
        out += [f"  {r.file_name}"] + [f"    - {f.reason}" for f in r.flags]
    return "\n".join(out) + "\n"
