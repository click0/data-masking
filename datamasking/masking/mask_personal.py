#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Personal data masking functions: IPN, passport, military ID, names.

Extracted from data_masking.py during the package refactoring (v2.5.0).
"""

import random
import re
from typing import Dict, List, Optional, Set

from datamasking.masking import constants as _cfg
from datamasking.masking.helpers import (
    add_to_mapping, clean_word, get_deterministic_seed, record_instance,
    _apply_original_case, normalize_identifier,
)
from datamasking.masking.declension import (
    ACCUSATIVE, DATIVE, GENITIVE, INSTRUMENTAL, NOMINATIVE, VOCATIVE,
    analyze_name, analyze_patronymic, decline_name, decline_patronymic, fold_homoglyphs,
)
from datamasking.masking.language import (
    generate_easy_name, same_name_forms, normalize_apostrophe,
)
from datamasking.masking import surname as _surname
from datamasking.masking.surname import synthesize_surname, known_surname_forms, paradigm_mask
from datamasking.masking.mask_military import _distinct_mask, _masks_in_use, _reseed


_IPN_WEIGHTS = (-1, 5, 7, 9, 4, 6, 10, 5, 7)


def ipn_checksum(first9: str) -> int:
    """Контрольна цифра РНОКПП (ІПН) за першими 9 цифрами."""
    return (sum(w * int(d) for w, d in zip(_IPN_WEIGHTS, first9)) % 11) % 10


def is_valid_ipn(value: str) -> bool:
    return len(value) == 10 and value.isdigit() and ipn_checksum(value[:9]) == int(value[9])


def mask_ipn(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує ІПН (Індивідуальний податковий номер).

    Формат: 10 цифр
    Логіка: Зберігає перші 3 та останню цифру, змінює середні 6 цифр
    """
    if original in masking_dict["mappings"]["ipn"]:
        masked = masking_dict["mappings"]["ipn"][original]["masked_as"]
    else:
        if len(original) != 10 or not original.isdigit(): return original
        # validation.validate_ipn_checksum: валідний ІПН → валідна маска
        # (контрольна цифра перераховується); невалідний — як і раніше
        fix_checksum = _cfg.VALIDATE_IPN_CHECKSUM and is_valid_ipn(original)

        def _gen(attempt: int) -> str:
            _reseed(original, attempt)
            first9 = original[:3] + ''.join(str(random.randint(0, 9)) for _ in range(6))
            return first9 + (str(ipn_checksum(first9)) if fix_checksum else original[-1])
        masked = _distinct_mask(original, _gen,
                                taken=_masks_in_use(masking_dict, "ipn"))
    return add_to_mapping(masking_dict, instance_counters, "ipn", original, masked)

def mask_passport_id(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує ID паспорту.

    Формат: 9 цифр
    Логіка: Зберігає перші 3 та останню цифру, змінює середні 5 цифр
    """
    if original in masking_dict["mappings"]["passport_id"]:
        masked = masking_dict["mappings"]["passport_id"][original]["masked_as"]
    else:
        if len(original) != 9 or not original.isdigit(): return original

        def _gen(attempt: int) -> str:
            _reseed(original, attempt)
            return original[:3] + ''.join(str(random.randint(0, 9)) for _ in range(5)) + original[-1]
        masked = _distinct_mask(original, _gen,
                                taken=_masks_in_use(masking_dict, "passport_id"))
    return add_to_mapping(masking_dict, instance_counters, "passport_id", original, masked)

def mask_military_id(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує військовий ID.

    Формати:
    - ######  (6 цифр)
    - AA ######  (2 великі літери + пробіл + 6 цифр)
    - AA-######  (2 великі літери + дефіс + 6 цифр)
    """
    if original in masking_dict["mappings"]["military_id"]:
        masked = masking_dict["mappings"]["military_id"][original]["masked_as"]
    else:
        # Серія — як в оригіналі (до 3.1.8 переводилась у верхній регістр:
        # «мт-123456» → «МТ-…», і unmask повертав «МТ-123456»)
        prefix_match = re.match(r'^([A-Za-zА-Яа-яІіЇїЄєҐґ]{2})?([\s-]*)(\d{6})$', original.strip())
        if not prefix_match: return original
        prefix = prefix_match.group(1) or ""
        sep = prefix_match.group(2) if prefix else ""
        digits = prefix_match.group(3)

        # Змінюються лише 2 середні цифри — без повторних спроб маска
        # збігалась з оригіналом у кожному сотому квитку (до 3.1.21)
        def _gen(attempt: int) -> str:
            _reseed(original, attempt)
            middle = ''.join(str(random.randint(0, 9)) for _ in range(2))
            return prefix + sep + digits[:2] + middle + digits[-2:]
        masked = _distinct_mask(original, _gen,
                                taken=_masks_in_use(masking_dict, "military_id"))
    return add_to_mapping(masking_dict, instance_counters, "military_id", original, masked)

def mask_surname(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує прізвище синтетичною формою без витоку оригіналу (v3.0.2).

    Відмінкове/родове закінчення оригіналу зберігається, основа —
    синтетична (див. masking/surname.py). До 3.0.2 маска була
    original[:3] + середина + original[-5:], і для прізвищ 5–8 літер
    оригінал читався в масці цілком.

    ВИКЛЮЧЕННЯ:
    - Абревіатури з ABBREVIATION_WHITELIST НЕ маскуються (ЗСУ, МОУ, СБУ тощо)
    """
    if original.lower() in _cfg.ABBREVIATION_WHITELIST: return original
    if original in masking_dict["mappings"]["surname"]:
        masked = masking_dict["mappings"]["surname"][original]["masked_as"]
    else:
        # … і маски називних відмінків, обрані наперед (surname.base_mask)
        forbidden = known_surname_forms(masking_dict, except_original=original) | _surname.reserved_masks(original)
        # Маска — від слова без невидимих символів і з ASCII-апострофом; ключ
        # mapping — написання з документа (unmask відновлює його точно)
        base = clean_word(original)
        hyphen_parts = base.split('-')
        if len(hyphen_parts) == 2 and all(len(p) >= 3 for p in hyphen_parts):
            # Подвійне прізвище: кожна частина — власна синтетична маска,
            # структура «Х-Y» зберігається (Петренко-Іванова → Сірченко-Юхимова)
            # Ціле подвійне прізвище теж не має збігатися з іншою маской:
            # «Дороше\u00adнка-Ґудзя» і «Дорошенка-Ґудзя» інакше діставали одну
            # маску, і unmask плутав, яке з написань де стояло
            masked_parts: List[str] = []
            taken: Set[str] = set()
            for _attempt in range(8):
                masked_parts = []
                for part in hyphen_parts:
                    avoid = forbidden | taken | {m.lower() for m in masked_parts}
                    # Частина у відмінку («Дорошенку-Ґудзю») — від маски своєї
                    # називної форми, як і окреме прізвище
                    mp = (_surname.base_mask(part, masking_dict, avoid) or paradigm_mask(part, masking_dict, avoid)
                          or synthesize_surname(part, forbidden=avoid))
                    masked_parts.append(_apply_original_case(part, mp))
                if '-'.join(masked_parts).lower() not in forbidden:
                    break
                taken.add(masked_parts[-1].lower())
            masked = '-'.join(masked_parts)
        else:
            # Інша форма того самого прізвища вже має маску — її основа
            # (див. surname.paradigm_mask), інакше синтез
            # … а якщо в документі є називний відмінок цього прізвища — від
            # його маски (surname.base_mask), у якому б порядку форми не стояли
            masked = _apply_original_case(
                base, _surname.base_mask(base, masking_dict, forbidden)
                or paradigm_mask(base, masking_dict, forbidden)
                or synthesize_surname(base, forbidden=forbidden))
    return add_to_mapping(masking_dict, instance_counters, "surname", original, masked)

def pseudo_gender(value: str) -> str:
    """masking_rules.preserve_gender: false — рід маски не залежить від
    реального: детерміновано з хешу самого значення (≈50/50)."""
    return 'male' if get_deterministic_seed("gender\x00" + value.lower()) % 2 == 0 else 'female'


def _mask_of_another_patronymic(entries: Dict, candidate: str, lemma: str) -> bool:
    """*candidate* (у будь-якому відмінку) уже є маскою іншого по батькові документа."""
    forms = {decline_patronymic(candidate, case).lower() for case in _NAME_CASES}
    for other, info in entries.items():
        if not isinstance(info, dict) or str(info.get("masked_as", "")).lower() not in forms:
            continue
        other_form = analyze_patronymic(str(other).lower())
        other_lemma = other_form.nominative if other_form.gender != 'unknown' else str(other).lower()
        if other_lemma.lower() != lemma.lower() and not same_name_forms(str(other), lemma):
            return True
    return False


def mask_patronymic(patronymic: str, gender: Optional[str], masking_dict: Dict, instance_counters: Dict) -> str:
    """
    Маскує по батькові з урахуванням роду і відмінка.

    З 3.1.12 маска стоїть у відмінку оригіналу («Петровича» → «Івановича»,
    «Сергіївною» → «Борисівною»), а всі відмінки одного по батькові дають
    одну маску (seed — від називного відмінка; для називного — як раніше).
    """
    if not _cfg.MASK_PATRONYMICS or not patronymic: return patronymic
    is_upper = patronymic.isupper()
    is_capitalize = patronymic[0].isupper() and patronymic[1:].islower() if len(patronymic) > 1 else False
    patronymic_lower = patronymic.lower()
    # Змішаний регістр (подвійне прізвище на місці по батькові — «Анна Марія
    # Петренко-Коваль», «Гасан-Огли»): ключ mapping — написання з документа,
    # маска — з великої. До 3.2.1 ключ і маска були малими літерами, і unmask
    # повертав «петренко-коваль»
    mixed = not (is_upper or is_capitalize or patronymic.islower())
    key = patronymic if mixed else patronymic_lower

    if "patronymic" not in masking_dict["mappings"]: masking_dict["mappings"]["patronymic"] = {}
    if key in masking_dict["mappings"]["patronymic"]:
        masked = masking_dict["mappings"]["patronymic"][key]["masked_as"]
        masked_with_case = _apply_original_case(patronymic, masked)
        record_instance(masking_dict, instance_counters, "patronymic", key, masked)
        return masked_with_case

    form = analyze_patronymic(patronymic_lower)
    if form.gender == 'unknown':
        lemma, case = patronymic_lower, NOMINATIVE
    else:
        lemma, case = form.nominative, form.case
        if gender not in ('male', 'female'):
            gender = form.gender

    # Генеруємо нове по батькові відповідного роду
    if not _cfg.PRESERVE_GENDER:
        gender = pseudo_gender(lemma)
    seed = get_deterministic_seed(lemma)
    random.seed(seed)
    _cfg.fake_uk.seed_instance(seed)
    # Більшість локалей faker не мають по батькові — беремо uk_UA-fallback
    provider = _cfg.fake_uk if hasattr(_cfg.fake_uk, 'middle_name_male') else _cfg.fake_uk_fallback
    if provider is not _cfg.fake_uk:
        provider.seed_instance(seed)

    def _generate() -> str:
        return normalize_apostrophe(provider.middle_name_male() if gender == 'male' else provider.middle_name_female())

    fake_nominative = _generate()
    fake_patronymic = decline_patronymic(fake_nominative, case)
    # Не те саме по батькові в іншому відмінку («Петровича» → «Петрович»)
    # і не слово, що лишається в документі відкритим
    # … і не маска іншого по батькові цього документа (з 3.2.2): «Петрівни» й
    # «Богданівни» з однією маскою розрізняв лише номер входження. Якщо за
    # 10 спроб вільної маски немає — перша, що пройшла решту умов
    entries = masking_dict["mappings"]["patronymic"]
    # … і не справжнє по батькові іншої особи документа (з 3.3.0)
    taken_patronymics = _surname.document_names() - {lemma.lower()}
    first_valid: Optional[tuple] = None
    for attempt in range(10):
        if (not same_name_forms(fake_nominative, lemma) and not same_name_forms(fake_patronymic, patronymic_lower)
                and not _surname.document_contains(fake_patronymic)
                and fake_nominative.lower() not in taken_patronymics):
            if not _mask_of_another_patronymic(entries, fake_nominative, lemma):
                first_valid = None
                break
            if first_valid is None:
                first_valid = (fake_nominative, fake_patronymic)
        provider.seed_instance(seed + attempt + 1)
        fake_nominative = _generate()
        fake_patronymic = decline_patronymic(fake_nominative, case)
    if first_valid is not None:
        fake_nominative, fake_patronymic = first_valid

    # Застосовуємо регістр
    if is_upper: fake_patronymic = fake_patronymic.upper()
    elif is_capitalize or (mixed and patronymic[0].isupper()): fake_patronymic = fake_patronymic.capitalize()
    else: fake_patronymic = fake_patronymic.lower()

    return add_to_mapping(masking_dict, instance_counters, "patronymic", key, fake_patronymic)

_NAME_CASES = (NOMINATIVE, GENITIVE, DATIVE, ACCUSATIVE, INSTRUMENTAL, VOCATIVE)


def _variant_of(candidate: str, nominative: str) -> bool:
    """Інше написання того самого імені («Сергій» / «Сергей», «Данило» /
    «Даниїл»): спільний початок від чотирьох літер і майже та сама довжина.
    До 3.2.2 таке ім'я могло стати маскою — і виказати оригінал."""
    a, b = fold_homoglyphs(candidate or ""), fold_homoglyphs(nominative or "")
    common = 0
    for x, y in zip(a, b):
        if x != y:
            break
        common += 1
    return common >= 4 and abs(len(a) - len(b)) <= 1


def _one_name(nominative: str, gender: str) -> str:
    """«Кирил» і «Кирило» — одне ім'я: непрямі відмінки в них однакові
    («Кирила», «Кирилом»), і розбір зводить їх до «Кирило». До 3.2.4 «Кирил»
    у називному мав власну маску — одна людина діставала два імені."""
    if gender == 'male' and nominative and nominative[-1] not in "аеиіоуюяь":
        longer = analyze_name(nominative + "о", 'male')
        if longer.known and longer.case == NOMINATIVE and longer.nominative == nominative + "о":
            return str(longer.nominative)
    return nominative


def _mask_of_the_same_name(entries: Dict, nominative: str, gender: str) -> Optional[str]:
    """Ім'я-маска (називний, з великої), яку в цьому документі вже має інша
    форма того самого імені. Коли вільних імен на літеру не лишилось («Юліана»
    і «Юлія» в одному документі), кожна форма шукала маску наново за іншого
    стану документа: до 3.2.4 «Юліана» ставала «Юстина», а «Юліані» — «Олені»."""
    for other, info in entries.items():
        if not isinstance(info, dict) or not info.get("masked_as"):
            continue
        form = analyze_name(str(other), gender)
        if not form.known or form.gender != gender or _one_name(form.nominative, gender) != nominative:
            continue
        mask_form = analyze_name(str(info["masked_as"]), gender, form.case)
        if mask_form.known and mask_form.case == form.case:
            return str(mask_form.nominative).capitalize()
    return None


def _merges_cases(candidate: str, nominative: str, gender: str, vocabulary: Set[str]) -> bool:
    """Ім'я-маска має однакову форму у двох відмінках, які оригінал розрізняє
    («Любов»: родовий і давальний — «Любові»; «Людмила» — «Людмили» /
    «Людмилі»; «Ігор»: давальний і кличний — «Ігорю»; «Іван» — «Івану» /
    «Іване»). Рахуються лише відмінки, в яких ім'я стоїть у цьому документі
    (*vocabulary* — його слова): інакше злиття нічого не псує, а «Іван»
    лишився б без маски на свою літеру."""
    present = [case for case in _NAME_CASES if decline_name(nominative, case, gender).lower() in vocabulary]
    original_forms = [decline_name(nominative, case, gender).lower() for case in present]
    mask_forms = [decline_name(candidate, case, gender).lower() for case in present]
    return any(mask_forms[i] == mask_forms[j] and original_forms[i] != original_forms[j]
               for i in range(len(present)) for j in range(i))


def _mask_of_another_name(entries: Dict, candidate: str, gender: str, original: str, nominative: str) -> bool:
    """*candidate* (у будь-якому відмінку) уже є маскою іншого імені документа.
    Те саме ім'я в іншому відмінку — не «інше»: воно й має дістати цю маску."""
    forms = {decline_name(candidate, case, gender).lower() for case in _NAME_CASES}
    known = analyze_name(original, gender).known
    for other, info in entries.items():
        if not isinstance(info, dict) or str(info.get("masked_as", "")).lower() not in forms:
            continue
        # Два відомі імені з різними називними («Юлією» і «Юліана») — різні
        # імена, хоч і схожі на форми одного: до 3.3.0 вони ділили одну маску.
        # Схожість вирішує лише там, де форму не вдалося розібрати («Тадею»)
        other_form = analyze_name(str(other), gender)
        if (other_form.known and known and other_form.gender == gender
                and _one_name(other_form.nominative, gender) != nominative.lower()):
            return True
        if same_name_forms(other, original) or same_name_forms(other, nominative):
            continue
        if other_form.nominative.lower() == nominative.lower():
            continue
        return True
    return False


def mask_name(original: str, masking_dict: Dict, instance_counters: Dict,
              gender_hint: Optional[str] = None, patronymic_hint: Optional[str] = None,
              case_hint: Optional[str] = None) -> str:
    """
    Маскує ім'я з автоматичним визначенням роду та відмінка.

    *patronymic_hint* дає рід і відмінок; *case_hint* — відмінок від звання
    («рядового Петренка Богуслава» → родовий від Богуслав), коли по батькові
    немає (v3.1.12). Маска стоїть у відмінку оригіналу, а всі відмінки одного
    імені дають одну маску.
    """
    if not original:
        return original
    # БАГ #17 FIX: Зберігаємо оригінальний регістр перед обробкою
    is_upper = original.isupper()
    is_capitalize = original[0].isupper() and (len(original) == 1 or original[1:].islower())
    is_lower = original.islower()

    if original in masking_dict["mappings"]["name"]:
        # Ім'я вже маскувалось раніше - беремо існуючу маску
        masked = masking_dict["mappings"]["name"][original]["masked_as"]
    else:
        # Перше маскування - генеруємо нову маску
        if not original: return original

        # Рід і відмінок: по батькові (якщо є) знімає неоднозначність форми
        # («Петра Івановича» — чоловічий родовий, «Наталі Петрівни» — родовий)
        if patronymic_hint:
            pat_form = analyze_patronymic(patronymic_hint)
            if pat_form.gender != 'unknown' and pat_form.case != VOCATIVE:
                case_hint = pat_form.case
                if gender_hint not in ('male', 'female'):
                    gender_hint = pat_form.gender
        form = analyze_name(original, gender_hint if gender_hint in ('male', 'female') else None, case_hint)
        case, gender = form.case, form.gender
        nominative = _one_name(form.nominative, form.gender)
        if not _cfg.PRESERVE_GENDER:
            gender = pseudo_gender(nominative)

        # Генеруємо нове ім'я (у називному) з тією ж першою літерою; оригінал
        # виключаємо з кандидатів явно — інакше єдина кандидатка на літеру
        # (Марія, Юлія, Ірина…) поверталась як «маска». Seed — від називного
        # відмінка оригіналу (в регістрі оригіналу), тож усі відмінки одного
        # імені дають одну маску: «Петро/Петра/Петром» → «Павло/Павла/Павлом»
        # (v3.1.12; для називного відмінка — як у попередніх версіях)
        first_letter = fold_homoglyphs(original[0])
        # Регістр seed-а — завжди «з великої», як пишуть імена: до 3.2.2 він
        # брався з оригіналу, і «ЮХИМ» у шапці та «Юхима» в тексті (одна
        # людина) діставали різні імена-маски
        lemma = _apply_original_case("Аа", nominative)
        seed = get_deterministic_seed(lemma)
        doc_words = _surname.residue_vocabulary()
        # Справжні імена інших осіб документа — теж не маска (з 3.3.0): коли
        # вільних імен на літеру немає, маска береться на іншу літеру
        own_forms = {decline_name(n, c, gender).lower() for n in (nominative, form.nominative) for c in _NAME_CASES}
        taken_names = _surname.document_names() - own_forms - {nominative.lower(), form.nominative.lower()}

        def _real_name(candidate: str) -> bool:
            # … у будь-якому відмінку: «Станіслава» — родовий від маски
            # «Станіслав» і називний справжнього жіночого імені того ж документа
            return any(decline_name(candidate, c, gender).lower() in taken_names for c in _NAME_CASES)
        new_name = generate_easy_name(gender, first_letter, seed, max_attempts=50,
                                      exclude=nominative, forbidden=doc_words | taken_names)
        masked = decline_name(new_name, case, gender)

        # Страховка: маска ніколи не є тим самим ім'ям (у будь-якому відмінку)
        # і не збігається зі словом документа
        # Відхилені кандидати більше не пропонуються: до 3.2.1 виключався лише
        # попередній, і за двох імен на літеру («Іван», «Ігор») спроби ходили
        # по колу — «Ігорю» діставало маску «Івану», хоча «Івану» стояло в
        # документі відкритим, і unmask міняв їх місцями
        # Крім того, маска має лишати різне різним (з 3.2.2): не зливати
        # відмінки, які оригінал розрізняє («Людмили» / «Людмилі» → «Любові»
        # в обох), і не бути маскою іншого імені цього документа. Таку пару
        # розрізняв лише номер входження — після перестановки рядків
        # замаскованого тексту unmask повертав не той відмінок чи не те ім'я.
        # Якщо за 10 спроб такої маски немає — перша, що пройшла решту умов
        rejected: Set[str] = set()
        attempts = 0
        first_valid: Optional[tuple] = None
        same = _mask_of_the_same_name(masking_dict["mappings"]["name"], nominative, gender)
        if same is not None:
            declined = decline_name(same, case, gender)
            # … якщо ця форма маски не є словом, що лишається в документі
            # відкритим: тоді unmask замінив би й те слово
            if not (same_name_forms(declined, original) or same_name_forms(same, nominative)
                    or declined.lower() in doc_words):
                new_name, masked = same, declined
                attempts = 10
        while attempts < 10:
            valid = not (same_name_forms(masked, original) or same_name_forms(new_name, original)
                         or same_name_forms(new_name, nominative) or masked.lower() in doc_words
                         or _real_name(new_name) or _variant_of(new_name, nominative))
            if valid:
                if not (_merges_cases(new_name, nominative, gender, _surname.document_vocabulary())
                        or _mask_of_another_name(masking_dict["mappings"]["name"], new_name, gender,
                                                 original, nominative)):
                    first_valid = None
                    break
                if first_valid is None:
                    first_valid = (new_name, masked)
            rejected.add(new_name.lower())
            seed = get_deterministic_seed(lemma + str(attempts))
            new_name = generate_easy_name(gender, first_letter, seed, max_attempts=50,
                                          exclude=nominative, forbidden=doc_words | rejected | taken_names)
            masked = decline_name(new_name, case, gender)
            attempts += 1
        if first_valid is not None:
            new_name, masked = first_valid

    # БАГ #17 FIX: Застосовуємо регістр до masked ПЕРЕД add_to_mapping
    if is_upper:
        masked = masked.upper()
    elif is_capitalize:
        masked = masked.capitalize()
    elif is_lower:
        masked = masked.lower()

    return add_to_mapping(masking_dict, instance_counters, "name", original, masked)
