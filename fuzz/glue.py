#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
"Glue" around people: list bullets and numbering, labels with a colon, quotes
and brackets, missing spaces after punctuation, two people in one line.

Findings:
  exception    the engine raised
  roundtrip    mask -> unmask did not give the original back
  leak         a surname, name or patronymic is still in its masked line
  coincidence  ... but the word is the mask of another value (not a leak)
"""
import random
import re
from collections import Counter
from typing import Callable

from . import common as F

BULLETS = ["-", "–", "—", "•", "·", "▪", "*", "+", "→", "1)", "2.", "а)", "12)", "✓", "#", "§", ">"]
LABELS = ["ПІБ:", "Прізвище, ім'я, по батькові:", "Військовослужбовець:", "Виконавець:", "Командир:",
          "Звання, ПІБ:", "Відповідальний:", "Підпис:", "Кому:", "Від:", "Склад комісії:", "Голова комісії —",
          "Члени комісії:", "Заявник -", "Особа:"]
OPEN_CLOSE = [("«", "»"), ('"', '"'), ("(", ")"), ("[", "]"), ("„", "“"), ("“", "”"), ("'", "'"), ("‘", "’"),
              ("*", "*"), ("**", "**"), ("_", "_"), ("/", "/"), ("<", ">")]
TAILS = ["", ".", ",", ";", ":", "!", "…", " —", "-", "/"]
JOINS = [", ", "; ", ",", ";", " та ", " і ", " / ", "/", " | ", "|", "\t", " — ", "—", ": "]


def piece(rng, people):
    """(text, secrets) — one person in some form."""
    p = rng.choice(people)
    case = rng.choice(F.CASES)
    s, n, pt = F.forms(p, case)
    s, n, pt = F.style(rng, s, n, pt)
    rank = F.RANK_DECLENSIONS[p["rank"]][case]
    k = rng.random()
    if k < 0.3:
        return f"{rank} {s} {n} {pt}", [s, n, pt]
    if k < 0.45:
        return f"{s} {n} {pt}", [s, n, pt]
    if k < 0.57:
        s0 = p["sur"][0]
        return f"{rank} {s0} {p['name'][0]}.{p['patr'][0]}.", [s0]
    if k < 0.67:
        s0 = p["sur"][0]
        return f"{p['name'][0]}.{p['patr'][0]}. {s0}", [s0]
    if k < 0.78:
        return f"{rank} {s}", [s]
    if k < 0.9:
        s0, n0 = p["sur"][0], p["name"]
        return f"{rank} {s0} {n0}", [s0, n0]
    s0, n0 = p["sur"][0], p["name"]
    return f"{n0} {s0.upper()}", [s0.upper(), n0]


def make_line(rng, people):
    text, secrets = piece(rng, people)
    r = rng.random()
    if r < 0.25:
        b = rng.choice(BULLETS)
        text = b + ("" if rng.random() < 0.6 else " ") + text
    elif r < 0.45:
        lab = rng.choice(LABELS)
        text = lab + ("" if rng.random() < 0.5 else " ") + text
    elif r < 0.65:
        o, c = rng.choice(OPEN_CLOSE)
        text = rng.choice(["", "Доповів ", "відповідальний ", "згідно з рапортом "]) + o + text + c
    elif r < 0.8:
        t2, s2 = piece(rng, people)
        text = text + rng.choice(JOINS) + t2
        secrets = secrets + s2
    text += rng.choice(TAILS)
    if rng.random() < 0.3:
        text += rng.choice([" прибув до частини", " відсутній", " — у відпустці", " (підпис)", " 12.03.2024"])
    return text, secrets


def make_doc(rng):
    """(text, its lines, the secrets of every line)."""
    people = [F.person(rng) for _ in range(rng.randint(1, 4))]
    lines, per_line = [], []
    for _ in range(rng.randint(2, 9)):
        if rng.random() < 0.8:
            line, sec = make_line(rng, people)
        else:
            line, sec = rng.choice(F.FILLER), []
        lines.append(line)
        per_line.append(sec)
    return "\n".join(lines) + "\n", lines, per_line


def run(n: int, seed: int, cap: int = 15, out: Callable[[str], None] = print) -> Counter:
    rng = random.Random(seed)
    report = F.Report(cap, out)
    for i in range(n):
        text, lines, per_line = make_doc(rng)
        try:
            masked, mapping, restored = F.roundtrip(text)
        except Exception as e:  # noqa: BLE001
            report.add("exception", f"[exception doc{i}] {type(e).__name__}: {e}\n  {text!r}")
            continue
        masked_lines, restored_lines = masked.split("\n"), restored.split("\n")
        if restored != text:
            report.kinds["roundtrip"] += 1
            for a, m, b in zip(lines, masked_lines, restored_lines):
                if a != b and report.shown["roundtrip"] < cap:
                    report.shown["roundtrip"] += 1
                    out(f"[roundtrip doc{i}]\n  O {a!r}\n  M {m!r}\n  R {b!r}")
        masks = F.masks_of(mapping)
        for a, m, sec in zip(lines, masked_lines, per_line):
            for w in sorted(set(sec)):
                if re.search(r"(?<![\w'’ʼ-])" + re.escape(w) + r"(?![\w'’ʼ])(?!-\w)", m, re.IGNORECASE):
                    if w.lower() in masks:
                        report.add("coincidence")
                        continue
                    report.add("leak", f"[leak doc{i}] {w!r}\n  O {a!r}\n  M {m!r}")
    return report.kinds
