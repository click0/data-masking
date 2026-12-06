#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Texts nobody would write, to find what the generators of realistic documents
cannot: crashes, hangs, a text that is not restored exactly.

  soup    random tokens from the engine's vocabulary (ranks, names, numbers,
          markers, punctuation) with random separators
  dense   many small numbers and people in one document: collisions of masks
  mutate  the example documents with tokens deleted, doubled, swapped, recased

Findings (every failing document is minimized before it is printed):
  exception:<Type>, recursion, timeout   the engine raised or hung
  roundtrip   mask -> unmask did not give the original back
  nondet      two runs gave different masks
"""
import random
import re
import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Callable, List

from . import common as F

MONTHS = F.MONTHS
RANK_FORMS = sorted({f for r in F.RANK_DECLENSIONS.values() for f in r.values() if isinstance(f, str)})
SUR_FORMS = sorted({f for pair in F.SURNAMES for forms in pair for f in forms})
NAME_FORMS = sorted({F.decline_name(n, c, g) for g, names in (("male", F.MALE_NAMES), ("female", F.FEMALE_NAMES))
                     for n in names for c in F.DCASE.values()})
PATR_FORMS = sorted({F.decline_patronymic(p, c) for p in F.PATR_MALE + F.PATR_FEMALE for c in F.DCASE.values()})
MARKERS = ["від", "№", "в/ч", "військової частини", "наказ", "наказу", "наказом", "р.н.", "року", "р.", "ІПН",
           "РНОКПП", "паспорт", "БР", "та", "і", "й", "з", "по", "до", "на", "у", "за", "про", "ТВО", "ЗСУ", "ТРО",
           "військовий квиток", "посвідчення", "бригади", "окремої механізованої бригади", "ОМБр", "серія",
           "Закону України", "постанови Кабінету Міністрів України", "статті", "пункту", "вих.", "вх.", "дск",
           "командир", "Командир", "начальник штабу", "Шановний", "Шановна", "пан", "пані", "гр.", "тов.",
           "підпис", "ПІБ", "Прізвище", "Ім'я", "По батькові", "дата народження", "народився", "народилася",
           "року народження", "НАКАЗУЮ:", "Підстава:", "рапорт", "Рапорт", "відпустку", "відрядження",
           "Київ", "м. Київ", "України", "області", "Харківської області", "роти", "взводу", "батальйону",
           "солдатів", "особового складу", "штаб", "служби", "медичної служби", "юстиції", "запасу", "у відставці"]
PUNCT = [",", ".", ";", ":", "(", ")", "«", "»", '"', "-", "—", "–", "/", "|", "!", "?", "*", "[", "]", "№", "…", "'"]
SEPS = [" "] * 14 + ["\n"] * 3 + ["", ", ", ". ", "\t", "  ", " ", "; ", ": ", " - ", " — ", "\n\n", " (", ") ", "/"]


def num_token(rng):
    k = rng.randint(0, 25)
    d = f"{rng.randint(1, 31):02d}.{rng.randint(1, 12):02d}.{rng.randint(1899, 2101)}"
    if k == 0:
        return d
    if k == 1:
        return f"{rng.randint(1, 31)}.{rng.randint(1, 12)}.{rng.randint(1990, 2030)}"
    if k == 2:
        return f"{rng.randint(1, 31):02d}.{rng.randint(1, 12):02d}.{rng.randint(0, 99):02d}"
    if k == 3:
        return f"{rng.randint(1, 31):02d} {rng.choice(MONTHS)} {rng.randint(1990, 2030)}"
    if k == 4:
        return f"«{rng.randint(1, 31)}» {rng.choice(MONTHS)} {rng.randint(1990, 2030)} р."
    if k == 5:
        return str(rng.randint(10**9, 10**10 - 1))
    if k == 6:
        return str(rng.randint(10**8, 10**9 - 1))
    if k == 7:
        return f"{rng.choice(['АА', 'КВ', 'МТ', 'ЄІ', 'СО'])}{rng.choice(['', ' ', '-'])}{rng.randint(100000, 999999)}"
    if k == 8:
        return f"{rng.choice('АВКМ')}{rng.choice(['', ' ', '-'])}{rng.randint(0, 9999):04d}"
    if k == 9:
        return f"№ {rng.randint(1, 999)}"
    if k == 10:
        return f"№{rng.randint(1, 999)}/{rng.randint(1, 99)}-{rng.choice(['дск', 'ОС', 'К', 'РС', 'п'])}"
    if k == 11:
        return f"№БР-{rng.randint(1, 999)}/{rng.randint(1, 99)}-К"
    if k == 12:
        return f"БР {rng.randint(1, 999)}"
    if k == 13:
        return f"{rng.randint(1, 155)}{rng.choice(['', '-ї', '-а', '-й', '-го'])}"
    if k == 14:
        return str(rng.randint(0, 99999))
    if k == 15:
        return f"{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}"
    if k == 16:
        return f"{rng.randint(1, 255)}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 255)}"
    if k == 17:
        return f"+380{rng.randint(10**8, 10**9 - 1)}"
    if k == 18:
        return f"{rng.randint(1, 31):02d}.{rng.randint(1, 12):02d}"
    if k == 19:
        return f"{rng.randint(1, 31):02d}-{rng.randint(1, 31):02d}.{rng.randint(1, 12):02d}.{rng.randint(2015, 2030)}"
    if k == 20:
        return f"{rng.randint(1, 31):02d}/{rng.randint(1, 12):02d}/{rng.randint(2015, 2030)}"
    if k == 21:
        return f"{rng.randint(2015, 2030)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    if k == 22:
        return f"{rng.randint(1, 999)} {rng.randint(0, 999):03d},{rng.randint(0, 99):02d} грн"
    if k == 23:
        return f"{d}р."
    if k == 24:
        return f"{d}-{rng.randint(1, 28):02d}.{rng.randint(1, 12):02d}.{rng.randint(2015, 2030)}"
    return f"{rng.randint(1, 9)}.{rng.randint(1, 9)}.{rng.randint(1, 9)}"


def word_token(rng):
    k = rng.random()
    if k < 0.16:
        w = rng.choice(RANK_FORMS)
    elif k < 0.34:
        w = rng.choice(SUR_FORMS)
    elif k < 0.48:
        w = rng.choice(NAME_FORMS)
    elif k < 0.6:
        w = rng.choice(PATR_FORMS)
    elif k < 0.66:
        w = f"{rng.choice('АБВГДІКМНОПРСТЮЯ')}.{rng.choice('АБВГДІКМНОПРСТЮЯ')}."
    elif k < 0.69:
        w = f"{rng.choice('АБВГДІКМНОПРСТЮЯ')}."
    elif k < 0.9:
        w = rng.choice(MARKERS)
    else:
        w = rng.choice(PUNCT)
    c = rng.random()
    if c < 0.08:
        w = w.upper()
    elif c < 0.14:
        w = w.lower()
    elif c < 0.2:
        w = w[:1].upper() + w[1:]
    return w


def soup(rng):
    out = []
    for _ in range(rng.randint(3, 60)):
        out.append(num_token(rng) if rng.random() < 0.3 else word_token(rng))
        out.append(rng.choice(SEPS))
    return "".join(out)


def dense(rng):
    lines = []
    people = [F.person(rng) for _ in range(rng.randint(5, 60))]
    kinds = rng.sample(range(9), rng.randint(1, 4))
    for _ in range(rng.randint(40, 250)):
        k = rng.choice(kinds)
        if k == 0:
            lines.append(f"наказ № {rng.randint(1, 60)} від {rng.randint(1, 28):02d}.{rng.randint(1, 12):02d}.2024")
        elif k == 1:
            lines.append(f"військової частини А{rng.randint(1000, 1100)}")
        elif k == 2:
            lines.append(f"{rng.randint(1, 60)} окремої механізованої бригади")
        elif k == 3:
            lines.append(f"№БР-{rng.randint(1, 40)}/{rng.randint(1, 5)}-К")
        elif k == 4:
            lines.append(f"Дата: {rng.randint(1, 28):02d}.{rng.randint(1, 3):02d}.{rng.randint(2022, 2024)}")
        elif k == 5:
            lines.append(F.person_line(rng, rng.choice(people))[0])
        elif k == 6:
            lines.append(f"ІПН {rng.randint(3000000000, 3000000300)}")
        elif k == 7:
            lines.append(f"військовий квиток АА {rng.randint(100000, 100200)}, паспорт {rng.randint(100000000, 100000200)}")
        else:
            lines.append(f"«{rng.randint(1, 28):02d}» {rng.choice(MONTHS)} {rng.randint(2022, 2025)} року № {rng.randint(1, 99)}/{rng.randint(1, 9)}")
    return "\n".join(lines) + "\n"


_EXAMPLES: List[str] = []


def examples():
    """The example documents of this checkout (the generator must not depend on DM_REPO)."""
    if not _EXAMPLES:
        root = Path(__file__).resolve().parent.parent
        for name in ("input_example.txt", "input_example.2.txt"):
            _EXAMPLES.append((root / name).read_text(encoding="utf-8"))
    return _EXAMPLES


TOKEN_RE = F.TOKEN_RE


def mutate(rng):
    text = rng.choice(examples())
    lines = text.split("\n")
    start = rng.randrange(len(lines))
    chunk = "\n".join(lines[start:start + rng.randint(3, 40)])
    toks = [t for t in TOKEN_RE.split(chunk) if t]
    for _ in range(rng.randint(1, 12)):
        if not toks:
            break
        i = rng.randrange(len(toks))
        k = rng.randint(0, 11)
        if k == 0:
            del toks[i]
        elif k == 1:
            toks.insert(i, toks[i])
        elif k == 2 and i + 1 < len(toks):
            toks[i], toks[i + 1] = toks[i + 1], toks[i]
        elif k == 3:
            toks[i] = toks[i].upper()
        elif k == 4:
            toks[i] = toks[i].lower()
        elif k == 5:
            toks[i] = toks[i].capitalize()
        elif k == 6 and toks[i].isspace():
            toks[i] = rng.choice(["\n", " ", "\t", "  ", "", "\n\n", "\r\n"])
        elif k == 7:
            toks.insert(i, rng.choice(PUNCT))
        elif k == 8:
            toks.insert(i, word_token(rng))
            toks.insert(i, " ")
        elif k == 9:
            toks.insert(i, num_token(rng))
            toks.insert(i, " ")
        elif k == 10:
            toks[i] = re.sub(r"\d", lambda m: str(rng.randint(0, 9)), toks[i])
        else:
            j = rng.randrange(len(toks))
            toks[i], toks[j] = toks[j], toks[i]
    return "".join(toks)


GENERATORS = {"soup": soup, "dense": dense, "mutate": mutate}


def run(mode: str, n: int, seed: int, cap: int = 12, out: Callable[[str], None] = print) -> Counter:
    gen = GENERATORS[mode]
    rng = random.Random(seed)
    report = F.Report(cap, out)
    slowest, slowest_text = 0.0, ""
    for i in range(n):
        text = gen(rng)
        started = time.time()
        kind = F.check(text, 60 if mode == "dense" else 20)
        elapsed = time.time() - started
        if elapsed > slowest:
            slowest, slowest_text = elapsed, text[:200]
        if not kind:
            if mode != "dense" and i % 4 == 0 and F.mask(text)[0] != F.mask(text)[0]:
                report.add("nondet", f"[nondet doc{i}] {text!r}")
            continue

        def describe(text=text, kind=kind, i=i) -> str:
            small = F.minimize(text, kind)
            message = f"[{kind} doc{i}] {small!r}"
            try:
                masked, _mapping, restored = F.roundtrip(small)
                if kind == "roundtrip":
                    message += f"\n   M {masked!r}\n   R {restored!r}"
            except Exception:  # noqa: BLE001
                trace = traceback.format_exc().strip().split("\n")
                message += "\n   " + trace[-1] + "\n   " + "".join(trace[-3:-1])
            return message

        report.add(kind, describe)
    out(f"slowest document: {slowest:.2f}s {slowest_text!r}")
    return report.kinds
