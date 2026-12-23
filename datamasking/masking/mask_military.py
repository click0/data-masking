#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Military data masking: ranks, units, orders, BR numbers, dates.

Extracted from data_masking.py during the package refactoring (v2.5.0).
"""

import random
import re
from datetime import datetime, timedelta
from typing import Dict, Optional, Set, Tuple, Callable

from datamasking.masking import constants as _cfg
from datamasking.masking import surname as _surname
from datamasking.masking.helpers import add_to_mapping, get_deterministic_seed, _apply_original_case
from datamasking.masking.context import extract_base_rank, fold_rank_spelling


def mask_military_unit(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує військову частину.

    Формат: A#### (одна велика літера + 4 цифри)
    Логіка: Зберігає літеру, змінює всі 4 цифри
    """
    if original in masking_dict["mappings"]["military_unit"]:
        masked = masking_dict["mappings"]["military_unit"][original]["masked_as"]
    else:
        match = re.match(r'^([А-ЯA-Z])([ \xa0-]?)(\d{4})$', original)
        if not match: return original
        letter, sep = match.group(1), match.group(2)

        def _gen(attempt: int) -> str:
            _reseed(original, attempt)
            return letter + sep + ''.join(str(random.randint(0, 9)) for _ in range(4))
        masked = _distinct_mask(original, _gen,
                                taken=_masks_in_use(masking_dict, "military_unit"))
    return add_to_mapping(masking_dict, instance_counters, "military_unit", original, masked)


def _reseed(original: str, attempt: int) -> None:
    """Seed генератора для спроби *attempt* (0 — як до появи повторних спроб,
    тож перша маска не змінюється)."""
    random.seed(get_deterministic_seed(original) if attempt == 0 else get_deterministic_seed(f"{original}\x00{attempt}"))


def _redigit(original: str, attempt: int = 0) -> str:
    """Замінює всі цифри випадковими (детерміновано від оригіналу й номера спроби)."""
    _reseed(original, attempt)
    return re.sub(r'\d', lambda _: str(random.randint(0, 9)), original)


def _distinct_mask(original: str, generate: "Callable[[int], str]", attempts: int = 10,
                   widen: "Optional[Callable[[int], str]]" = None,
                   taken: "Optional[Set[str]]" = None) -> str:
    """Маска, що не дорівнює оригіналу і не збігається з числом/словом
    документа (інакше unmask мінял би їх місцями, v3.1.9). *generate(attempt)*
    — детермінований генератор; *widen(attempt)* — запасний генератор
    довших масок, коли всі короткі зайняті; інакше — остання маска.

    Потрібна кожному генератору, що міняє лише частину цифр: до 3.1.21
    військовий квиток (змінюються 2 цифри з 6) маскувався сам у себе в ~1 %
    випадків, «№5дск» — у кожному десятому, і номер лишався відкритим."""
    # *taken* — маски інших значень цієї категорії (з 3.2.2): два різні
    # номери з однією маскою («№ 600» і «№ 822» → «650») розрізняв лише номер
    # входження, і після перестановки рядків unmask міняв їх місцями. Якщо
    # вільної маски немає — перша, що пройшла решту умов
    masked = original
    fallback: Optional[str] = None
    for gen in (generate, widen):
        if gen is None:
            continue
        for attempt in range(attempts + 1):
            masked = gen(attempt)
            if masked != original and not _surname.document_contains(masked):
                if not taken or masked not in taken:
                    return masked
                if fallback is None:
                    fallback = masked
    return fallback if fallback is not None else masked


def _masks_in_use(masking_dict: Dict, category: str) -> Set[str]:
    """Маски, які в цьому документі вже мають інші значення категорії."""
    return {str(info.get("masked_as")) for info in masking_dict["mappings"].get(category, {}).values()
            if isinstance(info, dict)}


def _widened(original: str) -> "Callable[[int], str]":
    """Генератор масок на одну цифру довших: однозначний номер «№ 5» у
    документі з відкритими пунктами 1–9 інакше діставав маску, що збігалась
    із номером пункту, і unmask міняв їх місцями (до 3.2.0 — у ~30 %
    однозначних номерів таких документів; остання спроба взагалі не
    перевірялась і могла дорівнювати оригіналу)."""
    longer = re.sub(r"\d+", lambda m: m.group(0) + "0", original, count=1)
    return lambda attempt: _redigit(longer, attempt)


def mask_order_number(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує номер наказу.

    Логіка: Замінює всі цифри, зберігає формат (№, пробіли, слеші)
    """
    if original in masking_dict["mappings"]["order_number"]:
        masked = masking_dict["mappings"]["order_number"][original]["masked_as"]
    else:
        masked = _distinct_mask(original, lambda a: _redigit(original, a), widen=_widened(original),
                                taken=_masks_in_use(masking_dict, "order_number"))
    return add_to_mapping(masking_dict, instance_counters, "order_number", original, masked)

def mask_order_number_with_letters(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    if original in masking_dict["mappings"]["order_number_with_letters"]:
        masked = masking_dict["mappings"]["order_number_with_letters"][original]["masked_as"]
    else:
        masked = _distinct_mask(original, lambda a: _redigit(original, a), widen=_widened(original),
                                taken=_masks_in_use(masking_dict, "order_number_with_letters"))
    return add_to_mapping(masking_dict, instance_counters, "order_number_with_letters", original, masked)

def mask_br_number(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує БР номер.

    Логіка: Замінює всі цифри, зберігає структуру (префікси, суфікси, слеші)
    """
    if original in masking_dict["mappings"]["br_number"]:
        masked = masking_dict["mappings"]["br_number"][original]["masked_as"]
    else:
        # Витягуємо суфікс (дск, п, к)
        suffix_match = re.search(r'(дск|п|к)$', original)
        suffix = suffix_match.group(1) if suffix_match else ""

        # Витягуємо префікс: «№», «БР», «БР-», «№БР-» (до 3.1.8 — лише «№»,
        # тож у «БР 123/45» перший сегмент, а в «БР 566» усе лишалось відкритим)
        prefix = ""
        number_part = original
        match = re.match(r'(№\s*)?(БР(?:\s*:\s*|[-\s])?)?', original, re.IGNORECASE)
        if match and match.group(0):
            prefix = match.group(0)
            number_part = original[len(prefix):]
        if suffix: number_part = number_part[:-len(suffix)]

        # Обробляємо частини розділені слешами
        parts = re.split(r'(/)', number_part)

        def _gen(attempt: int) -> str:
            _reseed(original, attempt)
            masked_parts = []
            for part in parts:
                if part == '/': masked_parts.append(part)
                elif part and re.match(r'^\d', part):
                    digit_match = re.match(r'(\d+)(.*)', part)
                    if digit_match:
                        digits = digit_match.group(1)
                        rest = digit_match.group(2)
                        masked_digits = ''.join([str(random.randint(0, 9)) for _ in range(len(digits))])
                        masked_parts.append(masked_digits + rest)
                    else: masked_parts.append(part)
                else: masked_parts.append(part)
            return prefix + ''.join(masked_parts) + suffix
        masked = _distinct_mask(original, _gen,
                                taken=_masks_in_use(masking_dict, "br_number"))
    return add_to_mapping(masking_dict, instance_counters, "br_number", original, masked)

def mask_br_number_slash(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    if original in masking_dict["mappings"]["br_number_slash"]:
        masked = masking_dict["mappings"]["br_number_slash"][original]["masked_as"]
    else:
        suffix_match = re.search(r'(дск|п|к)$', original)
        suffix = suffix_match.group(1) if suffix_match else ""
        prefix = ""
        number_part = original
        if original.startswith("№"):
            match = re.match(r'(№\s*)', original)
            if match:
                prefix = match.group(1)
                number_part = original[len(prefix):]
        if suffix: number_part = number_part[:-len(suffix)]

        parts = number_part.split('/')

        def _gen(attempt: int) -> str:
            _reseed(original, attempt)
            masked_parts = []
            for part in parts:
                if part.strip().isdigit():
                    masked_parts.append(''.join([str(random.randint(0, 9)) for _ in range(len(part.strip()))]))
                else:
                    masked_parts.append(part)
            return prefix + '/'.join(masked_parts) + suffix
        masked = _distinct_mask(original, _gen,
                                taken=_masks_in_use(masking_dict, "br_number_slash"))
    return add_to_mapping(masking_dict, instance_counters, "br_number_slash", original, masked)

def mask_br_number_complex(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    if original in masking_dict["mappings"]["br_number_complex"]:
        masked = masking_dict["mappings"]["br_number_complex"][original]["masked_as"]
    else:
        masked = _distinct_mask(original, lambda a: _redigit(original, a),
                                taken=_masks_in_use(masking_dict, "br_number_complex"))
    return add_to_mapping(masking_dict, instance_counters, "br_number_complex", original, masked)

def mask_brigade_number(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    if original in masking_dict["mappings"]["brigade_number"]:
        masked = masking_dict["mappings"]["brigade_number"][original]["masked_as"]
    else:
        # DOTALL: назва бригади може бути розірвана переносом рядка; без нього
        # «.+» зупинялось на \n, і решта назви зникала з маски (після 3.1.20)
        match = re.match(r'(\d+)((?:-[а-яіїєґА-ЯІЇЄҐ]{1,2})?\s+.+)', original, re.DOTALL)
        if not match: return original
        number, rest = match.group(1), match.group(2)
        seed = get_deterministic_seed(original)
        random.seed(seed)
        limit = _cfg.BRIGADE_NUMBER_MAX if hasattr(_cfg, 'BRIGADE_NUMBER_MAX') else 160
        new_number = random.randint(1, limit)
        # Номер ніколи не збігається з оригіналом (до 3.1.8 — 7 номерів зі 160)
        # і з маскою іншої бригади документа (з 3.2.3): «40 окремої
        # механізованої бригади» і «66 окремої механізованої бригади» з однією
        # маскою розрізняв лише номер входження, і після перестановки рядків
        # замаскованого тексту unmask міняв їх місцями
        taken = {mask.lower() for mask in _masks_in_use(masking_dict, "brigade_number")}
        for _attempt in range(200):
            if str(new_number) != number and f"{new_number}{rest}".lower() not in taken:
                break
            new_number = random.randint(1, limit)
        while str(new_number) == number:
            new_number = random.randint(1, limit)
        masked = f"{new_number}{rest}"
    return add_to_mapping(masking_dict, instance_counters, "brigade_number", original, masked)

def is_valid_date(day: int, month: int, year: int) -> bool:
    """Чи є ДД.ММ.РРРР датою, яку треба маскувати.

    До 3.0.22 тут стояли межі ЗСУВУ (2015–2035), і все поза ними не вважалось
    датою: дати народження («12.05.1985 р.н.») лишались відкритими поруч із
    замаскованим ПІБ. Розпізнаються роки DATE_DETECT_YEAR_MIN..MAX.
    """
    if year < _cfg.DATE_DETECT_YEAR_MIN or year > _cfg.DATE_DETECT_YEAR_MAX: return False
    try:
        datetime(year, month, day)
        return True
    except ValueError: return False

def mask_date(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує дату у форматі DD.MM.YYYY.

    Логіка: зсув на ±1..30 днів (ніколи 0 — інакше дата лишалась би
    відкритою). Дати документів (2015–2035) після зсуву лишаються в цих
    межах, як і раніше; давніші (дати народження) просто зсуваються.
    """
    masked = _date_mask(original, masking_dict)
    if masked is None:
        return original
    return add_to_mapping(masking_dict, instance_counters, "date", original, masked)


_FULL_DATE_RE = re.compile(r"(?<![\d.])\d{1,2}\.\d{1,2}\.\d{4}(?!\d)")


def _dates_in_masks(entries: Dict) -> Set[str]:
    """Усі повні дати, що стоять у масках категорії «date»: і окремих дат, і
    діапазонів («23.02 по 03.03.2024»)."""
    found: Set[str] = set()
    for info in entries.values():
        if isinstance(info, dict):
            found.update(_FULL_DATE_RE.findall(str(info.get("masked_as", ""))))
    return found


def _range_end_mask(entries: Dict, end: str) -> Optional[str]:
    """Маска дати *end*, якою вона вже стоїть у кінці діапазону: окремо ця
    дата має ту саму маску."""
    for original, info in entries.items():
        if isinstance(info, dict) and original != end and str(original).endswith(end):
            masks = _FULL_DATE_RE.findall(str(info.get("masked_as", "")))
            if masks and _FULL_DATE_RE.findall(str(original))[-1:] == [end]:
                return str(masks[-1])
    return None


def _date_mask(original: str, masking_dict: Dict) -> Optional[str]:
    """Маска дати ДД.ММ.РРРР (наявна в mapping або нова) без запису входження;
    None — це не дата."""
    entries = masking_dict["mappings"]["date"]
    if original in entries:
        return str(entries[original]["masked_as"])
    in_range = _range_end_mask(entries, original)
    if in_range is not None:
        return in_range
    else:
        try:
            match = re.match(r'(\d{1,2})\.(\d{1,2})\.(\d{4})$', original)
            if not match: return None
            # «1.1.2025» → маска теж без провідних нулів
            day_fmt = '%d' if len(match.group(1)) == 1 else '%02d'
            month_fmt = '%d' if len(match.group(2)) == 1 else '%02d'

            day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
            if not is_valid_date(day, month, year): return None

            # Створюємо об'єкт дати та зміщуємо на +-30 днів
            date_obj = datetime(year, month, day)
            seed = get_deterministic_seed(original)
            random.seed(seed)
            shift = random.randint(-30, 30) or random.choice((-1, 1))
            new_date = date_obj + timedelta(days=shift)
            # Маска не має збігатися з іншою датою документа (напр. датою
            # закону, яка не маскується) — інакше unmask їх переплутає.
            # І з маскою іншої дати (з 3.2.3): дві дати з однією маскою
            # розрізняв лише номер входження, і після перестановки рядків
            # замаскованого тексту unmask міняв їх місцями
            taken = _dates_in_masks(entries)
            for attempt in range(1, 11):
                probe = f"{day_fmt % new_date.day}.{month_fmt % new_date.month}.{new_date.year:04d}"
                if not _surname.document_contains(probe) and probe not in taken:
                    break
                random.seed(get_deterministic_seed(f"{original}\x00{attempt}"))
                shift = random.randint(-30, 30) or random.choice((-1, 1))
                new_date = date_obj + timedelta(days=shift)

            # Дати документів лишаються в межах 2015–2035 (як до 3.0.22 —
            # маски наявних дат не змінюються); дату народження 1985 року
            # «підтягувати» до 2015-го не можна — це вже не дата народження
            lo, hi = _cfg.DATE_SHIFT_YEAR_MIN, _cfg.DATE_SHIFT_YEAR_MAX
            if lo <= year <= hi:
                if new_date.year < lo:
                    new_date = datetime(lo, 1, 1) + timedelta(days=random.randint(0, 365))
                elif new_date.year > hi:
                    new_date = datetime(hi, 12, 31) - timedelta(days=random.randint(0, 365))

            masked = f"{day_fmt % new_date.day}.{month_fmt % new_date.month}.{new_date.year:04d}"
        except (ValueError, OverflowError, TypeError, AttributeError) as e:
            if _cfg.DEBUG_MODE:
                # Оригінал — лише з logging.log_sensitive_data: true
                shown = f"'{original}'" if _cfg.LOG_SENSITIVE_DATA else f"of {len(original)} characters"
                print(f"Warning: error parsing a date {shown}: {type(e).__name__}")
            return None
    return masked


def mask_date_range(original: str, start: str, joint: str, end: str, masking_dict: Dict,
                    instance_counters: Dict) -> str:
    """«01.03 по 10.03.2024», «01-10.03.2024»: початок діапазону без року.
    До 3.2.4 маскувався лише кінець: початок лишався відкритим і точним, а
    після зсуву кінця діапазон міг стати перевернутим. Діапазон — один запис
    mapping; початок зсувається на стільки ж днів, що й кінець (маска кінця —
    та сама, що й у цієї дати окремо)."""
    if original in masking_dict["mappings"]["date"]:
        masked = str(masking_dict["mappings"]["date"][original]["masked_as"])
    else:
        end_mask = _date_mask(end, masking_dict)
        if end_mask is None or end_mask == end:
            return original
        try:
            end_date = datetime.strptime(end, "%d.%m.%Y")
            delta = datetime.strptime(end_mask, "%d.%m.%Y") - end_date
            pieces = start.split(".")
            if len(pieces) == 3:
                start_date = datetime(int(pieces[2]), int(pieces[1]), int(pieces[0]))
            else:
                month = int(pieces[1]) if len(pieces) == 2 else end_date.month
                start_date = datetime(end_date.year, month, int(pieces[0]))
                if start_date > end_date:
                    # «з 25.12 по 05.01.2025» — початок у попередньому році; «з
                    # 25 по 05.01.2025» — у попередньому місяці
                    start_date = (datetime(end_date.year - 1, month, int(pieces[0])) if len(pieces) == 2
                                  else (start_date.replace(day=1) - timedelta(days=1)).replace(day=int(pieces[0])))
            # Початок лише з дня після зсуву може опинитись у попередньому
            # місяці («з 01 по 10.03.2024» → «з 23 по 03.03.2024»): день,
            # більший за день кінця, так і читається
            shifted = start_date + delta
        except (ValueError, OverflowError):
            return original
        formats = ["%d" if len(piece) == 1 else "%02d" for piece in pieces[:2]]
        new_start = formats[0] % shifted.day
        if len(pieces) >= 2:
            new_start += "." + formats[1] % shifted.month
        if len(pieces) == 3:
            new_start += f".{shifted.year:04d}"
        masked = new_start + joint + end_mask
        if masked == original or _surname.document_contains(masked):
            return original
    return add_to_mapping(masking_dict, instance_counters, "date", original, masked)


def mask_date_text(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує текстову дату у форматі: "06" жовтня 2025 року.

    Детерміновано (seed від дати), instance tracking через add_to_mapping —
    повторні входження тієї самої дати отримують instances [1, 2, ...]
    і коректно відновлюються при unmask.
    """
    match = _cfg.DATE_TEXT_PATTERN.search(original)
    if not match:
        return original

    day, month_name, year = match.group(1), match.group(2), match.group(3)
    key = f"{day} {month_name} {year}".lower()
    masked_key = add_to_mapping(masking_dict, instance_counters, "date_text", key,
                                _date_text_mask(day, month_name, year, masking_dict))
    return _date_text_as_written(original, day, month_name, year, masked_key)


def _date_text_mask(day: str, month_name: str, year: str, masking_dict: Dict) -> str:
    """Маска текстової дати («день місяць рік», наявна в mapping або нова)
    без запису входження."""
    original_key = f"{day} {month_name} {year}"
    key = original_key.lower()

    masking_dict["mappings"].setdefault("date_text", {})
    existing = masking_dict["mappings"]["date_text"].get(key)
    if existing is not None:
        masked_key = existing["masked_as"] if isinstance(existing, dict) else existing
    else:
        # Генеруємо детермінований seed
        seed = get_deterministic_seed(original_key)
        random.seed(seed)

        # Зміщуємо день на +-5 (в межах 1-28)
        day_shift = random.choice([-5, -3, -2, 2, 3, 5])
        # За межами 1–28 — зсув у інший бік: до 3.2.0 обрізання давало той
        # самий день («1» − 5 → 1, «28» + 3 → 28)
        shifted = int(day) + day_shift
        if not 1 <= shifted <= 28:
            shifted = int(day) - day_shift
        new_day = str(max(1, min(28, shifted))).zfill(len(day))

        # Замінюємо місяць на випадковий інший
        available_months = [m for m in _cfg._MONTHS_UA_LIST if m != month_name.lower()]
        new_month = random.choice(available_months)

        # Зміщуємо рік на +-1
        year_shift = random.choice([-1, 0, 1])
        new_year = str(int(year) + year_shift)

        masked_key = f"{new_day} {new_month} {new_year}"
        # … і не з маскою іншої текстової дати (з 3.2.3; див. mask_date)
        taken = _masks_in_use(masking_dict, "date_text")
        for attempt in range(1, 11):
            if not _surname.document_contains(masked_key) and masked_key not in taken:
                break
            random.seed(get_deterministic_seed(f"{original_key}\x00{attempt}"))
            new_month = random.choice(available_months)
            new_year = str(int(year) + random.choice([-1, 0, 1]))
            masked_key = f"{new_day} {new_month} {new_year}"
    return str(masked_key)


def _date_text_as_written(original: str, day: str, month_name: str, year: str, masked_key: str) -> str:
    """*original* («"06" жовтня 2025 року») з днем, місяцем і роком маски."""
    parts = masked_key.split()
    if len(parts) < 3:
        return original
    # Місяць — у регістрі оригіналу («Жовтня» → «Грудня», «ЖОВТНЯ» →
    # «ГРУДНЯ»): mapping зберігає дату в нижньому регістрі, і unmask бере
    # регістр місяця з маски (до 3.1.21 капс ставав «Грудня»)
    new_month_text = _apply_original_case(month_name, parts[1])
    return original.replace(day, parts[0], 1).replace(
        month_name, new_month_text, 1).replace(year, parts[2], 1)


def mask_date_text_range(original: str, start: str, joint: str, end: str, masking_dict: Dict,
                         instance_counters: Dict) -> str:
    """«5 по 15 березня 2024 року», «5–15 березня 2024»: день початку
    діапазону перед текстовою датою (до 3.2.4 лишався відкритим). Один запис
    mapping у категорії «date»: маска — початок, зсунутий разом із кінцем, і
    маска кінця, якою її має ця дата окремо."""
    if original in masking_dict["mappings"]["date"]:
        masked = str(masking_dict["mappings"]["date"][original]["masked_as"])
    else:
        match = _cfg.DATE_TEXT_PATTERN.search(end)
        if not match:
            return original
        day, month_name, year = match.group(1), match.group(2), match.group(3)
        # Регістр місяця відновлюється разом з усім записом: лише малими чи капсом
        if not (month_name.islower() or month_name.isupper()):
            return original
        masked_key = _date_text_mask(day, month_name, year, masking_dict)
        new_day = masked_key.split()[0]
        if not new_day.isdigit():
            return original
        new_start = max(1, int(new_day) - max(1, int(day) - int(start)))
        masked_end = _date_text_as_written(end, day, month_name, year, masked_key)
        # Два різні діапазони не мають дістати одну маску: день початку — найближчий вільний
        taken = _masks_in_use(masking_dict, "date")
        candidates = sorted(range(1, 29), key=lambda d: (abs(d - new_start), d))
        masked = next((text for text in (str(d).zfill(len(start)) + joint + masked_end for d in candidates)
                       if text not in taken), original)
        if masked == original or _surname.document_contains(masked):
            return original
    return add_to_mapping(masking_dict, instance_counters, "date", original, masked)


# Аліас для зворотної сумісності (історично було дві копії функції)
_mask_date_text = mask_date_text


# ============================================================================
# RANK MASKING
# ============================================================================

def get_rank_category_and_match(text: str) -> Tuple[Optional[str], Optional[str]]:
    """Категорія звання та збіг. Найдовший збіг серед усіх категорій (за
    рівної довжини — перша категорія): до 3.1.20 включно армійський шаблон знаходив
    «капітан» у «капітан 1-го рангу» і «капітан-лейтенант», і флотське
    звання маскувалось армійським («майор»)."""
    text_lower = text.lower()
    best: Tuple[Optional[str], Optional[str]] = (None, None)
    for category, pattern in _cfg.RANK_PATTERNS.items():
        match = re.search(pattern, text_lower, re.IGNORECASE)
        if match and (best[1] is None or len(match.group(0)) > len(best[1])):
            best = (category, match.group(0))
    return best

def get_rank_info(rank_form: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    rank_lower = rank_form.lower()
    if rank_lower in _cfg.RANK_TO_NOMINATIVE:
        return _cfg.RANK_TO_NOMINATIVE[rank_lower]
    return None, None, None

def get_rank_in_case(nominative_rank: str, target_case: str) -> str:
    if nominative_rank not in _cfg.RANK_DECLENSIONS: return nominative_rank
    if target_case == "dative_ovi":
        # Звання без форми на «-ові» (рядовий) — звичайний давальний
        return (_cfg.RANK_DATIVE_OVI.get(nominative_rank)
                or _cfg.RANK_DECLENSIONS[nominative_rank]["dative"])
    return _cfg.RANK_DECLENSIONS[nominative_rank].get(target_case, nominative_rank)

def _nearest_free_rank(hierarchy, idx: int, search_key: str, avoid) -> Optional[str]:
    """Найближче до позиції *idx* звання ієрархії, якого немає в *avoid*:
    спершу сусіди за дозволеними зсувами, далі — за відстанню."""
    for alt_shift in sorted(_cfg.RANK_SHIFT_OPTIONS, key=abs):
        alt = str(hierarchy[max(0, min(len(hierarchy) - 1, idx + alt_shift))])
        if alt.lower() != search_key and alt.lower() not in avoid:
            return alt
    for distance in range(1, len(hierarchy)):
        free = [str(hierarchy[i]) for i in (idx + distance, idx - distance)
                if 0 <= i < len(hierarchy) and hierarchy[i].lower() != search_key
                and hierarchy[i].lower() not in avoid]
        if free:
            return free[0]
    return None


def mask_rank(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує звання (базова версія).

    Логіка:
    1. Визначає категорію звання (army, naval, legal, medical)
    2. Знаходить позицію у відповідній ієрархії
    3. Генерує нове звання зі зсувом +-1-2 позиції
    4. Зберігає граматичний відмінок
    """
    original_key = original.lower()
    detected_base, detected_case, detected_gender = get_rank_info(original_key)

    # Use nominative (base) form as the lookup/storage key for consistent mapping
    lookup_key = detected_base.lower() if detected_base else original_key
    search_key = detected_base.lower() if detected_base else original_key

    # Instance tracking: перевіряємо чи це звання вже не є маскою іншого
    if lookup_key in masking_dict["mappings"]["rank"]:
        is_someone_else_mask = False
        for other_original, other_data in masking_dict["mappings"]["rank"].items():
            if isinstance(other_data, dict) and "masked_as" in other_data:
                if other_data["masked_as"].lower() == lookup_key and other_original != lookup_key:
                    is_someone_else_mask = True
                    break
        if not is_someone_else_mask:
            masked = masking_dict["mappings"]["rank"][lookup_key]["masked_as"]
            final_masked = add_to_mapping(masking_dict, instance_counters, "rank", lookup_key, masked)
            # Apply grammatical case if the original was not nominative
            if detected_case and detected_case != "nominative":
                final_masked = get_rank_in_case(final_masked, detected_case)
            if _cfg.PRESERVE_CASE: return _apply_original_case(original, final_masked)
            return final_masked

    # Визначаємо категорію та ієрархію звань
    category_name, matched = get_rank_category_and_match(search_key)
    if not matched: return original

    if category_name == "army": hierarchy = _cfg.ARMY_RANKS
    elif category_name == "naval": hierarchy = _cfg.NAVAL_RANKS
    elif category_name == "legal": hierarchy = _cfg.LEGAL_RANKS
    elif category_name == "medical": hierarchy = _cfg.MEDICAL_RANKS
    else: return original

    try: idx = [r.lower() for r in hierarchy].index(matched.lower())
    except ValueError: return original

    # Генеруємо нове звання зі зсувом позиції
    seed = get_deterministic_seed(search_key)
    random.seed(seed)
    shift = random.choice(_cfg.RANK_SHIFT_OPTIONS)
    new_idx = max(0, min(len(hierarchy) - 1, idx + shift))
    masked = hierarchy[new_idx]

    # Уникаємо випадків коли звання мапиться саме на себе
    attempts = 0
    while masked.lower() == search_key and attempts < 10:
        shift = random.choice(_cfg.RANK_SHIFT_OPTIONS)
        new_idx = max(0, min(len(hierarchy) - 1, idx + shift))
        masked = hierarchy[new_idx]
        attempts += 1

    # Звання, яке в документі лишиться відкритим (без ПІБ), — не маска:
    # інакше unmask переплутає його з маскою. Беремо найближчого сусіда
    # за зсувом; якщо всі зайняті — лишається перший варіант (v3.1.9)
    # Маска, яку в цьому документі вже має інше звання, — теж не маска, поки
    # є вільні: до 3.2.2 «капітан-лейтенант» і «молодший лейтенант» могли
    # обидва стати «лейтенантом», і розрізняв їх лише номер входження — після
    # перестановки рядків замаскованого тексту вони мінялись місцями
    taken = {str(info.get("masked_as", "")).lower()
             for key, info in masking_dict["mappings"]["rank"].items()
             if key != lookup_key and isinstance(info, dict)}
    if masked.lower() in taken and masked.lower() not in _cfg.AVOID_RANK_MASKS:
        masked = _nearest_free_rank(hierarchy, idx, search_key, _cfg.AVOID_RANK_MASKS | taken) or masked
    elif masked.lower() in _cfg.AVOID_RANK_MASKS:
        # Усі сусіди за зсувом відкрито стоять у документі (великий наказ,
        # де згадано десятки звань) — найближче вільне звання ієрархії.
        # До 3.2.0 лишався перший варіант, і unmask підміняв відкрите
        # звання («доповіла капітану роти» → «майору»).
        # Вільних звань немає зовсім (кожне звання ієрархії десь у
        # документі стоїть відкрито): будь-яка маска збіглася б із
        # відкритим текстом, і unmask мовчки ставив би чужі звання.
        # Звання лишається як є — так воно відновлюється точно
        masked = (_nearest_free_rank(hierarchy, idx, search_key, _cfg.AVOID_RANK_MASKS | taken)
                  or _nearest_free_rank(hierarchy, idx, search_key, _cfg.AVOID_RANK_MASKS)
                  or search_key)

    # Звання, що в документі стоїть і в жіночій формі («солдатки»), потребує
    # маски з жіночою формою: «рядовий» її не має, і «солдатки» ставало
    # «рядового», а unmask повертав «солдата» (v3.1.14). Беремо найближче
    # звання ієрархії з жіночою формою
    if search_key in _cfg.FEMININE_RANK_BASES and masked.lower() not in _cfg.RANK_FEMININE_MAP:
        for distance in range(1, len(hierarchy)):
            for alt_idx in (idx + distance, idx - distance):
                if 0 <= alt_idx < len(hierarchy):
                    alt = hierarchy[alt_idx]
                    if (alt.lower() != search_key and alt.lower() in _cfg.RANK_FEMININE_MAP
                            and alt.lower() not in _cfg.AVOID_RANK_MASKS):
                        masked = alt
                        break
            else:
                continue
            break

    # Звання, записане в документі з нерозривним пробілом, табом чи
    # подвійним пробілом між словами, потребує маски з тією самою кількістю
    # слів: роздільники переносяться в маску лише слово в слово, і
    # «старший\xa0майстер-сержант» → «майстер-сержант» розмасковувався зі
    # звичайним пробілом (після 3.1.20)
    if search_key in _cfg.SPACED_RANK_BASES and len(masked.split()) != len(search_key.split()):
        need_feminine = search_key in _cfg.FEMININE_RANK_BASES
        n_words = len(search_key.split())
        for distance in range(1, len(hierarchy)):
            for alt_idx in (idx + distance, idx - distance):
                if 0 <= alt_idx < len(hierarchy):
                    alt = hierarchy[alt_idx]
                    if (alt.lower() != search_key and len(alt.split()) == n_words
                            and alt.lower() not in _cfg.AVOID_RANK_MASKS
                            and (not need_feminine or alt.lower() in _cfg.RANK_FEMININE_MAP)):
                        masked = alt
                        break
            else:
                continue
            break

    # Звання, що в документі стоїть у давальному на «-ові» («майорові»),
    # потребує маски з такою формою — інакше «рядовому» розмасковувалось би
    # в «майору» (після 3.1.21). Решта вимог — як у блоках вище
    if search_key in _cfg.OVI_RANK_BASES and masked.lower() not in _cfg.RANK_DATIVE_OVI:
        need_feminine = search_key in _cfg.FEMININE_RANK_BASES
        same_words = len(search_key.split()) if search_key in _cfg.SPACED_RANK_BASES else None
        for distance in range(1, len(hierarchy)):
            for alt_idx in (idx + distance, idx - distance):
                if 0 <= alt_idx < len(hierarchy):
                    alt = hierarchy[alt_idx]
                    if (alt.lower() != search_key and alt.lower() in _cfg.RANK_DATIVE_OVI
                            and alt.lower() not in _cfg.AVOID_RANK_MASKS
                            and (same_words is None or len(alt.split()) == same_words)
                            and (not need_feminine or alt.lower() in _cfg.RANK_FEMININE_MAP)):
                        masked = alt
                        break
            else:
                continue
            break

    # Store mapping by base form (nominative) for consistency
    final_masked = add_to_mapping(masking_dict, instance_counters, "rank", lookup_key, masked)

    # Застосовуємо граматичний відмінок якщо потрібно
    if detected_case and detected_case != "nominative":
        final_masked = get_rank_in_case(final_masked, detected_case)
    # БАГ #16 & #18 FIX: Застосовуємо регістр ПІСЛЯ add_to_mapping
    if _cfg.PRESERVE_CASE:
        # Спеціальна обробка для складених звань (з дефісом або пробілом)
        if '-' in original and original.istitle():
            return final_masked.title()

        # БАГ #18 FIX: Перевірка для багатослівних звань у Title Case
        words = original.split()
        if len(words) > 1:
            all_title = all(word and word[0].isupper() for word in words if word)
            if all_title:
                return final_masked.title()

        # Інакше використовуємо стандартну логіку збереження регістру
        return _apply_original_case(original, final_masked)
    return final_masked

def mask_rank_preserve_case(original_text: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує звання зі збереженням регістру та граматичного відмінка (Bug Fix #16-18).
    """
    base_rank_text, additional_words = extract_base_rank(original_text)
    # Латинські літери-двійники («cтарший лейтенант») — як кириличні
    folded = fold_rank_spelling(base_rank_text)
    base_male_form, detected_case, gender = get_rank_info(folded)

    if not base_male_form:
        masked_result = mask_rank(base_rank_text, masking_dict, instance_counters)
        return f"{masked_result} {additional_words}" if additional_words else masked_result

    masked_base_male = mask_rank(base_male_form, masking_dict, instance_counters)
    final_rank = None

    if gender == 'female':
        if masked_base_male.lower() in _cfg.RANK_FEMININE_MAP:
            masked_base_female = _cfg.RANK_FEMININE_MAP[masked_base_male.lower()]
            if masked_base_female in _cfg.RANK_DECLENSIONS_FEMALE and detected_case:
                final_rank = _cfg.RANK_DECLENSIONS_FEMALE[masked_base_female].get(detected_case, masked_base_female)
            else: final_rank = masked_base_female
        else:
            if masked_base_male.lower() in _cfg.RANK_DECLENSIONS and detected_case:
                final_rank = get_rank_in_case(masked_base_male.lower(), detected_case)
            else: final_rank = masked_base_male
    else:
        if masked_base_male.lower() in _cfg.RANK_DECLENSIONS and detected_case:
            final_rank = get_rank_in_case(masked_base_male.lower(), detected_case)
        else: final_rank = masked_base_male

    if _cfg.PRESERVE_CASE and final_rank:
        final_rank = _apply_original_case(base_rank_text, final_rank)
        _remember_exact_rank(masking_dict, base_male_form, base_rank_text)
    # Жіноча форма («капітанці»), а маска жіночої форми не має («старшому
    # прапорщику» — коли решта звань зайнята): рід із маски не відновити. До
    # 3.2.1 unmask повертав «капітану»
    if gender == 'female' and masked_base_male.lower() not in _cfg.RANK_FEMININE_MAP:
        _remember_exact_rank(masking_dict, base_male_form, base_rank_text, always=True)
    # preserve_case: false — маска завжди малими літерами, тож
    # регістр звання теж лише з mapping (до 3.2.1 «МАЙОР» повертався як «майор»)
    if not _cfg.PRESERVE_CASE and not base_rank_text.islower():
        _remember_exact_rank(masking_dict, base_male_form, base_rank_text, always=True)
    # Написання з латинською літерою теж відновлюється лише з mapping
    if folded != base_rank_text.lower():
        _remember_exact_rank(masking_dict, base_male_form, base_rank_text, always=True)
    result = final_rank if final_rank else masked_base_male
    return f"{result} {additional_words}" if additional_words else result


def _remember_exact_rank(masking_dict: Dict, base_form: str, written: str, always: bool = False) -> None:
    """Звання, записане нестандартним регістром («Старший Лейтенант»,
    «старшому ЛЕЙТЕНАНТУ»): регістр маски його не передає, тож написання
    зберігається в mapping — «exact»: {номер входження: текст}. До 3.2.1
    unmask повертав «Старший лейтенант» / «старшому лейтенанту»."""
    regular = written.isupper() or written.islower() or (written[:1].isupper() and written[1:].islower())
    if regular and not always:
        return
    entry = masking_dict["mappings"]["rank"].get(base_form.lower())
    if isinstance(entry, dict) and entry.get("instances"):
        entry.setdefault("exact", {})[str(entry["instances"][-1])] = written
