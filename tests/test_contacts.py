#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Телефони, IBAN, адреси електронної пошти (v3.3.0): розпізнавання, вигляд
маски, розмаскування, перемикачі конфігурації та `--only` / `--exclude`.
"""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from datamasking.extras import selective  # noqa: E402
from datamasking.extras.config import EFFECTIVE_KEYS, MaskingRulesConfig  # noqa: E402
from datamasking.masking import cli as mask_cli  # noqa: E402
from datamasking.masking import constants  # noqa: E402
from datamasking.masking.mask_contacts import (  # noqa: E402
    EMAIL_RE, IBAN_RE, PHONE_RE, iban_check_digits, is_phone, is_valid_iban,
)
from datamasking.unmasking import cli as unmask_cli  # noqa: E402
from datamasking.unmasking.engine import unmask_text_v2  # noqa: E402
from datamasking.unmasking.helpers import check_mapping_version  # noqa: E402
from tests.test_initials import mask  # noqa: E402


def _unmask(masked, mapping):
    return unmask_text_v2(masked, mapping, check_mapping_version(mapping))[0]


def _rt(text):
    masked, mapping = mask(text)
    restored = _unmask(masked, mapping)
    assert restored == text, (masked, restored)
    return masked, mapping


def _masks(mapping, category):
    return {original: info["masked_as"] for original, info in mapping["mappings"].get(category, {}).items()}


def _digits(text):
    return re.sub(r"\D", "", text)


class TestPhone:
    @pytest.mark.parametrize("phone", [
        "+380501234567", "+38 (050) 123-45-67", "+38(050)1234567", "+38-050-123-45-67", "+38 050 123 45 67",
        "+380 50 123 45 67", "380501234567", "(050) 123-45-67", "(050)1234567", "(0432) 12-34-56",
        "(04563) 5-12-34", "050 123 45 67", "050-123-45-67", "050 123-45-67", "050\u00a0123\u00a045\u00a067",
    ])
    def test_notations(self, phone):
        text = f"Петренко Іван Петрович, {phone}, прибув."
        masked, mapping = _rt(text)
        (masked_phone,) = _masks(mapping, "phone").values()
        assert list(_masks(mapping, "phone")) == [phone] and phone not in masked
        # Розділові знаки, код країни й оператора — як були; останні сім цифр — нові
        assert re.sub(r"\d", "0", masked_phone) == re.sub(r"\d", "0", phone)
        assert _digits(masked_phone)[:-7] == _digits(phone)[:-7]
        assert _digits(masked_phone)[-7:] != _digits(phone)[-7:]

    @pytest.mark.parametrize("label", ["тел. ", "тел.: ", "моб. ", "телефон ", "Телефон: ", "т. ", "факс ", "tel: "])
    def test_ten_digits_after_a_word_about_a_phone(self, label):
        masked, mapping = _rt(f"{label}0501234567, ІПН 3012345678")
        assert list(_masks(mapping, "phone")) == ["0501234567"]
        assert list(_masks(mapping, "ipn")) == ["3012345678"]

    @pytest.mark.parametrize("text", ["РНОКПП 0501234567", "паспорт 0501234567", "звіт 0501234567", "Мобілізація 0501234567",
                                      "0501234567 тел."])
    def test_ten_digits_without_such_a_word_are_a_tax_number(self, text):
        _, mapping = _rt(text)
        assert not _masks(mapping, "phone") and list(_masks(mapping, "ipn")) == ["0501234567"]

    def test_one_number_in_two_notations_gets_the_same_digits(self):
        _, mapping = _rt("тел. +380501234567, він же (050) 123-45-67 та 050 123 45 67")
        tails = {_digits(m)[-7:] for m in _masks(mapping, "phone").values()}
        assert len(_masks(mapping, "phone")) == 3 and len(tails) == 1

    def test_two_numbers_get_different_masks(self):
        text = "".join(f"тел. +38050{n:07d}\n" for n in range(1000000, 1000040))
        _, mapping = _rt(text)
        masks = list(_masks(mapping, "phone").values())
        assert len(masks) == 40 == len(set(masks))

    @pytest.mark.parametrize("text", [
        "0 800 500 123", "картка 4149 4999 1234 5678", "код 12345678", "2024-2025", "123-45-67", "п. 050 123",
        "12 345 67 89", "А1234 та 05.03.2024", "ст. 050, п. 123, 45, 67", "версія 3.80.50.12",
        "(12) 345-67-89", "+1 (212) 555-01-23",
    ])
    def test_not_a_phone(self, text):
        _, mapping = _rt(text)
        assert not _masks(mapping, "phone")

    def test_phone_next_to_other_numbers(self):
        text = "т. (063) 977-27-57 25 травня 2029 року; пункту 15, 044-225-91-74, паспорт 123456789"
        masked, mapping = _rt(text)
        assert set(_masks(mapping, "phone")) == {"(063) 977-27-57", "044-225-91-74"}
        assert "25 травня 2029" not in masked and "123456789" not in masked

    def test_recognition(self):
        assert is_phone("+38 (050) 123-45-67") and is_phone("0501234567") and is_phone("380501234567")
        assert not is_phone("1234567890") and not is_phone("050 123") and not is_phone("+48 501 234 567")
        assert PHONE_RE.search("тел.+380501234567.").group(0) == "+380501234567"
        assert PHONE_RE.search("x+380501234567") is None


class TestIban:
    VALID = "UA213223130000026007233566001"

    def test_compact_and_spaced(self):
        spaced = "UA21 3223 1300 0002 6007 2335 6600 1"
        masked, mapping = _rt(f"IBAN {self.VALID}; р/р {spaced}.")
        masks = _masks(mapping, "iban")
        assert set(masks) == {self.VALID, spaced} and self.VALID not in masked and spaced not in masked
        assert re.sub(r"\s", "", masks[spaced]) == masks[self.VALID]
        assert re.sub(r"\d", "0", masks[spaced]) == re.sub(r"\d", "0", spaced)

    def test_bank_code_stays_account_changes_and_the_mask_is_valid(self):
        _, mapping = _rt(f"рахунок {self.VALID}")
        (masked,) = _masks(mapping, "iban").values()
        assert masked[:2] == "UA" and masked[4:10] == self.VALID[4:10]
        assert masked[10:] != self.VALID[10:]
        assert is_valid_iban(self.VALID) and is_valid_iban(masked)

    def test_check_digits(self):
        assert iban_check_digits(self.VALID[4:]) == self.VALID[2:4]
        assert not is_valid_iban("UA223223130000026007233566001")

    def test_lower_case_and_two_accounts(self):
        other = "UA" + iban_check_digits("300001" + "0000026007233566002") + "300001" + "0000026007233566002"
        masked, mapping = _rt(f"ua213223130000026007233566001 і {other}")
        masks = _masks(mapping, "iban")
        assert len(masks) == 2 and len(set(m.upper() for m in masks.values())) == 2
        assert masks["ua213223130000026007233566001"].startswith("ua")

    @pytest.mark.parametrize("text", [
        "UA21322313000002600723356600", "UA2132231300000260072335660012", "PL61109010140000071219812874",
        "XUA213223130000026007233566001", "UA21 3223 1300", "код UA2132",
    ])
    def test_not_an_iban(self, text):
        _, mapping = _rt(text)
        assert not _masks(mapping, "iban")
        assert IBAN_RE.fullmatch(text) is None


class TestEmail:
    @pytest.mark.parametrize("email", [
        "ivan.petrenko@example.com", "Ivan.Petrenko@Mil.Gov.UA", "OLENA_KOVAL85@UKR.NET", "o.shevchuk+work@i.ua",
        "petrenko85@gmail.com", "a@b.ua", "Ivan-Petrenko@Post-Office.mil.gov.ua", "IVAN@EXAMPLE.COM",
        "Ivan@example.com",
    ])
    def test_shape_is_kept(self, email):
        masked, mapping = _rt(f"Пошта: {email}. Дякую.")
        (masked_email,) = _masks(mapping, "email").values()
        assert email not in masked and masked_email in masked
        # Довжина, регістр, цифри й розділові знаки — як в оригіналі; домен верхнього рівня той самий
        shape = lambda s: re.sub(r"[a-z]", "a", re.sub(r"[A-Z]", "A", re.sub(r"\d", "0", s)))  # noqa: E731
        assert shape(masked_email) == shape(email)
        assert masked_email.rsplit(".", 1)[1] == email.rsplit(".", 1)[1]
        assert masked_email.split("@")[0].lower() != email.split("@")[0].lower()
        assert EMAIL_RE.fullmatch(masked_email)

    def test_one_address_in_two_cases(self):
        _, mapping = _rt("ivan.petrenko@ukr.net та Ivan.Petrenko@UKR.NET")
        first, second = _masks(mapping, "email").values()
        assert first.lower() == second.lower() and first != second

    def test_the_name_in_the_address_is_gone(self):
        masked, _ = _rt("Петренко Іван Петрович <ivan.petrenko@ukr.net>, копія: PETRENKO@UKR.NET")
        assert "petrenko" not in masked.lower() and "ivan" not in masked.lower()

    def test_digits_of_an_address_are_not_another_number(self):
        _, mapping = _rt("лист на 0501234567@ukr.net і ivan3012345678@i.ua")
        assert len(_masks(mapping, "email")) == 2
        assert not _masks(mapping, "ipn") and not _masks(mapping, "phone")

    @pytest.mark.parametrize("text", ["user@localhost", "@petrenko", "ціна 5@10", "a.b.c", "Петренко@штаб", "x@y."])
    def test_not_an_address(self, text):
        _, mapping = _rt(text)
        assert not _masks(mapping, "email")

    def test_the_dot_after_an_address_is_not_a_part_of_it(self):
        _, mapping = _rt("Пишіть на ivan@ukr.net.")
        assert list(_masks(mapping, "email")) == ["ivan@ukr.net"]


class TestTogether:
    TEXT = ("Старший сержант Петренко Іван Петрович, ІПН 3012345678, паспорт 123456789,\n"
            "тел. +38 (050) 123-45-67, моб. 0671234567, e-mail: Ivan.Petrenko@ukr.net,\n"
            "IBAN UA21 3223 1300 0002 6007 2335 6600 1, наказ № 17 від 05.03.2024.\n")

    def test_every_value_is_masked_and_restored(self):
        masked, mapping = _rt(self.TEXT)
        for value in ("Петренко", "3012345678", "123456789", "123-45-67", "0671234567", "Ivan.Petrenko",
                      "0002 6007 2335 6600 1", "05.03.2024"):
            assert value not in masked, value
        assert {c: len(_masks(mapping, c)) for c in ("phone", "iban", "email", "ipn", "passport_id")} == {
            "phone": 2, "iban": 1, "email": 1, "ipn": 1, "passport_id": 1}

    def test_lines_moved_in_the_masked_text(self):
        lines = [f"Особа {n}: тел. +38050{1000000 + n * 7:07d}, user{n}@ukr.net" for n in range(1, 13)]
        masked, mapping = mask("\n".join(lines) + "\n")
        moved = "\n".join(masked.rstrip("\n").split("\n")[::-1]) + "\n"
        assert _unmask(moved, mapping) == "\n".join(lines[::-1]) + "\n"

    def test_same_masks_every_run(self):
        assert mask(self.TEXT)[0] == mask(self.TEXT)[0]

    @pytest.mark.parametrize("flag, values", [
        ("MASK_PHONES", ["+38 (050) 123-45-67", "0671234567"]),
        ("MASK_IBAN", ["UA21 3223 1300 0002 6007 2335 6600 1"]),
        ("MASK_EMAILS", ["Ivan.Petrenko@ukr.net"]),
    ])
    def test_switch_off(self, monkeypatch, flag, values):
        monkeypatch.setattr(constants, flag, False)
        masked, mapping = _rt(self.TEXT)
        category = {"MASK_PHONES": "phone", "MASK_IBAN": "iban", "MASK_EMAILS": "email"}[flag]
        assert not _masks(mapping, category)
        # Телефон із десяти цифр без свого типу — знову ІПН, як до 3.3.0
        if flag == "MASK_PHONES":
            assert "+38 (050) 123-45-67" in masked and "0671234567" in _masks(mapping, "ipn")
        else:
            assert all(value in masked for value in values)


class TestSwitches:
    def test_keys_and_types(self):
        for key in ("enable_phones", "enable_iban", "enable_emails"):
            assert key in EFFECTIVE_KEYS["masking_rules"]
            assert getattr(MaskingRulesConfig(), key) is True
        assert {"phone", "iban", "email"} <= selective.AVAILABLE_TYPES
        assert selective.TYPE_GROUPS["contacts"] == {"phone", "email"}
        assert selective._TYPE_TO_GLOBAL["phone"] == "MASK_PHONES"
        for alias, name in (("телефони", "phone"), ("tel", "phone"), ("рахунок", "iban"), ("e-mail", "email"),
                            ("пошта", "email"), ("emails", "email")):
            assert selective.TYPE_ALIASES[alias] == name

    def test_processing_order(self):
        order = constants.DEFAULT_PROCESSING_ORDER
        for name in ("email", "iban", "phone"):
            assert order.index(name) < order.index("ipn")

    @pytest.mark.parametrize("path", ["config.yaml", "config_example.yaml", "config_example.py",
                                      "docs/config-examples/pii.yaml", "docs/README.md", "docs/README_UK.md"])
    def test_examples_name_the_keys(self, path):
        text = (ROOT / path).read_text(encoding="utf-8")
        for key in ("enable_phones", "enable_iban", "enable_emails"):
            assert key in text, (path, key)

    def test_init_config_template_names_the_keys(self, tmp_path, monkeypatch, capsys):
        pytest.importorskip("yaml")
        monkeypatch.chdir(tmp_path)
        assert mask_cli.main(["--init-config"]) == 0
        capsys.readouterr()
        text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
        for key in ("enable_phones", "enable_iban", "enable_emails"):
            assert f"{key}: true" in text


class TestCommandLine:
    TEXT = "Петренко Іван Петрович, тел. +380501234567, ivan@ukr.net, UA213223130000026007233566001\n"

    def _run(self, tmp_path, capsys, *extra, config=None):
        source = tmp_path / "source.txt"
        source.write_text(self.TEXT, encoding="utf-8")
        args = ["-i", str(source), "-o", str(tmp_path / "masked.txt"), "--no-report", "--force", "--no-local-config"]
        if config is not None:
            (tmp_path / "config.yaml").write_text(config, encoding="utf-8")
            args += ["-c", str(tmp_path / "config.yaml")]
        code = mask_cli.main(args + list(extra))
        capsys.readouterr()
        assert code == 0
        mapping_path = sorted(tmp_path.glob("masking_map_*.json"))[-1]
        return (tmp_path / "masked.txt").read_text(encoding="utf-8"), json.loads(mapping_path.read_text("utf-8")), mapping_path

    def test_mask_and_unmask_a_file(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        masked, mapping, mapping_path = self._run(tmp_path, capsys)
        for category in ("phone", "iban", "email"):
            assert mapping["mappings"][category], category
        assert "+380501234567" not in masked and "ivan@ukr.net" not in masked
        code = unmask_cli.main([str(tmp_path / "masked.txt"), "--map", str(mapping_path),
                                "--output", str(tmp_path / "restored.txt"), "--no-local-config"])
        capsys.readouterr()
        assert code == 0 and (tmp_path / "restored.txt").read_text(encoding="utf-8") == self.TEXT

    def test_only(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        masked, mapping, _ = self._run(tmp_path, capsys, "--only", "phone", "email")
        assert mapping["mappings"]["phone"] and mapping["mappings"]["email"]
        assert not mapping["mappings"]["iban"] and not mapping["mappings"]["surname"]
        assert "Петренко Іван Петрович" in masked and "UA213223130000026007233566001" in masked

    def test_exclude_group(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        masked, mapping, _ = self._run(tmp_path, capsys, "--exclude", "contacts")
        assert not mapping["mappings"]["phone"] and not mapping["mappings"]["email"]
        assert mapping["mappings"]["iban"] and mapping["mappings"]["surname"]
        assert "+380501234567" in masked and "ivan@ukr.net" in masked

    def test_config_switches(self, tmp_path, monkeypatch, capsys):
        pytest.importorskip("yaml")
        monkeypatch.chdir(tmp_path)
        config = "masking_rules:\n  enable_phones: false\n  enable_iban: false\n  enable_emails: true\n"
        masked, mapping, _ = self._run(tmp_path, capsys, config=config)
        assert not mapping["mappings"]["phone"] and not mapping["mappings"]["iban"] and mapping["mappings"]["email"]
        assert "+380501234567" in masked and "UA213223130000026007233566001" in masked

    def test_list_types(self, capsys):
        assert mask_cli.main(["--list-types"]) == 0
        out = capsys.readouterr().out
        for name in ("phone", "iban", "email", "contacts", "MASK_PHONES"):
            assert name in out
