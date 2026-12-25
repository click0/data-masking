#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Context analysis and line parsing functions.

Extracted from data_masking.py during the package refactoring (v2.5.0).
"""

import re
import unicodedata
from typing import Dict, List, Optional, Set, Tuple

from datamasking.masking import constants as _cfg
from datamasking.masking.declension import VOCATIVE, analyze_name, analyze_patronymic, fold_homoglyphs
from datamasking.masking.helpers import normalize_string, normalize_identifier, is_pib_anchor, strip_word, ends_clause
from datamasking.masking.language import (
    looks_like_name, detect_gender_by_patronymic, is_likely_surname_by_case, is_short_known_name,
)

# Роздільники слів усередині рядка: будь-які пробільні символи (пробіл, таб,
# NBSP) і «|» таблиць. До 3.1.7 ПІБ із табуляцією або подвійним пробілом
# між словами не маскувався взагалі: parse_hybrid_line стискав пробіли, а
# рушій шукав зібраний ПІБ дослівно в рядку (і не знаходив).
WORD_SEPARATOR_RE = re.compile(r"[\s|;]+")

# Канцелярські слова, після яких кандидат на ПІБ — не ПІБ («Наказ
# Міністерства…»). Збіг — лише цілим словом: до 3.1.7 порівнювався підрядок,
# і прізвище «Наказний» або «Законова» відкидало весь рядок
_BAD_WORD_RE = re.compile(
    r"\b(?:наказ(?:у|ом|и|ів|ах)?|статут(?:у|ом|и)?|вимог(?:а|и|у|ам|ами)?|порушенн(?:я|ю|ям|і)|"
    r"служб(?:а|и|у|ою|і)|закон(?:у|ом|и|ів|ах)?|указ(?:у|ом|и|ів)?|кодекс(?:у|ом|и)?|положенн(?:я|ю|ям|і))\b",
    re.IGNORECASE)


def _strip_word(word: str) -> str:
    return strip_word(word, leading_punct=True)


def is_patronymic_word(word: str, prev_word: Optional[str] = None) -> bool:
    """Слово — по батькові в будь-якому відмінку (v3.1.13). Кличний
    («Петрівно») приймається лише після відомого імені («Тетяно»): так само
    закінчуються звичайні слова («Рівно», «Дивно»)."""
    clean = _strip_word(word)
    if not clean or not clean[0].isupper():
        return False
    form = analyze_patronymic(clean)
    if form.gender == 'unknown':
        return False
    if form.case != VOCATIVE:
        return True
    prev = _strip_word(prev_word or "")
    return bool(prev) and prev[0].isupper() and analyze_name(prev, form.gender).known


def is_name_patronymic_pair(a: str, b: str) -> bool:
    """«Олегу Петровичу», «Петре Івановичу», «Тетяно Петрівно» — ім'я з по
    батькові без прізвища (звертання в листах, підписи). До 3.1.13 така пара
    розбиралась як «прізвище + ім'я»: ім'я діставало маску прізвища з його
    першими літерами, а по батькові — маску імені."""
    ca, cb = _strip_word(a), _strip_word(b)
    if not (ca and cb and ca[0].isupper() and looks_like_name(ca) and looks_like_name(cb)):
        return False
    if not is_patronymic_word(cb, ca) or is_patronymic_word(ca):
        return False
    return True


def _known_name(word: str, gender: str) -> bool:
    return analyze_name(_strip_word(word), gender).known


def has_name_patronymic_pair(words: List[str]) -> bool:
    """Відоме ім'я + по батькові поспіль — сильна ознака ПІБ, як і повне ПІБ."""
    clean = [_strip_word(w) for w in words]
    for a, b in zip(clean, clean[1:]):
        if is_name_patronymic_pair(a, b) and _known_name(a, analyze_patronymic(b).gender):
            return True
    return False


_SAME_FORM_CASES = {"accusative": "genitive", "dative_ovi": "dative"}
_INSTRUMENTAL_SURNAME_ENDINGS = ("ом", "ем", "єм", "им", "їм", "ою", "ею", "єю")
_INDECLINABLE_SURNAME_ENDINGS = ("их", "іх", "ых", "ово", "аго")
_CONSONANTS = "бвгґджзйклмнпрстфхцчшщь"


def surname_in_another_case(surname: str, case: str, gender: str, name_in_capitals: bool = False) -> bool:
    """Прізвище стоїть не в тому відмінку, в якому ім'я чи по батькові
    («Савчук» поруч із давальним «Ярославу Дмитровичу»: було б «Савчуку»;
    «Грамота Олегу Петровичу»). Прізвище капсом поруч з іменем не капсом
    часто пишуть у називному за будь-якого відмінка; «Черних», «Дурново» не
    відмінюються — для них відповіді немає."""
    low = surname.lower()
    case = _SAME_FORM_CASES.get(case, case)
    if case in ("nominative", "vocative") or low.endswith(_INDECLINABLE_SURNAME_ENDINGS):
        return False
    if surname.isupper() and not name_in_capitals:
        return False
    if gender == "male":
        if case == "instrumental":
            return not low.endswith(_INSTRUMENTAL_SURNAME_ENDINGS)
        if case == "dative":
            # Петренку, Ковалю, Хмарі, Іллі, Білому
            return low[-1:] not in "уюії"
        return low[-1:] in _CONSONANTS or low.endswith("ко")
    return gender == "female" and low[-1:] in "ая"


_INFINITIVE_ENDINGS = ('ати', 'яти', 'ити', 'іти', 'їти', 'ути', 'тися', 'тись')


def _is_infinitive(word: str) -> bool:
    clean = _strip_word(word).lower()
    return len(clean) >= 5 and clean.endswith(_INFINITIVE_ENDINGS) and not analyze_name(clean).known


def _surname_follows_name(parts: List[str], start: int) -> bool:
    """У «W Ім'я По батькові S» прізвище — S, а не W: «ВРУЧИТИ ГРАМОТУ ОЛЕГУ
    ПЕТРОВИЧУ ПЕТРЕНКУ», «Грамота Олегу Петровичу Петренку». W — додаток
    дієслова перед ним або стоїть не в тому відмінку, що ім'я з по батькові,
    а S відмінку відповідає. До 3.2.4 за прізвище бралось W, і справжнє
    прізвище лишалось відкритим."""
    first, name, patronymic, last = parts[start:start + 4]
    if not (is_name_patronymic_pair(name, patronymic) and looks_like_name(last)
            and not is_patronymic_word(last, patronymic) and not ends_clause(patronymic)):
        return False
    # «ПЕТРЕНКУ ОЛЕГУ ПЕТРОВИЧУ КОВАЛЮ ІВАНУ ІВАНОВИЧУ»: S — прізвище наступної особи
    if start + 5 < len(parts) and is_name_patronymic_pair(parts[start + 4], parts[start + 5]):
        return False
    form = analyze_patronymic(_strip_word(patronymic))
    capitals = _strip_word(name).isupper()
    if surname_in_another_case(_strip_word(last), form.case, form.gender, capitals):
        return False
    if start > 0 and _is_infinitive(parts[start - 1]):
        return True
    return surname_in_another_case(_strip_word(first), form.case, form.gender, capitals)


# ---- Слова латиницею ----
# Транслітерація імен (постанова КМУ № 55 від 2010 р.) і поширений варіант з
# «g» замість «h» («Oleh» / «Oleg»): за нею впізнається ім'я в «PETRENKO IVAN»
_TRANSLIT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'h', 'ґ': 'g', 'д': 'd', 'е': 'e', 'є': 'ie', 'ж': 'zh', 'з': 'z', 'и': 'y',
    'і': 'i', 'ї': 'i', 'й': 'i', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's',
    'т': 't', 'у': 'u', 'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch', 'ю': 'iu', 'я': 'ia',
    'ь': '', "'": '', '’': '', 'ʼ': '',
}
_TRANSLIT_INITIAL = {'є': 'ye', 'ї': 'yi', 'й': 'y', 'ю': 'yu', 'я': 'ya'}
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+(?:['’ʼ-][A-Za-z]+)*")
_LATIN_NAMES: Optional[frozenset] = None


def _transliterated(name: str) -> Set[str]:
    official = ''.join((_TRANSLIT_INITIAL.get(ch) if i == 0 else None) or _TRANSLIT.get(ch, ch)
                       for i, ch in enumerate(name))
    variants = {official, official.replace('h', 'g') if 'kh' not in official and 'zh' not in official
                and 'ch' not in official and 'sh' not in official else official}
    # «Serhii» / «Sergiy» / «Sergey», «Andrii» / «Andriy», «Yevhen» / «Evgen»: кінцеве «ii» та «y» замість «i»
    variants |= {v[:-2] + tail for v in list(variants) if v.endswith('ii') for tail in ('iy', 'ij', 'y', 'ey')}
    return variants


def _latin_given_name(word: str) -> bool:
    """Слово латиницею — транслітероване відоме ім'я в називному («Ivan», «OLENA»)."""
    global _LATIN_NAMES
    if _LATIN_NAMES is None:
        from datamasking.masking.declension import known_names
        _LATIN_NAMES = frozenset(v for gender in ('male', 'female') for name in known_names(gender)
                                 for v in _transliterated(name) if len(v) > 2)
    return _strip_word(word).lower() in _LATIN_NAMES


def _latin_words_without_a_name(words: List[str]) -> bool:
    """Усі слова кандидата — латиницею, і жодне не є транслітерованим ім'ям:
    «Instance Tracking», «Data Masking System», «GitHub Actions». До 3.2.4
    такі слова маскувались як ПІБ («Insоменко Сергій»). «Petrenko Ivan»,
    «OLENA KOVAL» маскуються, як і раніше."""
    clean = [_strip_word(w) for w in words]
    return all(_LATIN_WORD_RE.fullmatch(w) for w in clean) and not any(_latin_given_name(w) for w in clean)


def _known_given_name(word: str) -> bool:
    clean = _strip_word(word)
    return (len(clean) > 2 or is_short_known_name(clean)) and analyze_name(clean).known


def assign_pib_roles(parts: List[str]) -> Tuple[Optional[str], str, str, List[str]]:
    """Ролі слів ПІБ із 2–3 слів: (прізвище або None, ім'я, по батькові або "",
    порядок ролей у тексті).

    - «Петренко Олег Петрович» — звичайний порядок;
    - «Олег ПЕТРЕНКО» — прізвище капсом після імені;
    - «Олегу Петровичу» — ім'я з по батькові без прізвища (v3.1.13);
    - «Олегу Петровичу Петренку» — ім'я, по батькові, прізвище (v3.1.13).
    """
    if len(parts) == 2 and is_name_patronymic_pair(parts[0], parts[1]):
        return None, parts[0], parts[1], ['name', 'patronymic']
    if len(parts) >= 3 and looks_like_name(parts[0]) and is_patronymic_word(parts[1], parts[0]):
        gender = analyze_patronymic(_strip_word(parts[1])).gender
        # «Олег Петрович Іванович»: третє слово теж схоже на по батькові —
        # прізвищем є те, що не є відомим ім'ям
        if not is_patronymic_word(parts[2]) or (_known_name(parts[0], gender) and not _known_name(parts[2], gender)):
            return parts[2], parts[0], parts[1], ['name', 'patronymic', 'surname']
    patronymic = parts[2] if len(parts) >= 3 else ""
    if is_likely_surname_by_case(parts[1]) and not is_likely_surname_by_case(parts[0]):
        return parts[1], parts[0], patronymic, ['name', 'surname', 'patronymic']
    # «Іван Петренко», «Ренаті Коваль», «ЮХИМ ПЕТРЕНКО»: перше слово — відоме
    # ім'я, друге — ні. До 3.2.2 ім'я діставало маску прізвища, а прізвище —
    # маску імені (іншу, ніж там, де воно стоїть перед іменем)
    if len(parts) == 2 and _known_given_name(parts[0]) and not _known_given_name(parts[1]):
        return parts[1], parts[0], "", ['name', 'surname']
    return parts[0], parts[1], patronymic, ['surname', 'name', 'patronymic']


def has_full_pib(words: List[str]) -> bool:
    """Сильна ознака ПІБ: три слова поспіль схожі на імена, третє — по
    батькові (-ович/-івна … у будь-якому відмінку), або друге — по батькові,
    а перше — відоме ім'я («ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ», v3.1.13). Такий рядок
    маскується незалежно від евристик-фільтрів (капс, «Згідно…», «статуту»,
    довжина): до 3.1.7 вони відкидали весь рядок разом із ПІБ."""
    clean = [_strip_word(w) for w in words]
    for i in range(len(clean) - 2):
        a, b, c = clean[i], clean[i + 1], clean[i + 2]
        if not (a and b and c and a[0].isupper() and b[0].isupper() and c[0].isupper()
                and looks_like_name(a) and looks_like_name(b) and looks_like_name(c)):
            continue
        if detect_gender_by_patronymic(c) != 'unknown':
            return True
        if is_patronymic_word(b, a) and not is_patronymic_word(c) and _known_name(a, analyze_patronymic(b).gender):
            return True
    return False


# Літери в номері — індекс («№ 123дск», «№ 45-ОС», «№ 12/ОКП»): до п'яти літер
# і до кінця слова. До 3.2.1 у «№764Сидоренко О.» і «№ 907/Поліщуку» номером
# було й прізвище: воно маскувалось двічі, і unmask його не повертав
# Індекс — лише великими («ОС», «ОКП») або лише малими («дск», «п») літерами:
# у «№430Петру Сергійовичу» «Петру» — ім'я. До 3.2.2 воно входило в номер,
# далі маскувалось як ім'я, і unmask не знаходив маску номера
# Одна велика літера після «/» з крапкою перед великою літерою
# («№БР57-К/І.Литвина», «№БР908-К/Б. Василівну», «№БР-174/99-К/П.К.
# Андріївну») — ініціал, а не індекс
_INDEX = (r"(?-i:[А-ЯІЇЄҐA-Z]{1,5}|[а-яіїєґa-z]{1,5})(?![А-Яа-яІіЇїЄєҐґA-Za-z'’ʼ])"
          r"(?!(?<=/[А-ЯІЇЄҐ])\.\s?(?-i:[А-ЯІЇЄҐ]))")


def glued_capitals_start_a_name(letters: str, after: str) -> bool:
    """Літери капсом упритул після числа «№…» — початок ПІБ, а не індекс
    номера: слово від чотирьох літер з голосною, за яким стоїть ім'я чи по
    батькові («№5ХМАРИ ВІТАЛІЯ БОГДАНОВИЧА», «№430МОРОЗ | Ользі»). «№45ОС
    від …», «№123ДСК Міністерства», «№12ВИХ Начальнику штабу» — індекс.
    Одне правило для номера й для розбору ПІБ: до 3.2.3 прізвище капсом
    входило в номер, а індекс перед словом з великої літери маскувався ще й
    як прізвище — і unmask не повертав ні того, ні того."""
    if len(letters) < 4 or not re.search('[АЕЄИІЇОУЮЯ]', letters):
        return False
    following = re.match(r'[\s|]+([^\s|]+)', after)
    if following is None:
        return False
    return _known_given_name(following.group(1)) or is_patronymic_word(following.group(1))


# Число після «№», до якого впритул стоять літери
_NUMBER_SIGN_BEFORE_RE = re.compile(r'№\s*\d+(?:[/-]\d+)*$')
_CAPITAL_INDEX_RE = re.compile(r"[А-ЯІЇЄҐ]{1,5}(?![А-Яа-яІіЇїЄєҐґA-Za-z'’ʼ])")
_RANK_WORDS: Dict[int, frozenset] = {}


def _rank_words() -> frozenset:
    """Усі слова, з яких складаються звання (нижній регістр)."""
    key = id(_cfg.ALL_RANK_FORMS)
    if key not in _RANK_WORDS:
        _RANK_WORDS[key] = frozenset(w for form in _cfg.ALL_RANK_FORMS for w in form.lower().split())
    return _RANK_WORDS[key]


def analyze_number_sign_context(text: str, match: re.Match) -> Optional[Dict]:
    """Аналізує контекст після символу №"""
    pos = match.end()
    after_text = text[pos:pos+100]

    # 1. №БР...
    if re.match(r'\s*БР', after_text, re.IGNORECASE):
        br_match = re.match(r'\s*БР[-\s]?(\d+(?:[/-]\d+)*(?:[/-]' + _INDEX + r')*)', after_text, re.IGNORECASE)
        if br_match:
            full_text = text[match.start():match.end() + len(br_match.group(0))]
            return {
                'type': 'br_complex',
                'full_text': full_text,
                'number_part': br_match.group(1),
                'start': match.start(),
                'end': match.end() + len(br_match.group(0))
            }

    # 2. № 123...
    number_match = re.match(r'\s*(\d+(?:[/-]\d+)*(?:[/-]?' + _INDEX + r')?)', after_text)
    if not number_match:
        return None
    glued = re.match(r'(\s*(\d+(?:[/-]\d+)*))([А-ЯІЇЄҐ]+)$', number_match.group(0))
    if glued and glued_capitals_start_a_name(glued.group(3), after_text[number_match.end():]):
        # Літери — початок ПІБ: номер без них
        number_match = re.match(re.escape(glued.group(1)), after_text) or number_match
        number_text = glued.group(2)
    else:
        number_text = number_match.group(1)

    # «№ 15.01.2025» — це дата (її маскує фаза дат); до 3.2.0 «15» бралось як
    # номер, і маска «№ 98.01.2025» лишала місяць і рік відкритими
    if re.match(r'\.\d{1,2}\.\d{2,4}(?!\d)', after_text[number_match.end():]):
        return None
    full_text = text[match.start():match.end() + len(number_match.group(0))]

    # 3. № 123дск / № 45/12/3п — БР; «№ 123-к» (кадровий наказ) з дефісом —
    # номер наказу (до 3.1.8 вважався БР і підпадав під прапорець БР)
    if re.search(r'(дск|п|к)$', number_text, re.IGNORECASE) and not re.search(r'-[пк]$', number_text, re.IGNORECASE):
        if number_text.count('/') >= 2:
            return {'type': 'br_with_slashes', 'full_text': full_text, 'number_part': number_text, 'start': match.start(), 'end': match.end() + len(number_match.group(0))}
        else:
            return {'type': 'br_with_suffix', 'full_text': full_text, 'number_part': number_text, 'start': match.start(), 'end': match.end() + len(number_match.group(0))}

    # 4. № 123/ОКП
    if re.search(r'[А-Яа-яІіЇїЄєҐґA-Za-z]', number_text):
        return {'type': 'order_with_letters', 'full_text': full_text, 'number_part': number_text, 'start': match.start(), 'end': match.end() + len(number_match.group(0))}

    # 5. № 123
    return {'type': 'order_simple', 'full_text': full_text, 'number_part': number_text, 'start': match.start(), 'end': match.end() + len(number_match.group(0))}

def analyze_br_keyword(text: str, match: re.Match) -> Optional[Dict]:
    """Аналізує контекст після слова БР"""
    pos = match.end()
    after_text = text[pos:pos+100]
    # «БР 566», «БР-566», «БР566», «БР: 566» (до 3.2.0 два останні лишались відкритими)
    # Індекс («дск», «п», «к») — до кінця слова: у «БР208Капітану» «К» — не він
    br_match = re.match(r'(?:\s*:\s*|[-\s])?(\d+(?:[/-]\d+)*(?:(?:дск|п|к)(?![^\W\d_]))?)', after_text, re.IGNORECASE)
    if br_match:
        return {
            'type': 'br_standalone',
            'full_text': match.group(0) + br_match.group(0),
            'number_part': br_match.group(1),
            'start': match.start(),
            'end': match.end() + len(br_match.group(0))
        }
    return None

def _csv_cells(line: str) -> str:
    """Клітинки CSV через кому впритул («Петренко,Іван,Петрович,сержант») і
    в лапках («"Петренко","Іван"») — як окремі слова."""
    line = re.sub(r'(?<=[^\W\d_]),(?=[^\W\d_])', ' ', line)
    return re.sub(r'"\s*[,;]?\s*"', ' ', line)


# Знак упритул між двома словами (не дефіс і не апостроф — вони частина
# слова; не крапка — скорочення): після нього починається нове слово. «/» —
# перед словом від двох літер чи ініціалом («в/ч», «п/п» — скорочення,
# «посада/старший», «Ігоровичу/Є.С. Зінченко» — ні)
# Слово — і службовий токен уже замаскованого фрагмента («___PIB_MASKED_2___»)
_GLUE_RE = re.compile(
    # Кома впритул до слова чи токена («Дмитрівна,майором», «…,___RANK_MASKED_1___»:
    # до 3.2.1 після заміни звання токеном по батькові лишалось приклеєним
    # до нього й відкритим)
    r',(?=[^\W\d])'
    r'|(?<=[^\W\d])[:=+—–•№\\*#~→…!?<>%&@^$](?=[^\W\d])'
    # Тире впритул після крапки, дужки чи лапки («Мороз Д.Д.—Дмитро МОРОЗ»):
    # до 3.2.2 «Д.Д.—Дмитро» було одним словом, і ім'я лишалось відкритим
    r'|(?<=[^\w\s])[—–](?=[^\W\d])'
    r'|(?<=[^\s/])/(?=[^\W\d]{2}|[А-ЯІЇЄҐ]\.)'
    # Число впритул перед словом («1991старшого матроса») — теж окреме слово
    r'|(?<=\d)(?=[^\W\d_])'
    # Крапка в кінці речення без пробілу («прибув.Петренко Іван Петрович»);
    # «І.Петренко», «ст.сержант», «м.Київ» — ініціал і скорочення
    r'|(?<=[а-яіїєґ]{2})\.(?=[А-ЯІЇЄҐ])')


# Маркер на початку слова: знак (не лапка, не дужка, не «*» і «/» — їх знімає
# strip_word; не крапка й кома), «1)», «а)», «1.» або «_» / «__» розмітки
# перед кириличним словом (службові токени — «___» і латинка)
_BULLET_RE = re.compile(
    r'(?:^|(?<=\s))(?:[^\w\s' + re.escape(_cfg.WRAP_CHARS + _cfg.APOSTROPHE_CHARS + _cfg.INVISIBLE_CHARS)
    + r'.,|;]+|(?:\d{1,3}|[а-яіїєґa-z])\)|\d{1,3}\.|_{1,2}(?=[А-ЯІЇЄҐа-яіїєґ]))(?=[^\W\d_])')


def _glue_space(m: "re.Match[str]") -> str:
    # «/» у слові з цифрою — частина номера («№ 957/ШТАБ», «№БР-7/5-К/2»);
    # службовий токен («___PIB_MASKED_2___») — не номер. Слово з великої
    # літери («№ 12/Петру Сергійовичу») чи ініціал після «/» — не індекс
    # номера (див. _INDEX), а нове слово: до 3.2.2 таке ім'я лишалось відкритим
    if m.group(0) == '/':
        word = m.string[:m.start()].rsplit(None, 1)[-1:]
        if word and not word[0].endswith('___') and any(ch.isdigit() for ch in word[0]):
            following = m.string[m.end():m.end() + 2]
            if not (len(following) == 2 and following[0].isupper() and (following[1].islower() or following[1] == '.')):
                return '/'
    if m.group(0) == '':
        # Літери впритул після числа «№…» — його індекс («№123ДСК
        # Міністерства»), а не нове слово: до 3.2.3 «ДСК Міністерства» було
        # ще й ПІБ, і unmask не повертав оригінал. Винятки — початок ПІБ
        # капсом («№430МОРОЗ | Ользі») і звання («№5МАЙОР КОВАЛЬ»). Малі
        # літери слів ПІБ не починають
        index = _CAPITAL_INDEX_RE.match(m.string, m.end())
        if (index and index.group(0).lower() not in _rank_words()
                and _NUMBER_SIGN_BEFORE_RE.search(m.string, max(0, m.start() - 40), m.start())
                and not glued_capitals_start_a_name(index.group(0), m.string[index.end():])):
            return ''
    return m.group(0) + ' '


def separate_glued(line: str) -> str:
    """Слова, приклеєні до знака, — окремими словами (для розбору рядка;
    у самому тексті нічого не міняється)."""
    # Знак упритул між словами («звання:старший матрос», «посада/старший
    # сержант»): до 3.2.1 «звання:старший» було одним словом, за звання
    # бралось лише «матрос», і unmask бачив у «старший моряк» інше, двослівне
    # звання й не відновлював його. «в/ч», «п/п» лишаються словами
    line = _GLUE_RE.sub(_glue_space, line)
    # Маркер переліку впритул до слова («-Петренко Іван Петрович», «•сержант
    # Коваль», «1)Петренко»): до 3.2.1 «-Петренко» не було словом ПІБ, і
    # прізвище лишалось відкритим, а звання після маркера не маскувалось
    return _BULLET_RE.sub(lambda m: m.group(0) + ' ', line)


def clean_line_before_parsing(line: str) -> str:
    # «|» таблиць — як пробіл (рушій потім знаходить слова ПІБ у рядку з
    # оригінальними роздільниками, див. engine.locate_words)
    line = line.replace('|', ' ')
    # CSV з Excel («Петренко;Іван;Петрович;сержант»): «;» впритул до
    # наступного слова — роздільник клітинок, як «|»; «; » у тексті й далі
    # завершує ПІБ. Кома впритул до слова — як «, ». До 3.2.0 клітинка
    # «Петрович;сержант;1234567890» була одним словом, і по батькові
    # лишалось відкритим
    line = re.sub(r';(?=\S)', ' ', line)
    line = _csv_cells(line)
    # Невидимі символи біля пробілу чи краю рядка («\u200cстарший матрос»)
    # — не частина слова; всередині слова лишаються: рушій шукає слова ПІБ у
    # справжньому рядку, і слово без них там не знайшлося б
    line = re.sub(r'(?:^|(?<=\s))[' + _cfg.INVISIBLE_CHARS + r']+|[' + _cfg.INVISIBLE_CHARS + r']+(?=\s|$)', '', line)
    line = separate_glued(line)
    # Видаляємо нумерацію пунктів на початку рядка: "20.1.2.1.", "1.", "1.2.", "3.2." тощо
    line = re.sub(r'^\s*(?:\d+\.)+\s*', '', line)
    line = re.sub(r'\d{1,2}[.!]\d{1,2}\.\d{4}', '', line)
    line = re.sub(r'\s+року\s+', ' ', line, flags=re.IGNORECASE)
    line = re.sub(r'\s+', ' ', line)
    return line.strip()

def extract_identifier_from_line(line: str) -> Optional[str]:
    words = line.strip().split()
    if not words: return None
    last_word = words[-1]
    if re.match(r'^[A-Za-zА-Яа-яІіЇїЄєΐё]*\d+[\w\-]*$', last_word):
        return normalize_identifier(last_word)
    return None

def fold_rank_homoglyphs(text: str) -> str:
    """Нижній регістр *text*, де в кожному слові з кирилицею латинські
    літери-двійники замінено кириличними (довжина не змінюється)."""
    if text.isascii() or not _LATIN_RE.search(text):
        return text.lower()
    return _WORD_OR_GAP_RE.sub(lambda m: fold_homoglyphs(m.group(0)), text)


_LATIN_RE = re.compile(r"[A-Za-z]")
_RANK_NUMBER_RE = re.compile(r"(?<![\w-])([123])\s+(рангу)(?![\w-])")


# Скорочення першого слова звання: «ст. сержант», «мол. лейтенанта», «гол.
# старшині». Повне слово — у відмінку наступного: {(скорочення, наступне
# слово): перше слово форми звання}
_RANK_ABBREVIATION_STEMS = {"ст": "старш", "мол": "молодш", "гол": "головн"}
_RANK_ABBREVIATIONS: Dict[int, Dict[Tuple[str, str], str]] = {}
_RANK_ABBREVIATION_RE = re.compile(r"(?<![\w.-])(ст|мол|гол)\.[ \t\u00a0]+([^\W\d_]+(?:-[^\W\d_]+)*)", re.IGNORECASE)


def _rank_abbreviations() -> Dict[Tuple[str, str], str]:
    key = id(_cfg.ALL_RANK_FORMS)
    if key not in _RANK_ABBREVIATIONS:
        table: Dict[Tuple[str, str], str] = {}
        for form in _cfg.ALL_RANK_FORMS:
            words = form.lower().split()
            if len(words) < 2:
                continue
            for short, stem in _RANK_ABBREVIATION_STEMS.items():
                if words[0].startswith(stem):
                    table.setdefault((short, words[1]), words[0])
        _RANK_ABBREVIATIONS[key] = table
    return _RANK_ABBREVIATIONS[key]


# Скорочене звання: «к-н», «л-т», «п/п-к» з відмінковим закінченням («к-на
# Петренка», «л-ту Ковалю»), «серж.», «прап.» з крапкою, «ген.-майор». До
# 3.3.0 такі слова званнями не вважались: звання лишалось відкритим, а одне
# прізвище після нього («к-н Петренко прибув») не маскувалось
_SHORT_RANK_STEMS = {
    "к-н": "капітан", "л-т": "лейтенант", "м-р": "майор", "п-к": "полковник", "п/п-к": "підполковник",
    "підп-к": "підполковник", "с-т": "сержант", "с-нт": "сержант", "пр-к": "прапорщик",
}
_SHORT_RANK_ENDINGS = {"": "nominative", "а": "genitive", "у": "dative", "ом": "instrumental", "ові": "dative"}
_SHORT_RANK_RE = re.compile("(" + "|".join(re.escape(stem) for stem in sorted(_SHORT_RANK_STEMS, key=len, reverse=True))
                            + ")(а|у|ом|ові)?")
# З крапкою відмінка не видно: звання — у називному
_DOTTED_RANKS = {"серж": "сержант", "прап": "прапорщик", "солд": "солдат", "ряд": "рядовий", "лейт": "лейтенант",
                 "підполк": "підполковник"}
_GENERAL_RE = re.compile(r"ген\.?-(.+)")


def expand_short_rank(word: str, dotted: bool = False) -> Optional[str]:
    """Повна форма скороченого звання в нижньому регістрі («к-на» →
    «капітана», «ген.-м-р» → «генерал-майор») або None. *dotted* — у тексті
    після слова стоїть крапка («серж.»)."""
    low = fold_rank_homoglyphs(word.lower().rstrip("."))
    general = _GENERAL_RE.fullmatch(low)
    if general:
        low = general.group(1)
    short = _SHORT_RANK_RE.fullmatch(low)
    if short:
        full = _cfg.RANK_DECLENSIONS[_SHORT_RANK_STEMS[short.group(1)]][_SHORT_RANK_ENDINGS[short.group(2) or ""]]
    elif dotted and not general and low in _DOTTED_RANKS:
        full = _DOTTED_RANKS[low]
    elif general:
        full = low
    else:
        return None
    if general:
        full = "генерал-" + full
    return full if full in _cfg.ALL_RANK_FORMS_LOWER else None


def has_short_rank(line: str) -> bool:
    """У рядку є скорочене звання («к-н Петренко», «серж. Коваль»)."""
    if "-" not in line and "." not in line:
        return False
    return any(expand_short_rank(strip_word(word, leading_punct=True), word.rstrip(_SHORT_RANK_WRAP).endswith("."))
               for word in line.split() if "-" in word or word.endswith((".", ".,", ".)")))


_SHORT_RANK_WRAP = ''.join(_cfg.WRAP_CHARS) + ",;:)"


def expand_rank_abbreviation(short: str, following: str) -> Optional[str]:
    """«ст.» перед «лейтенанта» → «старшого»; None — не скорочення звання
    («ст. 26», «ст. Київ»)."""
    return _rank_abbreviations().get((short.lower().rstrip("."), fold_rank_homoglyphs(following.lower())))


def fold_rank_spelling(text: str) -> str:
    """fold_rank_homoglyphs і запис «капітан 1 рангу» як у переліку форм —
    «капітан 1-го рангу»; «ст. сержант» — «старший сержант» (точне написання
    зберігає mapping, ключ «exact»)."""
    folded = _RANK_NUMBER_RE.sub(r"\1-го \2", fold_rank_homoglyphs(text))
    # «к-на» → «капітана», «серж.» → «сержант» (потім «ст. л-т» → «старший лейтенант»)
    if "-" in folded or "." in folded:
        folded = " ".join(expand_short_rank(word, word.endswith(".")) or word for word in folded.split(" "))

    def _full(m: "re.Match[str]") -> str:
        word = expand_rank_abbreviation(m.group(1), m.group(2))
        return f"{word} {m.group(2)}" if word else m.group(0)
    return _RANK_ABBREVIATION_RE.sub(_full, folded)
_WORD_OR_GAP_RE = re.compile(r"\S+")


def extract_base_rank(full_rank_text: str) -> Tuple[str, str]:
    if not full_rank_text: return full_rank_text, ""
    service_type_phrases = ['медичної служби', 'юстиції']
    status_phrases = ['у відставці', 'в запасі', 'у запасі', 'на пенсії', 'в резерві', 'у резерві',
                      'запасу', 'резерву']
    full_rank_lower = full_rank_text.lower()
    base_rank = full_rank_text
    additional_parts = []

    for phrase in service_type_phrases:
        if phrase in full_rank_lower:
            phrase_index = full_rank_lower.find(phrase)
            base_rank = full_rank_text[:phrase_index].strip()
            additional_parts.append(full_rank_text[phrase_index:phrase_index + len(phrase)])
            remaining_text = full_rank_text[phrase_index + len(phrase):].strip()
            full_rank_lower = remaining_text.lower()
            full_rank_text = remaining_text
            break

    for phrase in status_phrases:
        if phrase in full_rank_lower:
            if not additional_parts:
                phrase_index = full_rank_text.lower().find(phrase)
                base_rank = full_rank_text[:phrase_index].strip()
            additional_parts.append(full_rank_text[full_rank_text.lower().find(phrase):full_rank_text.lower().find(phrase) + len(phrase)])
            break

    additional = ' '.join(additional_parts) if additional_parts else ""
    return base_rank, additional

def looks_like_pib_line(line: str) -> bool:
    if not line or len(line.strip()) < 6: return False
    line_clean = WORD_SEPARATOR_RE.sub(' ', separate_glued(_csv_cells(line))).strip()
    line_lower = line_clean.lower()

    if line_clean.startswith('===') or line_clean.startswith('---'): return False
    words = line_clean.split()
    # «НАКАЗУЮ:» — заголовок; «ПЕТРЕНКО ІВАН ПЕТРОВИЧ:» — ні (до 3.2.1 ім'я
    # та по батькові в такому рядку лишались відкритими)
    if re.match(r'^[А-ЯҐЄІЇA-Z\s]+:\s*$', line_clean) and not has_full_pib(words): return False

    normalized = fold_rank_homoglyphs(normalize_string(line_clean))
    has_rank = any(rank in normalized for rank in _cfg.RANKS_LIST) or has_short_rank(line_clean)

    # Повний ПІБ (…Прізвище Ім'я По-батькові…) — маскуємо завжди: і в рядку
    # капсом («КОВАЛЬ ТЕТЯНА СЕРГІЇВНА» — підпис), і після «Згідно з рапортом»,
    # і поруч зі «статуту». До 3.1.7 такі рядки лишались відкритими
    if has_full_pib(words): return True
    # Відоме ім'я + по батькові («Шановний Олегу Петровичу!», «Згідно … Петро
    # Іванович») — теж сильна ознака (v3.1.13)
    if has_name_patronymic_pair(words): return True

    if not has_rank:
        # Рядок капсом без звання і без ПІБ — заголовок («НАКАЗ КОМАНДИРА…»);
        # але «КОВАЛЬ ТЕТЯНА — ІВАНОВ ПЕТРО» містить відомі імена (v3.1.17)
        if line_clean.isupper() and len(words) >= 3:
            if (not re.search(r'\b\d{10}\b|\b\d{9}\b|[А-ЯA-Z]{2}\s*-?\s*\d{6}\b', line_clean)
                    and not _caps_line_has_known_name(words)):
                return False

    # Звання — сильний контекст: «Відповідно до рапорту старшого сержанта
    # Мазуренка…», «Згідно з наказом №12 лейтенант Петренко…» — типові
    # зачини військових документів, і раніше такі рядки пропускались
    # ЦІЛКОМ (ПІБ лишався відкритим). Канцелярські звороти на місці ПІБ
    # («Наказ Міністерства…») відсікає parse_hybrid_line (bad_words)
    if has_rank: return True

    # «Згідно…», «Відповідно…», «На підставі…» — зачин із назвами актів і
    # установ з великої літери, тож двох слів з великої тут замало. Відоме ім'я
    # поруч з іншим таким словом («Згідно з рапортом Петренка Івана», «…Олег
    # КОВАЛЬ») — особа; до 3.2.2 ім'я в такому рядку лишалось відкритим
    exclude_starts = ['відповідно', 'згідно', 'на підставі']
    for start in exclude_starts:
        if line_lower.startswith(start): return _known_name_next_to_name(words)

    if len(line_clean) < 100:
        legal_terms = ['статуту', 'кодексу', 'закону', 'указу']
        for term in legal_terms:
            if term in line_lower: return False

    # У лапках два слова з великої — частіше назва («Золота Зірка»), але
    # відоме ім'я з прізвищем КАПСОМ («Юлія ПЕТРЕНКО») — особа; до 3.2.2
    # такий підпис у лапках лишався відкритим
    if _quoted_name_and_caps_surname(words): return True

    capitalize_sequence = 0
    max_sequence = 0
    for word in words:
        # Слово без дужок, розмітки й розділових знаків: до 3.2.1 знімались лише
        # розділові, і «(Петренко Іван)», «**Петренко Іван**» лишались
        # відкритими. Слово після відкривної лапки не рахується, як і раніше:
        # два слова з великої в лапках — частіше назва («Золота Зірка»)
        if word.lstrip(',.!?;:')[:1] in _cfg.QUOTE_CHARS + _cfg.APOSTROPHE_CHARS:
            capitalize_sequence = 0
            continue
        clean_word = strip_word(word, leading_punct=True)
        if (clean_word and (len(clean_word) > 2 or is_short_known_name(clean_word))
                and clean_word[0].isupper() and looks_like_name(clean_word)):
            capitalize_sequence += 1
            max_sequence = max(max_sequence, capitalize_sequence)
        else:
            capitalize_sequence = 0

    if max_sequence >= 2: return True
    if re.search(r'\b\d{10}\b|\b\d{9}\b|[А-ЯA-Z]{2}\s*-?\s*\d{6}\b', line_clean): return True
    return False

def _is_given_name(word: str) -> bool:
    """Відоме ім'я з великої літери (не капсом)."""
    return (len(word) > 2 or is_short_known_name(word)) and word[0].isupper() and word[1:].islower() \
        and looks_like_name(word) and analyze_name(word).known


def _known_name_next_to_name(words: List[str]) -> bool:
    """Відоме ім'я поруч зі словом, схожим на прізвище: «Петренка Івана»,
    «Іван ПЕТРЕНКО». Слово перед іменем не має закінчувати речення."""
    clean = [_strip_word(w) for w in words]
    for i, word in enumerate(clean):
        if not _is_given_name(word):
            continue
        before = clean[i - 1] if i > 0 and not ends_clause(words[i - 1]) else ""
        after = clean[i + 1] if i + 1 < len(clean) and not ends_clause(words[i]) else ""
        for other in (before, after):
            if len(other) > 2 and other[0].isupper() and looks_like_name(other):
                return True
    return False


def _quoted_name_and_caps_surname(words: List[str]) -> bool:
    """«"Юлія ПЕТРЕНКО"»: після відкривної лапки — відоме ім'я, за ним прізвище капсом."""
    for word, following in zip(words, words[1:]):
        if word.lstrip(',.!?;:')[:1] not in _cfg.QUOTE_CHARS + _cfg.APOSTROPHE_CHARS:
            continue
        surname = _strip_word(following)
        if _is_given_name(_strip_word(word)) and len(surname) > 2 and _caps_word(surname) \
                and looks_like_name(surname) and not is_patronymic_word(surname):
            return True
    return False


def _caps_line_has_known_name(words: List[str]) -> bool:
    """У рядку капсом є відоме ім'я поруч із іншим словом-кандидатом
    («КОВАЛЬ ТЕТЯНА — ІВАНОВ ПЕТРО») — це перелік осіб, а не заголовок."""
    clean = [_strip_word(w) for w in words]
    for i, w in enumerate(clean):
        if len(w) < 3 or not looks_like_name(w) or not analyze_name(w).known:
            continue
        neighbours = [clean[j] for j in (i - 1, i + 1) if 0 <= j < len(clean)]
        if any(n and looks_like_name(n) and _caps_word(n) for n in neighbours):
            return True
    return False


def _rank_tail_length(words_after: List[str], service_taken: bool = False) -> int:
    """Скільки слів після звання належать до нього: «медичної служби»,
    «юстиції», «у відставці», «запасу» … *service_taken* — рід служби вже є
    в самій формі звання («підполковник медичної служби»)."""
    additional_words = 0
    # Один рід служби, як його й розбирає extract_base_rank: до 3.2.2 у
    # «підполковнику медичної служби юстиції» до звання входили обидва, а
    # маска мала лише перший — «юстиції» з тексту зникало
    if service_taken:
        pass
    elif len(words_after) >= 2 and ' '.join(words_after[:2]) == 'медичної служби':
        additional_words += 2
        words_after = words_after[2:]
    elif words_after and words_after[0] == 'юстиції':
        additional_words += 1
        words_after = words_after[1:]
    if words_after and words_after[0] in ['у', 'в', 'на']:
        if len(words_after) > 1 and words_after[1] in ['відставці', 'запасі', 'пенсії', 'резерві']:
            additional_words += 2
    elif words_after and words_after[0] in ['запасу', 'резерву']:
        # «майор запасу Петренко …» (до 3.2.0 звання лишалось відкритим)
        additional_words += 1
    return additional_words


def _short_rank_of(part: str) -> Optional[str]:
    """Повна форма, якщо слово рядка — скорочене звання (див. expand_short_rank)."""
    if "-" not in part and not part.rstrip(_SHORT_RANK_WRAP).endswith("."):
        return None
    return expand_short_rank(strip_word(part, leading_punct=True), part.rstrip(_SHORT_RANK_WRAP).endswith("."))


def parse_hybrid_line(line: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    line = line.strip()
    if not line: return None, None, None
    line = clean_line_before_parsing(line)
    identifier = extract_identifier_from_line(line)
    if identifier:
        words = line.split()
        line = ' '.join(words[:-1])
    parts = line.strip().split()
    if not parts: return None, None, identifier
    if parts and parts[0].isdigit(): parts = parts[1:]
    if not parts: return None, None, identifier

    # Нормалізуємо ПОСЛІВНО і пам'ятаємо, якому слову з parts належить кожен
    # символ. Раніше позиція звання рахувалась за словами normalize_string(line),
    # а та розбиває «Г.Г.», «т.ч.» на кілька слів: після таких слів індекс
    # зсувався відносно parts, і за звання бралось сусіднє слово («сержанта
    # Мазуренка», «Коваля»), а ПІБ — не той. Так само зсув давав номер на
    # початку рядка (відкинутий із parts, але не з нормалізованого рядка).
    chunks: List[str] = []
    char_tok: List[int] = []     # символ normalized_line → індекс у parts (-1 — роздільник)
    tok_start: Set[int] = set()  # позиції, з яких починається слово parts
    for i, part in enumerate(parts):
        # «*старший матрос …*», «/старшому моряку …/»: без цього звання
        # знаходилось без першого слова («матрос» → «моряк»), а unmask бачив
        # у «*старший моряк» інше, двослівне звання й не відновлював його
        # Латинська літера-двійник у званні («cтарший лейтенант» з латинською
        # «c») — як кирилична: до 3.2.1 званням вважалось лише «лейтенант», а
        # «cтарший» маскувалось як прізвище
        norm = fold_rank_homoglyphs(normalize_string(strip_word(part, leading_punct=True)))
        if not norm:
            continue
        # «капітан 1 рангу» — так звання записано в законі; у переліку форм
        # воно «капітан 1-го рангу». До 3.2.2 запис без «-го» званням не
        # вважався і лишався відкритим
        if norm in ('1', '2', '3') and i + 1 < len(parts) \
                and normalize_string(strip_word(parts[i + 1], leading_punct=True)) == 'рангу':
            norm += '-го'
        # «ст. сержант», «мол. лейтенанта»: скорочене перше слово звання. До
        # 3.2.4 званням був лише «сержант», і маска «ст. старший сержант»
        # лишала скорочення поруч із двослівним званням
        short = _short_rank_of(part)
        if short:
            norm = short
        if norm in _RANK_ABBREVIATION_STEMS and part.endswith('.') and i + 1 < len(parts):
            following = (_short_rank_of(parts[i + 1])
                         or normalize_string(strip_word(parts[i + 1], leading_punct=True)))
            full = expand_rank_abbreviation(norm, following)
            if full:
                norm = full
        if chunks:
            char_tok.append(-1)
        tok_start.add(len(char_tok))
        char_tok.extend([i] * len(norm))
        chunks.append(norm)
    # Пробіл у кінці: звання шукається як «форма + пробіл», і звання в кінці
    # рядка інакше не знаходилось — у «капітана 3-го рангу СТАРШОГО
    # ЛЕЙТЕНАНТА» «СТАРШОГО» до 3.2.2 маскувалось як прізвище, а відкрите
    # «ЛЕЙТЕНАНТА» unmask брав за маску іншого звання
    normalized_line = ' '.join(chunks) + ' '
    char_tok.append(-1)

    pib_start_index = -1
    found_rank = None
    found_rank_original_case = None
    rank_position = -1
    rank_matches = []

    for rank_form in _cfg.ALL_RANK_FORMS:
        rank_pattern = rank_form + ' '
        rank_index = normalized_line.find(rank_pattern)
        # Усі входження форми, а не лише перше: до 3.2.1 у «…доповів старший
        # лейтенант<новий рядок>Старший лейтенант Мороз Ігор Петрович» друге
        # «Старший» бралось за прізвище, а званням особи ставало «лейтенант»
        while rank_index != -1:
            # Звання — лише цілими словами: «майора» всередині «генерал-майора»
            # чи «солдата» всередині «Солдатенка» — не звання
            end = rank_index + len(rank_form)
            if rank_index in tok_start and char_tok[end] == -1:
                first_tok = char_tok[rank_index]
                last_tok = char_tok[rank_index + len(rank_form) - 1]
                additional_words = _rank_tail_length(normalized_line[rank_index + len(rank_pattern):].split(),
                                                     rank_form.endswith(('медичної служби', 'юстиції')))
                rank_matches.append((rank_index, rank_form, first_tok, last_tok - first_tok + 1 + additional_words))
            rank_index = normalized_line.find(rank_pattern, rank_index + 1)

    if rank_matches:
        rank_matches.sort(key=lambda x: x[0])
        rank_index, found_rank, rank_position, rank_word_count = rank_matches[0]
        pib_start_index = rank_position + rank_word_count
        # Одразу за званням — ще одне звання з кількох слів («…капітаном
        # СТАРШИЙ ЛЕЙТЕНАНТ ПИЛИП'ЮК…», рядки, склеєні на час розбору): ПІБ
        # іде після нього, і звання особи — воно. До 3.2.0 «СТАРШИЙ»
        # маскувалось як прізвище. Звання з одного слова («капітан Майор Іван
        # Іванович») може бути прізвищем, тож його не пропускаємо
        multiword = {m[2]: m for m in rank_matches if len(m[1].split()) > 1}
        while pib_start_index in multiword and multiword[pib_start_index][2] != rank_position:
            rank_index, found_rank, rank_position, rank_word_count = multiword[pib_start_index]
            pib_start_index = rank_position + rank_word_count
        rank_words = [strip_word(w) for w in
                      parts[rank_position:rank_position + rank_word_count]]
        # Скорочення «ст.», «серж.» — з крапкою, як у рядку: інакше звання в ньому не знайти
        for k, word in enumerate(rank_words):
            raw = parts[rank_position + k].rstrip(''.join(_cfg.WRAP_CHARS))
            if raw.endswith('.') and not word.endswith('.') and (
                    (k == 0 and word.lower() in _RANK_ABBREVIATION_STEMS) or word.lower() in _DOTTED_RANKS):
                rank_words[k] += '.'
        found_rank_original_case = ' '.join(rank_words) if rank_words else found_rank

    # Кандидати на початок ПІБ: після звання (пріоритет), далі — кожен
    # якір у рядку. Раніше брався лише ПЕРШИЙ якір; якщо за ним не було
    # ≥2 слів імені (наприклад, «Сірченко Е.Г.» — уже замаскована фаза
    # ініціалів), увесь рядок кидався і справжній ПІБ далі лишався відкритим.
    # Якорі — по всьому рядку, крім слів звань: до 3.1.20 включно бралися лише
    # якорі ПІСЛЯ першого звання, і «Петренко Іван Іванович доповів
    # капітану про виконання» лишалось відкритим цілком (звання знайдено,
    # після нього ПІБ немає, а ПІБ перед ним не розглядався)
    rank_tokens: Set[int] = set()
    # Слова звань із кількох слів — ніколи не слова ПІБ («Морозу Головному
    # майстер-сержанту»: до 3.2.2 «Головному» маскувалось як по батькові, а
    # звання лишалось без першого слова, і unmask його не відновлював).
    # Звання з одного слова може бути прізвищем (Майор, Сотник)
    multiword_rank_tokens: Set[int] = set()
    for _r_index, r_form, r_first, r_count in rank_matches:
        rank_tokens.update(range(r_first, r_first + r_count))
        if len(r_form.split()) > 1:
            multiword_rank_tokens.update(range(r_first, r_first + r_count))
    starts = []
    if pib_start_index != -1:
        starts.append((pib_start_index, True))
    for i, part in enumerate(parts):
        if i != pib_start_index and i not in rank_tokens and (
                is_pib_anchor(part) or is_short_known_name(strip_word(part, leading_punct=True))):
            starts.append((i, False))
    if not starts: return None, None, identifier

    if found_rank:
        rank = found_rank_original_case if found_rank_original_case else found_rank
    else:
        rank = ""

    if rank and len(rank) > 60: return None, None, identifier
    if rank:
        rank_without_number = re.sub(r'^\d+\.\s*', '', rank)
        if re.search(r'\d{2,}', rank_without_number): return None, None, identifier

    pib = None
    strong_only = False
    for start, after_rank in starts:
        pib_words = _extract_pib_words(parts, start, after_rank, multiword_rank_tokens)
        if not pib_words:
            continue
        # Посада чи назва підрозділу капсом без по батькові — не ПІБ (v3.1.17).
        # Кандидат із по батькові у вікні («НАКАЗУ БІЛИЙ Тарас Васильович») —
        # не назва, навіть коли капсом стоїть і заголовок перед ним (після 3.1.20)
        if (not after_rank and _caps_block_without_patronymic(parts, start)
                and not _strong_pib_words(pib_words)):
            continue
        # «Заява Петренка Олега Петровича», «Характеристика Коваль Тетяни
        # Сергіївни»: слово з великої перед ПІБ потрапляло у вікно з трьох
        # слів, і справжнє по батькові лишалось відкритим, а прізвище
        # маскувалось як ім'я. Якщо наступне за вікном слово — по батькові,
        # вікно зсувається на нього (v3.1.13)
        # Після звання так само: «старший матрос Хмара, Мельник Сергій
        # Іванович» — перше слово є прізвищем особи зі званням, а три наступні
        # — інша особа. До 3.2.2 вікно лишалось на місці: «Мельник» діставало
        # маску імені, «Сергій» — по батькові, а «Іванович» лишалось відкритим
        if (len(pib_words) == 3 and start + 3 < len(parts)
                and not is_patronymic_word(pib_words[2], pib_words[1])
                and not is_patronymic_word(pib_words[1], pib_words[0])
                and looks_like_name(parts[start + 3]) and is_patronymic_word(parts[start + 3], pib_words[2])):
            shifted = _extract_pib_words(parts, start + 1, False, multiword_rank_tokens)
            if len(shifted) == 3:
                pib_words = pib_words[:1] if after_rank else shifted
        if (len(pib_words) == 3 and not after_rank and start + 3 < len(parts)
                and _surname_follows_name(parts, start)):
            shifted = _extract_pib_words(parts, start + 1, False, multiword_rank_tokens)
            if len(shifted) == 3:
                pib_words = shifted
        # Закінчення слів не відповідають ролям («Маскувальником Імітаційного»,
        # «Старшого Петро») — не ПІБ (v3.1.17)
        if not roles_plausible(pib_words, after_rank):
            continue
        if not after_rank and _latin_words_without_a_name(pib_words):
            continue
        candidate = " ".join(pib_words)
        if _BAD_WORD_RE.search(candidate):
            # Канцелярський зворот («Наказ Міністерства Оборони…») — не ПІБ.
            # Далі в рядку приймаємо лише сильних кандидатів (після звання
            # або з по батькові), щоб «Міністерства Оборони» не стало ПІБ,
            # а «… капітан Петренко Іван Іванович» у тому ж рядку — маскувалось
            strong_only = True
            continue
        if strong_only and not after_rank and not _strong_pib_words(pib_words):
            continue
        # Одне слово приймаємо ЛИШЕ одразу після звання («рядовий Іванов прибув»,
        # «рядовий Кіт»): звання — сильний контекст, що далі стоїть прізвище
        if len(pib_words) >= 2 or (after_rank and len(pib_words[0]) >= 3):
            pib = candidate
            # ПІБ знайдено за якорем, а не після звання: звання належить
            # особі, лише якщо стоїть упритул перед ПІБ. До 3.1.9 бралось
            # перше звання рядка — «рядовий склад … солдат Коваль Олег
            # Петрович» маскувало «рядовий», а «солдат» лишало
            if not after_rank:
                rank = _adjacent_rank(parts, start, rank_matches)
            break

    if rank and not pib and not identifier: return None, None, None

    return rank, pib, identifier


def _caps_block_without_patronymic(parts: List[str], start: int) -> bool:
    """Три і більше слів КАПСОМ поспіль без по батькові — посада чи назва
    підрозділу («на посаду МАСКУВАЛЬНИКОМ ІМІТАЦІЙНОГО ВІДДІЛЕННЯ ІНЖЕНЕРНО-
    МАСКУВАЛЬНОГО ВЗВОДУ»), а не ПІБ: справжнє ПІБ капсом має по батькові
    («ПЕТРЕНКО ОЛЕГ ПЕТРОВИЧ», «ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ») або звання перед
    собою. До 3.1.17 назва посади маскувалась як «МАСАҐАНИКОМ ІГОР ОРЕСТОВИЧ»."""
    # Блок рахується в обидва боки від початку кандидата: «СТАРШОГО ОПЕРАТОРА
    # РОЗРАХУНКУ» відкидалось із першого слова, а з другого («ОПЕРАТОРА
    # РОЗРАХУНКУ») знову бралось за ПІБ. Кандидат не капсом — не частина
    # блоку: «ВИТЯГ З НАКАЗУ Коваль Сергій Васильович» (до 3.1.20 включно прізвище
    # лишалось відкритим, бо капсом стояв заголовок перед ним)
    if not _caps_word(parts[start]):
        return False
    begin = start
    while begin > 0 and _caps_word(parts[begin - 1]) and not ends_clause(parts[begin - 1]):
        begin -= 1
    run: List[str] = []
    for word in parts[begin:]:
        if not _caps_word(word):
            break
        run.append(_strip_word(word))
        if ends_clause(word):
            break
    if len(run) < 3:
        return False
    return not any(is_patronymic_word(w, run[i - 1]) for i, w in enumerate(run) if i >= 1)


def _caps_word(word: str) -> bool:
    letters = re.sub(r"[-']", "", _strip_word(word))
    return bool(letters) and letters.isalpha() and letters.isupper()


_NOT_A_FIRST_NAME_ENDINGS = ('ого', 'ому', 'ього', 'ьому')
# -их/-ів — множина прикметників та іменників («Авіаційних», «Комплексів»);
# імена з такими закінченнями є (Яків), тож вони мають бути відомими
_PLURAL_LIKE_ENDINGS = ('их', 'іх', 'ів', 'їв')
_INSTRUMENTAL_NAME_ENDINGS = ('ом', 'ем', 'єм', 'ою', 'ею', 'єю')


def roles_plausible(pib_words: List[str], after_rank: bool = False) -> bool:
    """Морфологія слів ПІБ відповідає їхнім ролям (v3.1.17):

    - ім'я не закінчується на -ого/-ому («ІМІТАЦІЙНОГО», «Старшого»), а на
      -их/-ів («Авіаційних», «Комплексів») — лише якщо це відоме ім'я (Яків);
    - прізвище в орудному відмінку (-ом/-ем, «Маскувальником», «Начальником»)
      потребує імені в орудному («Петренком Олегом»); прізвище-прикметник
      у родовому/давальному («Ковальського») — імені не в називному;
    - два слова КАПСОМ без звання і без по батькові («ПОМІЧНИКА
      ГРАНАТОМЕТНИКА», «ЗАХИСНИКУ ВІТЧИЗНИ») — ПІБ лише з відомим іменем
      («КОВАЛЬ ТЕТЯНА»): капс не дає інших ознак.
    Одне слово (прізвище після звання) не перевіряється."""
    if len(pib_words) < 2:
        return True
    surname, name, patronymic, _order = assign_pib_roles(pib_words)
    name_low = fold_homoglyphs(_strip_word(name))
    # Відоме ім'я в давальному на «-ому» («Пахому») — не прикметник: до 3.2.2
    # «сержанту Кучеру Пахому Леонідовичу» лишалось відкритим цілком
    if name_low.endswith(_NOT_A_FIRST_NAME_ENDINGS) and not analyze_name(name_low).known:
        return False
    if name_low.endswith(_PLURAL_LIKE_ENDINGS) and not analyze_name(name_low).known:
        return False
    if (not after_rank and not patronymic and len(pib_words) == 2 and all(_caps_word(w) for w in pib_words)
            and not analyze_name(name_low).known):
        return False
    if surname:
        surname_low = fold_homoglyphs(_strip_word(surname))
        if len(surname_low) >= 7 and surname_low.endswith(('ом', 'ем')) \
                and not name_low.endswith(_INSTRUMENTAL_NAME_ENDINGS):
            return False
        if surname_low.endswith(('ого', 'ього', 'ому', 'ьому')):
            # Відмінок імені — за по батькові, якщо воно є: «Білого Ярослава
            # Миколайовича» — родовий від Ярослав, а не жіноче «Ярослава» в
            # називному (до 3.1.20 включно прізвище лишалось відкритим)
            pat_case = analyze_patronymic(patronymic).case if patronymic else None
            if pat_case:
                name_cases = {pat_case}
            else:
                # «Білого Олександра» — родовий від Олександр, хоч «Олександра»
                # є й називним жіночого імені: форма годиться, якщо вона
                # непряма хоч для одного роду (до 3.2.3 ім'я лишалось відкритим)
                readings = [analyze_name(name_low, gender) for gender in ('male', 'female')]
                name_cases = {r.case for r in readings if r.known} or {analyze_name(name_low).case}
            if name_cases == {'nominative'}:
                return False
    return True


def _strong_pib_words(pib_words: List[str]) -> bool:
    """Кандидат із по батькові: повне ПІБ у будь-якому порядку або пара
    «відоме ім'я + по батькові»."""
    if len(pib_words) == 3:
        return has_full_pib(pib_words)
    if len(pib_words) == 2:
        return has_name_patronymic_pair(pib_words)
    return False


def _adjacent_rank(parts: List[str], start: int, rank_matches) -> str:
    """Звання, що стоїть упритул перед словом parts[start] (1–4 слова, у
    регістрі оригіналу), або "" — якщо його там немає. rank_matches містить
    лише перше входження кожної форми, тож спершу дивимось на самі слова."""
    for k in range(min(4, start), 0, -1):
        words = [strip_word(w, leading_punct=True) for w in parts[start - k:start]]
        phrase = ' '.join(words)
        if phrase.lower() in _cfg.RANKS_LIST_LOWER:
            return phrase
    for _idx, rank_form, pos, count in rank_matches:
        if pos + count == start:
            words = [strip_word(w) for w in parts[pos:pos + count]]
            return ' '.join(words) if words else rank_form
    return ""


def _rank_word_as_surname(word: str, next_word: Optional[str]) -> bool:
    """«капітан Майор Іван Іванович»: слово-звання з великої літери одразу
    після справжнього звання і перед іменем — це прізвище (Майор, Сотник,
    Полковник — реальні українські прізвища)."""
    clean = strip_word(word)
    if len(clean) < 3 or clean.lower() not in _cfg.RANKS_LIST_LOWER:
        return False
    if not (clean[0].isupper() and clean[1:].islower()):
        return False
    if not next_word:
        return False
    return looks_like_name(next_word)


_OPENING = '([{<«„“'


def _extract_pib_words(parts, start: int, after_rank: bool, blocked: Optional[Set[int]] = None):
    pib_words = []
    for idx, word in enumerate(parts[start:start + 3]):
        # Відкривна дужка чи лапка посеред ПІБ починає нове («Доповів [Петро
        # БІЛИЙ]»): до 3.2.1 «Доповів Петро БІЛИЙ» бралось як одне ПІБ, у
        # тексті не знаходилось, і рядок лишався відкритим цілком
        if idx > 0 and word[:1] in _OPENING:
            break
        # Слово звання з кількох слів — не слово ПІБ
        if idx > 0 and blocked and start + idx in blocked:
            break
        clean = strip_word(word)
        # Одразу після звання стоїть прізвище, а не дієслово: «сержанта
        # Лопати Івана» (до 3.2.2 «Лопати» бралось за інфінітив, і ПІБ
        # лишався відкритим)
        if looks_like_name(word, verbs=not (after_rank and idx == 0)):
            pib_words.append(clean)
        elif idx == 0 and after_rank and _rank_word_as_surname(
                word, parts[start + 1] if start + 1 < len(parts) else None):
            pib_words.append(clean)
        else:
            break
        # Розділовий знак після слова завершує ПІБ: «Сергійович, ІПН …» —
        # інакше наступне слово з великої приклеювалось, і зібраний рядок
        # не існував у тексті (заміна не спрацьовувала)
        if ends_clause(word):
            break
    # «Сергій РУДЕНКО<таб>Василь ДОРОШЕНКО»: ім'я, ПРІЗВИЩЕ капсом і ще одне
    # слово, що не є по батькові, — це вже наступна особа. До 3.2.1 «Василь»
    # маскувався як по батькові, а його прізвище лишалось відкритим
    if len(pib_words) == 3:
        # NFC: розкладені «Й», «Ї» (NFD) — ті самі літери
        first, second, third = (unicodedata.normalize("NFC", w) for w in pib_words)
        if (second.isupper() and first[1:].islower() and third[1:].islower()
                and not is_patronymic_word(third, second)):
            # Після звання перше слово — прізвище, а не ім'я («майстер-сержанта
            # Чорновола | МАР'ЯНЕНКА Валентина Георгійовича»): до 3.2.4 воно
            # діставало маску імені
            pib_words = pib_words[:1] if after_rank and not _is_given_name(first) else pib_words[:2]
    # «Доповів Юлія ПЕТРЕНКО», «Виконавець Олег КОВАЛЬ»: відоме ім'я з
    # прізвищем капсом — уже повне ПІБ, слово перед ним до нього не належить.
    # До 3.2.2 воно маскувалось як прізвище, а справжнє прізвище — як по батькові
    # «Ткач Йосип|Ткачем Йосипом Леонідовичем»: третє слово — не по батькові,
    # а за ним ім'я та по батькові — це прізвище наступної особи. До 3.2.2
    # воно маскувалось як по батькові першої
    if len(pib_words) == 3 and start + 4 < len(parts) and not ends_clause(parts[start + 2]) \
            and not ends_clause(parts[start + 3]):
        if (not is_patronymic_word(pib_words[2], pib_words[1]) and not is_patronymic_word(pib_words[1], pib_words[0])
                and looks_like_name(parts[start + 3]) and looks_like_name(parts[start + 4])
                and is_patronymic_word(parts[start + 4], parts[start + 3])):
            pib_words = pib_words[:2]
    # Після звання перше слово — прізвище особи зі званням («майор Коваль
    # <таб>Марко КОВАЛЬ»): до 3.2.2 друге прізвище маскувалось як по батькові
    if len(pib_words) == 3:
        first, second, third = (unicodedata.normalize("NFC", w) for w in pib_words)
        # … і коли перше прізвище теж капсом («прапорщику КАПУСТІ;Емма
        # КАПУСТА»): до 3.2.4 друге маскувалось як по батькові
        if (_is_given_name(second) and _caps_word(third) and (after_rank or not _caps_word(first))
                and not _is_given_name(first) and not is_patronymic_word(third, second)):
            return pib_words[:1] if after_rank else []
    # «Дорошенко Максим<таб>Максим ДОРОШЕНКО»: третє слово — відоме ім'я, а
    # за ним прізвище капсом — це наступна особа. До 3.2.2 друге «Максим»
    # маскувалось як по батькові, а прізвище після нього лишалось відкритим
    if len(pib_words) == 3 and start + 3 < len(parts) and not ends_clause(parts[start + 2]):
        third = unicodedata.normalize("NFC", pib_words[2])
        following = unicodedata.normalize("NFC", _strip_word(parts[start + 3]))
        if (_is_given_name(third) and not is_patronymic_word(third, pib_words[1])
                and len(following) > 2 and _caps_word(following) and looks_like_name(following)
                and not is_patronymic_word(following, third)):
            pib_words = pib_words[:2]
    return pib_words
