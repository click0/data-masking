#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Виключення маскування: вбудовані переліки і їх доповнення з конфігурації.

Вбудовані переліки (раніше — у masking/constants.py):
  BUILTIN_ABBREVIATIONS — абревіатури, які не маскуються як прізвища;
  BUILTIN_WORDS         — слова, які не є частиною ПІБ;
  BUILTIN_LEGAL_ACTS    — назви нормативних актів: дата після «… від» не
                          зсувається («Закону України від 06.12.1991»).

Повні переліки лежать у ``config.yaml`` (секція ``dictionaries``, v3.1.3):
``abbreviations``, ``non_name_words``, ``legal_acts``. Тут — їх запасна
копія: вона діє, коли ключа немає (або він null), напр. без PyYAML чи з
іншим файлом конфігурації. Тест звіряє її з config.yaml.

Секція конфігурації ``exclusions`` (v3.1.1) їх доповнює:

    exclusions:
      abbreviations: [ОК, ТРО]              # не маскувати як прізвище
      words: [Рада, Раді]                   # не вважати частиною ПІБ
      phrases: ["Верховн* Рад*"]            # не чіпати взагалі (як custom skip)
      legal_acts: ["розпорядженн* президента"]  # назва не маскується, дата
                                                # після «… від» не зсувається
      always_mask: ["Сокіл", "позивний Грім"]   # маскувати завжди (як custom mask)
      remove: [Положення]                   # прибрати вбудоване слово/абревіатуру/акт

Слово з ``*`` у кінці — основа з будь-яким закінченням (``Кабінет*`` =
Кабінет, Кабінету, Кабінетом …); слова фрази розділяються будь-якими
пробілами; регістр не враховується. Без цієї секції поведінка (і маски)
такі самі, як до 3.1.1.
"""
import re
from dataclasses import dataclass
from typing import Any, FrozenSet, Iterable, List, Pattern, Tuple

BUILTIN_ABBREVIATIONS: Tuple[str, ...] = (
    "зсу", "моу", "всу", "дпсу", "нгу", "дснс", "сбу", "гур", "тцк", "сп", "кму", "отцксп",
    "тво",  # тимчасово виконуючий обов'язки
    "тро",  # територіальна оборона
)

BUILTIN_WORDS: Tuple[str, ...] = (
    "Дійсним", "дійсним", "Відповідно", "відповідно", "Згідно", "згідно",
    "Відповідальний", "відповідальний", "Командир", "командир", "командира",
    "Начальник", "начальник", "Заступник", "заступник",
    "Виконуючий", "виконуючий", "обов'язки", "обав'язки",
    "доповідаю", "прошу", "наказую", "призначити", "звільнити",
    "проявив", "виконав", "оголосити",
    "про", "по", "від", "до", "за", "суті", "мною", "Вас", "вас",
    "Вам", "вам", "Вами", "вами", "Ваш", "ваш", "Ваша", "ваша", "Ваше", "ваше",
    "Повідомляємо", "повідомляємо", "Просимо", "просимо",
    "Направляємо", "направляємо", "Надаємо", "надаємо",
    "зв'язку", "порушення", "вимог",
    "Збройних", "збройних", "України", "україни", "служби", "Служби",
    "військової", "Військової", "частини", "Частини", "взводу", "Взводу",
    "батальйону", "Батальйону", "роти", "Роти",
    "Статуту", "статуту", "Указу", "указу", "Закону", "закону",
    "Кодексу", "кодексу", "Положення", "положення",
    "Інструкції", "інструкції", "наказу", "Наказу", "наказом", "Наказом",
    "рапорту", "Рапорту", "статей", "Статей", "пункту", "Пункту",
    "року", "Року", "числа", "місяця",
    "один", "два", "три", "чотири", "п'ять",
    # Службові маркери-мітки (щоб не плутались із самим ПІБ у форматах
    # "ПІБ: Петренко..." чи логах "ПІБ «138» → «Міронов...»")
    "ПІБ", "піб", "Піб", "звання", "Звання", "ЗВАННЯ",
    "ІПН", "іпн", "Іпн", "РНОКПП", "паспорт", "Паспорт",
    # «Кабінет Міністрів» у всіх відмінках — не ПІБ («постанови Кабінету
    # Міністрів» маскувалось як «Кабалу Михайло»). Змінюється лише перше
    # слово: Кабінет / Кабінету / Кабінетом / Кабінеті / Кабінете + Міністрів
    "Кабінет", "Кабінету", "Кабінетові", "Кабінетом", "Кабінеті", "Кабінете",
    "Міністрів",
    # Службові слова, що часто стоять з великої на початку речення перед
    # прізвищем («Потім Іванов пішов» маскувалось як ПІБ «Потім Іванов», v3.1.11)
    "потім", "також", "після", "згодом", "далі", "тому", "проте", "однак", "крім",
    "через", "між", "якщо", "коли", "тоді", "тут", "там", "зараз", "сьогодні", "вчора",
    "завтра", "нині", "отже", "тобто", "але", "або", "так", "цей", "ця", "це", "ці",
    "той", "те", "ті", "його", "її", "їх", "вони", "він", "вона", "воно", "ми", "ви",
    "хто", "що", "який", "яка", "яке", "які", "де", "куди", "звідки", "чому", "навіщо",
    "скільки", "разом", "окремо", "знову", "вже", "ще", "лише", "тільки", "саме", "навіть",
    "майже", "дуже", "більше", "менше", "можна", "треба", "потрібно", "необхідно", "слід",
    "варто", "станом", "протягом", "упродовж", "внаслідок", "щодо", "стосовно",
    "шановний", "шановна", "шановні", "повідомляю", "пропоную", "вважаю", "зазначаю",
    "інформую", "нагадую", "затверджую", "погоджено", "додаток", "додатки",
    # Звертання й назви документів перед ім'ям («Вельмишановний Іване
    # Івановичу», «Пане Олегу», «Доповідь Тетяни Петрівни») брались за
    # прізвище (v3.1.13)
    "вельмишановний", "вельмишановна", "вельмишановні", "високоповажний", "високоповажна",
    "високоповажні", "пан", "пане", "пані", "панове", "добродію", "добродійко",
    "доповідь", "доповіді", "доповіддю", "рапорт", "рапортом", "заява", "заяви", "заяву",
    "заявою", "пояснення", "характеристика", "характеристики", "характеристику", "довідка",
    "довідки", "довідку", "подання", "клопотання", "звернення", "повідомлення", "витяг",
    "витягу", "протокол", "протоколу", "пропозиція", "пропозиції", "висновок", "висновку",
    "рішення", "розпорядження", "розпорядженням", "директива", "директиви",
    # «З ПОВАГОЮ М.І. БОНДАР»: слово перед ініціалами бралось за прізвище, а
    # справжнє прізвище після них лишалось відкритим (до 3.2.2)
    "повагою",
    # «КАПІТАНОМ 1-ГО РАНГУ Зінченка»: коли звання не розпізнано цілим (знак
    # упритул перед ним), «РАНГУ» бралось за прізвище (до 3.2.2)
    "рангу",
    # Мітки полів анкети: «Прізвище<таб>Петренко», «Ім'я | Іван», «Посада:
    # командир» після рядка зі званням — до 3.2.4 сама мітка маскувалась як
    # прізвище («Прічук», «Пойда»), а значення за нею — як ім'я
    "прізвище", "ім'я", "посада", "посаду", "посади", "підрозділ", "дата", "підпис",
    "примітка", "адреса", "телефон", "стать", "освіта", "громадянство", "національність",
    "дівоче", "військове",
    # Гриф і посада в шапці документа («ТАЄМНО<новий рядок>Головнокомандувачу
    # Збройних Сил», «Командувачу військ»): до 3.2.4 маскувались як прізвище
    # з іменем
    "таємно", "цілком", "головнокомандувач", "головнокомандувача", "головнокомандувачу",
    "головнокомандувачем", "командувач", "командувача", "командувачу", "командувачем",
    "командиру", "командиром", "начальника", "начальнику", "начальником", "заступника",
    "заступнику", "заступником",
)

BUILTIN_LEGAL_ACTS: Tuple[str, ...] = (
    "закон*",
    "кодекс*",
    "конституці*",
    "указ* президента",
    "постанов* кабінету міністрів",
    "постанов* верховної ради",
    "постанов* кму",
    "постанов* кмy",  # латинська y — так трапляється в документах
)

KEYS = ("abbreviations", "words", "phrases", "legal_acts", "always_mask", "remove")
_MAX_ITEMS = 10_000
_MAX_LENGTH = 200
_WORD_EDGE_BEFORE = r"(?<![\w'’ʼ])"
_WORD_EDGE_AFTER = r"(?![\w'’ʼ])"


_APOSTROPHES = "'’ʼ"
_APOSTROPHE_CLASS = "[" + _APOSTROPHES + "]"


def _escape_word(word: str) -> str:
    # Апостроф — будь-який із трьох: у документах трапляються всі (до 3.1.21
    # «Дем'ян» у переліку не знаходив «Дем’ян» і «Демʼян»)
    return "".join(_APOSTROPHE_CLASS if ch in _APOSTROPHES else re.escape(ch) for ch in word)


def apostrophe_variants(words: Iterable[str]) -> FrozenSet[str]:
    """Слова з усіма варіантами апострофа (' ’ ʼ): перевірки «слово in
    перелік» знаходять будь-яке написання."""
    out = set()
    for w in words:
        out.add(w)
        if any(a in w for a in _APOSTROPHES):
            base = w.replace("’", "'").replace("ʼ", "'")
            out.update(base.replace("'", a) for a in _APOSTROPHES)
    return frozenset(out)


def phrase_regex(phrase: str) -> str:
    """«Кабінет* Міністрів» → ``Кабінет\\w*\\s+Міністрів`` (без меж слова)."""
    parts = []
    for word in phrase.split():
        if word.endswith("*"):
            parts.append(_escape_word(word[:-1]) + r"\w*")
        else:
            parts.append(_escape_word(word))
    return r"\s+".join(parts)


# Похідні «закон*», що не є назвою акта: «законодавства», «законних»,
# «закономірно» (до 3.2.0 дата після них лишалась відкритою)
_NOT_ACT = r"(?!законодав|законн|закономір)"
# Між назвою акта і «від»: слова без коми й крапки, назва в лапках будь-якої
# довжини («Закону України «Про соціальний і правовий захист
# військовослужбовців та членів їх сімей» від …»), перенос рядка. До 3.2.0 —
# будь-що до 80 символів у межах рядка: «на підставі закону, рапорт від
# 01.02.2025» лишав дату рапорту відкритою, а дата закону з довгою назвою
# чи «від» на новому рядку зсувалась
_ACT_GAP = r"(?:«[^»]{0,300}»|[^.;,«»]){0,120}?"


def legal_act_regex(acts: Iterable[str]) -> Pattern[str]:
    """Дата одразу після «<акт> … від» (див. _ACT_GAP)."""
    alternatives = "|".join(phrase_regex(a) for a in acts)
    return re.compile(r"(?<![\w'’ʼ-])" + _NOT_ACT + r"(?:" + alternatives + r")" + _ACT_GAP
                      + r"\bвід\s*$", re.IGNORECASE)


DICTIONARY_KEYS = ("abbreviations", "non_name_words", "legal_acts")


def _items(section: Any, key: str, where_section: str = "exclusions") -> List[str]:
    value = getattr(section, key, None) if not isinstance(section, dict) else section.get(key)
    where = f"{where_section}.{key}"
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{where} must be a list of strings")
    if len(value) > _MAX_ITEMS:
        raise ValueError(f"{where}: more than {_MAX_ITEMS} entries")
    out = []
    for i, item in enumerate(value, 1):
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{where}[{i}] must be a non-empty string")
        item = " ".join(item.split())
        if len(item) > _MAX_LENGTH:
            raise ValueError(f"{where}[{i}] is longer than {_MAX_LENGTH} characters")
        for word in item.split():
            stem = word[:-1] if word.endswith("*") else word
            if "*" in stem:
                raise ValueError(f"{where}[{i}]: '*' is allowed only at the end of a word")
            if len(stem) < 2:
                raise ValueError(f"{where}[{i}]: word {word!r} is too short")
        if key in ("abbreviations", "words", "non_name_words") and (" " in item or "*" in item):
            raise ValueError(f"{where}[{i}] must be a single word without '*'; "
                             f"use exclusions.phrases for {item!r}")
        out.append(item)
    return out


@dataclass(frozen=True)
class Exclusions:
    abbreviations: FrozenSet[str]
    words_lower: FrozenSet[str]
    legal_act_prefix: Pattern[str]
    skip_patterns: tuple  # CustomPattern (masking/custom.py)
    mask_patterns: tuple
    legal_acts: Tuple[str, ...]
    phrases: Tuple[str, ...]
    always_mask: Tuple[str, ...]
    added: int  # скільки записів додала конфігурація (для звіту — без самих слів)


def _patterns(items: List[str], name: str, action: str) -> tuple:
    # Імпорт тут: constants імпортує цей модуль, а custom — helpers → constants
    from datamasking.masking.custom import CustomPattern
    return tuple(
        CustomPattern(name=name,
                      regex=re.compile(_WORD_EDGE_BEFORE + "(?:" + phrase_regex(item) + ")"
                                       + _WORD_EDGE_AFTER, re.IGNORECASE),
                      group=0, action=action)
        for item in items)


def _base(dictionaries: Any, key: str, builtin: Tuple[str, ...]) -> Tuple[str, ...]:
    """Перелік із dictionaries.<key> (config.yaml) або вбудований, якщо ключа немає."""
    value = getattr(dictionaries, key, None) if not isinstance(dictionaries, dict) \
        else dictionaries.get(key)
    if value is None:
        return builtin
    return tuple(_items(dictionaries, key, "dictionaries"))


def build(section: Any = None, dictionaries: Any = None) -> Exclusions:
    """Переліки (dictionaries з config.yaml або вбудовані) + секція
    exclusions конфігурації. Raises ValueError."""
    lists = {key: _items(section, key) for key in KEYS}
    remove = apostrophe_variants(r.lower() for r in lists["remove"])
    base_abbreviations = _base(dictionaries, "abbreviations", BUILTIN_ABBREVIATIONS)
    base_words = _base(dictionaries, "non_name_words", BUILTIN_WORDS)
    base_acts = _base(dictionaries, "legal_acts", BUILTIN_LEGAL_ACTS)

    abbreviations = apostrophe_variants(
        [a.lower() for a in base_abbreviations if a.lower() not in remove]
        + [a.lower() for a in lists["abbreviations"]])
    words = apostrophe_variants(
        [w.lower() for w in base_words if w.lower() not in remove]
        + [w.lower() for w in lists["words"]])
    acts = tuple(a for a in base_acts if a.lower() not in remove) \
        + tuple(lists["legal_acts"])
    if acts:
        legal = legal_act_regex(acts)
    else:
        legal = re.compile(r"(?!)")  # нічого не збігається
    return Exclusions(
        abbreviations=abbreviations,
        words_lower=words,
        legal_act_prefix=legal,
        # Назви актів із конфігурації теж не маскуються («Розпорядженням
        # Президента» з великої інакше береться за ПІБ); вбудовані — ні, щоб
        # не змінювати типові маски
        skip_patterns=(_patterns(lists["phrases"], "exclusions.phrases", "skip")
                       + _patterns(lists["legal_acts"], "exclusions.legal_acts", "skip")),
        mask_patterns=_patterns(lists["always_mask"], "exclusions.always_mask", "mask"),
        legal_acts=acts,
        phrases=tuple(lists["phrases"]),
        always_mask=tuple(lists["always_mask"]),
        added=sum(len(lists[k]) for k in KEYS if k != "remove"),
    )


def describe(ex: Exclusions) -> str:
    """Текст для --list-exclusions (діючі переліки)."""
    def block(title: str, items: Iterable[str]) -> List[str]:
        # Варіанти апострофа (apostrophe_variants) — одним записом
        items = sorted(i for i in items if "’" not in i and "ʼ" not in i)
        return [f"{title} ({len(items)}):", "  " + (", ".join(items) if items else "—"), ""]
    lines: List[str] = []
    lines += block("Abbreviations (never masked as a surname)", ex.abbreviations)
    lines += block("Words that are never part of a name", ex.words_lower)
    lines += block("Legal acts (a date after '<act> ... від' is kept)", ex.legal_acts)
    lines += block("Phrases never masked", ex.phrases)
    lines += block("Always masked", ex.always_mask)
    return "\n".join(lines).rstrip() + "\n"


def dictionaries_yaml(indent: str = "  ") -> str:
    """Секція dictionaries для config.yaml / --init-config із вбудованих переліків."""
    import json

    def flow(items: Iterable[str], per_line: int) -> str:
        quoted = [json.dumps(i, ensure_ascii=False) for i in items]
        rows = [", ".join(quoted[k:k + per_line]) for k in range(0, len(quoted), per_line)]
        inner = (",\n" + indent * 2).join(rows)
        return "[\n" + indent * 2 + inner + "\n" + indent + "]"

    return (f"{indent}abbreviations: {flow(BUILTIN_ABBREVIATIONS, 12)}\n"
            f"{indent}non_name_words: {flow(BUILTIN_WORDS, 6)}\n"
            f"{indent}legal_acts: {flow(BUILTIN_LEGAL_ACTS, 4)}\n")
