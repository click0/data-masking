#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Core unmasking logic: text and JSON restoration.

Extracted from unmask_data.py during the package refactoring (v2.5.0).
"""

import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from typing import TypedDict
except ImportError:  # pragma: no cover — py3.7
    from typing_extensions import TypedDict  # type: ignore[assignment]

_logger = logging.getLogger(__name__)


class FoundRank(TypedDict, total=False):
    """Знайдене в тексті звання (span + текст; simple — маска-без-словника)."""
    start: int
    end: int
    text: str
    simple: bool

from datamasking import _jsontext
from datamasking.rank_data import (
    RANK_DATIVE_OVI,
    RANK_DECLENSIONS,
    RANK_FEMININE_MAP,
    RANK_DECLENSIONS_FEMALE,
    RANK_TO_NOMINATIVE,
    ALL_RANK_FORMS
)

from datamasking.unmasking.helpers import (
    get_rank_info, check_mapping_version,
    find_all_occurrences, build_instance_map, instance_original,
    _apply_original_case, is_real_mask, extract_base_rank,
)


def _reapply_separators(raw: str, restored: str) -> str:
    """Роздільники між словами звання (таб, подвійний пробіл) — як у
    замаскованому тексті, якщо кількість слів не змінилась."""
    seps = re.findall(r"\s+", raw.strip())
    words = restored.split()
    if len(seps) != len(words) - 1:
        return restored
    out = [words[0]]
    for sep, w in zip(seps, words[1:]):
        out.append(sep)
        out.append(w)
    return "".join(out)


# Межа слова з літер: поруч не літера. Цифра чи «_» впритул — не перешкода:
# маскування бере і «22.10.2004Іванов», і «28.02.1950капітану» (дата зникає
# на час розбору рядка), і «_Петренко І.П._», тож і unmask має їх знаходити
# — до 3.2.1 межею було «не літера/цифра/_», і такі маски лишались у тексті
# Апостроф між літерами — частина слова («Любов'ю», «Мар'яна»): до 3.2.2
# маска «Любов» знаходилась усередині «Любов'ю», і слово діставало чужий оригінал
_NOT_AFTER_LETTER = r"(?<![^\W\d_])(?<![^\W\d_]['’ʼ])"
_NOT_BEFORE_LETTER = r"(?![^\W\d_])(?!['’ʼ][^\W\d_])"


def _rank_pattern(rank_form: str) -> str:
    """Регулярний вираз звання: слова через будь-які пробільні роздільники,
    межі — не літера і не дефіс між літерами («майор» у «генерал-майор» і
    «майор-інструктор» — не звання, а «-майор Петренко» у переліку і «майор-
    Петренко» — звання)."""
    return (_NOT_AFTER_LETTER + r'(?<![^\W\d_]-)' + r'\s+'.join(re.escape(w) for w in rank_form.split())
            + _NOT_BEFORE_LETTER + r'(?!-[^\W\d_])')


def unmask_ranks_gender_aware(masked_text: str, masking_map: Dict) -> Tuple[str, Dict]:
    """
    Відновлення звань з урахуванням гендеру та граматичних відмінків.
    """
    restored_text = masked_text
    stats = {"restored_count": 0, "skipped_count": 0}

    mappings = masking_map.get("mappings", {})
    temp_map_for_ranks = {"mappings": {"rank": mappings.get("rank", {})}}
    rank_instance_map = build_instance_map(temp_map_for_ranks)

    all_masked_ranks = set()
    # Точне написання окремих входжень (звання нестандартним регістром —
    # «Старший Лейтенант»; з 3.2.1): маска -> {номер входження: текст}
    rank_exact: Dict[str, Dict[int, str]] = {}
    for original, mask_info in mappings.get("rank", {}).items():
        if isinstance(mask_info, dict) and "masked_as" in mask_info:
            all_masked_ranks.add(mask_info["masked_as"].lower())
            exact = mask_info.get("exact")
            if isinstance(exact, dict):
                for number, written in exact.items():
                    if isinstance(written, str) and str(number).isdigit():
                        rank_exact.setdefault(mask_info["masked_as"].lower(), {})[int(number)] = written

    # КРОК 1: ПОШУК ВСІХ ЗВАНЬ У ТЕКСТІ
    # ALL_RANK_FORMS відсортовано за довжиною спадно, тож довша форма
    # («головний майстер-сержант») зустрічається першою; коротша, що є її
    # підрядком («майстер-сержант»), НЕ має додаватись повторно: інакше
    # лічильник instances для коротшої форми зсувався і справжнє окреме
    # входження діставало неіснуючий instance → пропуск або чуже звання
    # (проявлялось у --re-mask, де маски проходів перекриваються як підрядки)
    all_found_ranks: List[FoundRank] = []
    covered = bytearray(len(restored_text) + 1)
    # Більшості форм звань у документі немає: перше слово форми спершу
    # шукається як підрядок (це значно дешевше за regex на весь текст)
    lowered_text = restored_text.lower()
    for rank_form in ALL_RANK_FORMS:
        if rank_form.split(None, 1)[0].lower() not in lowered_text:
            continue
        # Між словами звання — будь-який пробільний роздільник (маскування
        # зберігає таб/подвійний пробіл оригіналу, v3.1.7). Межа — не лише
        # \b: звання не починається й не закінчується на дефісі, інакше
        # «майор медичної служби» знаходилось усередині «генерал-майор
        # медичної служби», перекривало його, і маска лишалась у тексті
        pattern = _rank_pattern(rank_form)
        for match in re.finditer(pattern, restored_text, re.IGNORECASE):
            if 1 in covered[match.start():match.end()]:
                continue
            covered[match.start():match.end()] = b'\x01' * (match.end() - match.start())
            all_found_ranks.append({
                "start": match.start(),
                "end": match.end(),
                "text": match.group(0)
            })

    # Fallback: звання-маски, які відсутні у словнику
    for masked_rank in all_masked_ranks:
        pattern = _rank_pattern(masked_rank)
        for match in re.finditer(pattern, restored_text, re.IGNORECASE):
            overlaps = any(
                match.start() < found["end"] and match.end() > found["start"]
                for found in all_found_ranks
            )
            if not overlaps:
                all_found_ranks.append({
                    "start": match.start(),
                    "end": match.end(),
                    "text": match.group(0),
                    "simple": True
                })

    all_found_ranks.sort(key=lambda x: x['start'])

    # КРОК 2: ОБРОБКА КОЖНОГО ЗНАЙДЕНОГО ЗВАННЯ
    replacements_to_do: List[Tuple[int, int, str]] = []
    instance_counters: Dict[str, int] = {}

    for found in all_found_ranks:
        # ЛОГІКА A: ПРОСТА ЗАМІНА
        if found.get("simple", False):
            full_rank_text = " ".join(found["text"].split())
            base_rank, additional_words = extract_base_rank(full_rank_text)
            masked_rank_lower = base_rank.lower()

            instance_counters.setdefault(masked_rank_lower, 0)
            instance_counters[masked_rank_lower] += 1
            instance_num = instance_counters[masked_rank_lower]

            original_rank_opt = instance_original(rank_instance_map.get(masked_rank_lower, {}), instance_num)
            if original_rank_opt is not None:
                original_rank = original_rank_opt

                if not is_real_mask(masked_rank_lower, masking_map, all_masked_ranks):
                    stats["skipped_count"] += 1
                    continue

                original_rank = (rank_exact.get(masked_rank_lower, {}).get(instance_num)
                                 or _apply_original_case(base_rank, original_rank))
                restored_full_rank = f"{original_rank} {additional_words}" if additional_words else original_rank

                replacements_to_do.append((found["start"], found["end"],
                                           _reapply_separators(found["text"], restored_full_rank)))
                stats["restored_count"] += 1
            else:
                stats["skipped_count"] += 1
            continue

        # ЛОГІКА B: РОЗУМНА ЗАМІНА (з відновленням відмінку та роду)
        full_rank_text = " ".join(found["text"].split())
        base_rank_text, additional_words = extract_base_rank(full_rank_text)

        base_masked_form, case, gender = get_rank_info(base_rank_text)

        if not base_masked_form:
            continue

        instance_counters.setdefault(base_masked_form, 0)
        instance_counters[base_masked_form] += 1
        instance_num = instance_counters[base_masked_form]

        original_base_opt = instance_original(rank_instance_map.get(base_masked_form, {}), instance_num)
        if original_base_opt is not None:
            original_base_form = original_base_opt

            if not is_real_mask(base_masked_form, masking_map, all_masked_ranks):
                stats["skipped_count"] += 1
                continue

            reconstructed_form = original_base_form

            if gender == 'female':
                if original_base_form in RANK_FEMININE_MAP:
                    base_female = RANK_FEMININE_MAP[original_base_form]
                    if base_female in RANK_DECLENSIONS_FEMALE:
                        reconstructed_form = RANK_DECLENSIONS_FEMALE[base_female].get(case or 'nominative', base_female)

            else:
                if case == "dative_ovi" and original_base_form in RANK_DECLENSIONS:
                    # «майорові» (з 3.2.0; див. rank_data.RANK_DATIVE_OVI)
                    reconstructed_form = (RANK_DATIVE_OVI.get(original_base_form)
                                          or RANK_DECLENSIONS[original_base_form]["dative"])
                elif original_base_form in RANK_DECLENSIONS:
                    reconstructed_form = RANK_DECLENSIONS[original_base_form].get(case or 'nominative', original_base_form)

            reconstructed_form = (rank_exact.get(base_masked_form, {}).get(instance_num)
                                  or _apply_original_case(base_rank_text, reconstructed_form))
            restored_full_rank = f"{reconstructed_form} {additional_words}" if additional_words else reconstructed_form

            replacements_to_do.append((found["start"], found["end"],
                                       _reapply_separators(found["text"], restored_full_rank)))
            stats["restored_count"] += 1
        elif base_masked_form in rank_instance_map:
            # Маска є в mapping, але для цього входження оригіналу немає
            stats["skipped_count"] += 1
        # інакше — справжнє звання, яке не маскувалось (--exclude rank,
        # enable_ranks: false): це не пропуск, і строгий режим не має падати

    # КРОК 3: ВИКОНАННЯ ЗАМІН
    # Сегментами в порядку документа — O(n) замість квадратичної
    # пересборки рядка на кожну заміну
    replacements_to_do.sort(key=lambda x: x[0])
    segments = []
    prev_end = 0
    for start, end, original in replacements_to_do:
        if start < prev_end:
            continue
        segments.append(restored_text[prev_end:start])
        segments.append(original)
        prev_end = end
    if segments:
        segments.append(restored_text[prev_end:])
        restored_text = ''.join(segments)

    return restored_text, stats


# Пробіли — лише після лапки (інакше квадратичний час на довгих пробілах);
# між днем і місяцем пробілу може не бути («28»вересня — так маскується)
_DT_OPENING = '«"„“\'‘'
_DT_QUOTE_OPEN = r'(?:[' + _DT_OPENING + r']\s*)?'
_DT_QUOTE_CLOSE = r'\s*(?:[»"“”\'’]\s*)?'
_DT_STRIP_RE = re.compile(r'[«»"„“”\'‘’]')


def _restore_quoted_date(matched: str, masked_key: str, original_key: str) -> str:
    """Відновлює текстову дату, зберігаючи лапки/пробіли як у тексті:
    «28» вересня 2025 + (28 вересня 2025 → 31 грудня 2025) = «31» грудня 2025."""
    m_day, m_month, m_year = masked_key.split()
    o_day, o_month, o_year = original_key.split()
    out = matched
    out = re.sub(re.escape(m_day), o_day, out, count=1)
    out = re.sub(re.escape(m_month), lambda mm: _apply_original_case(mm.group(0), o_month), out, count=1, flags=re.IGNORECASE)
    out = re.sub(re.escape(m_year), o_year, out, count=1)
    return out


def _counts_any_case(masking_map: Dict) -> bool:
    """Номери входжень маски в цьому mapping рахуються без урахування її
    регістру: позначка «instance_case» (з 3.2.0). Прохід ланцюга --re-mask,
    записаний версіями 3.2.0–3.2.1, позначки не має (вона губилась при
    збиранні ланцюга), хоча рахувався так само, — його видає версія проходу."""
    marker = masking_map.get("instance_case")
    if marker is not None:
        return bool(marker == "insensitive")
    if "pass" not in masking_map:
        return False
    version = re.match(r"v?(\d+)\.(\d+)", str(masking_map.get("version", "")))
    return version is not None and (int(version.group(1)), int(version.group(2))) >= (3, 2)


# Місце номера наказу: одразу після «№» або далі в переліку («№ 12, 13 та 14»)
_NUMBER_SIGN_CONTEXT_RE = re.compile(
    r"№\s*(?:\d+(?:[/-]\d+)*(?:\s*,\s*|\s+(?:та|і|й)\s+))*$", re.IGNORECASE)


def _added_bare_numbers(text: str, matches: List["re.Match[str]"], mappings: Dict) -> Set[int]:
    """Позиції входжень маски номера наказу, які масками не є.

    Маска номера — саме число («№ 2» → «№ 1»), і шукається вона за
    значенням. Якщо до замаскованого тексту додали нумерацію рядків («1.»,
    «2.») чи будь-яке інше число, воно збігається з маскою: до 3.2.4 unmask
    відновлював «1.» як номер наказу. Номер наказу завжди стоїть після «№»
    (або далі в переліку номерів), тож коли в тексті є входження маски і на
    такому місці, і деінде — масками є лише перші. У неправленому тексті
    «деінде» не буває: маска не збігається з числами документа."""
    bare = {str(info["masked_as"]) for info in mappings.get("order_number", {}).values()
            if isinstance(info, dict) and str(info.get("masked_as", "")).isdigit()}
    if not bare:
        return set()
    for category, entries in mappings.items():
        if category != "order_number":
            bare -= {str(info.get("masked_as")) for info in entries.values() if isinstance(info, dict)}
    placed: Dict[str, List[int]] = {}
    elsewhere: Dict[str, List[int]] = {}
    for m in matches:
        mask = m.group(0)
        if mask in bare:
            in_place = _NUMBER_SIGN_CONTEXT_RE.search(text, max(0, m.start() - 120), m.start()) is not None
            (placed if in_place else elsewhere).setdefault(mask, []).append(m.start())
    return {pos for mask, positions in elsewhere.items() if mask in placed for pos in positions}


def unmask_other_data(masked_text: str, masking_map: Dict) -> Tuple[str, Dict]:
    """
    Відновлення інших типів даних (окрім звань).

    Один прохід по тексту єдиним alternation-regex з усіх масок —
    O(текст) замість O(масок × текст). Альтернативи сортуються за довжиною
    спадно, щоб довша маска мала пріоритет над коротшою (яка може бути її
    підрядком). Instance tracking: per-mask лічильник входжень зліва направо
    збігається з порядком, у якому instance-номери присвоювались при маскуванні.
    """
    restored_text = masked_text

    mappings_copy = masking_map.get("mappings", {}).copy()
    if "rank" in mappings_copy:
        del mappings_copy["rank"]

    instance_map = build_instance_map({"mappings": mappings_copy})
    stats = {"restored_count": 0, "skipped_count": 0}
    if not instance_map:
        return restored_text, stats

    # lower(маска) -> {точна маска: {instance_num: original}}. Маски, що
    # різняться лише регістром («Павло» / «ПАВЛО»), рахуються окремо — як
    # і при маскуванні (до 3.1.9 зливались, і третє входження відновлювалось
    # чужим ім'ям). Форма, якої немає в mapping, береться без урахування регістру
    by_lower: Dict[str, Dict[str, Dict[int, str]]] = {}
    for masked_value, inst_map in instance_map.items():
        by_lower.setdefault(masked_value.lower(), {})[masked_value] = inst_map
    # З 3.2.0 mask рахує входження без урахування регістру маски (позначка
    # instance_case у mapping): тоді номери в межах «маски в будь-якому
    # регістрі» унікальні, і рахувати треба так само. Старіші mapping —
    # за точним регістром, як і раніше
    case_insensitive = _counts_any_case(masking_map)

    def _lookup(matched: str, key: str):
        group = by_lower.get(key)
        if not group:
            return None, key
        if case_insensitive:
            merged_ci: Dict[int, str] = {}
            for inst in group.values():
                merged_ci.update(inst)
            return merged_ci, key
        if matched in group:
            return group[matched], matched
        if len(group) == 1:
            return next(iter(group.values())), key
        merged: Dict[int, str] = {}
        for inst in group.values():
            merged.update(inst)
        return merged, key

    # Текстові дати зберігаються в mapping без лапок («31 грудня 2025»), а в
    # тексті день часто в лапках: «28» вересня 2025. Для них — толерантний
    # до лапок патерн, а збіг нормалізується до ключа mapping
    date_text_masks = {
        info["masked_as"] for info in mappings_copy.get("date_text", {}).values()
        if isinstance(info, dict) and "masked_as" in info
    }
    date_text_lower = {m.lower() for m in date_text_masks}

    def _alternative(mask: str) -> str:
        if mask in date_text_masks:
            parts = mask.split()
            if len(parts) == 3 and parts[0].isdigit():
                return (_DT_QUOTE_OPEN + re.escape(parts[0]) + _DT_QUOTE_CLOSE
                        + re.escape(parts[1]) + r'\s+' + re.escape(parts[2]))
        return re.escape(mask)

    # Ініціали — одна-дві літери: їхня межа сувора («не літера/цифра»),
    # інакше маска «Р.» знаходилась би в «2024р.»
    initials_masks = {
        info["masked_as"] for info in mappings_copy.get("initials", {}).values()
        if isinstance(info, dict) and isinstance(info.get("masked_as"), str)
    }

    def _after(mask: str) -> str:
        last = mask[-1:]
        if last.isdigit():
            return r'(?!\d)'
        if last.isalpha():
            return r'(?![^\W_])' if mask in initials_masks else _NOT_BEFORE_LETTER
        return ''  # ініціали впритул до прізвища: «Ґ.Є.Пебоженко»

    def _combined(masks: List[str]) -> str:
        """Єдиний regex з усіх масок; *masks* — довші першими.

        Межа залежить від краю маски. Цифра (дата, ІПН, номер) може стояти
        впритул до літер («31.12.2024р.», «ІПН1234567890» — v3.1.8): межа
        «не цифра». Літера: «не літера» (див. _NOT_AFTER_LETTER). Інший знак
        («№19дск») — без межі: до 3.2.1 «наказ№19дск» не відновлювався, бо
        перед «№» стояла літера.

        Маски згруповано за межею на початку, а маски з літер — ще й за
        першою літерою: перевірка «не після літери» виконується один раз на
        позицію, а не для кожної маски, і всередині слова жодна маска з літер
        не пробується. Порядок «довша маска першою» зберігається: маски з
        різних груп не можуть починатися з того самого символу."""
        letter_tails: Dict[str, List[str]] = {}
        letter_literal: Dict[str, str] = {}
        digit_alts: List[str] = []
        digit_first: Set[str] = set()
        other_alts: List[str] = []
        other_first: Set[str] = set()
        for mask in masks:
            first = mask[:1]
            if not first:
                continue  # порожня маска «знаходилась» би між будь-якими символами
            if first.isdigit():
                alternative = _alternative(mask)
                digit_alts.append(alternative + _after(mask))
                digit_first.add(first)
                if alternative.startswith(_DT_QUOTE_OPEN):
                    digit_first.update(_DT_OPENING)
            elif first.isalpha():
                key = first.lower() if len(first.lower()) == 1 else first
                tail = re.escape(mask[1:]) + _after(mask)
                if mask in initials_masks:
                    # сувора межа: перед ініціалом і не цифра
                    tail = r'(?<!\d' + re.escape(first) + r')' + tail
                letter_tails.setdefault(key, []).append(tail)
                letter_literal.setdefault(key, re.escape(first))
            else:
                other_alts.append(re.escape(mask) + _after(mask))
                other_first.add(first)

        def _any_of(chars: Set[str]) -> str:
            return '[' + ''.join(re.escape(ch) for ch in sorted(chars)) + ']'

        groups = []
        if letter_tails:
            groups.append(_NOT_AFTER_LETTER + '(?:' + '|'.join(
                letter_literal[key] + '(?:' + '|'.join(tails) + ')' for key, tails in letter_tails.items()) + ')')
        if digit_alts:
            groups.append(r'(?<!\d)(?=' + _any_of(digit_first) + ')(?:' + '|'.join(digit_alts) + ')')
        if other_alts:
            groups.append('(?=' + _any_of(other_first) + ')(?:' + '|'.join(other_alts) + ')')
        return '(' + '|'.join(groups) + ')'

    masks_sorted = sorted((m for m in instance_map if m), key=len, reverse=True)
    if not masks_sorted:
        return restored_text, stats
    try:
        big_re = re.compile(_combined(masks_sorted), re.IGNORECASE)
    except re.error as e:
        # Запасний шлях (екзотичні символи в масках). Не тихо: логуємо,
        # бо повільний шлях значно дорожчий на великих документах.
        _logger.warning(
            "Combined unmask regex failed to compile (%s); falling back to "
            "per-mask scan over %d masks — this is much slower on large files",
            e, len(instance_map),
        )
        return _unmask_other_data_slow(restored_text, instance_map, case_insensitive)

    matches = list(big_re.finditer(restored_text))
    not_masks = _added_bare_numbers(restored_text, matches, mappings_copy)

    seen: Dict[str, int] = {}   # маска (точна або lower) -> скільки входжень уже зустріли
    segments: List[str] = []
    prev_end = 0
    for m in matches:
        if m.start() in not_masks:
            continue
        matched = m.group(0)
        key = matched.lower()
        inst, counter_key = _lookup(matched, key)
        # Текстова дата: mapping зберігає її в нижньому регістрі, тож регістр
        # місяця («Жовтня», «ЖОВТНЯ») — з тексту (до 3.1.21 губився)
        quoted_date = bool(inst) and key in date_text_lower
        if not inst and date_text_masks:
            # «28» вересня 2025 → ключ «28 вересня 2025»
            key = _DT_STRIP_RE.sub('', matched).lower()
            key = ' '.join(re.sub(r'(\d)(?=[^\W\d_])', r'\1 ', key).split())
            inst, counter_key = _lookup(key, key)
            quoted_date = inst is not None
        if not inst:
            continue
        n = seen.get(counter_key, 0) + 1
        seen[counter_key] = n
        original_value = instance_original(inst, n)
        if original_value is None:
            stats["skipped_count"] += 1
            continue
        if quoted_date:
            original_value = _restore_quoted_date(matched, key, original_value)
        else:
            original_value = _apply_original_case(matched, original_value)
        segments.append(restored_text[prev_end:m.start()])
        segments.append(original_value)
        prev_end = m.end()
        stats["restored_count"] += 1

    if segments:
        segments.append(restored_text[prev_end:])
        restored_text = ''.join(segments)

    return restored_text, stats


def _unmask_other_data_slow(restored_text: str, instance_map: Dict,
                            case_insensitive: bool = False) -> Tuple[str, Dict]:
    """Запасна реалізація через find_all_occurrences (коли єдиний regex
    не компілюється). Семантика збігається з основним шляхом."""
    stats = {"restored_count": 0, "skipped_count": 0}
    replacements_to_do = []
    if case_insensitive:
        merged: Dict[str, Dict[int, str]] = {}
        for masked_value, inst in instance_map.items():
            merged.setdefault(masked_value.lower(), {}).update(inst)
        instance_map = merged
    for masked_value, instance_to_original in instance_map.items():
        for instance_num, (start_pos, end_pos) in enumerate(
                find_all_occurrences(restored_text, masked_value), 1):
            original = instance_original(instance_to_original, instance_num)
            if original is not None:
                replacements_to_do.append((start_pos, end_pos, original, masked_value))
                stats["restored_count"] += 1
            else:
                stats["skipped_count"] += 1

    replacements_to_do.sort(key=lambda x: x[0])
    segments = []
    prev_end = 0
    for start_pos, end_pos, original_value, masked_value in replacements_to_do:
        if start_pos < prev_end:
            continue
        masked_segment = restored_text[start_pos:end_pos]
        if masked_segment.lower() != masked_value.lower():
            continue
        original_value = _apply_original_case(masked_segment, original_value)
        segments.append(restored_text[prev_end:start_pos])
        segments.append(original_value)
        prev_end = end_pos
    if segments:
        segments.append(restored_text[prev_end:])
        restored_text = ''.join(segments)
    return restored_text, stats


def unmask_text_v2(masked_text: str, masking_map: Dict, map_version: str) -> Tuple[str, Dict]:
    """
    Основна функція unmask для версій 2.x маппінгів.
    """
    if "re_mask_passes" in masking_map:
        passes = masking_map["re_mask_passes"]
        total_stats = {"restored_count": 0, "skipped_count": 0}
        text = masked_text
        for pass_map in reversed(passes):
            pass_version = check_mapping_version(pass_map)
            text, stats = unmask_text_v2(text, pass_map, pass_version)
            total_stats["restored_count"] += stats.get("restored_count", 0)
            total_stats["skipped_count"] += stats.get("skipped_count", 0)
        return text, total_stats

    # Звання — для будь-якого v2.x (до 3.2.0 лише для v2.1: у mapping v2.0
    # звання не відновлювались, бо unmask_other_data категорію rank пропускає)
    if map_version.startswith("v2"):
        text_after_ranks, rank_stats = unmask_ranks_gender_aware(masked_text, masking_map)
        final_text, other_stats = unmask_other_data(text_after_ranks, masking_map)
        return final_text, {
            "restored_count": rank_stats["restored_count"] + other_stats["restored_count"],
            "skipped_count": rank_stats["skipped_count"] + other_stats["skipped_count"]
        }
    else:
        return unmask_other_data(masked_text, masking_map)


def unmask_text_v1(masked_text: str, masking_map: Dict) -> Tuple[str, Dict]:
    """
    Unmask для старих версій 1.x (проста заміна рядків).
    """
    stats = {"restored_count": 0, "skipped_count": 0}
    originals: Dict[str, str] = {}

    for category, cat_mappings in masking_map.get("mappings", {}).items():
        for original, masked in cat_mappings.items():
            if isinstance(masked, str) and masked:
                originals.setdefault(masked, original)
    if not originals:
        return masked_text, stats

    # Один прохід, цілими словами, довші маски першими. До 3.2.0 маски
    # замінювались по черзі через str.replace: відновлений оригінал, що сам
    # був маскою іншого запису, замінювався ще раз («Сидоренко» → «Петренко»
    # → …), а маска «Петро» знаходилась усередині «Петрович»
    alternatives = sorted(originals, key=len, reverse=True)
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(m) for m in alternatives) + r")(?!\w)")

    def _replace(match: "re.Match[str]") -> str:
        stats["restored_count"] += 1
        return originals[match.group(0)]

    return pattern.sub(_replace, masked_text), stats


def unmask_json_with_stats(masked_data: Any, masking_map: Dict, map_version: str) -> Tuple[Any, Dict]:
    """Рекурсивний unmask для JSON структур зі статистикою (v3.1.10: до того
    JSON давав 0/0, і strict_mode завжди завершувався помилкою)."""
    stats = {"restored_count": 0, "skipped_count": 0}

    def unmask_one(text: str) -> Tuple[str, Dict]:
        if map_version.startswith("v2"):
            return unmask_text_v2(text, masking_map, map_version)
        return unmask_text_v1(text, masking_map)

    # Усі рядки — одним текстом, як при маскуванні (datamasking/_jsontext.py):
    # номери входжень масок спільні для всього документа. До 3.1.21 кожен
    # рядок розмасковувався з нуля, і однакова маска двох різних оригіналів
    # у різних рядках відновлювалась першим із них
    strings = _jsontext.collect_strings(masked_data)
    sep = _jsontext.separator(strings) if len(strings) > 1 else None
    if sep is not None:
        restored, st = unmask_one(sep.join(strings))
        parts = restored.split(sep)
        if len(parts) == len(strings):
            return _jsontext.replace_strings(masked_data, iter(parts)), st

    def walk(data: Any) -> Any:
        if isinstance(data, dict):
            return {k: walk(v) for k, v in data.items()}
        if isinstance(data, list):
            return [walk(item) for item in data]
        if isinstance(data, str):
            restored, st = unmask_one(data)
            stats["restored_count"] += st.get("restored_count", 0)
            stats["skipped_count"] += st.get("skipped_count", 0)
            return restored
        return data

    return walk(masked_data), stats


def unmask_json_recursive(masked_data: Any, masking_map: Dict, map_version: str) -> Any:
    """
    Рекурсивний unmask для JSON структур.
    """
    return unmask_json_with_stats(masked_data, masking_map, map_version)[0]


# ============================================================================
# CHAIN UNMASK
# ============================================================================

def unmask_chain(masked_text: str, chain_data: Dict, to_version: int = 0) -> Tuple[str, Dict]:
    """
    Unmask a multi-pass (re-mask chain) masked text by reversing passes.

    to_version: до якого проходу відкотити (0 = оригінал, N = стан після
    N-го проходу). Використовується CLI-прапорцем --to-version.
    """
    passes = chain_data.get("passes", [])
    if not passes:
        return masked_text, {"restored_count": 0, "skipped_count": 0}
    if to_version < 0 or to_version > len(passes):
        raise ValueError(f"to_version must be in 0..{len(passes)}, got {to_version}")

    total_stats = {"restored_count": 0, "skipped_count": 0}
    text = masked_text

    for pass_data in reversed(passes[to_version:]):
        pass_version = check_mapping_version(pass_data)
        text, stats = unmask_text_v2(text, pass_data, pass_version)
        total_stats["restored_count"] += stats.get("restored_count", 0)
        total_stats["skipped_count"] += stats.get("skipped_count", 0)

    return text, total_stats


def unmask_json_chain_with_stats(masked_data: Any, chain_data: Dict, to_version: int = 0) -> Tuple[Any, Dict]:
    """Unmask JSON data masked with multiple passes (chain), зі статистикою.

    to_version — як в unmask_chain (до 3.1.10 для JSON ігнорувався)."""
    passes = chain_data.get("passes", [])
    stats = {"restored_count": 0, "skipped_count": 0}
    if not passes:
        return masked_data, stats
    if to_version < 0 or to_version > len(passes):
        raise ValueError(f"to_version must be in 0..{len(passes)}, got {to_version}")
    data = masked_data
    for pass_data in reversed(passes[to_version:]):
        pass_version = check_mapping_version(pass_data)
        data, st = unmask_json_with_stats(data, pass_data, pass_version)
        stats["restored_count"] += st.get("restored_count", 0)
        stats["skipped_count"] += st.get("skipped_count", 0)
    return data, stats


def unmask_json_chain(masked_data: Any, chain_data: Dict, to_version: int = 0) -> Any:
    """
    Unmask JSON data masked with multiple passes (chain).
    """
    return unmask_json_chain_with_stats(masked_data, chain_data, to_version)[0]


def is_chain_mapping(masking_map: Dict) -> bool:
    """Check if a mapping dict is a chain (multi-pass) mapping."""
    return "passes" in masking_map and isinstance(masking_map["passes"], list)
