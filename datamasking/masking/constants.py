#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Masking constants, patterns, and configuration flags.

Extracted from data_masking.py during the package refactoring (v2.5.0).
"""

import re
from faker import Faker

from datamasking.rank_data import (
    RANK_DATIVE_OVI,
    RANK_DECLENSIONS,
    RANK_FEMININE_MAP,
    RANK_DECLENSIONS_FEMALE,
    RANK_TO_NOMINATIVE,
    ALL_RANK_FORMS,
    ARMY_RANKS,
    NAVAL_RANKS,
    LEGAL_RANKS,
    MEDICAL_RANKS,
    RANKS_LIST
)

# ============================================================================
# МЕТАДАНІ
# ============================================================================
from datamasking._version import __version__  # єдине джерело версії
from datamasking.masking import exclusions as _exclusions
__author__ = "Vladyslav V. Prodan"
__contact__ = "github.com/click0"
__phone__ = "+38(099)6053340"
__license__ = "BSD 3-Clause"
__year__ = "2025-2026"

# Локаль faker для синтетичних прізвищ/імен/по батькові. Перевизначається
# конфігом (system.faker_locale / DATA_MASKING_FAKER_LOCALE) через
# set_faker_locale(); морфологія (закінчення, відмінки, рід) лишається
# українською — інша локаль змінює лише словники.
FAKER_LOCALE = 'uk_UA'
fake_uk = Faker(FAKER_LOCALE)
# Запасний uk_UA-генератор для по батькові: більшість локалей faker не мають
# middle_name_* (є лише в uk/ru)
fake_uk_fallback = fake_uk

# Скільки перших символів оригінального прізвища зберігати в масці
# (0 = не зберігати). Разом зі збереженим закінченням — не більше половини
# прізвища, але не менше SURNAME_PREFIX_MIN (Коваль → 3, Іванов → 2,
# Петренко → 1; див. surname.prefix_length_for).
# Конфіг: masking_rules.surname_prefix_length / DATA_MASKING_SURNAME_PREFIX_LENGTH
SURNAME_PREFIX_LENGTH = 3
# Мінімум символів оригіналу в масці прізвища (v3.1.4): навіть коли правило
# «префікс + закінчення ≤ половини» дає 0 (Петренко, Мазуренко — «-енко» уже
# половина слова), лишається стільки (але не більше SURNAME_PREFIX_LENGTH).
# 0 — як до 3.1.4 (прізвища на «-енко» повністю синтетичні).
# Конфіг: masking_rules.surname_prefix_min / DATA_MASKING_SURNAME_PREFIX_MIN
SURNAME_PREFIX_MIN = 2

HASH_ALGORITHM = 'blake2b'


def set_faker_locale(locale: str) -> None:
    """Перемикає локаль faker (валідує; невідома локаль → ValueError)."""
    global fake_uk, FAKER_LOCALE
    locale = (locale or "").strip()
    if not locale:
        raise ValueError("faker locale must be a non-empty string, e.g. 'uk_UA'")
    try:
        instance = Faker(locale)
        instance.last_name()  # локаль без провайдера імен — теж помилка
    except (AttributeError, ValueError, ImportError) as exc:
        raise ValueError(f"Unknown or unsupported faker locale: {locale!r}") from exc
    fake_uk = instance
    FAKER_LOCALE = locale

# ============================================================================
# НАЛАШТУВАННЯ МАСКУВАННЯ
# ============================================================================
MASK_NAMES = True
# Окремо прізвища і по батькові (config: masking_rules.enable_surnames /
# enable_patronymics; за замовчуванням — як enable_names). MASK_NAMES — імена.
MASK_SURNAMES = True
MASK_PATRONYMICS = True
# Номери документів «№ N» не після слова «наказ…» (довідка, рапорт, протокол);
# config: masking_rules.enable_document_numbers (за замовчуванням — як MASK_ORDERS)
MASK_DOCUMENT_NUMBERS = True
MASK_IPN = True
MASK_PASSPORT = True
MASK_MILITARY_ID = True
MASK_RANKS = True
MASK_BRIGADES = True
MASK_UNITS = True
MASK_ORDERS = True
MASK_BR_NUMBERS = True
MASK_DATES = True
# Телефони, IBAN, адреси електронної пошти (v3.3.0); config:
# masking_rules.enable_phones / enable_iban / enable_emails
MASK_PHONES = True
MASK_IBAN = True
MASK_EMAILS = True
# Текстові дати («06» жовтня 2025 року); config: masking_rules.enable_date_text
# (за замовчуванням дорівнює MASK_DATES)
MASK_DATE_TEXT = True
# Склеювати звання, розірвані переносом рядка; config: masking_rules.rank_line_break_fix
RANK_LINE_BREAK_FIX = True
# Верхня межа --re-mask; config: remask.max_passes (не більше 10)
REMASK_MAX_PASSES = 10
# Оригінали у виводі налагодження (logging.log_sensitive_data); за замовчуванням ні
LOG_SENSITIVE_DATA = False
# Час етапів у лог (logging.log_performance)
LOG_PERFORMANCE = False
# Розмір дайджесту blake2b, байт (system.hash_digest_size). 64 — стандартний;
# будь-яке інше значення змінює ВСІ маски
HASH_DIGEST_SIZE = 64
# Маска ІПН з коректною контрольною цифрою (validation.validate_ipn_checksum).
# Змінює маски ІПН, тому за замовчуванням вимкнено
VALIDATE_IPN_CHECKSUM = False
# Довжина слова-кандидата в ПІБ (validation.min_name_length / max_name_length);
# 0 у максимумі — без обмеження
NAME_MIN_LENGTH = 3
NAME_MAX_LENGTH = 0
# ПІБ з ініціалами («Іванов І.І.») — validation.allow_abbreviated_patronymic
ALLOW_ABBREVIATED_PATRONYMIC = True
# Лише повний ПІБ із трьох слів — validation.strict_pib_format
STRICT_PIB_FORMAT = False
# Рід маски імені / по батькові = реальний рід (masking_rules.preserve_gender);
# false — псевдовипадковий (маска не видає стать)
PRESERVE_GENDER = True
# Власні шаблони (masking_rules.custom_patterns) — кортеж CustomPattern
CUSTOM_PATTERNS: tuple = ()
# Порядок фаз шаблонних типів (router_rules.processing_order /
# priority_overrides): при перекритті перемагає раніша. Звання й ПІБ —
# завжди після них
# Пошта, IBAN і телефон — першими: у них є цифри, які інакше взяла б фаза
# ІПН чи паспорта («тел. 0501234567», «ivan1985123@ukr.net»)
DEFAULT_PROCESSING_ORDER = ("custom", "email", "iban", "phone", "order_number", "br_number", "ipn", "passport_id",
                            "military_id", "military_unit", "brigade_number", "date", "date_text")
PROCESSING_ORDER: "tuple[str, ...]" = DEFAULT_PROCESSING_ORDER
# Кодування вхідного файлу (system.encoding) і кандидати для "auto"
# (validation.allowed_encodings); вихід пишеться тим самим кодуванням
INPUT_ENCODING = "utf-8"
ALLOWED_ENCODINGS: "tuple[str, ...]" = ("utf-8", "cp1251", "latin-1")

# Rank masking: allowed shift values for rank position offset
RANK_SHIFT_OPTIONS = [-2, -1, 1, 2]

# Дати ДД.ММ.РРРР: які роки розпізнаються як дата (маскуються), і в яких
# межах лишаються дати документів після зсуву. До 3.0.22 межі зсуву
# використовувались і для розпізнавання — дати народження не маскувались.
DATE_DETECT_YEAR_MIN = 1900
DATE_DETECT_YEAR_MAX = 2100
DATE_SHIFT_YEAR_MIN = 2015
DATE_SHIFT_YEAR_MAX = 2035

# Дата одразу після назви нормативного акта — реквізит закону, а не
# персональні дані: «Закону України від 06.12.1991 № 1932-XII»,
# «Кодексу …», «Указу Президента …», «постанови Кабінету Міністрів …».
# Її не зсуваємо (інакше ламаються юридичні посилання). Перелік актів —
# masking/exclusions.py (+ exclusions.legal_acts у конфігурації).
LEGAL_ACT_DATE_PREFIX = _exclusions.legal_act_regex(_exclusions.BUILTIN_LEGAL_ACTS)

DEBUG_MODE = False
PRESERVE_CASE = True

# Звання (називні форми), яких не можна брати за маску в поточному
# документі — вони стоять там без ПІБ і лишаться відкритими (engine
# визначає пробним прогоном, v3.1.9)
AVOID_RANK_MASKS: frozenset = frozenset()
# Базові звання, що в поточному документі вживаються в жіночій формі
# («солдатки», «сержантці»): їхня маска має теж мати жіночу форму, інакше
# жіноча форма маскується чоловічою і unmask повертає «солдата» замість
# «солдатки» (v3.1.14). Задається рушієм на час обробки документа.
FEMININE_RANK_BASES: frozenset = frozenset()
# Звання, що в документі стоять у давальному на «-ові» (див. rank_data.
# RANK_DATIVE_OVI): маска має теж мати цю форму. Задається рушієм
OVI_RANK_BASES: frozenset = frozenset()
# Базові звання, які в поточному документі записані з нерозривним пробілом,
# табом чи кількома пробілами між словами: маска має ту саму кількість слів,
# щоб роздільники перенеслись у неї й назад (після 3.1.20). Задається рушієм.
SPACED_RANK_BASES: frozenset = frozenset()

# ============================================================================
# СПИСКИ ТА КОНСТАНТИ
# ============================================================================

# Абревіатури, які НЕ маскуються як прізвища (ЗСУ, МОУ, СБУ …).
# Вбудований перелік — masking/exclusions.py; конфігурація
# (exclusions.abbreviations / remove) замінює значення під час запуску.
ABBREVIATION_WHITELIST = frozenset(_exclusions.BUILTIN_ABBREVIATIONS)

UKRAINIAN_DATE_PATTERN = r'\b\d{1,2}[.\-]\d{1,2}[.\-]\d{2,4}\b'

# Pattern for text dates like: "06" жовтня 2025 року / «06» жовтня 2025 року / 06 жовтня 2025 року
_MONTHS_UA = (
    r'січня|лютого|березня|квітня|травня|червня|'
    r'липня|серпня|вересня|жовтня|листопада|грудня'
)
# Лапки — і одинарні ('28', ‘28’); пробіли — лише після лапки: до 3.2.0
# «["“„«]?\s*» на початку давав квадратичний час на довгих послідовностях
# пробілів чи порожніх рядків (80 000 пробілів — 4 хвилини)
DATE_TEXT_PATTERN = re.compile(
    r'(?:["\u201c\u201e«\'\u2018]\s*)?'     # optional opening quote
    r'(?<!\d)(\d{1,2})'                   # day (не хвіст числа: «123 травня»)
    r'\s*(?:["\u201d\u201c»\'\u2019]\s*)?'   # optional closing quote + space
    r'(' + _MONTHS_UA + r')'              # month name
    r'\s+(\d{4})(?!\d)'                   # year
    r'(?:\s+року)?',                      # optional "року"
    re.IGNORECASE
)

GOOD_UKRAINIAN_NAMES_MALE = [
    "андрій", "богдан", "віктор", "володимир", "дмитро",
    "ігор", "іван", "максим", "олег", "олексій",
    "петро", "сергій", "тарас", "юрій", "михайло",
    "василь", "роман", "артем", "денис", "євген",
    "костянтин", "павло", "станіслав", "ярослав"
]

GOOD_UKRAINIAN_NAMES_FEMALE = [
    "анна", "вікторія", "галина", "дарія", "ірина",
    "катерина", "марія", "наталія", "олена", "оксана",
    "світлана", "тетяна", "юлія", "людмила", "надія",
    "валентина", "лариса", "ольга", "софія", "діана",
    "алла", "ганна", "любов"
]

PROBLEMATIC_NAMES = [
    "макаліім", "серубаій", "аарон", "іїлія",
    "аадам", "іісус", "ааріон", "єєва",
    "мелхіор", "валтасар", "йосип", "євстахій",
    "еммануїл", "рафаїл", "самуїл", "ієремія",
]

# Слова, які НЕ є частиною ПІБ (юридичні терміни, посади, прийменники,
# «Кабінет Міністрів» …). Вбудований перелік — masking/exclusions.py;
# конфігурація (exclusions.words / remove) замінює EXCLUDE_WORDS_LOWER.
EXCLUDE_WORDS = list(_exclusions.BUILTIN_WORDS)

# Regex паттерни для виявлення звань різних типів служб
RANK_PATTERNS = {
    "army": r"\b(рядовий|солдат|старший солдат|ефрейтор|молодший сержант|сержант|старший сержант|головний сержант|штабс-сержант|майстер-сержант|старший майстер-сержант|головний майстер-сержант|прапорщик|старший прапорщик|молодший лейтенант|лейтенант|старший лейтенант|капітан|майор|підполковник|полковник|бригадний генерал|генерал-майор|генерал-лейтенант|генерал)\b",
    "naval": r"\b(матрос|моряк|старший матрос|старший моряк|молодший сержант|сержант|старший сержант|головний сержант|штабс-сержант|майстер-сержант|старший майстер-сержант|головний майстер-сержант|молодший лейтенант|лейтенант|старший лейтенант|капітан-лейтенант|капітан \d+-го рангу|контр-адмірал|віце-адмірал|адмірал)\b",
    "legal": r"\b(молодший сержант юстиції|сержант юстиції|старший сержант юстиції|головний сержант юстиції|штабс-сержант юстиції|молодший лейтенант юстиції|лейтенант юстиції|старший лейтенант юстиції|капітан юстиції|майор юстиції|підполковник юстиції|полковник юстиції|генерал-майор юстиції|генерал-лейтенант юстиції)\b",
    "medical": r"\b(молодший сержант медичної служби|сержант медичної служби|старший сержант медичної служби|головний сержант медичної служби|штабс-сержант медичної служби|молодший лейтенант медичної служби|лейтенант медичної служби|старший лейтенант медичної служби|капітан медичної служби|майор медичної служби|підполковник медичної служби|полковник медичної служби|генерал-майор медичної служби|генерал-лейтенант медичної служби)\b"
}

PATTERNS = {
    "ipn": r"\b\d{10}\b",
    "passport_id": r"\b\d{9}\b",
    "military_id": r"(?:[A-ZА-Я]{2}\s*-?\s*)?\d{6}\b",
    "military_unit": r"\b[А-ЯA-Z]\d{4}\b",
    "br_number_complex": r"№БР-?\d+(?:[/-]\d+)*(?:[/-][A-ZА-ЯЇІЄҐa-zа-яїієґ]+)+",
    "br_number_slash": r"№\d+(?:/\d+){2,}(?:дск|п|к)",
    "order_number_with_letters": r"№\s*\d+(?:[/-](?:[A-ZА-ЯЏІЄҐa-zа-яїієґ]+\d*|\d+[A-ZА-ЯЇІЄҐa-zа-яїієґ]+))+",
    "br_number": r"(?<!\d\.)(?<!\d\d\.)№?\d+(?:/\d+)*(?:дск|п|к)?(?!\.\d{1,2}\.\d{4})",
    "order_number": r"(?<!\d\.)(?<!\d\d\.)№\s*\d+(?:/\d+)*(?!\.\d{1,2}\.\d{4})",
    # Бригада: номер (і «93-ї», «93-а») + назва в будь-якому відмінку або
    # абревіатура (до 3.1.8 — лише родовий відмінок)
    "brigade_number": r"\b(\d+)(?:-[а-яіїєґ]{1,2})?\s+((?:окрем(?:ої|а|у|ій|ою)\s+)?(?:механізован|штурмов|десантно-штурмов|танков|мотопіхотн|гірсько-штурмов|артилерійськ)(?:ої|а|у|ій|ою)\s+бригад(?:и|а|у|і|ою)|бригад(?:и|а|у|і|ою)|омбр|ошп|ошбр|дшб|тбр|оабр|омпбр|огшбр)\b",
    # Дата: межі — не цифра (а не \b): «31.12.2024р.», «01.01.2024по» теж
    # дати; день/місяць можуть бути однозначними («1.1.2025»)
    "date": r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)",
}

COMPILED_RANK_PATTERNS = {key: re.compile(pattern, re.IGNORECASE | re.UNICODE) for key, pattern in RANK_PATTERNS.items()}
COMPILED_PATTERNS = {key: re.compile(pattern, re.IGNORECASE | re.UNICODE) for key, pattern in PATTERNS.items()}

# Ukrainian month names in genitive case (for text date parsing)
MONTHS_GENITIVE = {
    "січня": 1, "лютого": 2, "березня": 3, "квітня": 4,
    "травня": 5, "червня": 6, "липня": 7, "серпня": 8,
    "вересня": 9, "жовтня": 10, "листопада": 11, "грудня": 12
}
MONTHS_GENITIVE_BY_NUM = {v: k for k, v in MONTHS_GENITIVE.items()}
MONTHS_GENITIVE_PATTERN = '|'.join(re.escape(m) for m in MONTHS_GENITIVE.keys())

# Maximum input file size in bytes (default: 100 MB)
# Лапки всіх стилів (українські «», німецькі „“, англійські "" '', ‟).
# Значення в лапках («сержант», «Петренко») мають розпізнаватись і маскуватись.
QUOTE_CHARS = '«»„“”‟“”„"\''
# Дужки та інші обрамлення слова: «(Петренко Іван Петрович)», «/Коваль/».
# До 3.1.21 «(Петренко» не вважалось словом ПІБ (прізвище лишалось
# відкритим), а «Петрович)» вважалось — разом із дужкою, що зникала з тексту
BRACKET_CHARS = '()[]{}<>'
WRAP_CHARS = QUOTE_CHARS + BRACKET_CHARS + '*/'
# Знаки всередині слова, що не є літерами: апостроф у будь-якому написанні
# (ASCII «'», «’», «ʼ», а також «‘» і «`», які ставлять замість нього) і
# невидимі символи з документів Word, PDF і вебсторінок (м'який перенос,
# zero-width space / non-joiner / joiner, word joiner, а також BOM посеред
# тексту — він лишається, коли файли з BOM склеюють). До 3.2.0 фаза
# «прізвище + ініціали» вважала «‘», «`» і невидимі символи межею слова й
# маскувала лише хвіст прізвища («ЗІНЧ\u200bЕНКО» → «ЗІНЧ\u200bЕНАНЕЦЬ»),
# а основний розбір маскував усе слово ще раз — unmask не відновлював оригінал
APOSTROPHE_CHARS = "'’ʼ‘`"
INVISIBLE_CHARS = "\u00ad\u200b\u200c\u200d\u2060\ufeff"
# «‘», «`» і невидимі — частина слова лише між літерами (на початку слова «‘» — лапка)
JOINER_CHARS = "‘`" + INVISIBLE_CHARS

MAX_INPUT_FILE_SIZE = 100 * 1024 * 1024

EXCLUDE_WORDS_LOWER = _exclusions.apostrophe_variants(w.lower() for w in EXCLUDE_WORDS)
RANKS_LIST_LOWER = frozenset(r.lower() for r in RANKS_LIST)
# Усі граматичні форми звань (для точного збігу вмісту лапок «...»)
ALL_RANK_FORMS_LOWER = frozenset(f.lower() for f in ALL_RANK_FORMS)

_MONTHS_UA_LIST = [
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"
]
