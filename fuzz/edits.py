#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
The masked text is edited before it is unmasked — what happens to a document
that was sent out masked and came back: lines deleted, moved, repeated, only
a part kept. Every mask that is still in the text must turn back into its
original, wherever it now stands.

Each mask of a document stands for one original (in any letter case), so the
edited masked text must unmask to the same edit of the original. A document
where two different originals share a mask cannot be restored after
reordering (only the occurrence number tells them apart): it is reported as
`shared mask`, and the edit is not tried on it.

Findings (the kind is the edit):
  delete      some lines removed
  keep-one    a single line kept
  reorder     lines shuffled
  reverse     lines in reverse order
  duplicate   some lines repeated
  indent      spaces or a tab before each line, spaces after it
  markup      each line as a list item, a quotation, in bold, in brackets or quotes
  reflow      line ends replaced with spaces
  lines       masking changed the number of lines (the edit cannot be applied)
  shared mask two different originals of the document have the same mask
"""
import random
from collections import Counter
from typing import Callable, Dict, List, Tuple

from . import common as F
from . import glue, numbers

EDITS = ["delete", "keep-one", "reorder", "reverse", "duplicate", "indent", "markup", "reflow"]
# (before the line, after it) — what a text editor or a language model adds around a line
MARKUP = [("- ", ""), ("* ", ""), ("> ", ""), ("1. ", ""), ("• ", ""), ("**", "**"), ("_", "_"), ("«", "»"),
          ("(", ")"), ('"', '"'), ("# ", ""), ("| ", " |"), ("    ", ""), ("— ", "")]


def make_doc(rng) -> str:
    """A document with LF line ends, without wrapped lines (a name never crosses a line end)."""
    k = rng.random()
    if k < 0.45:
        # make_doc of the people fuzzer wraps one document in five: build the lines here
        people = [F.person(rng) for _ in range(rng.randint(1, 4))]
        lines = []
        for _ in range(rng.randint(3, 14)):
            r = rng.random()
            if r < 0.45:
                lines.append(F.person_line(rng, rng.choice(people))[0])
            elif r < 0.7:
                lines.append(F.data_line(rng)[0])
            else:
                lines.append(rng.choice(F.FILLER))
        return "\n".join(lines) + "\n"
    if k < 0.7:
        return numbers.make_doc(rng)[0].replace("\r\n", "\n")
    if k < 0.92:
        return glue.make_doc(rng)[0]
    return dates_doc(rng)


def dates_doc(rng) -> str:
    """Many dates close to each other: a date is shifted by a few weeks, so
    two of them easily get one mask."""
    month, year = rng.randint(1, 12), rng.randint(2016, 2034)
    lines = []
    for day in rng.sample(range(1, 29), rng.randint(4, 9)):
        if rng.random() < 0.6:
            lines.append(f"Наказ від {day:02d}.{month:02d}.{year} № {rng.randint(1, 900)} про відпустку.")
        else:
            lines.append(f"Лист від {day} {rng.choice(F.MONTHS)} {year} року.")
    return "\n".join(lines) + "\n"


def shared_masks(mapping: Dict) -> List[str]:
    """Masks that stand for more than one original (letter case aside)."""
    originals: Dict[str, set] = {}
    for entries in mapping["mappings"].values():
        for original, info in entries.items():
            if isinstance(info, dict) and "masked_as" in info:
                originals.setdefault(str(info["masked_as"]).lower(), set()).add(str(original).lower())
    return sorted(mask for mask, group in originals.items() if len(group) > 1)


def edit(rng, count: int) -> Tuple[str, List[int], Callable[[List[str]], str]]:
    """(kind, indexes of the lines of the edited text, how those lines become the text)."""
    kind = rng.choice(EDITS)
    order = list(range(count))
    join: Callable[[List[str]], str] = "\n".join
    if kind == "indent":
        pads = [(rng.choice(["", " ", "  ", "\t", "    "]), rng.choice(["", "", " ", "  "])) for _ in order]
        return kind, order, lambda lines: "\n".join(a + line + b for (a, b), line in zip(pads, lines))
    if kind == "markup":
        marks = [rng.choice(MARKUP) for _ in order]
        return kind, order, lambda lines: "\n".join((a + line + b) if line.strip() else line
                                                    for (a, b), line in zip(marks, lines))
    if kind == "reflow":
        return kind, order, lambda lines: " ".join(line for line in lines if line.strip())
    if kind == "delete":
        order = [i for i in order if rng.random() < 0.6] or [rng.randrange(count)]
    elif kind == "keep-one":
        order = [rng.randrange(count)]
    elif kind == "reorder":
        rng.shuffle(order)
    elif kind == "reverse":
        order.reverse()
    else:
        order = [i for i in order for _ in range(rng.choice([1, 1, 2, 3]))]
    return kind, order, join


def run(n: int, seed: int, cap: int = 6, out: Callable[[str], None] = print) -> Counter:
    rng = random.Random(seed)
    report = F.Report(cap, out)
    for i in range(n):
        text = make_doc(rng)
        try:
            masked, mapping, restored = F.roundtrip(text)
        except Exception:  # noqa: BLE001
            continue        # the other fuzzers report it
        lines, masked_lines = text.split("\n"), masked.split("\n")
        kind, order, join = edit(rng, len(lines))
        if restored != text:
            continue
        if len(lines) != len(masked_lines):
            report.add("lines", f"[lines doc{i}] {len(lines)} lines became {len(masked_lines)}\n  O {text!r}\n  M {masked!r}")
            continue
        shared = shared_masks(mapping)
        if shared:
            originals = sorted(str(o) for entries in mapping["mappings"].values() for o, info in entries.items()
                               if str(info.get("masked_as", "")).lower() == shared[0])
            report.add("shared mask", f"[shared mask doc{i}] {shared[0]!r} stands for {originals}")
            continue
        edited = join([masked_lines[j] for j in order])
        expected = join([lines[j] for j in order])
        try:
            got = F.unmask(edited, mapping)
        except Exception as e:  # noqa: BLE001
            report.add("exception", f"[exception doc{i}] {kind}: {type(e).__name__}: {e}\n  {edited!r}")
            continue
        if got != expected:
            where = next(((a, m, b) for a, m, b in zip(expected.split("\n"), edited.split("\n"), got.split("\n"))
                          if a != b), (expected, edited, got))
            report.add(kind, f"[{kind} doc{i}] lines {order[:12]}{'…' if len(order) > 12 else ''}\n"
                             f"  expected {where[0]!r}\n  masked   {where[1]!r}\n  restored {where[2]!r}")
    return report.kinds
