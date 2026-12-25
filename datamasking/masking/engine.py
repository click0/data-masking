#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Main masking engine: context-aware text masking and JSON processing.

Extracted from data_masking.py during the package refactoring (v2.5.0).
"""

import bisect
import copy
import functools
import json
import random
import re
from typing import Any, Callable, Dict, List, Optional, Pattern, Set, Tuple, Union

from datamasking import _jsontext
from datamasking.masking import constants as _cfg
from datamasking.masking import surname as _surname
from datamasking.masking import custom as _custom
from datamasking.masking.context import (
    analyze_number_sign_context, analyze_br_keyword, assign_pib_roles,
    expand_short_rank, is_name_patronymic_pair, is_patronymic_word, looks_like_pib_line, parse_hybrid_line,
    surname_in_another_case, WORD_SEPARATOR_RE,
)
from datamasking.masking.declension import analyze_name, analyze_patronymic
from datamasking.masking.helpers import (
    get_deterministic_seed, add_to_mapping, clean_word, ends_clause, strip_word,
)
from datamasking.masking.language import (
    is_apostrophe_name, is_likely_surname_by_case, detect_gender_by_patronymic, looks_like_name,
)
from datamasking.masking.mask_personal import (
    mask_ipn, mask_passport_id, mask_military_id,
    mask_surname, mask_name, mask_patronymic,
)
from datamasking.masking.mask_military import (
    mask_military_unit, mask_order_number, mask_order_number_with_letters,
    mask_br_number, mask_br_number_slash, mask_br_number_complex,
    mask_brigade_number, mask_date, _mask_date_text, mask_date_range, mask_date_text_range,
    mask_rank_preserve_case, is_valid_date, get_rank_info,
)
from datamasking.masking.context import extract_base_rank, fold_rank_homoglyphs
from datamasking.masking.mask_contacts import (
    BARE_PHONE_RE, EMAIL_RE, IBAN_RE, PHONE_RE, is_phone, mask_email, mask_iban, mask_phone, phone_label_before,
)


def _rank_hints(rank: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """(відмінок, рід) звання поруч із ПІБ як підказка для імені без по
    батькові («рядового Петренка Богуслава» — родовий від Богуслав). Рід —
    лише з жіночої форми звання («сержантки»): чоловіча форма звання вживається
    і щодо жінок («сержант Коваль Тетяна»)."""
    if not rank:
        return None, None
    base, _ = extract_base_rank(rank)
    _nominative, case, gender = get_rank_info(base.strip())
    return case, (gender if gender == 'female' else None)

_UA_UPPER = "АБВГҐДЕЖЗІЙКЛМНОПРСТУФХЦЧШЩЮЯЄІЇҐ"

# Межі слова: не всередині слова — ні після літери, ні після літери з
# апострофом, дефісом, «‘», «`» чи невидимим символом (див.
# constants.JOINER_CHARS). Дефіс чи апостроф без слова перед ним («-Петренко»
# у переліку, «'Петренко І.П.'» в одинарних лапках) — маркер або лапка, а не
# частина слова (до 3.2.1 таке слово «не починалось», і прізвище лишалось
# відкритим)
# (фрагмент класу символів) — і комбінувальні знаки розкладених «й», «ї»
# (NFD: «и» + U+0306): до 3.2.1 у «БОЙКОМ В.М.» з таким «Й» прізвищем
# вважалось «КОМ», а «Бойком В.М.» лишалось відкритим
_JOIN = _cfg.JOINER_CHARS + "\u0300-\u036f"
WORD_BEFORE = r"(?<!\w)(?<!\w['’ʼ-])(?<![\w'’ʼ-][" + _JOIN + r"])"
WORD_AFTER = r"(?!\w)(?!['’ʼ-]\w)(?![" + _JOIN + r"]\w)"

# Прізвище у Title Case, зокрема подвійне з великої після дефіса
# (Петренко-Іванова, Нечуй-Левицький) і з апострофом після першої літери
# (О'Коннор — з 3.2.1)
_SURNAME_RE = (r"(?:[А-ЯІЇЄҐ]['ʼ’‘`](?=[А-ЯІЇЄҐ]))?[А-ЯІЇЄҐ][а-яіїєґ'ʼ’" + _JOIN + r"]{2,}"
               r"(?:-[" + _JOIN + r"]*[А-ЯІЇЄҐ]?[а-яіїєґ'ʼ’" + _JOIN + r"]{2,})?")
# КАПСОМ, зокрема подвійне (ПЕТРЕНКО-КОВАЛЬ): до 3.1.20 включно бралась лише одна
# частина, і друга (чи перша — «ПЕТРЕНКО» у «ПЕТРЕНКО-КОВАЛЬ І.М.») лишалась
_SURNAME_UPPER_RE = (r"[А-ЯІЇЄҐ][А-ЯІЇЄҐ'ʼ’" + _JOIN + r"]{2,}"
                     r"(?:-[" + _JOIN + r"]*[А-ЯІЇЄҐ][А-ЯІЇЄҐ'ʼ’" + _JOIN + r"]+)?")
_NAME_RE = r'(?:' + _SURNAME_RE + r'|' + _SURNAME_UPPER_RE + r')'
# Прізвище перед ініціалами починається з початку слова (не з «КОВАЛЬ»
# усередині «ПЕТРЕНКО-КОВАЛЬ»)
_NAME_START = (r"(?<![А-ЯІЇЄҐа-яіїєґA-Za-z])(?<![А-ЯІЇЄҐа-яіїєґA-Za-z]['ʼ’-])"
               r"(?<![А-ЯІЇЄҐа-яіїєґA-Za-z'ʼ’-][" + _JOIN + r"])")

# Пробіл у межах рядка (НЕ \s — щоб ініціали не склеювались
# з наступним рядком через \n)
_SP = r'[  ]'

# Ініціал — велика літера, зокрема розкладена «Й» / «Ї» (NFD: «И» + U+0306)
# Прізвище + 2 ініціали: Іванов П.А. / Іванов П. А. / ІВАНОВ П.А. / Іванов П.А (без
# останньої крапки — лише якщо далі не літера)
_RE_NAME_INI2 = re.compile(
    _NAME_START + r'(' + _NAME_RE + r')' + _SP + r'+([А-ЯІЇЄҐ][\u0300-\u036f]?)\.' + _SP + r'*([А-ЯІЇЄҐ][\u0300-\u036f]?)(?:\.|(?![а-яіїєґА-ЯІЇЄҐa-zA-Z\d\'ʼ’\u0300-\u036f]))'
)
# Ініціал не стоїть упритул після літери, цифри чи дефіса («12А. Петренко» —
# будинок 12А, «№ 953-К.», «№ 452/Я.» — номер наказу), а прізвище після ініціалів
# закінчується там, де закінчується слово: до 3.2.1 у «П.ГРИЦЕНКОкомандир»
# маскувалась частина слова, якої unmask потім не знаходив
_INI_START = r"(?<![а-яіїєґА-ЯІЇЄҐa-zA-Z\d'ʼ’-])(?<!\d/)"
# Апостроф перед літерою — слово триває: у «Ю.Мар'яниВасильович» прізвищем
# до 3.2.2 було «Мар», і маска опинялась усередині слова
_NAME_END = (r"(?![а-яіїєґА-ЯІЇЄҐa-zA-Z])(?![" + _JOIN + r"][а-яіїєґА-ЯІЇЄҐa-zA-Z])"
             r"(?!['ʼ’][а-яіїєґА-ЯІЇЄҐa-zA-Z])")
# 2 ініціали + Прізвище: П.А. Іванов / П. А. Іванов
_RE_INI2_NAME = re.compile(
    _INI_START +
    r'([А-ЯІЇЄҐ][\u0300-\u036f]?)\.' + _SP + r'*([А-ЯІЇЄҐ][\u0300-\u036f]?)\.' + _SP + r'*(' + _NAME_RE + r')' + _NAME_END
)
# Прізвище + 1 ініціал: Іванов П.
_RE_NAME_INI1 = re.compile(
    _NAME_START + r'(' + _NAME_RE + r')' + _SP + r'+([А-ЯІЇЄҐ][\u0300-\u036f]?)\.(?![а-яіїєґА-ЯІЇЄҐa-zA-Z])'
)
# 1 ініціал + Прізвище: П. Іванов
_RE_INI1_NAME = re.compile(
    _INI_START +
    r'([А-ЯІЇЄҐ][\u0300-\u036f]?)\.' + _SP + r'*(' + _NAME_RE + r')' + _NAME_END
)
# Те саме з переносом рядка між прізвищем і двома ініціалами (жорстко
# перенесений текст: «… Л.І.\nКоваль»): до 3.1.20 включно прізвище лишалось
# відкритим. Лише два ініціали — один («Додаток А.») надто часто не ініціал;
# рівному збігу в межах рядка програє (див. _non_overlapping)
_SP_BREAK = _SP + r'*\r?\n' + _SP + r'*'
_RE_NAME_BREAK_INI2 = re.compile(
    _NAME_START + r'(' + _NAME_RE + r')' + _SP_BREAK + r'([А-ЯІЇЄҐ][\u0300-\u036f]?)\.' + _SP + r'*([А-ЯІЇЄҐ][\u0300-\u036f]?)\.'
)
_RE_INI2_BREAK_NAME = re.compile(
    _INI_START +
    r'([А-ЯІЇЄҐ][\u0300-\u036f]?)\.' + _SP + r'*([А-ЯІЇЄҐ][\u0300-\u036f]?)\.' + _SP_BREAK + r'(' + _NAME_RE + r')' + _NAME_END
)


def _is_surname_candidate(word: str) -> bool:
    """Перевіряє чи слово схоже на прізвище (Title Case або UPPER, >= 3 літер;
    подвійне — кожна частина окремо: Нечуй-Левицький)."""
    if not word or len(word) < 3:
        return False
    clean = word.rstrip(',.!?;:')
    if len(clean) < 3:
        return False
    if clean.lower() in _cfg.ABBREVIATION_WHITELIST:
        return False
    if clean.lower() in _cfg.EXCLUDE_WORDS_LOWER:
        return False
    if clean.lower() in _cfg.RANKS_LIST_LOWER:
        return False
    # Перше слово складеного звання («СТАРШОГО лейтенанта», «Молодшому
    # сержанту») — не прізвище: до 3.2.2 у «Н.СТАРШОГО ЛЕЙТЕНАНТА» воно
    # маскувалось як прізвище з ініціалом, і звання не відновлювалось
    if fold_rank_homoglyphs(clean) in _rank_form_sets()[1]:
        return False
    parts = [p for p in clean.split('-') if p]
    if not parts:
        return False
    if is_apostrophe_name(clean_word(clean)):
        return True
    for part in parts:
        letters = clean_word(part).replace("'", "")
        if not letters:
            return False
        if letters.isupper() and len(letters) >= 2:
            continue
        if letters[0].isupper() and letters[1:].islower():
            continue
        return False
    return True


def _mask_initial(letter: str, context: str = "") -> str:
    """Маскує одну літеру ініціала: П -> В (детерміновано, з контекстом прізвища).

    Літера, що лишається в документі окремим токеном («п. В.» — буквений
    підпункт), не береться: unmask переплутав би її з маскою (v3.1.9)."""
    seed = get_deterministic_seed(letter.lower() + "_initial_" + context.lower())
    random.seed(seed)
    candidates = [c for c in _UA_UPPER if c != letter.upper()]
    free = [c for c in candidates if not _surname.document_contains(c)]
    return random.choice(free or candidates)


# Службові скорочення з крапкою. Якщо такий токен стоїть безпосередньо
# перед "ініціалом + прізвищем" (П. Іванов), то перша літера — це
# буквений підпункт ("п. В. Петренко" = пункт В), а не ім'я.
_NON_INITIAL_LEFT = frozenset({
    'п', 'пп', 'ч', 'чч', 'ст', 'стст', 'абз', 'гл', 'розд', 'р', 'рр',
    'арт', 'н', 'прим', 'дод', 'табл', 'мал', 'рис',
})


def _left_token(text: str, pos: int) -> str:
    """Останнє слово (без розділових) безпосередньо ліворуч від pos.
    «р.»/«рр.» одразу після числа («2024 р.») — рік, не підпункт: повертає ""."""
    left = text[:pos].rstrip()
    if not left:
        return ""
    words = left.split()
    tok = words[-1].rstrip('.').lower()
    if tok in ('р', 'рр') and len(words) >= 2 and re.search(r'\d$', words[-2]):
        return ""
    return tok


def _non_overlapping(candidates: List[Any], penalized: frozenset = frozenset()) -> List[Any]:
    """Неперекривні кандидати (start = [0], end = [1]) з найбільшою
    кількістю; за рівної — з меншою кількістю *penalized* (індекси), далі —
    з найбільшою сумарною довжиною, далі — раніші в списку. Для одного
    перекриття без штрафів — те саме, що «найдовший перший»."""
    order = sorted(range(len(candidates)), key=lambda i: candidates[i][1])
    ends = [candidates[i][1] for i in order]
    # best[k] — найкращий вибір серед перших k (за кінцем) кандидатів:
    # (кількість, -штрафи, довжина, -сума індексів), попередній стан, узятий кандидат
    best: List[Tuple[Tuple[int, int, int, int], int, int]] = [((0, 0, 0, 0), -1, -1)]
    for k, i in enumerate(order):
        start, end = candidates[i][0], candidates[i][1]
        j = bisect.bisect_right(ends, start, 0, k)
        prev = best[j][0]
        take = (prev[0] + 1, prev[1] - (i in penalized), prev[2] + end - start, prev[3] - i)
        best.append((take, j, i) if take > best[k][0] else (best[k][0], k, -1))
    chosen = []
    k = len(order)
    while k > 0:
        _score, back, taken = best[k]
        if taken >= 0:
            chosen.append(candidates[taken])
        k = back
    return chosen


def _patronymic_after_name(text: str, pos: int, word: str) -> bool:
    """Слово перед ініціалами — по батькові після імені («Мороз Ольги
    Богданівни Л.А. Мороз»), а не прізвище: до 3.1.20 включно «Богданівни» маскувалось
    як прізвище, далі основний розбір маскував маску ще раз, і unmask
    повертав «Богимовичи»."""
    before = text[:pos].split()
    return bool(before) and is_name_patronymic_pair(before[-1], word)


def _mask_initials_pib(text: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Знаходить ПІБ з ініціалами та маскує їх.

    Шукає ініціали (П.А., К.П., Т. А.), перевіряє сусіда — чи це прізвище.
    Фаза 1 збирає кандидатів без побічних ефектів, фаза 2 (після зняття
    перекриттів, у порядку документа) пише mapping — інакше instance
    tracking розійдеться з порядком входжень і unmask поверне не те.
    """
    mask_surnames = _cfg.MASK_SURNAMES
    mask_initials = _cfg.MASK_NAMES or _cfg.MASK_PATRONYMICS
    if not (mask_surnames or mask_initials):
        return text

    # Фаза 1: збір кандидатів (start, end, surname, [ініціали], has_space, ini_first)
    candidates = []

    # Кандидат: (start, end, прізвище, [ініціали], проміжок між ініціалами,
    # проміжок між блоком ініціалів і прізвищем, ініціали першими, остання
    # крапка). Проміжки — як у тексті (подвійний пробіл, NBSP, без пробілу):
    # до 3.1.9 вони зводились до одного пробілу, і unmask повертав не оригінал
    for m in _RE_NAME_INI2.finditer(text):
        surname, i1, i2 = m.group(1), m.group(2), m.group(3)
        if _is_surname_candidate(surname) and not _patronymic_after_name(text, m.start(1), surname):
            mid_gap = text[m.end(2) + 1:m.start(3)]
            sur_gap = text[m.end(1):m.start(2)]
            # «Петренко О.П» без останньої крапки — маска теж без неї
            candidates.append((m.start(), m.end(), surname, [i1, i2], mid_gap, sur_gap, False,
                               m.group(0).endswith('.')))

    for m in _RE_INI2_NAME.finditer(text):
        i1, i2, surname = m.group(1), m.group(2), m.group(3)
        if _is_surname_candidate(surname) and _left_token(text, m.start()) not in _NON_INITIAL_LEFT:
            mid_gap = text[m.end(1) + 1:m.start(2)]
            sur_gap = text[m.end(2) + 1:m.start(3)]
            candidates.append((m.start(), m.end(), surname, [i1, i2], mid_gap, sur_gap, True, True))

    for m in _RE_NAME_INI1.finditer(text):
        surname, i1 = m.group(1), m.group(2)
        if _is_surname_candidate(surname) and not _patronymic_after_name(text, m.start(1), surname):
            candidates.append((m.start(), m.end(), surname, [i1], "", text[m.end(1):m.start(2)], False, True))

    for m in _RE_INI1_NAME.finditer(text):
        i1, surname = m.group(1), m.group(2)
        if _is_surname_candidate(surname) and _left_token(text, m.start()) not in _NON_INITIAL_LEFT:
            candidates.append((m.start(), m.end(), surname, [i1], "", text[m.end(1) + 1:m.start(2)], True, True))

    # Через перенос рядка — програють рівному кандидатові в межах рядка, але
    # беруться, коли дають ще одне ПІБ («Ю.А. ЗІНЧЕНКО Н.І.\nСАВЧУК»)
    crossing_from = len(candidates)
    if '\n' in text:
        for m in _RE_NAME_BREAK_INI2.finditer(text):
            surname, i1, i2 = m.group(1), m.group(2), m.group(3)
            if (_is_surname_candidate(surname)
                    and not _patronymic_after_name(text, m.start(1), surname)):
                candidates.append((m.start(), m.end(), surname, [i1, i2], text[m.end(2) + 1:m.start(3)],
                                   text[m.end(1):m.start(2)], False, True))
        for m in _RE_INI2_BREAK_NAME.finditer(text):
            i1, i2, surname = m.group(1), m.group(2), m.group(3)
            if (_is_surname_candidate(surname)
                    and _left_token(text, m.start()) not in _NON_INITIAL_LEFT):
                candidates.append((m.start(), m.end(), surname, [i1, i2], text[m.end(1) + 1:m.start(2)],
                                   text[m.end(2) + 1:m.start(3)], True, True))

    # Знімаємо перекриття: якомога більше ПІБ, за рівної кількості — довші,
    # далі — у порядку пошуку. До 3.1.20 включно брався найдовший першим:
    # у «Ю.А. Зінченко Н.І. Савчук» перемагало «Зінченко Н.І.», і «Ю.А.» та
    # «Савчук» лишались відкритими
    kept: List[Tuple[int, int, str, List[str], str, str, bool, bool]] = _non_overlapping(
        candidates, frozenset(range(crossing_from, len(candidates))))

    # Фаза 2: у порядку документа маскуємо, записуємо mapping
    # і збираємо результат сегментами (O(n))
    masking_dict["mappings"].setdefault("initials", {})
    kept.sort(key=lambda x: x[0])
    segments = []
    prev_end = 0
    for start, end, surname, initials, mid_gap, sur_gap, ini_first, final_dot in kept:
        ms = mask_surname(surname, masking_dict, instance_counters) if mask_surnames else surname
        sep = '.' + mid_gap
        tail = '.' if final_dot else ''
        orig_ini = sep.join(initials) + tail
        if mask_initials:
            masked_letters = [_mask_initial(i, surname) for i in initials]
            masked_ini = sep.join(masked_letters) + tail
            # Не маска інших ініціалів документа (з 3.2.2): «І.М.» і «М.Ю.» з
            # однією маскою розрізняв лише номер входження
            others = {str(info.get("masked_as", "")).lower()
                      for key, info in masking_dict["mappings"]["initials"].items()
                      if key != orig_ini and isinstance(info, dict)}
            for salt in range(1, 6):
                if orig_ini in masking_dict["mappings"]["initials"] or masked_ini.lower() not in others:
                    break
                masked_letters = [_mask_initial(i, f"{surname}#{salt}") for i in initials]
                masked_ini = sep.join(masked_letters) + tail
            # Зберігаємо у mapping — інакше unmask не зможе відновити ініціали
            masked_ini = add_to_mapping(masking_dict, instance_counters,
                                        "initials", orig_ini, masked_ini)
        else:
            masked_ini = orig_ini
        new_text = f"{masked_ini}{sur_gap}{ms}" if ini_first else f"{ms}{sur_gap}{masked_ini}"
        segments.append(text[prev_end:start])
        segments.append(new_text)
        prev_end = end

    if segments:
        segments.append(text[prev_end:])
        text = ''.join(segments)

    return text


_RANK_FORMS_RE: Optional[Pattern[str]] = None


def _get_rank_forms_re() -> Pattern[str]:
    global _RANK_FORMS_RE
    if _RANK_FORMS_RE is None:
        forms = sorted(_cfg.ALL_RANK_FORMS, key=len, reverse=True)
        alternation = '|'.join(re.escape(f).replace(r'\ ', r'\s+') for f in forms)
        # Межі — як у unmask (unmasking.engine._rank_pattern): не літера і не
        # дефіс між літерами. Звання впритул до цифри («рядового1», «1912рядового») unmask
        # знаходить, тож і тут воно — відкрите звання, якого маска не повторює
        _RANK_FORMS_RE = re.compile(
            r"(?<![^\W\d_])(?<![^\W\d_]-)(?:" + alternation + r")(?![^\W\d_])(?!-[^\W\d_])", re.IGNORECASE)
    return _RANK_FORMS_RE


_TOKEN_RE = re.compile(r"\d+(?:[./-]\d+)*|[А-ЯІЇЄҐа-яіїєґA-Za-z][А-ЯІЇЄҐа-яіїєґA-Za-z'’ʼ" + _JOIN + r"-]*")

# Частини токена, які unmask бачить окремими словами: через дефіс, «‘», «`»
# чи невидимий символ
_TOKEN_PART_RE = re.compile("[-" + re.escape(_cfg.JOINER_CHARS) + "]+")

# Число з літерним індексом («81-ОС», «3-го», «12/ОКП») — маска номера з
# літерами шукається при unmask цілою, тож і відкрите таке число — слово
_NUMBER_INDEX_RE = re.compile(
    r"\d+(?:[./-]\d+)*[/-]?(?:[А-ЯІЇЄҐA-Z]{1,5}|[а-яіїєґa-z]{1,5})(?![А-Яа-яІіЇїЄєҐґA-Za-z'’ʼ])")

# Слово перед позицією, відділене від неї лише пробілами; межа зліва — як у
# unmask для звань (не літера і не дефіс між літерами)
_PREV_WORD_RE = re.compile(r"(?<![^\W\d_])(?<![^\W\d_]-)([^\W\d_]+(?:-[^\W\d_]+)*)(\s+)$")

_RANK_FORM_SETS: Dict[int, Tuple[frozenset, Dict[str, frozenset]]] = {}


def _rank_form_sets() -> Tuple[frozenset, Dict[str, frozenset]]:
    """(усі форми звань у нижньому регістрі; перші слова складених звань ->
    базові звання, з формами яких вони утворюють довше звання: «старший» ->
    {лейтенант, сержант, солдат …})."""
    key = id(_cfg.ALL_RANK_FORMS)
    if key not in _RANK_FORM_SETS:
        forms = frozenset(f.lower() for f in _cfg.ALL_RANK_FORMS)
        prefixes: Dict[str, set] = {}
        for form in forms:
            words = form.split()
            for k in range(1, len(words)):
                info = _cfg.RANK_TO_NOMINATIVE.get(" ".join(words[k:]))
                if info:
                    prefixes.setdefault(" ".join(words[:k]), set()).add(extract_base_rank(info[0])[0].lower())
        _RANK_FORM_SETS[key] = (forms, {k: frozenset(v) for k, v in prefixes.items()})
    return _RANK_FORM_SETS[key]


def _widen_rank(line: str, rank: str, span: Tuple[int, int, List[str]]) -> Tuple[str, Tuple[int, int, List[str]]]:
    """Звання — найдовша форма, яку на цьому місці знайде unmask. Розбір
    бачить рядок словами, і в «М.О.—старшим матросом», «2047/старший матрос»
    перше слово звання приклеєне до сусіднього: до 3.2.2 званням був лише
    «матрос», а unmask бачив у «старшим <маска>» інше, двослівне звання й
    не відновлював його."""
    forms, _prefixes = _rank_form_sets()
    base, _additional = extract_base_rank(" ".join(rank.split()))
    while True:
        m = _PREV_WORD_RE.search(line, max(0, span[0] - 80), span[0])
        if not m:
            break
        longer = fold_rank_homoglyphs(m.group(1) + " " + base)
        if longer not in forms:
            break
        rank = m.group(1) + " " + rank
        base = m.group(1) + " " + base
        span = (m.start(1), span[1], [m.group(2)] + list(span[2]))
    return rank, span


def _combining_rank_bases(text: str) -> frozenset:
    """Звання, які не можуть бути масками: перед званням у тексті стоїть слово
    («старший капітан»), з яким маска утворила б інше, довше звання («старший
    лейтенант») — unmask знайшов би його, а не маску."""
    _forms, prefixes = _rank_form_sets()
    lowered = text.lower()
    if not any(prefix in lowered for prefix in prefixes):
        return frozenset()
    bases: set = set()
    for match in _get_rank_forms_re().finditer(text):
        before = _PREV_WORD_RE.search(text, max(0, match.start() - 80), match.start())
        if before:
            bases.update(prefixes.get(fold_rank_homoglyphs(before.group(1)), ()))
    return frozenset(bases)


def _instance_counts(masking_dict: Dict) -> Dict[str, int]:
    """Скільки входжень замасковано для кожного оригіналу (нижній регістр), за всіма категоріями."""
    counts: Dict[str, int] = {}
    for category in masking_dict.get("mappings", {}).values():
        if not isinstance(category, dict):
            continue
        for original, info in category.items():
            if isinstance(info, dict):
                key = str(original).lower()
                counts[key] = counts.get(key, 0) + len(info.get("instances", []))
    return counts


def _unmasked_residue(text: str, masking_dict: Dict, instance_counters: Dict,
                      kept: Optional[List[Tuple[str, str]]]) -> Tuple[set, set, set, set]:
    """Що після маскування лишиться в тексті відкритим: (звання за називною
    формою, слова/числа в нижньому регістрі). Маска не має з ними збігатися,
    інакше unmask міняє їх місцями: «Командир роти капітан», «рядовий склад»,
    «778 одиниць», «Ім'я: Ігор», дата закону (v3.1.9).

    Пробний прогін на копіях mapping і лічильників: скільки разів слово
    трапляється в тексті, мінус скільки разів його замасковано."""
    rank_counts: Dict[str, int] = {}
    if _cfg.MASK_RANKS:
        for m in _get_rank_forms_re().finditer(text):
            info = _cfg.RANK_TO_NOMINATIVE.get(" ".join(m.group(0).split()).lower())
            if info:
                # Ключ — як у mapping: без «медичної служби» / «юстиції»
                # (mask_rank отримує базове звання). До 3.1.20 включно відкрите
                # «капітан медичної служби» рахувалось окремо від «капітан»,
                # могло стати маскою іншого звання, і unmask його підміняв
                base = extract_base_rank(info[0])[0].lower()
                rank_counts[base] = rank_counts.get(base, 0) + 1
    token_counts: Dict[str, int] = {}
    for m in _TOKEN_RE.finditer(text):
        tok = m.group(0).lower()
        token_counts[tok] = token_counts.get(tok, 0) + 1
        # Слово перед лапкою, «`» чи дефісом і частини слова через дефіс —
        # для unmask окремі слова (межа маски — лише літера й апостроф між
        # літерами). До 3.2.2 рахувався лише токен цілком («іван`», «іван-»),
        # маска могла збігтися з таким відкритим словом, і unmask його заміняв
        if not tok.isalnum():
            for part in _TOKEN_PART_RE.split(tok):
                part = part.strip("'’ʼ")
                if part and part != tok:
                    token_counts[part] = token_counts.get(part, 0) + 1
    # «3-го», «81-ОС» цілими: до 3.2.2 рахувались лише «3» і «го», маска номера
    # «№ 4-го» → «3-го» збігалась із відкритим «капітану 3-го рангу», і unmask
    # повертав номер не тому входженню
    for m in _NUMBER_INDEX_RE.finditer(text):
        tok = m.group(0).lower()
        if tok not in token_counts or not tok.isdigit():
            token_counts[tok] = token_counts.get(tok, 0) + 1

    trial_dict = copy.deepcopy(masking_dict)
    trial_counters = dict(instance_counters)
    before = _instance_counts(masking_dict)
    saved_ranks, saved_residue = _cfg.AVOID_RANK_MASKS, _surname._residue_tokens
    _cfg.AVOID_RANK_MASKS = frozenset()
    _surname.set_residue(set())
    try:
        _mask_text_core_impl(text, trial_dict, trial_counters, kept)
    finally:
        _cfg.AVOID_RANK_MASKS = saved_ranks
        _surname.set_residue(saved_residue)
    after = _instance_counts(trial_dict)
    masked = {k: after.get(k, 0) - before.get(k, 0) for k in after}

    rank_residue = {base for base, n in rank_counts.items() if n > masked.get(base, 0)}
    token_residue = {tok for tok, n in token_counts.items() if n > masked.get(tok, 0)}
    # Числова маска шукається при unmask з межею «не цифра», тож «1» знаходиться
    # і всередині відкритого «п. 1.2» / «2024-2025». До 3.1.21 тут був лише
    # токен цілком, маска наказу «№ 1» могла збігтися з частиною такого числа,
    # і unmask віддавав її номер не тому входженню
    for tok in [t for t in token_residue if t[:1].isdigit()]:
        token_residue.update(re.findall(r'\d+', tok))
    return (rank_residue, token_residue, set(trial_dict["mappings"].get("surname", {})),
            _name_lemmas(trial_dict["mappings"]))


def _name_lemmas(mappings: Dict) -> Set[str]:
    """Називні відмінки імен і по батькові, знайдених у документі (нижній регістр)."""
    lemmas: Set[str] = set()
    for original in mappings.get("name", {}):
        word = clean_word(str(original)).lower()
        lemmas.add(word)
        for gender in ("male", "female"):
            form = analyze_name(word, gender)
            if form.known:
                lemmas.add(str(form.nominative).lower())
    for original in mappings.get("patronymic", {}):
        patronymic = analyze_patronymic(clean_word(str(original)).lower())
        lemmas.add(str(patronymic.nominative).lower() if patronymic.gender != "unknown" else str(original).lower())
    return lemmas


_BROKEN_RANKS_RE: Optional[Pattern[str]] = None

def _get_broken_ranks_re() -> Optional[Pattern[str]]:
    global _BROKEN_RANKS_RE
    if _BROKEN_RANKS_RE is None:
        multi_word_ranks = [r for r in _cfg.ALL_RANK_FORMS if ' ' in r]
        if multi_word_ranks:
            patterns = [re.escape(r).replace(r'\ ', r'\s+') for r in multi_word_ranks]
            _BROKEN_RANKS_RE = re.compile(r'(?i)\b(' + '|'.join(patterns) + r')\b')
    return _BROKEN_RANKS_RE

def normalize_broken_ranks(text: str, line_joiner: Optional[str] = None) -> str:
    """
    Нормалізує розірвані звання у тексті (Bug Fix #15).

    Звання може бути розірване переносом рядка в документах:
    - "старшого\nсержанта" -> "старшого сержанта"

    *line_joiner* (рушій, після 3.1.20): перенос замінюється цим символом, а
    пробіли довкола лишаються — після маскування рушій повертає перенос, і
    розмаскований текст збігається з оригіналом.
    """
    pattern = _get_broken_ranks_re()
    if pattern is None:
        return text

    def replace_match(match):
        # Лише розрив переносом рядка; таб чи подвійний пробіл між словами
        # звання лишаються (до 3.1.7 стискались безповоротно — unmask не
        # відновлював оригінальні роздільники)
        if line_joiner is not None:
            return match.group(0).replace('\n', line_joiner)
        return re.sub(r'\s*\n\s*', ' ', match.group(0))

    return pattern.sub(replace_match, text)


# Службовий пробіл на місці переносу рядка всередині звання чи ПІБ на час
# розбору (рядок розбирається цілком): для str.split() і \s це пробіл, але
# не межа рядка; після маскування знову стає '\n' (після 3.1.20)
_LINE_JOIN = "\x1f"


_RANK_TAIL_WORDS: Optional[frozenset] = None


def _rank_tail_words() -> frozenset:
    """Слова, якими може закінчуватись звання перед ПІБ («сержанта»,
    «служби», «відставці»)."""
    global _RANK_TAIL_WORDS
    if _RANK_TAIL_WORDS is None:
        words = {w for form in _cfg.ALL_RANK_FORMS for w in form.split()}
        words |= {"служби", "юстиції", "відставці", "запасі", "запасу", "резерві", "резерву", "пенсії"}
        _RANK_TAIL_WORDS = frozenset(words)
    return _RANK_TAIL_WORDS


# Початок рядка: два слова, за ними, можливо, третє — з тим, що між ними
_LINE_START_RE = re.compile(r"\s*([^\s|]+)([\s|]+)([^\s|]+)(?:([\s|]+)([^\s|:]+)(:?))?")
_SAME_FORM_CASES = {"accusative": "genitive", "dative_ovi": "dative"}


def _rank_case_before_last_word(words: List[str]) -> Optional[str]:
    """Відмінок звання, що стоїть упритул перед останнім словом рядка
    («1234567890молодшим сержантом Савчук» → орудний)."""
    for size in range(min(4, len(words) - 1), 0, -1):
        candidate = words[-1 - size:-1]
        candidate[0] = re.sub(r"^[\W\d_]+", "", candidate[0])
        case = get_rank_info(" ".join(candidate))[1]
        if case:
            return str(case)
    return None


def _two_word_name_fits(surname: str, name: str, rank: Optional[str]) -> bool:
    """«Прізвище Ім'я» без по батькові, розірване переносом рядка, — одна
    особа: ім'я відоме, і хоч одне його прочитання (рід, відмінок) не
    суперечить ні формі прізвища, ні відмінку звання перед ним («сержант
    Петренко», далі «Марії вручили» — різні особи)."""
    clean = strip_word(name, leading_punct=True)
    if len(clean) < 3 or not clean[:1].isupper():
        return False
    readings = [form for form in (analyze_name(clean, gender) for gender in ("male", "female")) if form.known]
    if not readings:
        return False
    rank_case = str(get_rank_info(" ".join(rank.split()))[1] or "") if rank else ""
    rank_case = _SAME_FORM_CASES.get(rank_case, rank_case)
    last = strip_word(surname, leading_punct=True)
    for form in readings:
        case = _SAME_FORM_CASES.get(form.case, form.case)
        if rank_case and rank_case != "vocative" and case != "vocative" and rank_case != case:
            continue
        if not surname_in_another_case(last, form.case, form.gender):
            return True
    return False


def _next_line_has_its_own_name(prev: str, nxt: str) -> bool:
    """Наступний рядок починається іменем із по батькові, які не належать
    останньому слову попереднього рядка, хоч воно й схоже на прізвище. До
    3.2.3 такі рядки склеювались, і прізвище одного з них лишалось відкритим.

    Ознаки (досить однієї):
    - попередній рядок закінчується «Прізвище Ім'я» («Литвин Віталій», далі
      «Віталія Сергійовича Литвина»);
    - звання перед останнім словом стоїть в іншому відмінку, ніж по батькові
      («молодшим сержантом Савчук», далі «Ярославу Дмитровичу Поліщуку»);
    - саме слово стоїть не в тому відмінку («Савчук», далі «Ярославу
      Дмитровичу»: давальний був би «Савчуку»);
    - третє слово наступного рядка — його прізвище з вигляду: капсом після
      імені не капсом («Ірині Петрівні ЛИТВИН») або в окремій клітинці
      таблиці («Ірині|Петрівні|Литвин»).
    Без ознак («Ковальської», далі «Світлани Андріївни Дата народження»)
    рядки склеюються, як і раніше."""
    match = _LINE_START_RE.match(nxt)
    if match is None:
        return False
    name, gap1, patronymic, gap2, third, colon = match.groups()
    if not is_name_patronymic_pair(name, patronymic):
        return False
    words = WORD_SEPARATOR_RE.sub(" ", prev).split()
    if not words:
        return False
    last = strip_word(words[-1], leading_punct=True)
    # Слово перед останнім — без того, до чого воно приклеєне («п.3ХМАРА»)
    before = re.sub(r"^.*[\d.)№]", "", words[-2]) if len(words) > 1 else ""
    if (len(last) > 2 and analyze_name(last).known and before[:1].isupper() and looks_like_name(before)
            and before[-1:].isalpha()):
        return True
    form = analyze_patronymic(strip_word(patronymic, leading_punct=True))
    case = _SAME_FORM_CASES.get(form.case, form.case)
    if case != "vocative":
        rank_case = _rank_case_before_last_word(words)
        if rank_case and rank_case != "vocative" and _SAME_FORM_CASES.get(rank_case, rank_case) != case:
            return True
        if surname_in_another_case(last, form.case, form.gender):
            return True
    if third is None or colon:
        return False
    third = strip_word(third, leading_punct=True)
    if not looks_like_name(third) or is_patronymic_word(third, patronymic):
        return False
    cells = any(c in gap1 + gap2 for c in "\t|")
    capitals = len(third) > 1 and third.isupper() and not name.isupper()
    return cells or capitals


def _pib_crosses_break(prev: str, nxt: str) -> bool:
    """Чи розриває перенос між *prev* і *nxt* ПІБ із по батькові («Петренка
    Івана\\nІвановича», «Шановний Олегу\\nПетровичу!») або відділяє звання
    від ПІБ («старшого сержанта\\nПетренка Івана Івановича»).

    Рядки розбираються разом, як основний цикл: знайдений ПІБ (і звання
    перед ним) замінюється підкресленнями тієї самої довжини, далі —
    наступний, поки не знайдеться той, що перетинає межу."""
    tail, head = prev.split()[-1:], nxt.split()[:1]
    if not tail or not head or not head[0][:1].isupper():
        return False
    last = tail[0].strip(".,;:!?»\"'()").lower()
    # Звання наприкінці рядка — і скорочене («…к-н<новий рядок>Петренко Іван»)
    rank_tail = last in _rank_tail_words() or expand_short_rank(last, tail[0].endswith(".")) is not None
    if not (tail[0][:1].isupper() or rank_tail):
        return False
    if not rank_tail and _next_line_has_its_own_name(prev, nxt):
        return False
    fragment = prev + " " + nxt
    boundary = len(prev)
    if not looks_like_pib_line(fragment):
        return False
    for _ in range(50):
        rank, pib, _ = parse_hybrid_line(fragment)
        if not pib or "___" in pib:
            return False
        rank_span, span = locate_rank_and_pib(fragment, rank or "", pib)
        if span is None:
            return False
        if span[0] < boundary < span[1]:
            # Через межу рядків іде ПІБ зі справжнім по батькові. Третє слово,
            # що ним не є («Мельнику Юрію<новий рядок>Мельнику Юрію»), — це
            # наступна особа: до 3.2.3 рядки склеювались, друге прізвище
            # маскувалось як по батькові, а ім'я за ним лишалось відкритим
            words = pib.split()
            surname_part, name_part, patronymic_part, _order = assign_pib_roles(words)
            if patronymic_part:
                return is_patronymic_word(patronymic_part, name_part)
            # «сержанта Петренка<новий рядок>Івана», «Коваль<новий рядок>
            # Тетяна»: прізвище з відомим іменем без по батькові. До 3.2.4
            # через перенос склеювалось лише ПІБ із по батькові, і ім'я (а без
            # звання — і прізвище) лишалось відкритим
            if len(words) != 2 or surname_part is None:
                return False
            # Слово ПІБ упритул перед парою чи після неї — це вже інший запис:
            # «Руденко Ірина<новий рядок>РУДЕНКО Ірина» — два рядки списку, а
            # не «Ірина РУДЕНКО» через перенос
            before = fragment[:span[0]].split()[-1:] if rank_span is None else []
            after = fragment[span[1]:].split()[:1]
            for neighbour in before + after:
                # … і слово, приклеєне до числа («12Руденко»)
                word = re.sub(r"^.*[\d.)№]", "", neighbour)
                if word[:1].isupper() and not ends_clause(neighbour) and looks_like_name(word):
                    return False
            if after and re.match(r"[А-ЯІЇЄҐ]\.", after[0]):
                return False
            return _two_word_name_fits(surname_part, name_part, rank if rank_span is not None else None)
        if rank_span is not None and rank_span[1] <= boundary < span[0]:
            return True
        start = rank_span[0] if rank_span is not None else span[0]
        replaced = fragment[:start] + "_" * (span[1] - start) + fragment[span[1]:]
        if replaced == fragment:
            return False
        fragment = replaced
    return False


def _join_broken_pib_lines(text: str) -> str:
    """Рядки, між якими перенос розриває ПІБ (див. _pib_crosses_break),
    склеюються через _LINE_JOIN: інакше частина ПІБ на іншому рядку лишалась
    відкритою («Петренка\\nІвана Івановича» — прізвище, «Петренка Івана\\n
    Івановича» — по батькові)."""
    if '\n' not in text:
        return text
    lines = text.split('\n')
    out = [lines[0]]
    for nxt in lines[1:]:
        if _pib_crosses_break(out[-1], nxt):
            out[-1] = out[-1] + _LINE_JOIN + nxt
        else:
            out.append(nxt)
    return '\n'.join(out)


# Лапки (відкриваючі/закриваючі будь-якого стилю) для пошуку значень у лапках
_QUOTED_RE = re.compile(r'([«"„“\'])([^«»"„“”\']{1,60})([»"”“\'])')


def _mask_quoted_ranks(text: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує звання, взяте в лапки як самостійне значення: «молодший сержант».

    Основний парсер маскує звання лише в парі з ПІБ. Але у форматах-логах
    звання йде як окреме значення в лапках без ПІБ. Тут маскуємо ТІЛЬКИ якщо
    весь вміст лапок — рівно відома форма звання (ALL_RANK_FORMS), щоб не
    зачепити довільний текст. Лапки лишаються на місці; unmask відновлює
    звання зі словника rank як звичайно.
    """
    if not _cfg.MASK_RANKS:
        return text

    # Вже використані маски звань — у всіх відмінках і родах — щоб не
    # маскувати результат повторно («старшого сержанта» в лапках — це вже
    # маска, до 3.1.9 порівнювався лише називний відмінок)
    already = set()
    for info in masking_dict["mappings"].get("rank", {}).values():
        if not (isinstance(info, dict) and "masked_as" in info):
            continue
        base = info["masked_as"].lower()
        already.add(base)
        already.update(f.lower() for f in _cfg.RANK_DECLENSIONS.get(base, {}).values())
        female = _cfg.RANK_FEMININE_MAP.get(base)
        if female:
            already.add(female.lower())
            already.update(f.lower() for f in _cfg.RANK_DECLENSIONS_FEMALE.get(female, {}).values())

    segments = []
    prev_end = 0
    for m in _QUOTED_RE.finditer(text):
        raw = m.group(2)
        inner = raw.strip()
        low = inner.lower()
        if low not in _cfg.ALL_RANK_FORMS_LOWER or low in already:
            continue
        # Цей прохід іде після основного, тож номер входження тут — не за
        # порядком тексту. Поки маска має один оригінал, це нічого не важить;
        # якщо ж вона спільна з іншим званням (вільних звань не лишилось),
        # unmask за номером повернув би не те звання (до 3.2.2). Таке звання
        # в лапках лишається як є
        saved_ranks = copy.deepcopy(masking_dict["mappings"].get("rank", {}))
        saved_counters = dict(instance_counters)
        saved_statistics = dict(masking_dict.get("statistics", {}))
        masked = mask_rank_preserve_case(inner, masking_dict, instance_counters)
        owners: Dict[str, Set[str]] = {}
        for original, info in masking_dict["mappings"].get("rank", {}).items():
            if isinstance(info, dict) and "masked_as" in info:
                owners.setdefault(str(info["masked_as"]).lower(), set()).add(str(original).lower())
        # Запис, до якого щойно додано входження, — це звання з лапок
        new_mask = next((str(info["masked_as"]).lower() for original, info in masking_dict["mappings"]["rank"].items()
                         if isinstance(info, dict)
                         and info.get("instances") != saved_ranks.get(original, {}).get("instances")), None)
        if masked != inner and new_mask is not None and len(owners.get(new_mask, ())) > 1:
            masking_dict["mappings"]["rank"] = saved_ranks
            instance_counters.clear()
            instance_counters.update(saved_counters)
            if "statistics" in masking_dict:
                masking_dict["statistics"] = saved_statistics
            continue
        if masked == inner:
            continue
        already.add(masked.lower())
        segments.append(text[prev_end:m.start()])
        # Пробіли всередині лапок («сержант ») — як в оригіналі (до 3.2.1 зникали)
        lead, trail = raw[:len(raw) - len(raw.lstrip())], raw[len(raw.rstrip()):]
        segments.append(m.group(1) + lead + masked + trail + m.group(3))
        prev_end = m.end()

    if segments:
        segments.append(text[prev_end:])
        text = ''.join(segments)
    return text


# Початок діапазону перед датою: «з 01.03 по », «з 5 до », «01.03-», «5–»,
# «з «5» по ». Після прийменника — «по» / «до»; тире — лише впритул до чисел
# чи через один пробіл («п. 3.2 до 10.03.2024» — не діапазон: немає «з»)
_RANGE_START_RE = re.compile(
    r"(?:(?<![\w'’ʼ])(?:з|із|від)\s+[\"«„“'‘]?(?P<a>\d{1,2}(?:\.\d{1,2})?)(?P<ja>[\"»”“'’]?\s+(?:по|до)\s+)"
    r"|(?<![\w.,/№-])(?P<b>\d{1,2}(?:\.\d{1,2})?)(?P<jb> ?[-–—] ?))$", re.IGNORECASE)
# Друга дата діапазону одразу після першої: «01.03.2024 по 10.03.2024», «01.03.2024–10.03.2024»
_RANGE_END_RE = re.compile(r"(\s+(?:по|до)\s+| ?[-–—] ?)(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)", re.IGNORECASE)
_NUMBER_SIGN_BEFORE_RE = re.compile(r"№\s*$")


def _range_start(text: str, pos: int, day: int, month: int, numeric: bool) -> Optional[Tuple[int, str, str]]:
    """(позиція, початок, сполучник) діапазону, що закінчується датою на
    позиції *pos* (її день і місяць — *day*, *month*): «01.03» чи «5» перед
    «по 10.03.2024», «–15 березня 2024». Після «№» це номер («№ 5-10.03.2024»);
    «12-10.03.2024» без «з» — теж не діапазон: день початку не раніше за кінець."""
    m = _RANGE_START_RE.search(text, max(0, pos - 28), pos)
    if m is None:
        return None
    key = "a" if m.group("a") else "b"
    start, joint = m.group(key), m.group("j" + key)
    if _NUMBER_SIGN_BEFORE_RE.search(text, max(0, m.start(key) - 4), m.start(key)):
        return None
    pieces = [int(piece) for piece in start.split(".")]
    if len(pieces) == 2:
        if not numeric or not (1 <= pieces[0] <= 31 and 1 <= pieces[1] <= 12):
            return None
        if pieces[1] == month and pieces[0] >= day:
            return None
    elif not 1 <= pieces[0] <= 31 or (pieces[0] >= day and not (numeric and key == "a")):
        return None
    return m.start(key), start, joint


# Наступний номер переліку після «№ 12»: «, 13», « та 14»; далі — кінець
# речення/рядка, кома, «та/і/й» чи «від» (не «13 травня», не «13.05.2025»)
# Після «та/і/й» номер може бути останнім і перед будь-яким словом, крім
# місяця чи «року» («та 14 скасувати», не «та 14 травня»)
_LISTED_NUMBER_RE = re.compile(
    r"(?:\s*,\s*(\d+(?:[/-]\d+)*)(?=[ \t]*(?:[,;)\r\n]|\.(?!\d)|(?:та|і|й|від)\b|$))"
    r"|\s+(?:та|і|й)\s+(\d+(?:[/-]\d+)*)(?![\d.,/-]?\d)(?![ \t]*(?:" + _cfg._MONTHS_UA
    + r"|року|рік|років|р\.)))", re.IGNORECASE)

# CR перед службовим _LINE_JOIN — це CRLF рядка, склеєного з наступним
_LINE_SPLIT_RE = re.compile("(\n|\r(?![\n" + _LINE_JOIN + "])|\u2028|\u2029)")

# Номер в/ч «А1234»; група 1 — роздільник між літерою і цифрами
_UNIT_RE = re.compile(r"\b[А-ЯA-Z]([ \xa0-]?)\d{4}\b")
_UNIT_CONTEXT_RE = re.compile(r"(?:\bв/ч|\bчастин\w*)\.?\s*$", re.IGNORECASE)

_ORDER_CONTEXT = re.compile(
    r"(?:наказ|розпорядженн|розпорядж|директив)\w*(?:[^.;\n№]|(?<=\d)\.(?=\d)){0,80}$", re.IGNORECASE)


def _number_sign_enabled(text: str, start: int, item_type: str) -> bool:
    """Чи маскувати «№ …» цього типу: БР — MASK_BR_NUMBERS; після слова
    «наказ…/розпорядження…/директива…» у тому ж реченні — MASK_ORDERS;
    інші (довідка, рапорт, протокол …) — MASK_DOCUMENT_NUMBERS."""
    if item_type.startswith('br_'):
        return _cfg.MASK_BR_NUMBERS
    if _ORDER_CONTEXT.search(text[max(0, start - 120):start]):
        return _cfg.MASK_ORDERS
    return _cfg.MASK_DOCUMENT_NUMBERS


def mask_text_context_aware(text: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Головна функція маскування тексту з контекстним аналізом.

    Це центральна функція всього процесу маскування. Вона координує роботу
    всіх інших функцій та забезпечує правильний порядок обробки даних.
    """
    # Словник документа для синтетичних масок прізвищ (див. surname.py):
    # маска не має збігатися з жодним словом тексту
    _surname.enter_document(text)
    try:
        return _mask_text_context_aware_impl(text, masking_dict, instance_counters)
    finally:
        _surname.exit_document()


def _protect_custom(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    """custom_patterns з action skip/warn: збіги замінюються токенами з
    латинських літер (їх не чіпає жоден тип маскування), а наприкінці
    повертаються. warn — ще й рахує збіги для попередження в CLI."""
    kept: List[Tuple[str, str]] = []
    if not _cfg.CUSTOM_PATTERNS:
        return text, kept
    spans: List[Tuple[int, int, str]] = []
    for cp in _cfg.CUSTOM_PATTERNS:
        if cp.action == "mask":
            continue
        for s, e in _custom.iter_matches(cp, text):
            if not any(s < pe and e > ps for ps, pe, _ in spans):
                spans.append((s, e, cp.name))
                if cp.action == "warn":
                    _custom.WARN_COUNTS[cp.name] = _custom.WARN_COUNTS.get(cp.name, 0) + 1
    if not spans:
        return text, kept
    spans.sort()
    out, prev = [], 0
    for i, (s, e, _name) in enumerate(spans):
        token = "___KEEP" + _letters(i) + "___"
        kept.append((token, text[s:e]))
        out.append(text[prev:s])
        out.append(token)
        prev = e
    out.append(text[prev:])
    return "".join(out), kept


def _letters(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(ord("A") + r) + s
    return s


def _mask_text_context_aware_impl(text: str, masking_dict: Dict, instance_counters: Dict) -> str:
    text, kept = _protect_custom(text)
    text = _mask_text_core(text, masking_dict, instance_counters, kept)
    for token, original in kept:
        text = text.replace(token, original, 1)
    return text


# Роздільник слів ПІБ у рядку: пробіли, «|» і «;» таблиць, а також клітинки
# CSV — кома впритул до наступного слова («Петренко,Іван,Петрович») і лапки
# навколо клітинок («"Петренко";"Іван"»); до 3.2.0 такі ПІБ лишались відкритими
_SEPARATOR = r"((?:[\s|;\"]|,(?=[^\s,]))+)"


def locate_words(line: str, phrase: str) -> Optional[Tuple[int, int, List[str]]]:
    """Знаходить слова *phrase* (розділені пробілом) у *line*, де між ними
    може стояти будь-який роздільник: кілька пробілів, таб, NBSP, «|»
    таблиць, «;» клітинок CSV. Повертає (start, end, роздільники між словами) або None.
    До 3.1.7 ПІБ шукався дослівно, і «Коваль\tТетяна\tСергіївна» не маскувався."""
    words = phrase.split()
    if not words:
        return None
    m = _phrase_re(phrase).search(line)
    if not m:
        # Слово могло бути приклеєне до лапок/розділового знака — як раніше, дослівно
        idx = line.find(phrase)
        if idx < 0:
            return None
        return idx, idx + len(phrase), [" "] * (len(words) - 1)
    return m.start(), m.end(), list(m.groups())


def locate_words_before(line: str, phrase: str, before: int) -> Optional[Tuple[int, int, List[str]]]:
    """Як locate_words, але входження, що закінчується найближче ПЕРЕД
    позицією *before* (звання безпосередньо перед ПІБ). До 3.1.9 бралось
    перше входження в рядку: у «рядовий склад … рядовий Петренко Іван
    Іванович» маскувалось «рядовий склад», а звання особи лишалось."""
    words = phrase.split()
    if not words:
        return None
    best = None
    for m in _phrase_re(phrase).finditer(line):
        if m.end() <= before:
            best = m
        else:
            break
    if best is None:
        return locate_words(line, phrase)
    return best.start(), best.end(), list(best.groups())


# Початок фрази в рядку — як його бачить розбір (context.separate_glued):
# слово одразу після цифри — окреме слово. З WORD_BEFORE «Петру» у
# «№430Петру  Сергійовичу» не знаходилось; фраза з одним пробілом шукалась
# дослівно, а з табом, подвійним пробілом, «|» чи через кінець рядка — ні, і
# перше слово ПІБ (або все ПІБ) лишалось відкритим (до 3.2.3)
_PHRASE_BEFORE = r"(?<![^\W\d])(?<![^\W\d]['’ʼ-])(?<![\w'’ʼ-][" + _JOIN + r"])"


@functools.lru_cache(maxsize=4096)
def _phrase_re(phrase: str) -> Pattern[str]:
    """Скомпільований шаблон слів *phrase* з будь-якими роздільниками між
    ними. Кеш: той самий ПІБ шукається в документі багато разів, а
    вбудований кеш re (512 шаблонів) на великих документах витісняється."""
    return re.compile(_PHRASE_BEFORE + _SEPARATOR.join(re.escape(w) for w in phrase.split()) + WORD_AFTER)


_RANK_PIB_GAP_RE = re.compile(r"[\s|;«»\"„“”']*")


def locate_rank_and_pib(line: str, rank: str, pib: str) -> Tuple[Optional[Tuple[int, int, List[str]]],
                                                                  Optional[Tuple[int, int, List[str]]]]:
    """(звання, ПІБ) — входження ПІБ, перед яким упритул (через пробіли чи
    лапки) стоїть звання, як їх і знаходить розбір. Немає такої пари — (None,
    перше входження ПІБ). До 3.1.20 включно ПІБ брався за першим входженням у рядку:
    у «М.О. Ткачук Адмірал Ткачук» звання діставалось першому «Ткачук»."""
    if rank and rank.split() and pib.split():
        rank_matches = list(_phrase_re(rank).finditer(line))
        for m in _phrase_re(pib).finditer(line):
            for r in reversed(rank_matches):
                if r.end() <= m.start():
                    if _RANK_PIB_GAP_RE.fullmatch(line[r.end():m.start()]):
                        return ((r.start(), r.end(), list(r.groups())),
                                (m.start(), m.end(), list(m.groups())))
                    break
    return None, locate_words(line, pib)


def _locate_from(line: str, phrase: str, pos: int) -> Optional[Tuple[int, int, List[str]]]:
    """Перше входження *phrase*, що починається не раніше *pos*."""
    if not phrase.split():
        return None
    m = _phrase_re(phrase).search(line, pos)
    return (m.start(), m.end(), list(m.groups())) if m else None


# ---- Поля з міткою («Прізвище: Петренко», «Ім'я<таб>Іван», «Звання | сержант») ----
# Між міткою і значенням — знак (двокрапка, «=», тире, риска таблиці, дефіс
# між пробілами) або самі пробіли («на прізвище Петренко»)
_FIELD_SPACE = "[ \t\u00a0]"
_FIELD_SIGN = (_FIELD_SPACE + r"*(?:[:=|—–]|(?<=" + _FIELD_SPACE + r")-(?=" + _FIELD_SPACE + r"))" + _FIELD_SPACE + "*")
_FIELD_WORD_PART = r"(?:['’ʼ][а-яіїєґ]+)*"
_FIELD_WORD = (r"(?-i:[А-ЯІЇЄҐ][а-яіїєґ]*" + _FIELD_WORD_PART + r"(?:-[А-ЯІЇЄҐ][а-яіїєґ]*" + _FIELD_WORD_PART + r")?"
               r"|[А-ЯІЇЄҐ]{2,}(?:['’ʼ][А-ЯІЇЄҐ]+)*(?:-[А-ЯІЇЄҐ]{2,}(?:['’ʼ][А-ЯІЇЄҐ]+)*)?)")
_LABELLED_FIELD_RE = re.compile(
    r"(?<![\w'’ʼ-])(?:(?P<surname>прізвище)|(?P<name>ім['’ʼ`]?я)|(?P<patronymic>по[ \t\u00a0-]батькові))"
    r"(?:" + _FIELD_SIGN + "|" + _FIELD_SPACE + r"+)"
    r"(?P<value>" + _FIELD_WORD + r")(?![\w'’ʼ])(?!-[^\W\d_])", re.IGNORECASE)
# Після мітки особи («Виконавець: Коваль», «Склав — Петренко») одне слово з
# великої — прізвище. Лише після знака: «командир Петренко» без знака — проза
_PERSON_LABEL_RE = re.compile(
    r"(?<![\w'’ʼ-])(?:виконавець|виконав(?:ла)?|склав|склала|перевірив|перевірила|затвердив|затвердила|погодив|погодила"
    r"|підготував|підготувала|підписав|підписала|доповідач|керівник|командир|начальник|голова|секретар"
    r"|відповідальний|відповідальна|заявник)" + _FIELD_SIGN
    + r"(?P<value>" + _FIELD_WORD + r")(?![\w'’ʼ])(?!-[^\W\d_])", re.IGNORECASE)
# Звання — лише після знака: у «звання рядового і сержантського складу»
# слово після «звання» не є званням особи
_RANK_LABEL_RE = re.compile(
    r"(?<![\w'’ʼ-])(?:(?:військове|спеціальне)" + _FIELD_SPACE + r"+|в/)?звання(?:" + _FIELD_SIGN
    + r"|[ \u00a0]*\t" + _FIELD_SPACE + "*)", re.IGNORECASE)
_NEXT_WORD_RE = re.compile(r"[ \t\u00a0|]*([^\s|,;()]+)")
# Частини слів, без яких у рядку немає жодної мітки (нижній регістр)
_LABEL_KEYS = ("прізвищ", "батькові", "звання", "викона", "склав", "склала", "перевіри", "затверди", "погоди",
               "підготува", "підписа", "доповідач", "керівник", "командир", "начальник", "голова", "секретар",
               "відповідальн", "заявник", "ім'я", "ім’я", "імʼя", "ім`я", "імя")


def _own_word_follows(line: str, pos: int, value: str = "") -> bool:
    """За значенням поля стоїть ще одне слово ПІБ чи ініціал («Прізвище:
    Петренко Іван Петрович», «…Петренко І.П.») — тоді це не поле з одного
    слова, і його маскує загальний розбір. Наступна мітка («…Петренко
    Ім'я: Іван», «…Петренко Посада: командир») — не слово ПІБ; слово з
    двокрапкою після відомого імені («Відповідальний: Федір ЛУК'ЯНЕНКО:») —
    прізвище."""
    m = _NEXT_WORD_RE.match(line, pos)
    if m is None or line[pos:m.start(1)].strip(" \t\u00a0|"):
        return False
    word = m.group(1)
    if not word[:1].isupper():
        return False
    if word.endswith(":") and not (value and analyze_name(value).known):
        return False
    if re.match(r"[А-ЯІЇЄҐ]\.", word):
        return True
    return looks_like_name(word.rstrip(".:!?"))


def _patronymic_field(value: str, masking_dict: Dict, instance_counters: Dict) -> Callable[[], str]:
    gender = analyze_patronymic(value).gender
    return functools.partial(mask_patronymic, value, gender if gender != 'unknown' else 'male',
                             masking_dict, instance_counters)


# Ключ JSON (без пробілів, «_», «-», крапок і апострофів, малими) -> роль значення
_JSON_KEY_ROLES = {
    "прізвище": "surname", "surname": "surname", "lastname": "surname", "familyname": "surname",
    "імя": "name", "firstname": "name", "givenname": "name", "forename": "name", "name": "known_name",
    "побатькові": "patronymic", "patronymic": "patronymic", "middlename": "patronymic", "fathername": "patronymic",
    "звання": "rank", "військовезвання": "rank", "rank": "rank", "militaryrank": "rank",
    # десять цифр поспіль під таким ключем — телефон, а не ІПН
    "телефон": "phone", "мобільний": "phone", "моб": "phone", "тел": "phone", "phone": "phone", "tel": "phone",
    "telephone": "phone", "mobile": "phone", "mobilephone": "phone", "phonenumber": "phone",
}
# Значення полів JSON-документа, що маскується: рядок -> роль (див. mask_json_recursive)
_field_hints: Dict[str, str] = {}


def _json_field_hints(data: Any) -> Dict[str, str]:
    """Значення з одного слова (звання — з кількох) під ключем-роллю:
    {"surname": "Петренко", "name": "Іван", "rank": "старший сержант"}. Ключі
    в текст не входять, тож до 3.2.4 такі значення лишались відкритими."""
    hints: Dict[str, str] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                role = _JSON_KEY_ROLES.get(re.sub(r"[\s_.'’ʼ`-]+", "", str(key).lower()))
                if role and isinstance(value, str) and value.strip() and "\n" not in value.strip():
                    hints.setdefault(value.strip(), role)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return hints


def _hinted_field(line: str, masking_dict: Dict,
                  instance_counters: Dict) -> List[Tuple[int, int, str, Callable[[], str]]]:
    """Рядок, що цілком є значенням поля JSON з відомою роллю."""
    value = line.strip()
    role = _field_hints.get(value)
    if not role:
        return []
    start = line.index(value)
    span = (start, start + len(value))
    if role == "rank":
        if _cfg.MASK_RANKS and " ".join(value.split(" ")) == value \
                and fold_rank_homoglyphs(value.lower()) in _rank_form_sets()[0]:
            return [(span[0], span[1], "RANK", functools.partial(
                _mask_rank_in_line, value, [" "] * value.count(" "), masking_dict, instance_counters))]
        return []
    if _cfg.STRICT_PIB_FORMAT or not re.fullmatch(_FIELD_WORD, value) or not looks_like_name(value):
        return []
    if role == "surname" and _cfg.MASK_SURNAMES:
        masks = {str(info["masked_as"]).lower() for info in masking_dict["mappings"].get("surname", {}).values()
                 if isinstance(info, dict) and "masked_as" in info}
        if value.lower() not in masks:
            return [(span[0], span[1], "PIB", functools.partial(mask_surname, value, masking_dict, instance_counters))]
    elif role in ("name", "known_name") and _cfg.MASK_NAMES and not is_patronymic_word(value):
        if role == "name" or analyze_name(value).known:
            return [(span[0], span[1], "PIB", functools.partial(mask_name, value, masking_dict, instance_counters))]
    elif role == "patronymic" and _cfg.MASK_PATRONYMICS and is_patronymic_word(value):
        return [(span[0], span[1], "PIB", _patronymic_field(value, masking_dict, instance_counters))]
    return []


def _labelled_fields(line: str, masking_dict: Dict,
                     instance_counters: Dict) -> List[Tuple[int, int, str, Callable[[], str]]]:
    """Значення з одного слова після мітки ролі: (початок, кінець, вид
    плейсхолдера, відкладене маскування). До 3.2.4 «Прізвище: Петренко»,
    «Ім'я: Іван», «По батькові: Петрович», «Звання: сержант» лишались
    відкритими: розбір рядка шукає ПІБ із двох слів або слово після звання,
    а звання маскує лише поруч із ПІБ."""
    if _field_hints:
        hinted = _hinted_field(line, masking_dict, instance_counters)
        if hinted:
            return hinted
    found: List[Tuple[int, int, str, Callable[[], str]]] = []
    low = line.lower()
    # Більшість рядків міток не має: решта перевірок — лише для тих, де вони можуть бути
    if not any(key in low for key in _LABEL_KEYS):
        return found
    if not _cfg.STRICT_PIB_FORMAT:
        surname_masks = {str(info["masked_as"]).lower() for info in masking_dict["mappings"].get("surname", {}).values()
                         if isinstance(info, dict) and "masked_as" in info}
        for m in _LABELLED_FIELD_RE.finditer(line):
            value, span = m.group("value"), m.span("value")
            if "___" in value or not looks_like_name(value) or _own_word_follows(line, span[1], value):
                continue
            if m.group("surname"):
                if _cfg.MASK_SURNAMES and value.lower() not in surname_masks:
                    found.append((span[0], span[1], "PIB",
                                  functools.partial(mask_surname, value, masking_dict, instance_counters)))
            elif m.group("name"):
                if _cfg.MASK_NAMES and not is_patronymic_word(value):
                    found.append((span[0], span[1], "PIB",
                                  functools.partial(mask_name, value, masking_dict, instance_counters)))
            elif _cfg.MASK_PATRONYMICS and is_patronymic_word(value):
                found.append((span[0], span[1], "PIB", _patronymic_field(value, masking_dict, instance_counters)))
        if _cfg.MASK_SURNAMES:
            for m in _PERSON_LABEL_RE.finditer(line):
                value, span = m.group("value"), m.span("value")
                if ("___" not in value and looks_like_name(value) and value.lower() not in surname_masks
                        and not _own_word_follows(line, span[1], value)):
                    found.append((span[0], span[1], "PIB",
                                  functools.partial(mask_surname, value, masking_dict, instance_counters)))
    if _cfg.MASK_RANKS:
        forms = _rank_form_sets()[0]
        for m in _RANK_LABEL_RE.finditer(line):
            words = line[m.end():m.end() + 80].split(" ")[:4]
            for size in range(len(words), 0, -1):
                rank = " ".join(words[:size]).rstrip(".,;:!?)")
                if rank and fold_rank_homoglyphs(rank.lower()) in forms:
                    end = m.end() + len(rank)
                    if not _own_word_follows(line, end):
                        found.append((m.end(), end, "RANK", functools.partial(
                            _mask_rank_in_line, rank, [" "] * (size - 1), masking_dict, instance_counters)))
                    break
    return found


def _mask_rank_in_line(rank: str, separators: List[str], masking_dict: Dict,
                       instance_counters: Dict) -> str:
    """Маска звання з роздільниками оригіналу (відкладене маскування рядка)."""
    masked = mask_rank_preserve_case(rank, masking_dict, instance_counters)
    return join_with_separators(masked.split(), separators)


def _mask_pib_in_line(parts: List[str], rank: Optional[str], separators: List[str],
                      masking_dict: Dict, instance_counters: Dict) -> str:
    """Маска ПІБ із 2+ слів (відкладене маскування рядка)."""
    # Ролі слів: «Петренко Олег Петрович», «Іван ПЕТРЕНКО» (прізвище капсом
    # після імені), «Олегу Петровичу» (без прізвища), «Олегу Петровичу
    # Петренку» (v3.1.13)
    surname, name, patronymic, order = assign_pib_roles(parts)
    # Рід і відмінок імені: по батькові (і в кличному — «Тетяно Петрівно»),
    # інакше — звання поруч (v3.1.12)
    rank_case, rank_gender = _rank_hints(rank)
    pat_gender = analyze_patronymic(patronymic).gender if patronymic else 'unknown'
    gender_hint = pat_gender if pat_gender != 'unknown' else rank_gender
    if gender_hint is None and surname and strip_word(surname).lower().endswith(('ого', 'ому')):
        # «Білого Олександра»: прізвище-прикметник чоловічого роду — ім'я теж
        # чоловіче в родовому, а не жіноче «Олександра» в називному
        gender_hint = 'male'
    masked_roles: Dict[str, str] = {}
    if surname:
        masked_roles['surname'] = mask_surname(surname, masking_dict, instance_counters) if _cfg.MASK_SURNAMES else surname
    masked_roles['name'] = mask_name(name, masking_dict, instance_counters, gender_hint=gender_hint,
                                     patronymic_hint=patronymic, case_hint=rank_case) if _cfg.MASK_NAMES else name
    if patronymic:
        masked_roles['patronymic'] = mask_patronymic(patronymic, gender_hint or 'male', masking_dict, instance_counters)
    masked_parts = [masked_roles[role] for role in order if role in masked_roles]
    # Роздільники між словами (таб, «|», подвійний пробіл) — як в оригіналі
    return join_with_separators(masked_parts, separators)


def join_with_separators(words: List[str], separators: List[str]) -> str:
    """Склеює слова оригінальними роздільниками (їх на 1 менше, ніж слів;
    якщо кількість слів змінилась — одинарні пробіли)."""
    if len(separators) != len(words) - 1:
        return " ".join(words)
    out = [words[0]]
    for sep, w in zip(separators, words[1:]):
        out.append(sep)
        out.append(w)
    return "".join(out)


_PLAIN_CASE_ENDINGS = frozenset({"", "а", "я", "у", "ю", "ом", "ем", "єм", "и", "і", "ою", "ею"})


def _plain_stem(word: str, split: Optional[Tuple[str, str, str]] = None) -> Optional[str]:
    """Основа прізвища «простої» родини (на приголосний, «-а», «-я») без
    м'якого знака і кінцевого «й»: Коваль / Коваля / Ковалем → «ковал»,
    Шамрай / Шамрая → «шамра», Хмара / Хмару → «хмар». Інші родини — None.
    *split* — уже відомий результат split_surname(word)."""
    stem, ending, family = split or _surname.split_surname(word)
    if family not in ("", "а", "я") or ending not in _PLAIN_CASE_ENDINGS:
        return None
    if not ending and stem[-1:] in "ьй":
        stem = stem[:-1]
    return stem if len(stem) >= 3 else None


def _mask_known_surnames_standalone(text: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """Прізвище, яке вже замасковано в документі, маскується і там, де воно
    стоїть само («…Івенов Павло Данилович звільнений. Іванов отримав
    виплату.») — до 3.1.7 другий «Іванов» лишався відкритим поруч із
    маскою. Інші відмінки того ж прізвища (Іванова, Іванову) розпізнаються
    за основою і дістають ту саму синтетичну основу."""
    if not _cfg.MASK_SURNAMES:
        return text
    mappings = masking_dict.get("mappings", {})
    surnames = mappings.get("surname", {})
    if not surnames:
        return text
    # Відоме прізвище — пара (основа, родове закінчення): «Іванов»/«Іванова»/
    # «Іванову» → (іван, ов). Лише основи недостатньо: ім'я «Івана» має ту
    # саму основу «іван», і його маска перемаскувалась би як прізвище
    known_pairs = set()
    # Прізвища на приголосний, «-а», «-я» (Мороз, Коваль, Шамрай, Хмара) — ще
    # й за основою без м'якого знака / «й»: їхні відмінкові закінчення
    # збігаються з закінченнями інших родин. До 3.2.1 після «сержант Мороз»
    # окреме «Мороза», а після «сержант Коваль» — «Коваля», «Ковалю»,
    # «Ковалем» лишались відкритими
    known_plain = set()
    for original in surnames:
        split = _surname.split_surname(original)
        stem, _ending, family = split
        if len(stem) >= 3:
            known_pairs.add((stem.lower(), family.lower()))
        plain = _plain_stem(original, split)
        if plain:
            known_plain.add(plain)
    if not known_pairs:
        return text
    # Жодну вже вставлену маску (будь-якої категорії) не чіпаємо
    masks_lower = {
        info["masked_as"].lower()
        for category in mappings.values() if isinstance(category, dict)
        for info in category.values() if isinstance(info, dict) and info.get("masked_as")
    }

    # Слова звань у тексті (і масок звань): «Старшому» у «Старшому сержанту» —
    # не прізвище «Старший» в іншому відмінку. До 3.2.2 після «сержанту
    # СТАРШИЙ» перше слово маски звання маскувалось як це прізвище, і звання
    # не відновлювалось
    in_rank = bytearray(len(text) + 1)
    for found in _get_rank_forms_re().finditer(text):
        if any(ch.isspace() for ch in found.group(0)):
            in_rank[found.start():found.end()] = b"\x01" * (found.end() - found.start())

    def _replace(m: "re.Match[str]") -> str:
        word: str = m.group(0)
        low = word.lower()
        if low in masks_lower or low in _cfg.EXCLUDE_WORDS_LOWER or low in _cfg.ABBREVIATION_WHITELIST \
                or low in _cfg.RANKS_LIST_LOWER or not looks_like_name(word) or in_rank[m.start()]:
            return word
        split = _surname.split_surname(word)
        stem, _ending, family = split
        if ((len(stem) < 3 or (stem.lower(), family.lower()) not in known_pairs)
                and _plain_stem(word, split) not in known_plain):
            return word
        # Лапка чи дефіс у кінці («Петренко’», «Петренко-») — не частина прізвища
        core = word.rstrip(_cfg.APOSTROPHE_CHARS + "-")
        return mask_surname(core, masking_dict, instance_counters) + word[len(core):]

    return re.sub(WORD_BEFORE + r"[А-ЯІЇЄҐ][А-ЯІЇЄҐа-яіїєґ'’ʼ" + _JOIN + r"-]{2,}" + WORD_AFTER, _replace, text)


def _mask_text_core(text: str, masking_dict: Dict, instance_counters: Dict,
                    kept: Optional[List[Tuple[str, str]]] = None) -> str:
    # BOM на початку файлу інакше «приклеюється» до першого слова, і перше
    # прізвище лишається відкритим
    bom = text.startswith("\ufeff")
    if bom:
        text = text[1:]
    # Звання, вжиті в документі в жіночій формі, дістають маску з жіночою
    # формою (див. mask_rank, v3.1.14) — і в пробному, і в основному прогоні
    saved_feminine = _cfg.FEMININE_RANK_BASES
    _cfg.FEMININE_RANK_BASES = _feminine_rank_bases(text)
    saved_ovi = _cfg.OVI_RANK_BASES
    _cfg.OVI_RANK_BASES = _ovi_rank_bases(text)
    saved_spaced = _cfg.SPACED_RANK_BASES
    _cfg.SPACED_RANK_BASES = _spaced_rank_bases(text)
    saved = _cfg.AVOID_RANK_MASKS
    try:
        # Звання і слова, що лишаться відкритими, — заборонені як маски (див. _unmasked_residue)
        rank_residue, token_residue, surnames, names = _unmasked_residue(text, masking_dict, instance_counters, kept)
        # Прізвища документа: відмінкові форми беруть основу з маски свого
        # називного відмінка (surname.base_mask)
        _surname.set_document_surnames(surnames)
        # Імена документа: маска одного імені не є справжнім іменем іншої особи
        _surname.set_document_names(names)
        _cfg.AVOID_RANK_MASKS = frozenset(rank_residue) | _combining_rank_bases(text)
        _surname.set_residue(token_residue)
        text = _mask_text_core_impl(text, masking_dict, instance_counters, kept)
    finally:
        _cfg.AVOID_RANK_MASKS = saved
        _cfg.FEMININE_RANK_BASES = saved_feminine
        _cfg.OVI_RANK_BASES = saved_ovi
        _cfg.SPACED_RANK_BASES = saved_spaced
        _surname.set_residue(None)
        _surname.set_document_surnames(())
        _surname.set_document_names(())
    return ("\ufeff" + text) if bom else text


def _feminine_rank_bases(text: str) -> frozenset:
    """Базові (чоловічі) звання, що зустрічаються в тексті в жіночій формі
    («солдатки», «старшій сержантці»)."""
    lowered = re.sub(r"\s+", " ", text.lower())
    bases = set()
    for form, (base, _case, gender) in _cfg.RANK_TO_NOMINATIVE.items():
        if gender == 'female' and re.search(r"(?<![\w'])" + re.escape(form) + r"(?![\w'])", lowered):
            bases.add(base.lower())
    return frozenset(bases)


def _ovi_rank_bases(text: str) -> frozenset:
    """Базові звання, що в тексті стоять у давальному на «-ові» («майорові»)."""
    lowered = re.sub(r"\s+", " ", text.lower())
    return frozenset(
        base.lower() for form, (base, case, _gender) in _cfg.RANK_TO_NOMINATIVE.items()
        if case == "dative_ovi" and re.search(r"(?<![\w'-])" + re.escape(form) + r"(?![\w'-])", lowered))


# Роздільник між словами, який не є одним звичайним пробілом
_IRREGULAR_SPACE = re.compile(r"[^\S ]| {2,}")


_RANK_SPAN_CACHE: Dict[int, Pattern] = {}


def _rank_span_regex() -> Pattern:
    """Будь-яка форма звання (довші — першими) з необов'язковими «медичної
    служби» / «юстиції» і «у відставці» / «в запасі» …; слова — через будь-які
    пробільні роздільники."""
    key = id(_cfg.RANK_TO_NOMINATIVE)
    if key not in _RANK_SPAN_CACHE:
        forms = sorted(_cfg.RANK_TO_NOMINATIVE, key=len, reverse=True)
        alternatives = "|".join(r"\s+".join(re.escape(w) for w in f.split()) for f in forms)
        _RANK_SPAN_CACHE[key] = re.compile(
            r"(?<![\w-])(?:" + alternatives + r")"
            r"(?:\s+(?:медичної\s+служби|юстиції))?"
            r"(?:\s+(?:(?:у|в)\s+(?:відставці|запасі|резерві)|на\s+пенсії|запасу|резерву))?"
            r"(?![\w-])", re.IGNORECASE)
    return _RANK_SPAN_CACHE[key]


def _spaced_rank_bases(text: str) -> frozenset:
    """Базові звання (як їх отримує mask_rank: без «медичної служби» /
    «юстиції»), записані в тексті з нестандартним роздільником між словами
    («старший\\xa0сержант», «сержант\\xa0медичної служби»)."""
    if not _IRREGULAR_SPACE.search(text):
        return frozenset()
    bases = set()
    for match in _rank_span_regex().finditer(text):
        if _IRREGULAR_SPACE.search(match.group(0)):
            base_text = extract_base_rank(" ".join(match.group(0).split()))[0]
            base = get_rank_info(base_text)[0]
            if base:
                bases.add(base.lower())
    return frozenset(bases)


def _mask_text_core_impl(text: str, masking_dict: Dict, instance_counters: Dict,
                         kept: Optional[List[Tuple[str, str]]] = None) -> str:
    # Переноси всередині звання чи ПІБ — службовий пробіл на час розбору
    # (у кінці знову '\n'); якщо цей символ уже є в тексті — як у 3.1.20
    line_join = _LINE_JOIN not in text

    # === ШАГ 0: Нормалізація розірваних звань
    if _cfg.RANK_LINE_BREAK_FIX:
        text = normalize_broken_ranks(text, _LINE_JOIN if line_join else None)

    # === ШАГ 0.5: ПІБ з ініціалами (Іванов П.А., П. Іванов тощо)
    # Запускаємо ДО основного парсера, щоб ініціали не плутали looks_like_pib_line
    if _cfg.ALLOW_ABBREVIATED_PATRONYMIC:
        text = _mask_initials_pib(text, masking_dict, instance_counters)

    items_to_mask = []
    items_to_skip = []

    # Перевірка перекриттів через покриття позицій (bytearray) замість
    # any(...) по всіх зібраних елементах — O(довжина спану) замість O(елементів);
    # на великих файлах old-варіант давав ~60% часу маскування
    covered_mask = bytearray(len(text) + 1)
    covered_skip = bytearray(len(text) + 1)

    def _overlaps_mask(s: int, e: int) -> bool:
        return 1 in covered_mask[s:e]

    def _inside_skip(s: int, e: int) -> bool:
        # елемент цілком усередині пропущеного спану
        return e > s and covered_skip[s:e].count(1) == e - s

    def _overlaps_skip(s: int, e: int) -> bool:
        return 1 in covered_skip[s:e]

    def _add_mask(item) -> None:
        items_to_mask.append(item)
        covered_mask[item['start']:item['end']] = b'\x01' * (item['end'] - item['start'])

    def _add_skip(item) -> None:
        items_to_skip.append(item)
        covered_skip[item['start']:item['end']] = b'\x01' * (item['end'] - item['start'])

    # Захищені фрази (___KEEP…___) не маскуються жодною фазою: до 3.1.21
    # custom-шаблон «[A-Z]{3,}» знаходив «KEEPA» в токені, і фраза зникала
    for token, _original in kept or ():
        pos = text.find(token)
        while pos != -1:
            covered_skip[pos:pos + len(token)] = b'\x01' * len(token)
            pos = text.find(token, pos + len(token))

    if not _cfg.MASK_DATES:
        for match in re.finditer(_cfg.UKRAINIAN_DATE_PATTERN, text):
            _add_skip({'start': match.start(), 'end': match.end(), 'text': match.group(0), 'reason': 'full_date', 'type': 'date'})

    legal_patterns = [
        r'(стате[йї]|стать[іеюя])\s+(\d+(?:\s*,\s*\d+)*)',
        r'(пункт[уаиіеє])\s+(\d+(?:\s*,\s*\d+)*)',
        r'(частин[аиюіеє])\s+(\d+(?:\s*,\s*\d+)*)',
        r'(розділ[уаіеє])\s+(\d+(?:\s*,\s*\d+)*)',
    ]
    for pattern in legal_patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            term, numbers_text = match.group(1), match.group(2)
            base_pos = match.start(2)
            for num_match in re.finditer(r'\d+', numbers_text):
                _add_skip({'start': base_pos + num_match.start(), 'end': base_pos + num_match.end(), 'text': num_match.group(0), 'reason': 'legal', 'type': 'legal_number', 'context': term})

    def _phase_custom() -> None:
        for cp in _cfg.CUSTOM_PATTERNS:
            if cp.action != "mask":
                continue
            for s, e in _custom.iter_matches(cp, text):
                if not (_overlaps_skip(s, e) or _overlaps_mask(s, e)):
                    _add_mask({'type': 'custom', 'full_text': text[s:e], 'number_part': text[s:e],
                               'start': s, 'end': e})

    def _phase_order_number() -> None:
        if not (_cfg.MASK_ORDERS or _cfg.MASK_BR_NUMBERS or _cfg.MASK_DOCUMENT_NUMBERS):
            return
        for match in re.finditer(r'№', text):
            result = analyze_number_sign_context(text, match)
            # Кожен тип — за своїм прапорцем (до 3.0.28 тип не перевірявся:
            # з увімкненими БР маскувались і номери наказів, і навпаки)
            if result and _number_sign_enabled(text, match.start(), result['type']) \
                    and not _overlaps_mask(result['start'], result['end']):
                _add_mask(result)
                if result['type'] == 'order_simple':
                    _add_listed_numbers(result['end'])

    def _add_listed_numbers(pos: int) -> None:
        # «накази № 12, 13 та 14» — і решта номерів переліку (до 3.2.0
        # маскувався лише перший); «№ 12, 13 травня» — не перелік
        while True:
            m = _LISTED_NUMBER_RE.match(text, pos)
            if not m:
                return
            group = 1 if m.group(1) is not None else 2
            s, e = m.start(group), m.end(group)
            if _overlaps_mask(s, e) or _inside_skip(s, e):
                return
            _add_mask({'type': 'order_simple', 'full_text': m.group(group), 'number_part': m.group(group),
                       'start': s, 'end': e})
            pos = e

    def _phase_br_number() -> None:
        if not _cfg.MASK_BR_NUMBERS:
            return
        for match in re.finditer(r'\bБР(?![^\W\d_])', text, re.IGNORECASE):
            result = analyze_br_keyword(text, match)
            if result:
                skip = _overlaps_skip(result['start'], result['end']) or _overlaps_mask(result['start'], result['end'])
                if not skip: _add_mask(result)

    def _simple_phase(item_type: str, flag_name: str, pattern: str):
        def run() -> None:
            if not getattr(_cfg, flag_name):
                return
            for match in re.finditer(pattern, text):
                skip = _inside_skip(match.start(), match.end()) or _overlaps_mask(match.start(), match.end())
                if not skip: _add_mask({'type': item_type, 'full_text': match.group(0), 'number_part': match.group(0), 'start': match.start(), 'end': match.end()})
        return run

    # Телефони, IBAN, адреси електронної пошти (v3.3.0)
    def _phase_phone() -> None:
        if not _cfg.MASK_PHONES:
            return
        for match in PHONE_RE.finditer(text):
            if is_phone(match.group(0)) and not (_inside_skip(match.start(), match.end())
                                                 or _overlaps_mask(match.start(), match.end())):
                _add_mask({'type': 'phone', 'full_text': match.group(0), 'number_part': match.group(0),
                           'start': match.start(), 'end': match.end()})
        # Десять цифр поспіль — телефон лише після слова про телефон («тел. 0501234567»)
        for match in BARE_PHONE_RE.finditer(text):
            labelled = phone_label_before(text, match.start()) or _field_hints.get(match.group(0)) == "phone"
            if labelled and not (_inside_skip(match.start(), match.end())
                                                                or _overlaps_mask(match.start(), match.end())):
                _add_mask({'type': 'phone', 'full_text': match.group(0), 'number_part': match.group(0),
                           'start': match.start(), 'end': match.end()})

    def _contact_phase(item_type: str, flag_name: str, pattern: Pattern[str]):
        def run() -> None:
            if not getattr(_cfg, flag_name):
                return
            for match in pattern.finditer(text):
                if not (_inside_skip(match.start(), match.end()) or _overlaps_mask(match.start(), match.end())):
                    _add_mask({'type': item_type, 'full_text': match.group(0), 'number_part': match.group(0),
                               'start': match.start(), 'end': match.end()})
        return run

    def _phase_military_unit() -> None:
        # «А1234» — завжди; з пробілом, нерозривним пробілом чи дефісом
        # («в/ч А 1234», «в/ч А\xa01234», «А-1234») — лише після «в/ч» /
        # «частина»: до 3.2.0 «А 1234» з пробілом бралось без контексту, і
        # «У 2025 році», «В 2024 р.», «А 2000 грн» маскувались як в/ч
        if not _cfg.MASK_UNITS:
            return
        for match in _UNIT_RE.finditer(text):
            if match.group(1) and not _UNIT_CONTEXT_RE.search(text[max(0, match.start() - 40):match.start()]):
                continue
            skip = _inside_skip(match.start(), match.end()) or _overlaps_mask(match.start(), match.end())
            if not skip: _add_mask({'type': 'military_unit', 'full_text': match.group(0), 'number_part': match.group(0), 'start': match.start(), 'end': match.end()})

    def _phase_brigade_number() -> None:
        if not _cfg.MASK_BRIGADES:
            return
        for match in _cfg.COMPILED_PATTERNS["brigade_number"].finditer(text):
            skip = _inside_skip(match.start(), match.end()) or _overlaps_mask(match.start(), match.end())
            if not skip: _add_mask({'type': 'brigade_number', 'full_text': match.group(0), 'number_part': match.group(1), 'start': match.start(), 'end': match.end()})

    def _legal_act_date(start: int) -> bool:
        window = text[max(0, start - 500):start]
        # Захищені фрази (exclusions.phrases, custom skip) тут — токени
        # ___KEEP…___; для пошуку назви акта повертаємо оригінал
        for token, original in kept or ():
            if token in window:
                window = window.replace(token, original)
        return _cfg.LEGAL_ACT_DATE_PREFIX.search(window) is not None

    def _phase_date() -> None:
        if not _cfg.MASK_DATES:
            return
        for match in _cfg.COMPILED_PATTERNS["date"].finditer(text):
            if _legal_act_date(match.start()):
                continue
            if is_valid_date(int(match.group(1)), int(match.group(2)), int(match.group(3))):
                start = _range_start(text, match.start(), int(match.group(1)), int(match.group(2)), True)
                if start and not (_inside_skip(start[0], match.end()) or _overlaps_mask(start[0], match.end())):
                    _add_mask({'type': 'date_range', 'full_text': text[start[0]:match.end()],
                               'number_part': match.group(0), 'range': (start[1], start[2]),
                               'start': start[0], 'end': match.end()})
                    continue
                # «з 01.03.2024 по 10.03.2024»: дві повні дати — теж діапазон.
                # До 3.2.4 кожна зсувалась окремо, і діапазон міг стати
                # перевернутим («з 19.03.2024 по 03.03.2024»)
                second = _RANGE_END_RE.match(text, match.end())
                if (second and is_valid_date(int(second.group(2)), int(second.group(3)), int(second.group(4)))
                        and (int(match.group(3)), int(match.group(2)), int(match.group(1)))
                        < (int(second.group(4)), int(second.group(3)), int(second.group(2)))
                        and not _legal_act_date(second.start(2))
                        and not (_inside_skip(match.start(), second.end())
                                 or _overlaps_mask(match.start(), second.end()))):
                    _add_mask({'type': 'date_range', 'full_text': text[match.start():second.end()],
                               'number_part': text[second.start(2):second.end()],
                               'range': (match.group(0), second.group(1)),
                               'start': match.start(), 'end': second.end()})
                    continue
                skip = _inside_skip(match.start(), match.end()) or _overlaps_mask(match.start(), match.end())
                if not skip: _add_mask({'type': 'date', 'full_text': match.group(0), 'number_part': match.group(0), 'start': match.start(), 'end': match.end()})

    def _phase_date_text() -> None:
        if not _cfg.MASK_DATE_TEXT:
            return
        # Text dates: "06" жовтня 2025 року
        if "date_text" not in masking_dict["mappings"]:
            masking_dict["mappings"]["date_text"] = {}
        for match in _cfg.DATE_TEXT_PATTERN.finditer(text):
            if _legal_act_date(match.start()):
                continue
            start = (_range_start(text, match.start(), int(match.group(1)), 0, False)
                     if _cfg.MASK_DATES else None)
            if start and not (_inside_skip(start[0], match.end()) or _overlaps_mask(start[0], match.end())):
                _add_mask({'type': 'date_text_range', 'full_text': text[start[0]:match.end()],
                           'number_part': match.group(0), 'range': (start[1], start[2]),
                           'start': start[0], 'end': match.end()})
                continue
            skip = _inside_skip(match.start(), match.end()) or _overlaps_mask(match.start(), match.end())
            if not skip:
                _add_mask({'type': 'date_text', 'full_text': match.group(0), 'number_part': match.group(0), 'start': match.start(), 'end': match.end()})

    # Фази шаблонних типів — у порядку router_rules.processing_order /
    # priority_overrides: при перекритті перемагає раніша фаза. Звання й ПІБ
    # розбирають рядок цілком і завжди йдуть після них (нижче)
    phases = {
        'custom': _phase_custom,
        'email': _contact_phase('email', 'MASK_EMAILS', EMAIL_RE),
        'iban': _contact_phase('iban', 'MASK_IBAN', IBAN_RE),
        'phone': _phase_phone,
        'order_number': _phase_order_number,
        'br_number': _phase_br_number,
        # (?<!\d)…(?!\d) замість \b: «ІПН1234567890» теж маскується (v3.1.8)
        'ipn': _simple_phase('ipn', 'MASK_IPN', r'(?<!\d)\d{10}(?!\d)'),
        'passport_id': _simple_phase('passport_id', 'MASK_PASSPORT', r'(?<!\d)\d{9}(?!\d)'),
        # Серія: 2 великі літери (І/Ї/Є/Ґ теж) або малі з дефісом впритул
        # («мт-123456»); «до 150000» (слово + пробіл) — не серія
        # Паспорт старого зразка «АА123456» — той самий формат, що й квиток:
        # без MASK_MILITARY_ID (--only passport) фаза бере лише номери з
        # серією. До 3.2.0 паспорт тоді лишався відкритим
        'military_id': (_simple_phase('military_id', 'MASK_MILITARY_ID',
                                      r"(?<![\w'])(?:[A-ZА-ЯІЇЄҐ]{2}[\s-]?|[a-zа-яіїєґ]{2}-)?\d{6}(?!\d)")
                        if _cfg.MASK_MILITARY_ID else
                        _simple_phase('military_id', 'MASK_PASSPORT',
                                      r"(?<![\w'])[A-ZА-ЯІЇЄҐ]{2}[\s-]?\d{6}(?!\d)")),
        'military_unit': _phase_military_unit,
        'brigade_number': _phase_brigade_number,
        'date': _phase_date,
        'date_text': _phase_date_text,
    }
    for phase_name in _cfg.PROCESSING_ORDER:
        phases[phase_name]()

    # Обхід у порядку документа: instance tracking збігається з порядком
    # входжень (потрібно для unmask), а заміни збираються сегментами —
    # O(n) замість квадратичного text[:i] + ... + text[j:] на кожен елемент
    items_to_mask.sort(key=lambda x: x['start'])

    segments = []
    prev_end = 0
    # Маски custom-шаблонів і always_mask — за токенами до кінця розбору
    # ПІБ: до 3.1.21 «сержант Сокіл» → «сержант Цуліж», далі фаза ПІБ
    # маскувала маску ще раз («Цулій»), і unmask не повертав «Сокіл»
    custom_held: List[Tuple[str, str]] = []
    for item in items_to_mask:
        if item['start'] < prev_end: continue  # перекриття — пропускаємо
        if text[item['start']:item['end']] != item['full_text']: continue

        replacement = None
        if item['type'] == 'ipn': replacement = mask_ipn(item['number_part'], masking_dict, instance_counters)
        elif item['type'] == 'passport_id': replacement = mask_passport_id(item['number_part'], masking_dict, instance_counters)
        elif item['type'] == 'military_id': replacement = mask_military_id(item['number_part'], masking_dict, instance_counters)
        elif item['type'] == 'military_unit': replacement = mask_military_unit(item['number_part'], masking_dict, instance_counters)
        elif item['type'] == 'brigade_number':
            replacement = mask_brigade_number(item['full_text'], masking_dict, instance_counters)
            # Слово з великої в масці бригади («5 Бригади», «2 БРИГАДИ») фаза
            # ПІБ брала за прізвище чи ім'я: маска бригади зникала з тексту, і
            # unmask не повертав номер (до 3.2.2). Маска — за токеном до кінця розбору
            if replacement and any(ch.isupper() for ch in replacement):
                token = "___CMASK" + _letters(len(custom_held)) + "___"
                custom_held.append((token, replacement))
                replacement = token
        elif item['type'] == 'phone':
            replacement = mask_phone(item['full_text'], masking_dict, instance_counters)
        elif item['type'] == 'iban':
            replacement = mask_iban(item['full_text'], masking_dict, instance_counters)
        elif item['type'] == 'email':
            replacement = mask_email(item['full_text'], masking_dict, instance_counters)
            # У масці літери: до кінця розбору ПІБ вона — за токеном, як і
            # маска власного шаблону
            if replacement and replacement != item['full_text']:
                token = "___CMASK" + _letters(len(custom_held)) + "___"
                custom_held.append((token, replacement))
                replacement = token
        elif item['type'] == 'date':
            replacement = mask_date(item['full_text'], masking_dict, instance_counters)
        elif item['type'] == 'date_text':
            replacement = _mask_date_text(item['full_text'], masking_dict, instance_counters)
        elif item['type'] == 'date_range':
            replacement = mask_date_range(item['full_text'], item['range'][0], item['range'][1], item['number_part'],
                                          masking_dict, instance_counters)
            if replacement == item['full_text']:
                # Діапазон не склався — маскується лише його кінець, як раніше
                replacement = (item['full_text'][:len(item['full_text']) - len(item['number_part'])]
                               + mask_date(item['number_part'], masking_dict, instance_counters))
        elif item['type'] == 'date_text_range':
            replacement = mask_date_text_range(item['full_text'], item['range'][0], item['range'][1],
                                               item['number_part'], masking_dict, instance_counters)
            if replacement == item['full_text']:
                replacement = (item['full_text'][:len(item['full_text']) - len(item['number_part'])]
                               + _mask_date_text(item['number_part'], masking_dict, instance_counters))
        elif item['type'] == 'custom':
            replacement = _custom.mask_custom(item['full_text'], masking_dict, instance_counters, text)
            if replacement and replacement != item['full_text']:
                token = "___CMASK" + _letters(len(custom_held)) + "___"
                custom_held.append((token, replacement))
                replacement = token
        elif item['type'] == 'order_simple':
            masked = mask_order_number(item['number_part'], masking_dict, instance_counters)
            replacement = item['full_text'].replace(item['number_part'], masked, 1)
        elif item['type'] == 'order_with_letters':
            masked = mask_order_number_with_letters(item['number_part'], masking_dict, instance_counters)
            replacement = item['full_text'].replace(item['number_part'], masked, 1)
        elif item['type'] in ['br_complex', 'br_with_slashes', 'br_with_suffix', 'br_standalone']:
            replacement = mask_br_number(item['full_text'], masking_dict, instance_counters)

        if replacement is None or replacement == "":
            continue
        segments.append(text[prev_end:item['start']])
        segments.append(replacement)
        prev_end = item['end']

    if segments:
        segments.append(text[prev_end:])
        text = ''.join(segments)

    if line_join:
        text = _join_broken_pib_lines(text)
    # Рядки — і за одиночним CR (старі файли Mac) чи U+2028/U+2029: до 3.2.0
    # такий файл розбирався як один рядок — у десятки разів повільніше
    parts = _LINE_SPLIT_RE.split(text)
    lines, line_breaks = parts[0::2], parts[1::2]
    masked_lines = []
    for line in lines:
        labelled = _labelled_fields(line, masking_dict, instance_counters)
        if not labelled and not looks_like_pib_line(line):
            masked_lines.append(line)
            continue

        iteration = 0
        # Заміни збираються як нумеровані плейсхолдери в РОБОЧІЙ копії рядка,
        # а не підставляються одразу в final_line через str.replace(x, mask, 1):
        # так «перше входження» могло влучити в уже вставлену маску. Приклад:
        # «рядового МАЗУРЕНКА та солдата КОВАЛЕНКА» → «рядового»→«старшого
        # солдата», далі «солдата»→«рядового» замінювало «солдата» всередині
        # щойно вставленого «старшого солдата» → «старшого рядового» (такого
        # звання немає), а справжнє «солдата» лишалось відкритим.
        current_line_for_parsing = line
        # Значення — рядок або відкладене маскування: маски обчислюються
        # після розбору рядка в порядку позицій (див. нижче)
        placeholders: List[Tuple[str, Union[str, Callable[[], str]]]] = []

        def _hold(kind: str, value: Union[str, Callable[[], str]]) -> str:
            token = f"___{kind}_MASKED_{len(placeholders) + 1}___"
            placeholders.append((token, value))
            return token

        def _replace_span(line: str, span: Tuple[int, int, List[str]], token: str) -> str:
            return line[:span[0]] + token + line[span[1]:]

        # Поля з міткою — першими (з кінця рядка, щоб позиції не зсувались):
        # далі розбір бачить на їхньому місці плейсхолдери
        for start, end, kind, deferred in sorted(labelled, reverse=True):
            current_line_for_parsing = _replace_span(current_line_for_parsing, (start, end, []), _hold(kind, deferred))
        if labelled and not looks_like_pib_line(current_line_for_parsing):
            iteration = 500

        # Без жорсткого ліміту ПІБ на рядок (до 3.1.7 — 10: у списку з 12
        # осіб останні дві лишались відкритими); кожна ітерація або замінює
        # фрагмент плейсхолдером, або завершує цикл
        while iteration < 500:
            rank, pib, identifier = parse_hybrid_line(current_line_for_parsing)
            if not pib: break
            # ПІБ має бути в рядку (слова — з будь-якими роздільниками) —
            # інакше заміна не спрацює, а mask_* уже запишуть сміття в mapping
            pib_span = locate_words(current_line_for_parsing, pib)
            if pib_span is None:
                # Розбір бачить слова інакше, ніж вони стоять у рядку. Перше
                # слово ховається, і розбір іде далі: до 3.2.1 тут рядок
                # кидався, і решта ПІБ у ньому лишалась відкритою
                first_word = locate_words(current_line_for_parsing, pib.split()[0])
                if first_word is None or "___" in pib:
                    break
                current_line_for_parsing = _replace_span(
                    current_line_for_parsing, first_word,
                    _hold("PIB", current_line_for_parsing[first_word[0]:first_word[1]]))
                iteration += 1
                continue
            # Плейсхолдер уже замаскованого фрагмента ніколи не є званням чи
            # частиною ПІБ (інакше маска загорнулась би в маску, а токен
            # потрапив у mapping і вихідний текст)
            if "___" in pib or (rank and "___" in rank):
                break

            if rank and _cfg.MASK_RANKS:
                # Звання й ПІБ — пара, що стоїть упритул (як її знаходить
                # розбір), а не перше входження ПІБ у рядку
                rank_span, adjacent_pib = locate_rank_and_pib(current_line_for_parsing, rank, pib)
                if rank_span is None:
                    rank_span = locate_words_before(current_line_for_parsing, rank, pib_span[0])
                # Між словами звання — лише пробіли: unmask шукає звання саме
                # так. «капітану 2-го|рангу» (слова в різних клітинках) до 3.2.2
                # маскувалось, а назад не поверталось
                if rank_span is not None and any(sep.strip() for sep in rank_span[2]):
                    rank_span = None
                if rank_span is not None:
                    rank, rank_span = _widen_rank(current_line_for_parsing, rank, rank_span)
                    token = _hold("RANK", functools.partial(_mask_rank_in_line, rank, rank_span[2],
                                                            masking_dict, instance_counters))
                    current_line_for_parsing = _replace_span(current_line_for_parsing, rank_span, token)
                    after_rank = rank_span[0] + len(token)
                    pib_span = ((_locate_from(current_line_for_parsing, pib, after_rank) if adjacent_pib else None)
                                or locate_words(current_line_for_parsing, pib))
                    if pib_span is None:
                        break

            if pib and (_cfg.MASK_NAMES or _cfg.MASK_SURNAMES or _cfg.MASK_PATRONYMICS):
                parts = pib.split()
                # Не маскуємо повторно те, що вже є маскою (наприклад,
                # прізвище, замасковане фазою ініціалів: «сержант Коваль П.П.»
                # → «Ковар К.К.», далі «сержант Ковар» давав «Ковк») — вкладену
                # маску unmask не розкручує за один прохід. Стосується і ПІБ
                # з одного слова після звання.
                # Лише маски ПРІЗВИЩ: вони гарантовано не збігаються з жодним
                # словом документа (surname.py), тож збіг = це справді маска.
                # Маски імен такої гарантії не мають («Олега» → «Олег»), і
                # справжній «Ґудзь Олег Олегович» далі в рядку вважався
                # замаскованим і лишався відкритим
                already_masked = {
                    info["masked_as"].lower()
                    for info in masking_dict["mappings"].get("surname", {}).values()
                    if isinstance(info, dict) and "masked_as" in info
                }
                original_pib_text = current_line_for_parsing[pib_span[0]:pib_span[1]]
                # Ховається лише саме слово-маска, і розбір іде далі: решта
                # слів — окреме ПІБ («Ковар К.К.|Світлана ЗІНЧЕНКО», «Олег
                # Лисенко<таб>Ковар К.К.»). До 3.2.1 ховалось усе знайдене
                # (ім'я поруч лишалось відкритим), а маска на третьому місці
                # маскувалась ще раз як по батькові, і unmask повертав «Ковар»
                masked_at = next((i for i, p in enumerate(parts) if p.lower() in already_masked), None)
                if masked_at is not None and len(pib_span[2]) == len(parts) - 1:
                    word_start = pib_span[0] + sum(len(parts[i]) + len(pib_span[2][i]) for i in range(masked_at))
                    word_span: Tuple[int, int, List[str]] = (word_start, word_start + len(parts[masked_at]), [])
                    current_line_for_parsing = _replace_span(
                        current_line_for_parsing, word_span,
                        _hold("PIB", current_line_for_parsing[word_span[0]:word_span[1]]))
                    iteration += 1
                    continue
                if masked_at is not None:
                    current_line_for_parsing = _replace_span(current_line_for_parsing, pib_span,
                                                             _hold("PIB", original_pib_text))
                    iteration += 1
                    continue
                # validation.strict_pib_format: лише повне «Прізвище Ім'я По батькові»
                if _cfg.STRICT_PIB_FORMAT and len(parts) < 3:
                    current_line_for_parsing = _replace_span(current_line_for_parsing, pib_span,
                                                             _hold("PIB", original_pib_text))
                    iteration += 1
                    continue
                if len(parts) >= 2:
                    current_line_for_parsing = _replace_span(
                        current_line_for_parsing, pib_span,
                        _hold("PIB", functools.partial(_mask_pib_in_line, parts, rank, pib_span[2],
                                                       masking_dict, instance_counters)))
                elif len(parts) == 1 and rank:
                    # Звання + лише прізвище («рядовий Іванов прибув») —
                    # раніше такий ПІБ узагалі не маскувався
                    lone = parts[0]
                    current_line_for_parsing = _replace_span(
                        current_line_for_parsing, pib_span,
                        _hold("PIB", (functools.partial(mask_surname, lone, masking_dict, instance_counters)
                                      if _cfg.MASK_SURNAMES else lone)))
                else:
                    # Нічого не замінено (напр. один ПІБ-кандидат без звання) —
                    # сховати фрагмент, щоб цикл не крутився на тому ж місці
                    current_line_for_parsing = _replace_span(current_line_for_parsing, pib_span,
                                                             _hold("PIB", original_pib_text))
            else:
                current_line_for_parsing = _replace_span(current_line_for_parsing, pib_span,
                                                         _hold("PIB", current_line_for_parsing[pib_span[0]:pib_span[1]]))
            iteration += 1

        final_line = current_line_for_parsing
        # Маски — у порядку позицій у рядку, а не розбору: розбір бере ПІБ
        # після звання раніше за ПІБ перед ним, а unmask роздає номери
        # входжень маски в порядку тексту. Коли дві різні форми дістають
        # однакову маску («Іване» і «Івану» → «Ігорю»), до 3.1.20 включно вони
        # розмасковувались навпаки
        values: Dict[str, str] = {}
        for token, value in sorted(placeholders, key=lambda tv: final_line.find(tv[0])):
            values[token] = value() if callable(value) else value
        # У зворотному порядку: значення пізнішого плейсхолдера може містити
        # раніший токен (перестраховка — див. перевірку "___" вище)
        for token, _value in reversed(placeholders):
            final_line = final_line.replace(token, values[token], 1)
        masked_lines.append(final_line)

    text = ''.join(line + brk for line, brk in zip(masked_lines, line_breaks + ['']))

    # Прізвища, вже замасковані в документі, — і там, де стоять самі
    text = _mask_known_surnames_standalone(text, masking_dict, instance_counters)

    # Звання-значення в лапках без ПІБ («молодший сержант») — після
    # основного циклу, з пропуском уже замаскованих форм
    text = _mask_quoted_ranks(text, masking_dict, instance_counters)

    for token, value in custom_held:
        text = text.replace(token, value, 1)
    if line_join:
        text = text.replace(_LINE_JOIN, '\n')
    return text

def mask_json_recursive(data: Any, masking_dict: Dict, instance_counters: Dict) -> Any:
    # Словник усього JSON-документа (не окремого рядка) — щоб маска прізвища
    # не збіглась зі словом з іншого поля
    _surname.enter_document(json.dumps(data, ensure_ascii=False) if isinstance(data, (dict, list)) else str(data))
    global _field_hints
    saved_hints, _field_hints = _field_hints, _json_field_hints(data)
    try:
        # Усі рядки — одним текстом (див. datamasking/_jsontext.py): так
        # unmask рахує входження масок так само, а маска не збігається з
        # відкритим словом іншого рядка
        strings = _jsontext.collect_strings(data)
        sep = _jsontext.separator(strings) if len(strings) > 1 else None
        if sep is not None:
            saved = copy.deepcopy(masking_dict), dict(instance_counters)
            parts = mask_text_context_aware(sep.join(strings), masking_dict, instance_counters).split(sep)
            if len(parts) == len(strings):
                return _jsontext.replace_strings(data, iter(parts))
            # Маскування зачепило роздільник (не мало б статися) — по рядку
            masking_dict.clear()
            masking_dict.update(saved[0])
            instance_counters.clear()
            instance_counters.update(saved[1])
        return _mask_json_recursive_impl(data, masking_dict, instance_counters)
    finally:
        _field_hints = saved_hints
        _surname.exit_document()


def _mask_json_recursive_impl(data: Any, masking_dict: Dict, instance_counters: Dict) -> Any:
    if isinstance(data, dict): return {key: _mask_json_recursive_impl(value, masking_dict, instance_counters) for key, value in data.items()}
    elif isinstance(data, list): return [_mask_json_recursive_impl(item, masking_dict, instance_counters) for item in data]
    elif isinstance(data, str): return mask_text_wrapper(data, masking_dict, instance_counters)
    else: return data

def mask_text_wrapper(text: str, masking_dict: Dict, instance_counters: Dict) -> str:
    return mask_text_context_aware(text, masking_dict, instance_counters)
