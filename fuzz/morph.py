#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Morphology: the other fuzzers use two dozen surnames and three dozen names.
Here every kind of surname (in -енко, -ук, -ський, -ов, -ів, -ин, -а, -я,
after a sibilant, with a soft sign, with an apostrophe, double, short), every
name the engine knows and a wide list of patronymics stand in every case, in
the lines of the `people` and `glue` fuzzers.

Besides the round trip and leaks, the roles and the invariants of the masks
are checked for every person of the document:

Findings:
  exception   the engine raised
  roundtrip   mask -> unmask did not give the original back
  leak        a surname, name or patronymic is still in the masked text
  role        a surname was masked as a name or a patronymic, a name as a
              surname, and so on (the word is in the wrong part of the mapping)
  stem        the case forms of one surname got masks with different stems
  name-stem   the case forms of one first name got different mask names
  prefix      a surname mask does not start with the first two letters of the surname
              (of the form, or of its nominative when the letters change: «Кіт» — «Кота»)
  same        a mask is the original itself or another case of the same name
  real-name   the mask of a first name or a patronymic is the real one of another person of the document
  alternation as `stem`, for surnames whose stem changes between cases
              (Кравець — Кравця, Сорока — Сороці, Кіт — Кота)
"""
import random
import re
import traceback
from collections import Counter
from typing import Callable, Dict, List, Tuple

from . import common as F
from . import glue
from datamasking.masking import declension as D
from datamasking.masking.language import same_name_forms

Forms = Tuple[str, str, str, str]   # nominative, genitive, dative, instrumental


def _m(nominative: str, base: str, a: str, u: str, om: str) -> Forms:
    return (nominative, base + a, base + u, base + om)


def _same(word: str) -> Forms:
    return (word, word, word, word)


def _hard(word: str) -> Tuple[Forms, Forms]:
    """Шевчук: Шевчука, Шевчуку, Шевчуком; a woman's surname does not change."""
    return _m(word, word, "а", "у", "ом"), _same(word)


def _sibilant(word: str) -> Tuple[Forms, Forms]:
    """Ткач: Ткача, Ткачу, Ткачем."""
    return _m(word, word, "а", "у", "ем"), _same(word)


def _soft(word: str) -> Tuple[Forms, Forms]:
    """Коваль: Коваля, Ковалю, Ковалем."""
    return _m(word, word[:-1], "я", "ю", "ем"), _same(word)


def _r_soft(word: str) -> Tuple[Forms, Forms]:
    """Бондар: Бондаря, Бондарю, Бондарем."""
    return _m(word, word, "я", "ю", "ем"), _same(word)


def _o(word: str) -> Tuple[Forms, Forms]:
    """Петренко: Петренка, Петренку, Петренком."""
    return _m(word, word[:-1], "а", "у", "ом"), _same(word)


def _adjective(word: str) -> Tuple[Forms, Forms]:
    """Ковальський / Ковальська."""
    base = word[:-2]
    soft = word.endswith("ій")
    male = (word, base + ("ього" if soft else "ого"), base + ("ьому" if soft else "ому"), base + ("ім" if soft else "им"))
    female = (base + ("я" if soft else "а"), base + ("ьої" if soft else "ої"), base + "ій", base + ("ьою" if soft else "ою"))
    return male, female


def _ov(word: str) -> Tuple[Forms, Forms]:
    """Сидоров / Сидорова, Романишин / Романишина."""
    return _m(word, word, "а", "у", "им"), (word + "а", word + "ої", word + "ій", word + "ою")


def _iv(word: str, base: str) -> Tuple[Forms, Forms]:
    """Ковалів: Коваліва / Ковальова — both are in use; the plain one here."""
    return _m(word, base, "а", "у", "им"), _same(word)


def _a(word: str) -> Tuple[Forms, Forms]:
    """Хмара: Хмари, Хмарі, Хмарою — for a man and for a woman."""
    base = word[:-1]
    forms = (word, base + "и", base + "і", base + "ою")
    return forms, forms


def _ya(word: str) -> Tuple[Forms, Forms]:
    """Зозуля: Зозулі, Зозулі, Зозулею."""
    base = word[:-1]
    forms = (word, base + "і", base + "і", base + "ею")
    return forms, forms


# (tag, male forms, female forms)
SURNAMES: List[Tuple[str, Forms, Forms]] = [("regular",) + pair for pair in [
    _o("Петренко"), _o("Шевченко"), _o("Бойко"), _o("Сало"), _o("Мар'яненко"), _o("Лук'яненко"), _o("Дмитренко"),
    _o("Голобородько"), _o("Стельмащенко"),
    _hard("Шевчук"), _hard("Мельник"), _hard("Гнатюк"), _hard("Пилип'юк"), _hard("Дем'янчук"), _hard("Ковальчук"),
    _hard("Мороз"), _hard("Литвин"), _hard("Кучер"), _hard("Давид"), _hard("Стус"), _hard("Вовк"), _hard("Дуб"),
    _hard("Лис"), _hard("Богдан"), _hard("Роман"), _hard("Мирон"), _hard("Гук"), _hard("Яценюк"),
    _sibilant("Ткач"), _sibilant("Сторож"), _sibilant("Барабаш"), _sibilant("Кулиш"), _sibilant("Деркач"),
    _soft("Коваль"), _soft("Стельмах") if False else _hard("Стельмах"), _soft("Довгаль"), _soft("Щур") if False else _hard("Щур"),
    _r_soft("Бондар"), _r_soft("Кобзар"), _r_soft("Лимар"), _r_soft("Скляр"),
    _adjective("Ковальський"), _adjective("Білий"), _adjective("Гребінний"), _adjective("Зелений"),
    _adjective("Вишневецький"), _adjective("Задорожний"), _adjective("Нижній"), _adjective("Чорновол") if False else _hard("Чорновол"),
    _ov("Сидоров"), _ov("Романишин"), _ov("Іванов"), _ov("Гриценків") if False else _ov("Павлов"), _ov("Ільїн"),
    _ov("Савин"), _ov("Кузнецов"),
    _a("Хмара"), _a("Гонта"), _a("Заверуха") if False else _a("Лагода"), _a("Сирота"), _a("Капуста"),
    _ya("Зозуля"), _ya("Гмиря"), _ya("Задоя") if False else _ya("Суля"),
    (_m("Дорошенко-Ґудзь", "Дорошенка-Ґудз", "я", "ю", "ем")[:1] + ("Дорошенка-Ґудзя", "Дорошенку-Ґудзю", "Дорошенком-Ґудзем"),
     _same("Дорошенко-Ґудзь")),
    (("Нечуй-Левицький", "Нечуя-Левицького", "Нечую-Левицькому", "Нечуєм-Левицьким"),
     ("Нечуй-Левицька", "Нечуй-Левицької", "Нечуй-Левицькій", "Нечуй-Левицькою")),
    (("Квітка-Основ'яненко", "Квітки-Основ'яненка", "Квітці-Основ'яненку", "Квіткою-Основ'яненком"),
     _same("Квітка-Основ'яненко")),
    _iv("Ковалів", "Ковалів"), _iv("Федорів", "Федорів"), _iv("Якимів", "Якимів"),
]] + [("alternation",) + pair for pair in [
    (("Кравець", "Кравця", "Кравцю", "Кравцем"), _same("Кравець")),
    (("Швець", "Шевця", "Шевцю", "Шевцем"), _same("Швець")),
    (("Заєць", "Зайця", "Зайцю", "Зайцем"), _same("Заєць")),
    (("Садок", "Садка", "Садку", "Садком"), _same("Садок")),
    (("Орел", "Орла", "Орлу", "Орлом"), _same("Орел")),
    (("Кіт", "Кота", "Коту", "Котом"), _same("Кіт")),
    (("Кисіль", "Киселя", "Киселю", "Киселем"), _same("Кисіль")),
    (("Корінь", "Кореня", "Кореню", "Коренем"), _same("Корінь")),
    (("Перець", "Перця", "Перцю", "Перцем"), _same("Перець")),
    (("Чобіт", "Чобота", "Чоботу", "Чоботом"), _same("Чобіт")),
    (("Сорока", "Сороки", "Сороці", "Сорокою"), ("Сорока", "Сороки", "Сороці", "Сорокою")),
    (("Муха", "Мухи", "Мусі", "Мухою"), ("Муха", "Мухи", "Мусі", "Мухою")),
    (("Кравченок", "Кравченка", "Кравченку", "Кравченком"), _same("Кравченок")),
    (("Вітер", "Вітра", "Вітру", "Вітром"), _same("Вітер")),
]]

PATR_MALE = ["Петрович", "Іванович", "Олегович", "Сергійович", "Андрійович", "Миколайович", "Васильович",
             "Ігорович", "Юрійович", "Олександрович", "Дмитрович", "Богданович", "Романович", "Ілліч", "Кузьмич",
             "Лукич", "Савич", "Хомич", "Якович", "Григорович", "В'ячеславович", "Мар'янович", "Юліанович",
             "Георгійович", "Валерійович", "Анатолійович", "Геннадійович", "Євгенович", "Олексійович",
             "Степанович", "Тарасович", "Леонідович", "Мирославович", "Ярославович", "Зіновійович", "Орестович",
             "Тимофійович", "Матвійович", "Захарович", "Назарович", "Максимович", "Денисович", "Артемович"]
PATR_FEMALE = ["Петрівна", "Іванівна", "Олегівна", "Сергіївна", "Андріївна", "Миколаївна", "Василівна",
               "Ігорівна", "Юріївна", "Олександрівна", "Дмитрівна", "Богданівна", "Романівна", "Іллівна",
               "Кузьмівна", "Луківна", "Савівна", "Яківна", "Григорівна", "В'ячеславівна", "Мар'янівна",
               "Георгіївна", "Валеріївна", "Анатоліївна", "Геннадіївна", "Євгенівна", "Олексіївна", "Степанівна",
               "Тарасівна", "Леонідівна", "Мирославівна", "Ярославівна", "Зіновіївна", "Орестівна",
               "Тимофіївна", "Матвіївна", "Захарівна", "Назарівна", "Максимівна", "Денисівна", "Артемівна"]
MALE_NAMES = sorted(n.capitalize() for n in D._BUILTIN_MALE if n.isalpha() or "'" in n)
FEMALE_NAMES = sorted(n.capitalize() for n in D._BUILTIN_FEMALE if n.isalpha() or "'" in n)


def person(rng) -> Dict:
    """A person in the format of fuzz.common.person, from the wide vocabulary."""
    female = rng.random() < 0.4
    tag, male_forms, female_forms = rng.choice(SURNAMES)
    return {"female": female, "sur": female_forms if female else male_forms, "tag": tag,
            "name": rng.choice(FEMALE_NAMES if female else MALE_NAMES),
            "patr": rng.choice(PATR_FEMALE if female else PATR_MALE),
            "rank": rng.choice(F.RANKS)}


def make_doc(rng) -> Tuple[str, List[Dict], List[List[str]]]:
    """(text, its people, the secrets of every line)."""
    people = [person(rng) for _ in range(rng.randint(1, 3))]
    lines, per_line = [], []
    for _ in range(rng.randint(3, 10)):
        k = rng.random()
        if k < 0.55:
            line, secrets = F.person_line(rng, rng.choice(people))
        elif k < 0.85:
            line, secrets = glue.make_line(rng, people)
        else:
            line, secrets = rng.choice(F.FILLER), []
        lines.append(line)
        per_line.append(secrets)
    return "\n".join(lines) + "\n", people, per_line


def document(rng) -> str:
    return make_doc(rng)[0]


def _lcp(words: List[str]) -> int:
    shortest = min(words, key=len)
    for i, ch in enumerate(shortest):
        if any(w[i] != ch for w in words):
            return i
    return len(shortest)


def _forms_of_name(p: Dict) -> List[str]:
    gender = "female" if p["female"] else "male"
    return sorted({F.decline_name(p["name"], case, gender) for case in list(F.DCASE.values()) + [F.VOCATIVE]})


def _forms_of_patronymic(p: Dict) -> List[str]:
    return sorted({F.decline_patronymic(p["patr"], case) for case in list(F.DCASE.values()) + [F.VOCATIVE]})


def check_people(people: List[Dict], mapping: Dict) -> List[Tuple[str, str]]:
    """Roles and invariants of the masks of every person; [(kind, details)]."""
    found: List[Tuple[str, str]] = []
    surnames = {k.lower(): v["masked_as"] for k, v in mapping["mappings"].get("surname", {}).items()}
    names = {k.lower(): v["masked_as"] for k, v in mapping["mappings"].get("name", {}).items()}
    patronymics = {k.lower(): v["masked_as"] for k, v in mapping["mappings"].get("patronymic", {}).items()}
    # A word that is a surname of one person and a name of another has no single role
    all_surnames = {f.lower() for p in people for f in p["sur"]}
    all_names = {f.lower() for p in people for f in _forms_of_name(p)}
    all_patronymics = {f.lower() for p in people for f in _forms_of_patronymic(p)}
    # The mask of a name is not the real name of a person of this document
    # (a person of the list whose name the engine met in the text)
    for table, forms_of in ((names, _forms_of_name), (patronymics, _forms_of_patronymic)):
        real = {f.lower() for p in people for f in forms_of(p) if any(x.lower() in table for x in forms_of(p))}
        for word, mask in sorted(table.items()):
            if mask.lower() in real and word in real:
                found.append(("real-name", f"{word!r} -> {mask!r}: a name of this document"))
    for p in people:
        sur = sorted({f.lower() for f in p["sur"]} - all_names - all_patronymics)
        name = sorted({f.lower() for f in _forms_of_name(p)} - all_surnames - all_patronymics)
        patr = sorted({f.lower() for f in _forms_of_patronymic(p)} - all_surnames - all_names)
        for word in sur:
            for wrong, table in (("name", names), ("patronymic", patronymics)):
                if word in table:
                    found.append(("role", f"surname {word!r} was masked as a {wrong}: {table[word]!r}"))
        for word in name:
            for wrong, table in (("surname", surnames), ("patronymic", patronymics)):
                if word in table:
                    found.append(("role", f"name {word!r} was masked as a {wrong}: {table[word]!r}"))
        for word in patr:
            for wrong, table in (("surname", surnames), ("name", names)):
                if word in table:
                    found.append(("role", f"patronymic {word!r} was masked as a {wrong}: {table[word]!r}"))

        masked_surnames = {w: surnames[w] for w in sur if w in surnames}
        # The first letters of the form, or of the nominative when they differ
        # («Кіт» — «Кота», «Швець» — «Шевця»): all forms share the mask of the nominative
        nominative = p["sur"][0].lower()
        for word, mask in masked_surnames.items():
            if mask[:2].lower() not in (word[:2], nominative[:2]):
                found.append(("prefix", f"{word!r} -> {mask!r}"))
            if word in mask.lower():
                found.append(("same", f"surname {word!r} -> {mask!r}"))
        if len(masked_surnames) > 1:
            masks = sorted({m.lower() for m in masked_surnames.values()})
            # The masks differ in the case ending only: at most two letters of the
            # shortest one — in each part of a double surname
            parts = [m.split("-") for m in masks]
            columns = list(zip(*parts)) if len({len(x) for x in parts}) == 1 else [tuple(masks)]
            if len(masks) > 1 and any(_lcp(list(column)) < max(2, min(len(m) for m in column) - 2)
                                      for column in columns):
                kind = "alternation" if p["tag"] == "alternation" else "stem"
                found.append((kind, f"{masked_surnames}"))

        # A form that is also a form of a name of the other gender («Владислава»:
        # she, or of him) is masked by its context: not a form to compare
        gender, other = ("female", "male") if p["female"] else ("male", "female")
        masked_names = {w: names[w] for w in name
                        if w in names and not D.analyze_name(w, other).known}
        for word, mask in masked_names.items():
            if same_name_forms(mask, word):
                found.append(("same", f"name {word!r} -> {mask!r}"))
        if len(masked_names) > 1:
            masks = sorted({m.lower() for m in masked_names.values()})
            if len(masks) > 1 and _lcp(masks) < max(2, min(len(m) for m in masks) - 3):
                found.append(("name-stem", f"{masked_names}"))
    return found


def run(n: int, seed: int, cap: int = 8, out: Callable[[str], None] = print) -> Counter:
    rng = random.Random(seed)
    report = F.Report(cap, out)
    for i in range(n):
        text, people, per_line = make_doc(rng)
        try:
            masked, mapping, restored = F.roundtrip(text)
        except Exception:  # noqa: BLE001
            report.add("exception", f"[exception doc{i}] {text!r}\n{traceback.format_exc()}")
            continue
        lines, masked_lines, restored_lines = text.split("\n"), masked.split("\n"), restored.split("\n")
        if restored != text:
            where = next(((a, m, b) for a, m, b in zip(lines, masked_lines, restored_lines) if a != b), (text, masked, restored))
            report.add("roundtrip", f"[roundtrip doc{i}]\n  O {where[0]!r}\n  M {where[1]!r}\n  R {where[2]!r}")
        masks = F.masks_of(mapping)
        for a, m, secrets in zip(lines, masked_lines, per_line):
            for word in sorted(set(secrets)):
                if re.search(r"(?<![\w'’ʼ-])" + re.escape(word) + r"(?![\w'’ʼ])(?!-\w)", m, re.IGNORECASE):
                    if word.lower() in masks:
                        report.add("coincidence")
                    else:
                        report.add("leak", f"[leak doc{i}] {word!r}\n  O {a!r}\n  M {m!r}")
        for kind, details in check_people(people, mapping):
            report.add(kind, f"[{kind} doc{i}] {details}")
    return report.kinds
