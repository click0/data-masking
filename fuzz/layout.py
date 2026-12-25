#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Names the way tables and forms give them: right after a number (no space),
and with a tab, several spaces, a no-break space or a table bar between the
words. The parser sees such a line word by word; the engine then has to find
the same words in the line as it is written.

A number with a letter index right before a capitalised word («№123ДСК
Міністерства оборони») is the opposite case: the letters belong to the
number, not to a name.

A rank is often shortened («к-на Петренка», «ст. л-т Коваль»): the surname
alone after it is masked only when the abbreviation is read as a rank.

A card of a person gives every part of the name in its own field
(«Прізвище: Петренко», «Ім'я<Tab>Іван», «Звання | сержант»): one word after
a label, which no rule for a name of two or three words can see.

Findings:
  exception    the engine raised
  roundtrip    mask -> unmask did not give the original back
  leak         a surname, name or patronymic is still in its masked line
               (a word glued to a number counts too)
  coincidence  ... but the word is the mask of another value (not a leak)
  overmask     letters of a line without personal data were changed
  label        the label of a field was changed
  rank         the rank of a «Звання» field was left as it is
"""
import random
import re
from collections import Counter
from typing import Callable, List, Optional, Tuple

from . import common as F

# What stands right before the name, without a space
PREFIXES = ["", "", "", "12", "2024", "№5", "№430", "п.3", "3)", "1.", "08.05.2024", "№ 7 ", "1234567890"]
SEPARATORS = [" ", " ", "  ", "\t", " | ", "|", "\u00a0", "   ", " \t "]
TAILS = ["", "", "", " прибув", ",", ";", " — підпис", "\t12", " | 2024"]
# Letter indexes of document numbers and what official text puts after them
INDEXES = ["ДСК", "ОС", "ВИХ", "АГ", "РС", "НОКР", "К", "ОКП", "дск", "п", "од", "ВК", "АГЧ"]
AFTER_INDEX = ["Міністерства оборони України", "Командира військової частини", "Начальнику штабу",
               "Головного управління персоналу", "Генерального штабу", "від 01.02.2024", "Про призначення на посаду",
               "Командувача Сухопутних військ", "Начальника Генерального штабу"]


def index_line(rng) -> str:
    """A number with a letter index and official words after it: no personal data."""
    number = f"№{rng.choice(['', ' '])}{rng.randint(1, 999)}{rng.choice(['', '', '-', '/'])}{rng.choice(INDEXES)}"
    return f"{rng.choice(['наказ', 'вх.', 'лист', 'розпорядження', ''])} {number} {rng.choice(AFTER_INDEX)}".strip()


# The way ranks are shortened in working papers: «к-на Петренка», «ст. л-т Коваль»
SHORT_RANKS = {"капітан": "к-н", "лейтенант": "л-т", "майор": "м-р", "полковник": "п-к", "підполковник": "п/п-к",
               "сержант": "с-т", "прапорщик": "пр-к", "старший лейтенант": "ст. л-т", "молодший лейтенант": "мол. л-т",
               "старший сержант": "ст. с-т", "молодший сержант": "мол. с-нт", "головний сержант": "гол. с-т",
               "старший прапорщик": "ст. пр-к"}
SHORT_ENDINGS = {"nominative": "", "genitive": "а", "dative": "у", "instrumental": "ом"}


def short_rank(rank: str, case: str) -> str:
    """The abbreviation of *rank* in *case*, or "" when it has none."""
    short = SHORT_RANKS.get(rank, "")
    return short + SHORT_ENDINGS[case] if short else ""


def make_line(rng, people) -> Tuple[str, List[str]]:
    """(line, the words of it that must not stay in the masked line)."""
    p = rng.choice(people)
    case = rng.choice(F.CASES)
    s, n, pt = F.forms(p, case)
    s, n, pt = F.style(rng, s, n, pt)
    rank = F.RANK_DECLENSIONS[p["rank"]][case]
    if rng.random() < 0.25:
        rank = short_rank(p["rank"], case) or rank
    k = rng.random()
    if k < 0.4:
        words, secrets = [s, n, pt], [s, n, pt]
    elif k < 0.55:
        words, secrets = [n, pt, s], [s, n, pt]
    elif k < 0.7:
        words, secrets = [s, n], [s, n]
    elif k < 0.9:
        words, secrets = [rank, s, n, pt], [s, n, pt]
    else:
        words, secrets = [rank, s], [s]
    separator = rng.choice(SEPARATORS)
    return rng.choice(PREFIXES) + separator.join(words) + rng.choice(TAILS), secrets


FIELD_LABELS = {
    "surname": ["Прізвище", "прізвище", "ПРІЗВИЩЕ", "Дівоче прізвище"],
    "name": ["Ім'я", "ім'я", "ІМ'Я", "Ім’я"],
    "patronymic": ["По батькові", "по батькові", "По-батькові"],
    "rank": ["Звання", "Військове звання", "звання"],
}
FIELD_SIGNS = [": ", ":", "\t", " | ", " — ", " - ", " = ", ":\t"]
FIELD_JOINS = [", ", "; ", "\t", " | "]


def form_fields(rng, people) -> List[Tuple[str, str, str]]:
    """(label, sign, value) of a person's card; the rank is the last field."""
    p = rng.choice(people)
    case = rng.choice(["nominative"] * 3 + F.CASES)
    s, n, pt = F.forms(p, case)
    if rng.random() < 0.25:
        s, n, pt = s.upper(), n.upper(), pt.upper()
    sign = rng.choice(FIELD_SIGNS)
    fields = [(rng.choice(FIELD_LABELS["surname"]), sign, s), (rng.choice(FIELD_LABELS["name"]), sign, n),
              (rng.choice(FIELD_LABELS["patronymic"]), sign, pt)]
    fields = fields[:rng.choice([1, 2, 3, 3, 3])]
    if rng.random() < 0.5:
        fields.append((rng.choice(FIELD_LABELS["rank"]), rng.choice([s for s in FIELD_SIGNS if s.strip()]),
                       F.RANK_DECLENSIONS[p["rank"]]["nominative"]))
    return fields


def form_lines(rng, people) -> List[Tuple[str, List[str]]]:
    """The card as lines: a field per line, or all of them in one line."""
    fields = form_fields(rng, people)
    if rng.random() < 0.7:
        return [(label + sign + value, [value] if "вання" not in label else []) for label, sign, value in fields]
    join = rng.choice(FIELD_JOINS)
    line = join.join(label + sign + value for label, sign, value in fields)
    return [(line, [value for label, _sign, value in fields if "вання" not in label])]


def make_doc(rng) -> Tuple[str, List[str], List[Optional[List[str]]]]:
    """(text, its lines, the secrets of every line; None — a line where only
    digits may change)."""
    people = [F.person(rng) for _ in range(rng.randint(1, 3))]
    lines: List[str] = []
    per_line: List[Optional[List[str]]] = []
    for _ in range(rng.randint(2, 8)):
        k = rng.random()
        if k < 0.72:
            line, secrets = make_line(rng, people)
            lines.append(line)
            per_line.append(secrets)
        elif k < 0.82:
            lines.append(index_line(rng))
            per_line.append(None)
        elif k < 0.92:
            for line, field_secrets in form_lines(rng, people):
                lines.append(line)
                per_line.append(field_secrets)
        else:
            lines.append(rng.choice(F.FILLER))
            per_line.append([])
    return "\n".join(lines) + "\n", lines, per_line


def document(rng) -> str:
    return make_doc(rng)[0]


_DIGITS_RE = re.compile(r"\d+")
_LABEL_RE = re.compile("|".join(sorted((re.escape(label) for labels in FIELD_LABELS.values() for label in labels),
                                       key=len, reverse=True)))
# A rank field as the fuzzer writes it: the label, a sign, the rank up to the end of the field
_RANK_FIELD_RE = re.compile(r"(?i:звання)(?: [|—=-] |:\t|: ?)[а-яіїєґ' -]+?(?=$|, |; |\t| \| )")


def _open(word: str, line: str) -> bool:
    """*word* stands in *line* as a word: not inside a longer word. A digit
    before it does not hide it — «430Петру» shows the name."""
    return re.search(r"(?<![^\W\d])(?<![^\W\d]['’ʼ-])" + re.escape(word) + r"(?![\w'’ʼ])(?!-\w)", line,
                     re.IGNORECASE) is not None


def run(n: int, seed: int, cap: int = 12, out: Callable[[str], None] = print) -> Counter:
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
            where = next(((a, m, b) for a, m, b in zip(lines, masked_lines, restored_lines) if a != b),
                         (text, masked, restored))
            report.add("roundtrip", f"[roundtrip doc{i}]\n  O {where[0]!r}\n  M {where[1]!r}\n  R {where[2]!r}")
        masks = F.masks_of(mapping)
        for a, m, secrets in zip(lines, masked_lines, per_line):
            if secrets is None:
                if _DIGITS_RE.sub("", m) != _DIGITS_RE.sub("", a):
                    report.add("overmask", f"[overmask doc{i}]\n  O {a!r}\n  M {m!r}")
                continue
            for label in _LABEL_RE.findall(a):
                if label not in m:
                    report.add("label", f"[label doc{i}] {label!r}\n  O {a!r}\n  M {m!r}")
            rank = _RANK_FIELD_RE.search(a)
            if rank and re.search(re.escape(rank.group(0)) + r"(?![\w-])", m):
                report.add("rank", f"[rank doc{i}]\n  O {a!r}\n  M {m!r}")
            for word in sorted(set(secrets)):
                if _open(word, m):
                    if word.lower() in masks:
                        report.add("coincidence")
                    else:
                        report.add("leak", f"[leak doc{i}] {word!r}\n  O {a!r}\n  M {m!r}")
    return report.kinds
