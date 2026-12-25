#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Контактні й платіжні дані: телефони, IBAN, адреси електронної пошти (v3.3.0).

До 3.3.0 таких типів не було: телефон, рахунок і пошта особи лишались у
документі відкритими поруч із замаскованим ПІБ. Маска зберігає вигляд
значення — розділові знаки, довжину, регістр літер — і ту його частину, що
не вказує на особу: код країни й оператора телефону, код банку в IBAN, домен
верхнього рівня адреси.
"""

import random
import re
from typing import Dict, List

from datamasking.masking.helpers import add_to_mapping, get_deterministic_seed
from datamasking.masking.mask_military import _distinct_mask, _masks_in_use

_GAP = r"[ \u00a0-]"

# ---------------------------------------------------------------------------
# Телефон
# ---------------------------------------------------------------------------
# «+380501234567», «+38 (050) 123-45-67», «+380 50 123 45 67», «380501234567»; «(050) 123-45-67»,
# «(0432) 12-34-56»; «050 123 45 67», «050-123-45-67», «050 1234567»
PHONE_RE = re.compile(
    r"(?<![\w+])(?:"
    r"\+?38" + _GAP + r"?\(?0\d{2}\)?" + _GAP + r"?\d{3}" + _GAP + r"?\d{2}" + _GAP + r"?\d{2}"
    r"|\+?380" + _GAP + r"\(?\d{2}\)?" + _GAP + r"?\d{3}" + _GAP + r"?\d{2}" + _GAP + r"?\d{2}"
    # З дужками: код із 2–4 цифр після нуля, разом десять цифр
    r"|\(0\d{2}\)" + _GAP + r"?\d{3}" + _GAP + r"?\d{2}" + _GAP + r"?\d{2}"
    r"|\(0\d{3}\)" + _GAP + r"?\d{2}" + _GAP + r"?\d{2}" + _GAP + r"?\d{2}"
    r"|\(0\d{4}\)" + _GAP + r"?\d" + _GAP + r"?\d{2}" + _GAP + r"?\d{2}"
    r"|0\d{2}" + _GAP + r"\d{3}" + _GAP + r"?\d{2}" + _GAP + r"?\d{2}"
    r")(?!\w|-\d|\.\d)")
# Десять цифр поспіль, що починаються з нуля, — телефон лише після слова про
# телефон: без нього це ІПН (так було й до 3.3.0)
BARE_PHONE_RE = re.compile(r"(?<![\w+.-])0\d{9}(?!\d)")
PHONE_LABEL_RE = re.compile(
    r"(?<![\w'’ʼ-])(?:тел(?:ефон\w*)?|моб(?:ільн\w*)?|факс|т|phone|tel|mob)\s*[.:]?[\s:№]*$", re.IGNORECASE)
# Скільки останніх цифр номера змінюється: абонентська частина; код країни й
# оператора лишаються
PHONE_MASKED_DIGITS = 7


def is_phone(text: str) -> bool:
    """Знайдений шаблоном фрагмент — телефонний номер: 10 цифр національного
    номера («0XX…») або 12 з кодом країни («380XX…»)."""
    digits = re.sub(r"\D", "", text)
    return (len(digits) == 10 and digits[0] == "0") or (len(digits) == 12 and digits.startswith("380"))


def _phone_key(original: str) -> str:
    """Національний номер без коду країни й розділових знаків: «+38 (050)
    123-45-67» і «0501234567» — один номер, і маска цифр у них однакова."""
    return re.sub(r"\D", "", original)[-9:]


def _replace_last_digits(original: str, new_digits: str) -> str:
    out: List[str] = list(original)
    positions = [i for i, ch in enumerate(original) if ch.isdigit()][-len(new_digits):]
    for position, digit in zip(positions, new_digits):
        out[position] = digit
    return "".join(out)


def mask_phone(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """Маскує телефон: останні сім цифр — нові, решта й усі розділові знаки —
    як в оригіналі («+38 (050) 123-45-67» → «+38 (050) 917-30-52»)."""
    entries = masking_dict["mappings"].setdefault("phone", {})
    if original in entries:
        masked = entries[original]["masked_as"]
    else:
        if not is_phone(original):
            return original
        key = _phone_key(original)

        def _gen(attempt: int) -> str:
            rnd = random.Random(get_deterministic_seed(f"phone\x00{key}\x00{attempt}"))
            return _replace_last_digits(original, "".join(str(rnd.randint(0, 9)) for _ in range(PHONE_MASKED_DIGITS)))
        masked = _distinct_mask(original, _gen, taken=_masks_in_use(masking_dict, "phone"))
    return add_to_mapping(masking_dict, instance_counters, "phone", original, masked)


# ---------------------------------------------------------------------------
# IBAN (український: UA + 2 контрольні цифри + 6 цифр МФО + 19 цифр рахунку)
# ---------------------------------------------------------------------------
IBAN_RE = re.compile(r"(?<![A-Za-z0-9])[Uu][Aa]\d{2}(?:[ \u00a0]?\d{4}){6}[ \u00a0]?\d(?![A-Za-z0-9])")
_IBAN_BANK_DIGITS = 6      # МФО банку — лишається
_IBAN_ACCOUNT_DIGITS = 19  # рахунок — змінюється


def iban_check_digits(bank_and_account: str) -> str:
    """Контрольні цифри IBAN (ISO 13616, mod 97) для «UA» і 25 цифр після них."""
    return f"{98 - int(bank_and_account + '301000') % 97:02d}"       # U = 30, A = 10, «00»


def is_valid_iban(text: str) -> bool:
    compact = re.sub(r"\s", "", text).upper()
    return (len(compact) == 29 and compact.startswith("UA") and compact[2:].isdigit()
            and int(compact[4:] + "3010" + compact[2:4]) % 97 == 1)


def mask_iban(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """Маскує IBAN: код банку лишається, 19 цифр рахунку — нові, контрольні
    цифри перераховано (маска — теж коректний IBAN). Пробіли — як в оригіналі."""
    entries = masking_dict["mappings"].setdefault("iban", {})
    if original in entries:
        masked = entries[original]["masked_as"]
    else:
        compact = re.sub(r"\s", "", original)
        if len(compact) != 29 or not compact[2:].isdigit():
            return original
        bank = compact[4:4 + _IBAN_BANK_DIGITS]

        def _gen(attempt: int) -> str:
            rnd = random.Random(get_deterministic_seed(f"iban\x00{compact.upper()}\x00{attempt}"))
            account = "".join(str(rnd.randint(0, 9)) for _ in range(_IBAN_ACCOUNT_DIGITS))
            digits = iban_check_digits(bank + account) + bank + account
            return _replace_last_digits(original, digits)
        masked = _distinct_mask(original, _gen, taken=_masks_in_use(masking_dict, "iban"))
    return add_to_mapping(masking_dict, instance_counters, "iban", original, masked)


# ---------------------------------------------------------------------------
# Адреса електронної пошти
# ---------------------------------------------------------------------------
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
EMAIL_RE = re.compile(
    r"(?<![\w.%+-])[A-Za-z0-9][A-Za-z0-9._%+-]*@" + _LABEL + r"(?:\." + _LABEL + r")+(?![\w-])")
_VOWELS = "aeiou"
_CONSONANTS = "bcdfghjklmnprstvz"


def _pseudo_word(length: int, rnd: random.Random) -> str:
    """Вигадане слово з *length* малих латинських літер, яке можна вимовити."""
    start = rnd.randint(0, 1)
    return "".join(rnd.choice(_VOWELS if (i + start) % 2 else _CONSONANTS) for i in range(length))


def _mask_email_text(original: str, attempt: int) -> str:
    """Літери й цифри адреси — нові (регістр і довжина ті самі), розділові
    знаки й домен верхнього рівня — як в оригіналі. Seed — від адреси в
    нижньому регістрі: «Ivan@ukr.net» і «ivan@ukr.net» дають одну маску."""
    rnd = random.Random(get_deterministic_seed(f"email\x00{original.lower()}\x00{attempt}"))
    keep_from = original.rfind(".")
    out: List[str] = []
    for run in re.finditer(r"[A-Za-z]+|\d+|[^A-Za-z\d]+", original[:keep_from]):
        text = run.group(0)
        if text[0].isalpha():
            word = _pseudo_word(len(text), rnd)
            out.append("".join(ch.upper() if src.isupper() else ch for ch, src in zip(word, text)))
        elif text[0].isdigit():
            out.append("".join(str(rnd.randint(0, 9)) for _ in text))
        else:
            out.append(text)
    return "".join(out) + original[keep_from:]


def mask_email(original: str, masking_dict: Dict, instance_counters: Dict) -> str:
    """Маскує адресу електронної пошти («ivan.petrenko@ukr.net» →
    «kedo.falunemi@zab.net»)."""
    entries = masking_dict["mappings"].setdefault("email", {})
    if original in entries:
        masked = entries[original]["masked_as"]
    else:
        if not EMAIL_RE.fullmatch(original):
            return original
        masked = _distinct_mask(original, lambda attempt: _mask_email_text(original, attempt),
                                taken=_masks_in_use(masking_dict, "email"))
    return add_to_mapping(masking_dict, instance_counters, "email", original, masked)


def phone_label_before(text: str, pos: int) -> bool:
    """Перед позицією *pos* стоїть слово про телефон («тел.», «моб.:», «т.»)."""
    return PHONE_LABEL_RE.search(text, max(0, pos - 24), pos) is not None


__all__ = [
    "PHONE_RE", "BARE_PHONE_RE", "IBAN_RE", "EMAIL_RE", "is_phone", "is_valid_iban", "iban_check_digits",
    "mask_phone", "mask_iban", "mask_email", "phone_label_before",
]
