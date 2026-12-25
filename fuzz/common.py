#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared parts of the fuzzers: access to the engine, the vocabulary, generators
of people and documents, the round-trip check, the minimizer and the report.

The engine is taken from this checkout. DM_REPO=<path> points the fuzzers at
another checkout (a worktree of an older version) to tell failures that are
new from failures that were always there.
"""
import os
import re
import signal
import sys
import threading
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Set, Tuple, Union

REPO = Path(os.environ.get("DM_REPO") or Path(__file__).resolve().parent.parent).resolve()
# First on the path: the engine must come from REPO, not from an installed copy
sys.path.insert(0, str(REPO))

from datamasking.masking.constants import __version__  # noqa: E402
from datamasking.masking.declension import (  # noqa: E402
    decline_name, decline_patronymic, NOMINATIVE, GENITIVE, DATIVE, INSTRUMENTAL, VOCATIVE, ACCUSATIVE,
)
from datamasking.masking.engine import mask_text_context_aware  # noqa: E402
from datamasking.rank_data import RANK_DECLENSIONS  # noqa: E402
from datamasking.unmasking.engine import unmask_text_v2  # noqa: E402
from datamasking.unmasking.helpers import check_mapping_version  # noqa: E402

__all__ = [
    "REPO", "VOCATIVE", "RANK_DECLENSIONS", "decline_name", "decline_patronymic",
    "mask", "unmask", "roundtrip", "masks_of", "check", "minimize", "Report", "Timeout", "time_limit",
]

# The categories masking.cli puts into a new mapping
_CATEGORIES = [
    "ipn", "passport_id", "military_id", "surname", "name",
    "military_unit", "order_number", "order_number_with_letters",
    "br_number", "br_number_slash", "br_number_complex",
    "rank", "brigade_number", "date", "date_text", "patronymic",
    "initials", "phone", "iban", "email",
]


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

def mask(text: str) -> Tuple[str, Dict]:
    """(masked text, mapping) — what `data-mask` does with the text of a file."""
    mapping: Dict = {
        "version": __version__,
        "timestamp": "2026-01-01T00:00:00",
        "input_file": "fuzz",
        "statistics": {},
        "mappings": {k: {} for k in _CATEGORIES},
        "instance_tracking": {},
    }
    counters: Dict[str, int] = {}
    masked = mask_text_context_aware(text, mapping, counters)
    mapping["instance_tracking"] = counters
    return masked, mapping


def unmask(masked: str, mapping: Dict) -> str:
    """What `data-unmask` does with the masked text and its mapping."""
    return unmask_text_v2(masked, mapping, check_mapping_version(mapping))[0]


def roundtrip(text: str) -> Tuple[str, Dict, str]:
    """(masked, mapping, restored)."""
    masked, mapping = mask(text)
    return masked, mapping, unmask(masked, mapping)


def masks_of(mapping: Dict) -> Set[str]:
    """Every mask in the mapping, lower case. A secret that is still in the
    masked text may be the mask of another value — a coincidence, not a leak."""
    return {str(v["masked_as"]).lower() for c in mapping["mappings"].values() for v in c.values()
            if isinstance(v, dict) and "masked_as" in v}


# ---------------------------------------------------------------------------
# Vocabulary and generators (a seed gives the same documents on every run)
# ---------------------------------------------------------------------------

CASES = ["nominative", "genitive", "dative", "instrumental"]
DCASE = {"nominative": NOMINATIVE, "genitive": GENITIVE, "dative": DATIVE,
         "instrumental": INSTRUMENTAL, "accusative": ACCUSATIVE}

# surname: male forms (nom, gen, dat, ins), female forms (nom, gen, dat, ins)
SURNAMES = [
    (("Петренко", "Петренка", "Петренку", "Петренком"), ("Петренко",) * 4),
    (("Коваль", "Коваля", "Ковалю", "Ковалем"), ("Коваль",) * 4),
    (("Шевчук", "Шевчука", "Шевчуку", "Шевчуком"), ("Шевчук",) * 4),
    (("Бондар", "Бондаря", "Бондарю", "Бондарем"), ("Бондар",) * 4),
    (("Мельник", "Мельника", "Мельнику", "Мельником"), ("Мельник",) * 4),
    (("Кравченко", "Кравченка", "Кравченку", "Кравченком"), ("Кравченко",) * 4),
    (("Сидоров", "Сидорова", "Сидорову", "Сидоровим"), ("Сидорова", "Сидорової", "Сидоровій", "Сидоровою")),
    (("Ковальський", "Ковальського", "Ковальському", "Ковальським"),
     ("Ковальська", "Ковальської", "Ковальській", "Ковальською")),
    (("Білий", "Білого", "Білому", "Білим"), ("Біла", "Білої", "Білій", "Білою")),
    (("Литвин", "Литвина", "Литвину", "Литвином"), ("Литвин",) * 4),
    (("Пилип'юк", "Пилип'юка", "Пилип'юку", "Пилип'юком"), ("Пилип'юк",) * 4),
    (("Гнатюк", "Гнатюка", "Гнатюку", "Гнатюком"), ("Гнатюк",) * 4),
    (("Хмара", "Хмари", "Хмарі", "Хмарою"), ("Хмара", "Хмари", "Хмарі", "Хмарою")),
    (("Лисенко", "Лисенка", "Лисенку", "Лисенком"), ("Лисенко",) * 4),
    (("Ткачук", "Ткачука", "Ткачуку", "Ткачуком"), ("Ткачук",) * 4),
    (("Гончаренко", "Гончаренка", "Гончаренку", "Гончаренком"), ("Гончаренко",) * 4),
    (("Зінченко", "Зінченка", "Зінченку", "Зінченком"), ("Зінченко",) * 4),
    (("Савчук", "Савчука", "Савчуку", "Савчуком"), ("Савчук",) * 4),
    (("Мороз", "Мороза", "Морозу", "Морозом"), ("Мороз",) * 4),
    (("Ярошенко", "Ярошенка", "Ярошенку", "Ярошенком"), ("Ярошенко",) * 4),
    (("Дорошенко-Ґудзь", "Дорошенка-Ґудзя", "Дорошенку-Ґудзю", "Дорошенком-Ґудзем"), ("Дорошенко-Ґудзь",) * 4),
    (("Остапчук", "Остапчука", "Остапчуку", "Остапчуком"), ("Остапчук",) * 4),
    (("Руденко", "Руденка", "Руденку", "Руденком"), ("Руденко",) * 4),
    (("Поліщук", "Поліщука", "Поліщуку", "Поліщуком"), ("Поліщук",) * 4),
]
MALE_NAMES = ["Олег", "Іван", "Петро", "Сергій", "Андрій", "Микола", "Василь", "Ігор", "Юрій",
              "Олександр", "Дмитро", "Тарас", "Богдан", "Роман", "Максим", "Віталій", "Євген", "Ярослав"]
FEMALE_NAMES = ["Тетяна", "Марія", "Олена", "Наталія", "Ірина", "Оксана", "Людмила", "Ольга",
                "Любов", "Галина", "Мар'яна", "Юлія", "Вікторія", "Катерина", "Світлана"]
PATR_MALE = ["Петрович", "Іванович", "Олегович", "Сергійович", "Андрійович", "Миколайович",
             "Васильович", "Ігорович", "Юрійович", "Олександрович", "Дмитрович", "Богданович", "Романович"]
PATR_FEMALE = ["Петрівна", "Іванівна", "Олегівна", "Сергіївна", "Андріївна", "Миколаївна",
               "Василівна", "Ігорівна", "Юріївна", "Олександрівна", "Дмитрівна", "Богданівна"]
RANKS = [r for r in RANK_DECLENSIONS if all(c in RANK_DECLENSIONS[r] for c in CASES)]
SERVICE_OK = {"молодший сержант", "сержант", "старший сержант", "головний сержант", "молодший лейтенант",
              "лейтенант", "старший лейтенант", "капітан", "майор", "підполковник", "полковник",
              "генерал-майор", "генерал-лейтенант"}

FILLER = [
    "Відповідно до плану бойової підготовки на поточний період.",
    "Контроль за виконанням наказу покласти на начальника штабу.",
    "Наказ довести до особового складу в частині, що стосується.",
    "Підстава: рапорт командира роти, вхідний документ від сьогодні.",
    "ЗСУ, ТВО, ТРО та ДШВ виконують завдання за призначенням.",
    "на посаду МАСКУВАЛЬНИКОМ ІМІТАЦІЙНОГО ВІДДІЛЕННЯ ІНЖЕНЕРНО-МАСКУВАЛЬНОГО ВЗВОДУ",
    "НАКАЗУЮ:",
    "Командир військової частини",
    "Начальник відділення персоналу",
    "Про призначення на посаду та присвоєння військових звань",
    "Особовий склад забезпечити речовим майном за нормами.",
    "Виключити зі списків особового складу та всіх видів забезпечення.",
    "З ПОВАГОЮ",
    "1. Загальні положення.",
    "Зарахувати до списків особового складу частини.",
    "ВИТЯГ З НАКАЗУ",
    "Доповідь про стан справ заслухано на нараді.",
]

VERBS_NOM = ["прибув до частини.", "вибув у відрядження.", "доповів про виконання.", "заступив на чергування."]
VERBS_NOM_F = ["прибула до частини.", "вибула у відрядження.", "доповіла про виконання."]


def person(rng):
    female = rng.random() < 0.35
    sur = rng.choice(SURNAMES)[1 if female else 0]
    name = rng.choice(FEMALE_NAMES if female else MALE_NAMES)
    patr = rng.choice(PATR_FEMALE if female else PATR_MALE)
    return {"female": female, "sur": sur, "name": name, "patr": patr,
            "rank": rng.choice(RANKS)}


def forms(p, case):
    i = CASES.index(case)
    g = "female" if p["female"] else "male"
    return (p["sur"][i], decline_name(p["name"], DCASE[case], g), decline_patronymic(p["patr"], DCASE[case]))


def style(rng, s, n, pt):
    r = rng.random()
    if r < 0.15:
        return s.upper(), n.upper(), pt.upper()
    if r < 0.3:
        return s.upper(), n, pt
    return s, n, pt


def person_line(rng, p):
    """Returns (line, words that must not stay in the text)."""
    kind = rng.random()
    case = rng.choice(CASES)
    s, n, pt = forms(p, case)
    s, n, pt = style(rng, s, n, pt)
    rank = RANK_DECLENSIONS[p["rank"]][case]
    sfx = rng.random()
    if sfx < 0.12 and p["rank"] in SERVICE_OK:
        rank += rng.choice([" медичної служби", " юстиції"])
    elif sfx < 0.18:
        rank += rng.choice([" у відставці", " запасу"])
    if rng.random() < 0.2 and case == "nominative":
        rank = rank[0].upper() + rank[1:]
    with_rank = rng.random() < 0.75
    pre = (rank + " ") if with_rank else ""
    secret = [s, n, pt]
    if kind < 0.45:
        lead = {"nominative": "", "genitive": "Рапорт ", "dative": "Надати відпустку ",
                "instrumental": "Разом з "}[case]
        tail = {"nominative": " " + rng.choice(VERBS_NOM_F if p["female"] else VERBS_NOM),
                "genitive": " про відпустку.", "dative": " з 01 по 10 число.",
                "instrumental": " перевірити склад."}[case]
        if not lead and not pre:
            lead = ""
        line = f"{lead}{pre}{s} {n} {pt}{tail}"
        if line[0].islower():
            line = line[0].upper() + line[1:] if rng.random() < 0.3 else line
    elif kind < 0.6:
        # initials
        s0 = p["sur"][CASES.index(case)]
        if rng.random() < 0.5:
            line = f"{pre}{s0} {p['name'][0]}.{p['patr'][0]}. — {rng.choice(['підпис', 'ознайомлений'])}"
        else:
            line = f"{p['name'][0]}.{p['patr'][0]}. {s0.upper() if rng.random() < 0.5 else s0}"
        secret = [s0]
    elif kind < 0.72:
        # name patronymic surname (dative)
        s, n, pt = forms(p, "dative")
        rank = RANK_DECLENSIONS[p["rank"]]["dative"]
        if rng.random() < 0.3:
            s = s.upper()
        line = f"{rank} {n} {pt} {s} оголосити подяку."
        secret = [s, n, pt]
    elif kind < 0.8:
        g = "female" if p["female"] else "male"
        n = decline_name(p["name"], VOCATIVE, g)
        pt = decline_patronymic(p["patr"], VOCATIVE)
        line = f"{'Шановна' if p['female'] else 'Шановний'} {n} {pt}!"
        secret = [n, pt]
    elif kind < 0.85:
        s, n, pt = forms(p, "nominative")
        s, n, pt = style(rng, s, n, pt)
        if rng.random() < 0.5:
            line = f"{s} {n} {pt}, {RANK_DECLENSIONS[p['rank']]['nominative']} за контрактом, {rng.choice(VERBS_NOM_F if p['female'] else VERBS_NOM)}"
        else:
            line = f"{s} {n} {pt} {'доповіла' if p['female'] else 'доповів'} {RANK_DECLENSIONS[p['rank']]['dative']} роти про виконання."
        secret = [s, n, pt]
    elif kind < 0.9:
        s, n, pt = forms(p, "nominative")
        line = f"{rank} {s} {n} {pt}, {rng.randint(1970, 2004)} р.н., РНОКПП {rng.randint(10**9, 10**10 - 1)}"
        line = f"{RANK_DECLENSIONS[p['rank']]['nominative']} {s} {n} {pt}, РНОКПП {rng.randint(10**9, 10**10 - 1)}"
        secret = [s, n, pt]
    else:
        s, n, pt = forms(p, "genitive")
        line = f"Видати військовий квиток АА {rng.randint(100000, 999999)} {RANK_DECLENSIONS[p['rank']]['genitive']} {s} {n} {pt}"
        secret = [s, n, pt]
    return line, secret


MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня",
          "жовтня", "листопада", "грудня"]


def data_line(rng):
    d = f"{rng.randint(1, 28):02d}.{rng.randint(1, 12):02d}.{rng.randint(2016, 2030)}"
    k = rng.randint(0, 7)
    if k == 0:
        return f"Наказ командира військової частини А{rng.randint(1000, 9999)} від {d} № {rng.randint(1, 999)}", []
    if k == 1:
        return f"«{rng.randint(1, 28):02d}» {rng.choice(MONTHS)} {rng.randint(2016, 2030)} року", []
    if k == 2:
        return f"Згідно із Законом України від {d} № {rng.randint(100, 9999)}-IX", []
    if k == 3:
        return f"вих. № {rng.randint(1, 999)}/{rng.randint(1, 99)}-дск від {d}", []
    if k == 4:
        return f"у складі {rng.randint(10, 155)} окремої механізованої бригади", []
    if k == 5:
        return f"№БР-{rng.randint(1, 999)}/{rng.randint(1, 99)}-К", []
    if k == 6:
        ipn = str(rng.randint(10**9, 10**10 - 1))
        return f"паспорт {rng.randint(10**8, 10**9 - 1)}, ІПН {ipn}", [ipn]
    return f"Дата народження {rng.randint(1, 28):02d}.{rng.randint(1, 12):02d}.{rng.randint(1965, 2005)}", []


def word_re(w):
    return re.compile(r"(?<![\w'’ʼ-])" + re.escape(w) + r"(?![\w'’ʼ-])", re.IGNORECASE)


def make_doc(rng):
    people = [person(rng) for _ in range(rng.randint(1, 4))]
    lines, secrets, plain = [], [], []
    for _ in range(rng.randint(3, 14)):
        r = rng.random()
        if r < 0.45:
            line, sec = person_line(rng, rng.choice(people))
        elif r < 0.7:
            line, sec = data_line(rng)
        else:
            line, sec = rng.choice(FILLER), []
            plain.append(len(lines))
        if rng.random() < 0.05:
            line = line.replace(" ", "\u00a0", 1)
        if rng.random() < 0.05:
            line = line + "  "
        if rng.random() < 0.03:
            line = "\t" + line
        lines.append(line)
        secrets.extend(sec)
    nl = "\r\n" if rng.random() < 0.15 else "\n"
    if rng.random() < 0.2:
        width = rng.randint(25, 60)
        words = " ".join(lines).split(" ")
        out, cur = [], ""
        for w in words:
            if cur and len(cur) + 1 + len(w) > width:
                out.append(cur)
                cur = w
            else:
                cur = (cur + " " + w) if cur else w
        out.append(cur)
        lines, plain = out, []
    text = nl.join(lines) + (nl if rng.random() < 0.7 else "")
    return text, secrets, plain, nl


# ---------------------------------------------------------------------------
# Checks, minimizer, report
# ---------------------------------------------------------------------------

class Timeout(Exception):
    pass


@contextmanager
def time_limit(seconds: int) -> Iterator[None]:
    """Raises Timeout after *seconds*. Needs SIGALRM and the main thread;
    elsewhere (Windows, worker threads) there is no limit."""
    if not hasattr(signal, "SIGALRM") or threading.current_thread() is not threading.main_thread():
        yield
        return

    def _raise(*_args):
        raise Timeout()

    previous = signal.signal(signal.SIGALRM, _raise)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def check(text: str, limit: int = 20) -> str:
    """'' if the text is masked and restored exactly, else the kind of failure:
    'timeout', 'recursion', 'exception:<Type>' or 'roundtrip'."""
    try:
        with time_limit(limit):
            _masked, _mapping, restored = roundtrip(text)
    except Timeout:
        return "timeout"
    except RecursionError:
        return "recursion"
    except Exception as e:  # noqa: BLE001
        return "exception:" + type(e).__name__
    return "" if restored == text else "roundtrip"


TOKEN_RE = re.compile(r"(\s+|[^\w\s'’ʼ]|[\w'’ʼ]+)")


def minimize(text: str, kind: str, budget: int = 400) -> str:
    """The smallest text found (ddmin over tokens) that still fails with *kind*."""
    toks = [t for t in TOKEN_RE.split(text) if t]
    n = 2
    while len(toks) >= 2 and budget > 0:
        size = max(1, len(toks) // n)
        reduced = False
        for i in range(0, len(toks), size):
            cand = toks[:i] + toks[i + size:]
            budget -= 1
            if cand and check("".join(cand), 10) == kind:
                toks = cand
                n = max(n - 1, 2)
                reduced = True
                break
            if budget <= 0:
                break
        if not reduced:
            if size == 1:
                break
            n = min(n * 2, len(toks))
    return "".join(toks)


class Report:
    """Counts findings by kind and prints the first *cap* of each kind."""

    def __init__(self, cap: int = 12, out: Callable[[str], None] = print) -> None:
        self.kinds: Counter = Counter()
        self.shown: Counter = Counter()
        self.cap = cap
        self.out = out

    def add(self, kind: str, message: Union[None, str, Callable[[], str]] = None) -> None:
        """*message* may be a function: it is called only if the finding is
        printed (minimizing a document is slow)."""
        self.kinds[kind] += 1
        if message is None or self.shown[kind] >= self.cap:
            return
        self.shown[kind] += 1
        self.out(message() if callable(message) else message)

    def lines(self) -> List[str]:
        return [f"{kind}: {count}" for kind, count in sorted(self.kinds.items())]
