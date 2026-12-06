#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Documents the way they are written: orders with people in every case and
letter case, initials, numbers, filler lines, CRLF, wrapped text.

Findings:
  exception         the engine raised
  roundtrip         mask -> unmask did not give the original back
  nondeterministic  two runs gave different masks
  leak              a surname, name or patronymic is still in the masked text
  coincidence       ... but the word is the mask of another value (not a leak)
  overmask          a line without personal data was changed
"""
import random
import traceback
from collections import Counter
from typing import Callable

from . import common as F


def run(n: int, seed: int, cap: int = 8, out: Callable[[str], None] = print) -> Counter:
    rng = random.Random(seed)
    report = F.Report(cap, out)
    for i in range(n):
        text, secrets, plain, nl = F.make_doc(rng)
        try:
            masked, mapping, restored = F.roundtrip(text)
        except Exception:  # noqa: BLE001
            report.add("exception", f"[exception doc{i}] {text!r}\n{traceback.format_exc()}")
            continue
        if restored != text:
            report.add("roundtrip", f"[roundtrip doc{i}]\n  O {text!r}\n  M {masked!r}\n  R {restored!r}")
        masked2 = F.mask(text)[0]
        if masked2 != masked:
            report.add("nondeterministic", f"[nondeterministic doc{i}]\n  O {text!r}\n  1 {masked!r}\n  2 {masked2!r}")
        masks = F.masks_of(mapping)
        for secret in secrets:
            if F.word_re(secret).search(masked):
                if secret.lower() in masks:
                    report.add("coincidence")
                else:
                    report.add("leak", f"[leak doc{i}] {secret!r}\n  O {text!r}\n  M {masked!r}")
        masked_lines, lines = masked.split(nl), text.split(nl)
        for idx in plain:
            if idx < len(masked_lines) and masked_lines[idx] != lines[idx]:
                report.add("overmask", f"[overmask doc{i}]\n  O {lines[idx]!r}\n  M {masked_lines[idx]!r}")
    return report.kinds
