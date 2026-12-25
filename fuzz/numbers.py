#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Numbers: unit numbers, tax numbers, passports, military IDs, dates in every
notation, order and BR numbers, brigades, legal acts, phones, IBAN, e-mail
addresses, several in one line.

Findings:
  exception, timeout  the engine raised or hung
  roundtrip           mask -> unmask did not give the original back
  nondet              two runs gave different masks
  range               the start of a date range («з 01.03 по 10.03.2024») is as it was,
                      or after the end
  leak                a number that must be masked is still in the text
  coincidence         ... but it is the mask of another value (not a leak)
"""
import random
import re
import traceback
from collections import Counter
from typing import Callable

from . import common as F

MONTHS = F.MONTHS
UNIT_LETTERS = "АВКМ"


def d2(rng):
    return f"{rng.randint(1, 28):02d}"


def date(rng, lo=2016, hi=2030):
    return f"{d2(rng)}.{rng.randint(1, 12):02d}.{rng.randint(lo, hi)}"


def ipn(rng):
    return str(rng.randint(10**9, 10**10 - 1))


def ent(rng):
    """(fragment, secrets that must vanish)"""
    k = rng.randint(0, 28)
    if k == 0:
        u = f"{rng.choice(UNIT_LETTERS)}{rng.randint(1000, 9999)}"
        return f"військової частини {u}", [u]
    if k == 1:
        u = f"{rng.choice(UNIT_LETTERS)} {rng.randint(1000, 9999)}"
        return f"в/ч {u}", [u]
    if k == 2:
        x = ipn(rng)
        return rng.choice([f"РНОКПП {x}", f"ІПН{x}", f"(ІПН: {x})", f"код {x};"]), [x]
    if k == 3:
        p = str(rng.randint(10**8, 10**9 - 1))
        return f"паспорт (ID-картка) № {p}", [p]
    if k == 4:
        s = rng.choice(["АА", "КВ", "МТ", "ЄІ", "ҐЇ"])
        n = str(rng.randint(100000, 999999))
        sep = rng.choice(["", " ", "-"])
        return f"військовий квиток {s}{sep}{n}", [n]
    if k == 5:
        n = str(rng.randint(100000, 999999))
        return f"посвідчення мт-{n}", [n]
    if k == 6:
        d = date(rng)
        return rng.choice([f"від {d}", f"з {d} по {date(rng)}", f"{d}р.", f"({d})"]), [d]
    if k == 7:
        d = f"{d2(rng)}.{rng.randint(1, 12):02d}.{rng.randint(1965, 2005)}"
        return f"{d} р.н.", [d]
    if k == 8:
        day, mon, y = d2(rng), rng.choice(MONTHS), rng.randint(2016, 2030)
        q = rng.choice([("«", "»"), ('"', '"'), ("", ""), ("„", "“")])
        return f"{q[0]}{day}{q[1]} {mon} {y} року", []
    if k == 9:
        n = rng.randint(1, 999)
        return rng.choice([f"наказ № {n}", f"наказом №{n}", f"№ {n}/{rng.randint(1, 99)}-дск"]), []
    if k == 10:
        return f"№БР-{rng.randint(1, 999)}/{rng.randint(1, 99)}-К", []
    if k == 11:
        return f"БР {rng.randint(100, 999)}", []
    if k == 12:
        b = rng.randint(1, 155)
        return rng.choice([f"{b}-ї окремої механізованої бригади", f"{b} ОМБр", f"{b} омбр",
                           f"{b}-а окрема штурмова бригада", f"{b} бригади"]), []
    if k == 13:
        # legal act (dates must stay)
        return f"Закону України від {date(rng, 1991, 2024)} № {rng.randint(100, 9999)}-IX", []
    if k == 14:
        return f"статті {rng.randint(1, 120)}, пункту {rng.randint(1, 30)}", []
    if k == 15:
        return f"{rng.randint(2, 999)} одиниць", []
    if k == 16:
        return f"вих. № {rng.randint(1, 999)}/{rng.randint(1, 99)} від {date(rng)}", []
    if k == 17:
        return f"№ {rng.randint(1, 999)}-ОС", []
    if k == 18:
        phone = f"+380{rng.randint(10**8, 10**9 - 1)}"
        return f"тел. {phone}", [phone]
    if k == 19:
        n = rng.randint(1, 999)
        return f"наказ № {n} та наказ № {n}", []
    if k == 20:
        d = date(rng)
        return f"{d} та {d}", [d]
    if k == 21:
        return f"{rng.randint(1, 9)}.{rng.randint(1, 9)}.{rng.randint(2000, 2030)}", []
    if k in (23, 24, 25):
        # a range whose start has no year: checked as a range (see run), not as a secret
        first, last = sorted(rng.sample(range(1, 29), 2))
        month, year = rng.randint(1, 12), rng.randint(2016, 2030)
        if k == 23:
            return f"з {first:02d}.{month:02d} по {last:02d}.{month:02d}.{year}", []
        if k == 24:
            return f"з {first:02d} по {last:02d}.{month:02d}.{year}", []
        return f"з {first} по {last} {MONTHS[month - 1]} {year} року", []
    if k == 26:
        # a phone in the notations people use; ten digits in a row need a word about a phone
        code, a, b, c = rng.choice(["50", "67", "93", "44", "63"]), rng.randint(100, 999), rng.randint(10, 99), rng.randint(10, 99)
        phone = rng.choice([f"+38 (0{code}) {a}-{b}-{c}", f"(0{code}) {a}-{b}-{c}", f"0{code} {a} {b} {c}",
                            f"0{code}-{a}-{b}-{c}", f"+380 {code} {a} {b} {c}", f"380{code}{a}{b}{c}",
                            f"+38(0{code}){a}{b}{c}"])
        label = rng.choice(["тел. ", "моб.: ", "телефон ", "т. ", ""])
        if rng.random() < 0.2:
            phone, label = f"0{code}{a}{b}{c}", rng.choice(["тел. ", "моб. ", "телефон: "])
        return label + phone, [phone]
    if k == 27:
        bank, account = rng.randint(300000, 399999), "".join(str(rng.randint(0, 9)) for _ in range(19))
        check = f"{98 - int(str(bank) + account + '301000') % 97:02d}"
        iban = f"UA{check}{bank}{account}"
        if rng.random() < 0.4:
            iban = " ".join(iban[i:i + 4] for i in range(0, 29, 4))
        return rng.choice(["IBAN ", "р/р ", "рахунок "]) + iban, [iban]
    if k == 28:
        local = rng.choice(["ivan.petrenko", "o.koval", "Olena_Shevchuk", "petrenko85", "t.moroz+work", "BONDAR.I", "info"])
        domain = rng.choice(["ukr.net", "gmail.com", "mil.gov.ua", "i.ua", "Example.ORG", "post.mil.gov.ua"])
        email = f"{local}{rng.randint(1, 99) if rng.random() < 0.4 else ''}@{domain}"
        return rng.choice(["e-mail: ", "пошта ", "email ", ""]) + email, [email]
    return f"п. {rng.randint(1, 9)}.{rng.randint(1, 9)}", []


_RANGE_RE = re.compile(r"(?<!\w)з (\d{2})(?:\.(\d{2}))? по (\d{2})\.(\d{2})\.(\d{4})")
_TEXT_RANGE_RE = re.compile(r"(?<!\w)з (\d{1,2}) по (\d{1,2}) (" + "|".join(MONTHS) + r") (\d{4})")


def _ranges(line: str):
    """[(start, end)] of the date ranges of a line, as comparable tuples (year, month, day)."""
    found = []
    for m in _RANGE_RE.finditer(line):
        end = (int(m.group(5)), int(m.group(4)), int(m.group(3)))
        day, month = int(m.group(1)), int(m.group(2) or end[1])
        if not m.group(2) and day > end[2]:
            month = month - 1 or 12       # «з 23 по 03.03.2024»: the start is in the month before
        # «з 30.12 по 10.01.2019»: the start is in the year before
        found.append(((end[0] - (1 if month > end[1] else 0), month, day), end))
    for m in _TEXT_RANGE_RE.finditer(line):
        end = (int(m.group(4)), MONTHS.index(m.group(3)) + 1, int(m.group(2)))
        found.append(((end[0], end[1], int(m.group(1))), end))
    return found


def make_doc(rng):
    lines, secrets = [], []
    for _ in range(rng.randint(2, 10)):
        r = rng.random()
        if r < 0.3:
            line, sec = F.person_line(rng, F.person(rng))
        elif r < 0.85:
            parts = []
            for _ in range(rng.randint(1, 3)):
                frag, sec1 = ent(rng)
                parts.append(frag)
                secrets.extend(sec1)
            sec = []
            line = rng.choice([" ", ", ", " і "]).join(parts)
            if rng.random() < 0.5:
                line = rng.choice(["Згідно ", "Підстава: ", "", "Видати "]) + line + rng.choice([".", "", ";"])
        else:
            line, sec = rng.choice(F.FILLER), []
        lines.append(line)
        secrets.extend(sec)
    nl = "\r\n" if rng.random() < 0.15 else "\n"
    text = nl.join(lines) + (nl if rng.random() < 0.7 else "")
    return text, [s for s in secrets if s], nl


def run(n: int, seed: int, cap: int = 20, out: Callable[[str], None] = print) -> Counter:
    rng = random.Random(seed)
    report = F.Report(cap, out)
    for i in range(n):
        text, secrets, nl = make_doc(rng)
        try:
            with F.time_limit(30):
                masked, mapping, restored = F.roundtrip(text)
        except F.Timeout:
            report.add("timeout", f"[timeout doc{i}] {text!r}"[:600])
            continue
        except Exception:  # noqa: BLE001
            report.add("exception", f"[exception doc{i}] {text!r}\n{traceback.format_exc()}")
            continue
        if F.mask(text)[0] != masked:
            report.add("nondet", f"[nondet doc{i}] {text!r}")
        lines, masked_lines, restored_lines = text.split(nl), masked.split(nl), restored.split(nl)
        if restored != text:
            report.kinds["roundtrip"] += 1
            for a, m, b in zip(lines, masked_lines, restored_lines):
                if a != b and report.shown["roundtrip"] < cap:
                    report.shown["roundtrip"] += 1
                    out(f"[roundtrip doc{i}]\n  O {a!r}\n  M {m!r}\n  R {b!r}")
        # The start of a range is masked with its end: a new date, and not after the end
        for a, m in zip(lines, masked_lines):
            before, after = _ranges(a), _ranges(m)
            if len(before) != len(after):
                report.add("range", f"[range doc{i}] the range is gone\n  O {a!r}\n  M {m!r}")
                continue
            for (start, _end), (new_start, new_end) in zip(before, after):
                if new_start == start or new_start > new_end:
                    report.add("range", f"[range doc{i}]\n  O {a!r}\n  M {m!r}")
        masks = F.masks_of(mapping)
        # … and the dates inside the mask of a range («31 по 12.08.2021»)
        masks |= {d for mask in list(masks) for d in re.findall(r"\d{1,2}\.\d{1,2}\.\d{4}", mask)}
        for secret in sorted(set(secrets)):
            if re.search(r"(?<![\w.])" + re.escape(secret) + r"(?![\w'’ʼ])", masked):
                if secret.lower() in masks:
                    report.add("coincidence")
                    continue
                where = next(((a, m) for a, m in zip(lines, masked_lines) if secret in m), ("", ""))
                report.add("leak", f"[leak doc{i}] {secret!r}\n  O {where[0]!r}\n  M {where[1]!r}")
    return report.kinds
