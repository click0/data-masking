#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Random combinations of the masking switches (MASK_*, PRESERVE_*, ...) on
"glue" lines and token soup: with any set of switches the engine must not
crash, and what it masked must be restored exactly.

Findings:
  exception   the engine raised
  roundtrip   mask -> unmask did not give the original back
"""
import random
import traceback
from collections import Counter
from typing import Callable, Dict, Tuple

from . import common as F
from . import glue, soup
from datamasking.masking import constants as C

FLAGS = ["MASK_NAMES", "MASK_SURNAMES", "MASK_PATRONYMICS", "MASK_DOCUMENT_NUMBERS", "MASK_IPN", "MASK_PASSPORT",
         "MASK_MILITARY_ID", "MASK_RANKS", "MASK_BRIGADES", "MASK_UNITS", "MASK_ORDERS", "MASK_BR_NUMBERS",
         "MASK_DATES", "MASK_DATE_TEXT", "ALLOW_ABBREVIATED_PATRONYMIC", "STRICT_PIB_FORMAT", "PRESERVE_GENDER",
         "PRESERVE_CASE", "RANK_LINE_BREAK_FIX", "VALIDATE_IPN_CHECKSUM", "MASK_PHONES", "MASK_IBAN", "MASK_EMAILS"]


def make_case(rng, saved: Dict[str, bool]) -> Tuple[Dict[str, bool], str]:
    """(values of the switches, text)."""
    combo = {f: (rng.random() < 0.7) if saved[f] else (rng.random() < 0.3) for f in FLAGS}
    if rng.random() < 0.3:
        combo = dict(saved)
        combo[rng.choice(FLAGS)] = not saved[rng.choice(FLAGS)]
    if rng.random() < 0.5:
        people = [F.person(rng) for _ in range(3)]
        text = "\n".join(glue.make_line(rng, people)[0] for _ in range(rng.randint(2, 8))) + "\n"
    else:
        text = soup.soup(rng)
    return combo, text


def document(rng) -> str:
    """The text of the next case, with the switches that differ from the defaults in the first line."""
    saved = {f: getattr(C, f) for f in FLAGS}
    combo, text = make_case(rng, saved)
    changed = {f: combo[f] for f in FLAGS if combo[f] != saved[f]}
    return f"# switches changed: {changed}\n{text}"


def run(n: int, seed: int, cap: int = 12, out: Callable[[str], None] = print) -> Counter:
    rng = random.Random(seed)
    report = F.Report(cap, out)
    saved = {f: getattr(C, f) for f in FLAGS}
    for i in range(n):
        combo, text = make_case(rng, saved)
        changed = [f for f in FLAGS if combo[f] != saved[f]]
        for f, v in combo.items():
            setattr(C, f, v)
        try:
            masked, _mapping, restored = F.roundtrip(text)
            if restored != text:
                where = next(((a, b, c) for a, b, c in zip(text.split("\n"), masked.split("\n"), restored.split("\n"))
                              if a != c), (text, masked, restored))
                report.add("roundtrip", f"[roundtrip doc{i}] changed={changed}\n  O {where[0]!r}\n  M {where[1]!r}\n  R {where[2]!r}")
        except Exception:  # noqa: BLE001
            last = traceback.format_exc().strip().split("\n")[-1]
            report.add("exception", f"[exception doc{i}] changed={changed}\n  {text[:200]!r}\n  {last}")
        finally:
            for f, v in saved.items():
                setattr(C, f, v)
    return report.kinds
