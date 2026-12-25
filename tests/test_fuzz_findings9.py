#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Відомі обмеження, зняті після 3.2.3 (усі були й у попередніх версіях):

  - розмаскування: маска номера з однієї цифри («№ 2» → «№ 1») збігалась із
    нумерацією рядків, доданою до замаскованого тексту;
  - поля з міткою: «Прізвище: Петренко», «Ім'я<таб>Іван», «Звання: сержант»,
    «Виконавець: Коваль» і значення JSON під ключами surname / name / rank
    лишались відкритими, а сама мітка без двокрапки маскувалась як прізвище;
  - ПІБ із двох слів, розірване переносом рядка («сержанта Петренка», далі
    «Івана»), лишалось відкритим;
  - «ВРУЧИТИ ГРАМОТУ ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ»: маскувалось «ГРАМОТУ», а
    прізвище після по батькові лишалось відкритим;
  - «ст. сержант» діставало маску «ст. старший сержант»;
  - форми одного прізвища чи імені діставали різні маски: «Кіт» / «Кота»,
    «Швець» / «Шевця», «Лебідь» / «Лебедя», «Ільїн» / «Ільїним»,
    «Квітки-Основ'яненка» / «Квітці-Основ'яненку», «Кирил» / «Кирилом»;
  - слова латиницею («Instance Tracking») і гриф із посадою («ТАЄМНО
    Головнокомандувачу») маскувались як ПІБ;
  - початок діапазону дат без року («з 01.03 по 10.03.2024», «з 5 по 15
    березня 2024 року») лишався відкритим, а дві повні дати діапазону після
    зсуву могли помінятись місцями.
"""
import copy
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from datamasking.masking import surname as S  # noqa: E402
from datamasking.masking.context import (  # noqa: E402
    expand_rank_abbreviation, fold_rank_spelling, parse_hybrid_line, surname_in_another_case,
)
from datamasking.masking.engine import _pib_crosses_break, mask_json_recursive  # noqa: E402
from datamasking.masking.language import looks_like_name  # noqa: E402
from datamasking.unmasking.engine import unmask_json_recursive, unmask_text_v2  # noqa: E402
from datamasking.unmasking.helpers import check_mapping_version  # noqa: E402
from tests.test_initials import mask  # noqa: E402


def _unmask(masked, mapping):
    return unmask_text_v2(masked, mapping, check_mapping_version(mapping))[0]


def _rt(text):
    masked, mapping = mask(text)
    restored = _unmask(masked, mapping)
    assert restored == text, (masked, restored)
    return masked, mapping


def _gone(masked, *words):
    for word in words:
        found = re.search(r"(?<![^\W\d])" + re.escape(word) + r"(?![\w'’ʼ])", masked, re.IGNORECASE)
        assert found is None, (word, masked)


def _masks(mapping, category):
    return {original: info["masked_as"] for original, info in mapping["mappings"].get(category, {}).items()}


def _one_stem(masks):
    """Маски різняться лише відмінковим закінченням (до трьох літер)."""
    lowered = sorted(m.lower() for m in masks)
    shortest = min(lowered, key=len)
    common = 0
    while common < len(shortest) and all(m[common] == shortest[common] for m in lowered):
        common += 1
    return all(len(m) - common <= 3 for m in lowered) and common >= 2


class TestNumberingAddedToMaskedText:
    TEXT = ("Наказ командира військової частини А1623 від 26.02.2020 № 2\n"
            "Згідно із Законом України від 26.10.2018 № 419-IX\n"
            "накази № 12, 13 та 14 скасувати\n"
            "Видати 3 комплекти.\n")

    def _numbered(self, text):
        return "".join(f"{i}. {line}\n" for i, line in enumerate(text.rstrip("\n").split("\n"), 1))

    def test_numbering_is_not_the_number_of_an_order(self):
        masked, mapping = mask(self.TEXT)
        assert _unmask(masked, mapping) == self.TEXT
        bare = [m for m in _masks(mapping, "order_number").values() if m.isdigit()]
        assert bare
        assert _unmask(self._numbered(masked), mapping) == self._numbered(self.TEXT)

    def test_every_one_digit_mask(self):
        # Маска «№ N» з однієї цифри поруч із нумерацією 1–9 — у кожному документі
        for number in range(1, 40):
            text = f"Наказ від 26.02.2020 № {number}\nВидати майно.\nВідповідальний — черговий.\n"
            masked, mapping = mask(text)
            assert _unmask(self._numbered(masked), mapping) == self._numbered(text), (number, masked)

    def test_other_text_with_the_same_number(self):
        text = "Наказ № 7 виконати.\n"
        masked, mapping = mask(text)
        (number_mask,) = _masks(mapping, "order_number").values()
        edited = masked + f"Додаток {number_mask} на {number_mask} аркушах.\n"
        assert _unmask(edited, mapping) == text + f"Додаток {number_mask} на {number_mask} аркушах.\n"

    def test_listed_numbers_are_in_their_place(self):
        text = "накази № 12, 13 та 14 скасувати\nнаказ № 13 лишити\n"
        masked, mapping = mask(text)
        assert _unmask(masked, mapping) == text
        thirteen = _masks(mapping, "order_number")["13"]
        assert _unmask(f"{thirteen}. " + masked, mapping) == f"{thirteen}. " + text

    def test_without_a_number_sign_nothing_changes(self):
        # Жодного входження після «№» — усе як раніше: маска відновлюється скрізь
        text = "Наказ № 7 виконати.\n"
        masked, mapping = mask(text)
        (number_mask,) = _masks(mapping, "order_number").values()
        assert _unmask(f"наказ {number_mask}", mapping) == "наказ 7"


class TestLabelledFields:
    @pytest.mark.parametrize("text, words", [
        ("Прізвище: Петренко\nІм'я: Іван\nПо батькові: Петрович\n", ["Петренко", "Іван", "Петрович"]),
        ("Прізвище\tПетренко\nІм'я\tІван\nПо батькові\tПетрович\n", ["Петренко", "Іван", "Петрович"]),
        ("Прізвище | Петренко | Ім'я | Іван | По батькові | Петрович", ["Петренко", "Іван", "Петрович"]),
        ("Прізвище Петренко, ім'я Іван, по батькові Петрович", ["Петренко", "Іван", "Петрович"]),
        ("прізвище - Петренко; ім'я - Іван", ["Петренко", "Іван"]),
        ("Прізвище = Петренко\nІм’я = Іван\nПо-батькові = Петрович\n", ["Петренко", "Іван", "Петрович"]),
        ("ПРІЗВИЩЕ: ПЕТРЕНКО\nІМ'Я: ІВАН\nПО БАТЬКОВІ: ПЕТРОВИЧ\n", ["ПЕТРЕНКО", "ІВАН", "ПЕТРОВИЧ"]),
        ("Прізвище: Петренку\nІм'я: Іванові\nПо батькові: Петровичу\n", ["Петренку", "Іванові", "Петровичу"]),
        ("Дівоче прізвище: Шевченко", ["Шевченко"]),
        ("Прізвище: Петренко-Коваль\nІм'я: Тетяна\n", ["Петренко", "Коваль", "Тетяна"]),
        ("Прізвище: Сало\nІм'я: Ян\n", ["Сало", "Ян"]),
        ("Прізвище: Петренко Ім'я: Іван По батькові: Петрович", ["Петренко", "Іван", "Петрович"]),
    ])
    def test_one_word_after_a_label(self, text, words):
        masked, _ = _rt(text)
        _gone(masked, *words)

    @pytest.mark.parametrize("text", [
        "Прізвище: Петренко\nІм'я: Іван\nПо батькові: Петрович\nЗвання: сержант\nПосада: командир\n",
        "Прізвище\tПетренко\nІм'я\tІван\nПо батькові\tПетрович\nПосада\tкомандир\n",
        "Прізвище | Петренко | Ім'я | Іван | Військове звання | сержант",
        "ПРІЗВИЩЕ: ПЕТРЕНКО\nІМ'Я: ІВАН\nДівоче прізвище: Коваль\n",
    ])
    def test_the_labels_stay(self, text):
        masked, _ = _rt(text)
        labels = re.findall(r"(?i)(?:дівоче |військове )?(?:прізвище|ім'я|по батькові|звання|посада)", text)
        assert labels
        for label in labels:
            assert label in masked, (label, masked)

    def test_roles(self):
        _, mapping = _rt("Прізвище: Петренко\nІм'я: Іван\nПо батькові: Петрович\nЗвання: сержант\n")
        assert set(_masks(mapping, "surname")) == {"Петренко"}
        assert set(_masks(mapping, "name")) == {"Іван"}
        assert set(_masks(mapping, "patronymic")) == {"петрович"}
        assert set(_masks(mapping, "rank")) == {"сержант"}

    def test_the_same_masks_as_in_running_text(self):
        _, card = _rt("Прізвище: Петренко\nІм'я: Іван\nПо батькові: Петрович\n")
        _, line = _rt("Петренко Іван Петрович прибув.\n")
        for category in ("surname", "name", "patronymic"):
            assert _masks(card, category) == _masks(line, category)

    @pytest.mark.parametrize("text, words", [
        # Значення з кількох слів маскує загальний розбір, як і раніше
        ("ПІБ: Петренко Іван Петрович", ["Петренко", "Іван", "Петрович"]),
        ("Прізвище, ім'я, по батькові: Петренко Іван Петрович", ["Петренко", "Іван", "Петрович"]),
        ("Прізвище та ініціали: Петренко І.П.", ["Петренко"]),
        ("Ім'я та по батькові: Іван Петрович", ["Іван", "Петрович"]),
        ("Відповідальний: Федір ЛУК'ЯНЕНКО:", ["Федір", "ЛУК'ЯНЕНКО"]),
    ])
    def test_several_words_after_a_label(self, text, words):
        masked, mapping = _rt(text)
        _gone(masked, *words)
        assert "Петрович" not in _masks(mapping, "surname") and "Іван" not in _masks(mapping, "surname")

    @pytest.mark.parametrize("text", [
        "Прізвище | Ім'я | По батькові | Звання | Посада",        # шапка таблиці
        "Прізвище та ім'я вказати повністю.",
        "змінити прізвище на підставі заяви",
        "По батькові: немає",
        "Звання: не присвоєно",
        "військові звання рядового і сержантського складу",       # без знака — не поле
    ])
    def test_not_a_field_value(self, text):
        masked, _ = _rt(text)
        assert masked == text

    @pytest.mark.parametrize("text, words", [
        ("Виконавець: Коваль\nТел.: 123\n", ["Коваль"]),
        ("Командир: Петренко\nСклав — Шевчук\n", ["Петренко", "Шевчук"]),
        ("Відповідальний: Мороз, доповідач: Бондар", ["Мороз", "Бондар"]),
    ])
    def test_a_surname_after_the_label_of_a_person(self, text, words):
        masked, mapping = _rt(text)
        _gone(masked, *words)
        assert set(_masks(mapping, "surname")) == set(words)

    def test_person_label_needs_a_sign(self):
        masked, _ = _rt("командир Вирішив інакше")
        assert masked == "командир Вирішив інакше"

    @pytest.mark.parametrize("text, rank", [
        ("Звання: сержант", "сержант"),
        ("Військове звання: старший сержант\nПосада: командир відділення\n", "старший сержант"),
        ("звання\tкапітан 2-го рангу", "капітан 2-го рангу"),
        ("Звання | генерал-майор | Посада | командир", "генерал-майор"),
        ("ЗВАННЯ: МАЙОР", "МАЙОР"),
    ])
    def test_a_rank_after_its_label(self, text, rank):
        masked, mapping = _rt(text)
        (original,) = _masks(mapping, "rank")
        assert original.lower() == rank.lower()
        value = re.split(r"(?i)звання\s*[:|]?\s*", text.split("\n")[0], maxsplit=1)[1].split(" | ")[0]
        assert value == rank and masked.split("\n")[0] != text.split("\n")[0], masked
        assert not re.search(r"(?i)звання\s*[:|]?\s*" + re.escape(rank) + r"(?![\w-])", masked), masked

    def test_rank_with_a_name_goes_the_usual_way(self):
        masked, mapping = _rt("Звання: сержант Петренко\n")
        _gone(masked, "Петренко")
        assert set(_masks(mapping, "rank")) == {"сержант"} and set(_masks(mapping, "surname")) == {"Петренко"}

    def test_strict_format_leaves_single_fields(self, monkeypatch):
        from datamasking.masking import constants
        monkeypatch.setattr(constants, "STRICT_PIB_FORMAT", True)
        masked, _ = _rt("Прізвище: Петренко\nІм'я: Іван\n")
        assert "Петренко" in masked and "Іван" in masked

    def test_a_label_is_never_a_surname(self):
        for word in ("Прізвище", "Ім'я", "Ім’я", "Посада", "Підрозділ", "Дата", "Підпис", "Дівоче", "Військове"):
            assert not looks_like_name(word), word


class TestJsonKeysAsLabels:
    def _roundtrip(self, data):
        mapping = {"version": "3.2.3", "timestamp": "x", "input_file": "x", "statistics": {}, "instance_tracking": {},
                   "mappings": {k: {} for k in ("ipn", "passport_id", "military_id", "surname", "name", "military_unit",
                                                "order_number", "order_number_with_letters", "br_number",
                                                "br_number_slash", "br_number_complex", "rank", "brigade_number",
                                                "date", "date_text", "patronymic", "initials")}}
        counters = {}
        masked = mask_json_recursive(copy.deepcopy(data), mapping, counters)
        mapping["instance_tracking"] = counters
        assert unmask_json_recursive(copy.deepcopy(masked), mapping, check_mapping_version(mapping)) == data
        return masked, mapping

    def test_fields_of_a_person(self):
        data = {"people": [
            {"surname": "Петренко", "name": "Іван", "patronymic": "Петрович", "rank": "старший сержант"},
            {"прізвище": "Коваль", "ім'я": "Тетяна", "по батькові": "Сергіївна", "звання": "майор"},
            {"last_name": "Шевчук", "firstName": "Олег", "middle_name": "Ігорович", "military_rank": "капітан"},
        ]}
        masked, mapping = self._roundtrip(data)
        for before, after in zip(data["people"], masked["people"]):
            for key in before:
                assert after[key] != before[key], (key, after)
        assert set(_masks(mapping, "surname")) == {"Петренко", "Коваль", "Шевчук"}
        assert set(_masks(mapping, "name")) == {"Іван", "Тетяна", "Олег"}
        assert set(_masks(mapping, "patronymic")) == {"петрович", "сергіївна", "ігорович"}
        assert set(_masks(mapping, "rank")) == {"старший сержант", "майор", "капітан"}

    def test_other_keys_and_other_values_stay(self):
        data = {"title": "Наказ", "name": "Київ", "note": "капітан", "rank": "не присвоєно", "surname": "немає",
                "city": "Петренко"}
        masked, _ = self._roundtrip(data)
        assert masked == data

    def test_key_name_takes_a_known_first_name_only(self):
        masked, mapping = self._roundtrip({"name": "Олена", "unit": {"name": "Сокіл"}})
        assert masked["name"] != "Олена" and masked["unit"]["name"] == "Сокіл"
        assert set(_masks(mapping, "name")) == {"Олена"}

    def test_full_name_under_one_key(self):
        masked, _ = self._roundtrip({"name": "Петренко Іван Петрович", "rank": "сержант"})
        _gone(masked["name"], "Петренко", "Іван", "Петрович")
        assert masked["rank"] != "сержант"


class TestTwoWordNameAcrossALineBreak:
    @pytest.mark.parametrize("text, words", [
        ("нагородити сержанта Петренка\nІвана медаллю.\n", ["Петренка", "Івана"]),
        ("Коваль\nТетяна прибула.\n", ["Коваль", "Тетяна"]),
        ("наказую Петренку\nІвану прибути до частини.\n", ["Петренку", "Івану"]),
        ("майор Петренко\nІван прибув, а капітан Коваль\nОлег вибув.\n", ["Петренко", "Іван", "Коваль", "Олег"]),
        ("з солдатом Морозом\nІваном та сержантом Бондарем\nПетром.\n", ["Морозом", "Іваном", "Бондарем", "Петром"]),
        ("Командир роти Іван\nПетренко наказав.\n", ["Іван", "Петренко"]),
        ("Список:\nПетренко\nІван\nПетрович\n", ["Петренко", "Іван", "Петрович"]),
        ("КОВАЛЬ\nТЕТЯНА\nСЕРГІЇВНА\n", ["КОВАЛЬ", "ТЕТЯНА", "СЕРГІЇВНА"]),
    ])
    def test_surname_and_first_name(self, text, words):
        masked, _ = _rt(text)
        _gone(masked, *words)
        assert masked.count("\n") == text.count("\n")

    @pytest.mark.parametrize("text, words", [
        # Список по одному запису в рядку — не «Ірина РУДЕНКО» через перенос
        ("12Руденко   Ірина\nРУДЕНКО\tІрина;\n", ["Руденко", "РУДЕНКО", "Ірина"]),
        ("№ 7 Мельника   Сергія\nШЕВЧУК \t Юрій\n", ["Мельника", "Сергія", "ШЕВЧУК", "Юрій"]),
        ("Коваль Тетяна\nПетренко Іван\nШевчук Олег\n", ["Коваль", "Тетяна", "Петренко", "Іван", "Шевчук", "Олег"]),
    ])
    def test_a_list_of_names_is_not_joined(self, text, words):
        masked, mapping = _rt(text)
        _gone(masked, *words)
        assert not any(name in _masks(mapping, "surname") for name in ("Ірина", "Юрій", "Тетяна", "Іван", "Олег"))

    def test_the_decision(self):
        assert not _pib_crosses_break("12Руденко   Ірина", "РУДЕНКО\tІрина;")
        assert not _pib_crosses_break("Коваль Тетяна", "Петренко Іван")
        assert _pib_crosses_break("нагородити сержанта Петренка", "Івана медаллю.")
        assert _pib_crosses_break("Коваль", "Тетяна прибула.")
        # Звання в називному, ім'я в давальному — різні особи
        assert not _pib_crosses_break("доповів сержант Петренко", "Марії вручили грамоту.")
        # Прізвище не в тому відмінку, що ім'я
        assert not _pib_crosses_break("підписав Петренко", "Івану вручили грамоту.")
        # Перше слово наступного рядка — не ім'я
        assert not _pib_crosses_break("сержанта Петренка", "Нагородити медаллю.")
        assert not _pib_crosses_break("прибув Петренко.", "Іван доповів.")

    def test_case_of_a_surname(self):
        assert surname_in_another_case("Савчук", "dative", "male")
        assert surname_in_another_case("Грамота", "dative", "male")
        assert surname_in_another_case("Шевченко", "genitive", "male")
        assert surname_in_another_case("Хмара", "genitive", "female")
        assert not surname_in_another_case("Савчуку", "dative", "male")
        assert not surname_in_another_case("Хмарі", "dative", "male")
        assert not surname_in_another_case("Ковалем", "instrumental", "male")
        assert not surname_in_another_case("Поліщук", "dative", "female")     # не відмінюється
        assert not surname_in_another_case("Черних", "dative", "male")
        assert not surname_in_another_case("Савчук", "nominative", "male")
        # Капсом поруч з іменем не капсом прізвище пишуть і в називному
        assert not surname_in_another_case("САВЧУК", "dative", "male")
        assert surname_in_another_case("САВЧУК", "dative", "male", name_in_capitals=True)


class TestSurnameAfterNameAndPatronymic:
    @pytest.mark.parametrize("text, kept, words", [
        ("ВРУЧИТИ ГРАМОТУ ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ", "ВРУЧИТИ ГРАМОТУ", ["ОЛЕГУ", "ПЕТРОВИЧУ", "ПЕТРЕНКУ"]),
        ("ОГОЛОСИТИ ПОДЯКУ ІВАНУ ІВАНОВИЧУ КОВАЛЮ", "ОГОЛОСИТИ ПОДЯКУ", ["ІВАНУ", "ІВАНОВИЧУ", "КОВАЛЮ"]),
        ("НАГОРОДИТИ МЕДАЛЛЮ ТЕТЯНУ СЕРГІЇВНУ ШЕВЧУК", "НАГОРОДИТИ МЕДАЛЛЮ", ["ТЕТЯНУ", "СЕРГІЇВНУ", "ШЕВЧУК"]),
        ("НАДАТИ ВІДПУСТКУ ІВАНУ ІВАНОВИЧУ КОВАЛЮ", "НАДАТИ ВІДПУСТКУ", ["ІВАНУ", "ІВАНОВИЧУ", "КОВАЛЮ"]),
        ("ГРАМОТА ОЛЕГУ ПЕТРОВИЧУ ПЕТРЕНКУ", "ГРАМОТА", ["ОЛЕГУ", "ПЕТРОВИЧУ", "ПЕТРЕНКУ"]),
        ("Грамота Олегу Петровичу Петренку вручена.", "Грамота", ["Олегу", "Петровичу", "Петренку"]),
    ])
    def test_the_word_before_the_name_is_not_the_surname(self, text, kept, words):
        masked, mapping = _rt(text)
        assert masked.startswith(kept + " ")
        _gone(masked, *words)
        assert set(_masks(mapping, "surname")) == {words[2]}

    @pytest.mark.parametrize("text, surname", [
        ("ПЕТРЕНКУ ОЛЕГУ ПЕТРОВИЧУ ВРУЧИТИ ГРАМОТУ", "ПЕТРЕНКУ"),
        ("ПЕТРЕНКУ ОЛЕГУ ПЕТРОВИЧУ ГРАМОТУ ВРУЧИТИ", "ПЕТРЕНКУ"),
        ("КОВАЛЬ ІВАН ІВАНОВИЧ ШЕВЧУК ОЛЕГ ПЕТРОВИЧ", "КОВАЛЬ"),
        ("Петренку Олегу Петровичу Ковалю Івану Івановичу", "Петренку"),
    ])
    def test_surname_first_stays(self, text, surname):
        _, mapping = _rt(text)
        assert surname in _masks(mapping, "surname")


class TestAbbreviatedRank:
    @pytest.mark.parametrize("text, full", [
        ("ст. сержант Петренко Іван Петрович", "старший сержант"),
        ("мол. сержант Коваль Олег", "молодший сержант"),
        ("ст. лейтенанта Мороза Петра Івановича", "старший лейтенант"),
        ("гол. сержанту Бондарю", "головний сержант"),
        ("Ст. сержант Петренко прибув.", "старший сержант"),
        ("СТ. СЕРЖАНТ ПЕТРЕНКО ІВАН ПЕТРОВИЧ", "старший сержант"),
    ])
    def test_one_rank(self, text, full):
        masked, mapping = _rt(text)
        assert set(_masks(mapping, "rank")) == {full}
        assert not re.search(r"(?i)\b(?:ст|мол|гол)\.", masked), masked

    def test_two_people(self):
        masked, mapping = _rt("ст. солдат Шевчук, мол. лейтенант Ткаченко та старший сержант Коваль, ст. сержант Мороз")
        assert set(_masks(mapping, "rank")) == {"старший солдат", "молодший лейтенант", "старший сержант"}
        assert "ст." not in masked and "мол." not in masked

    @pytest.mark.parametrize("text", ["ст. 5 сержант Петренко", "згідно ст. 26 сержант Петренко звільнений"])
    def test_an_article_is_not_a_rank(self, text):
        masked, mapping = _rt(text)
        assert masked.split("сержант")[0].rstrip().endswith(("ст. 5 старший", "ст. 26 старший")) or "ст. " in masked
        assert set(_masks(mapping, "rank")) == {"сержант"}

    def test_the_rule(self):
        assert expand_rank_abbreviation("ст.", "сержант") == "старший"
        assert expand_rank_abbreviation("ст", "лейтенанта") == "старшого"
        assert expand_rank_abbreviation("мол.", "сержанту") == "молодшому"
        assert expand_rank_abbreviation("гол.", "сержантом") == "головним"
        assert expand_rank_abbreviation("ст.", "Київ") is None and expand_rank_abbreviation("ст.", "26") is None
        assert fold_rank_spelling("ст. сержант") == "старший сержант"
        assert fold_rank_spelling("ст. 26 сержант") == "ст. 26 сержант"
        assert parse_hybrid_line("ст. сержант Петренко Іван Петрович")[0] == "ст. сержант"


FORMS = [
    ["Кіт", "Кота", "Коту", "Котом"],
    ["Швець", "Шевця", "Шевцю", "Шевцем"],
    ["Лебідь", "Лебедя", "Лебедю", "Лебедем"],
    ["Ведмідь", "Ведмедя", "Ведмедю", "Ведмедем"],
    ["Сокіл", "Сокола", "Соколу", "Соколом"],
    ["Ніс", "Носа", "Носу", "Носом"],
    ["Біб", "Боба", "Бобу", "Бобом"],
    ["Ільїн", "Ільїна", "Ільїну", "Ільїним"],
]
NAMES = ["Іван Петрович", "Івана Петровича", "Івану Петровичу", "Іваном Петровичем"]


class TestFormsOfOneSurnameWithAVowelChange:
    @pytest.mark.parametrize("forms", FORMS, ids=[f[0] for f in FORMS])
    @pytest.mark.parametrize("order", [(0, 1, 2, 3), (3, 2, 1, 0), (1, 0, 3, 2), (2, 3, 0, 1)])
    def test_one_stem_in_any_order(self, forms, order):
        text = "".join(f"{forms[i]} {NAMES[i]} — запис {n}.\n" for n, i in enumerate(order))
        _, mapping = _rt(text)
        masks = _masks(mapping, "surname")
        assert set(masks) == set(forms)
        assert _one_stem(masks.values()), masks
        for original, masked in masks.items():
            assert original.lower() not in masked.lower()
            # Перші літери — називного відмінка («Кота» → «Кі…»)
            assert masked[:2].lower() == forms[0][:2].lower(), masks

    def test_without_the_nominative(self):
        _, mapping = _rt("Кота Івана Петровича звільнити.\nКоту Івану Петровичу подяка.\n")
        masks = _masks(mapping, "surname")
        assert _one_stem(masks.values()), masks
        assert all(m[:2] == "Ко" for m in masks.values())

    def test_relations(self):
        assert S._oblique_case("кіт", "кота") == ("gen", "а")
        assert S._oblique_case("швець", "шевцем") == ("ins", "ем")
        assert S._oblique_case("лебідь", "лебедю") == ("dat", "ю")
        assert S._oblique_case("кіт", "китом") is None and S._oblique_case("швець", "швацю") is None
        assert "шевц" in S._noun_stems("швець") and "женц" in S._noun_stems("жнець")
        assert S._inflect("лебій", "gen", "я", True) == "лебія"
        assert S._inflect("лебій", "gen", "я", False) is None and S._inflect("бірасий", "gen", "а", True) is None

    def test_double_surname_without_its_nominative(self):
        text = ("Квітки-Основ'яненка Григорія Федоровича нагородити.\n"
                "Квітці-Основ'яненку Григорію Федоровичу подяка.\n"
                "Квіткою-Основ'яненком Григорієм Федоровичем підписано.\n")
        for lines in (text.split("\n")[:3], text.split("\n")[2::-1]):
            _, mapping = _rt("\n".join(lines) + "\n")
            masks = _masks(mapping, "surname")
            firsts = [m.split("-")[0] for m in masks.values()]
            seconds = [m.split("-")[1] for m in masks.values()]
            assert _one_stem(firsts) and _one_stem(seconds), masks

    def test_part_of_a_double_surname_and_the_surname_alone(self):
        _, mapping = _rt("Петренко-Коваля Івана Петровича звільнити.\nКовалю Олегу Івановичу подяка.\n")
        masks = _masks(mapping, "surname")
        assert _one_stem([masks["Петренко-Коваля"].split("-")[1], masks["Ковалю"]]), masks


class TestOneNameTwoNominatives:
    def test_kyryl(self):
        text = "ЧОБІТ КИРИЛ ПЕТРОВИЧ заступив.\n- ЧОБОТОМ КИРИЛОМ ПЕТРОВИЧЕМ (підпис)\nКирила Петровича Чобота звільнити.\n"
        _, mapping = _rt(text)
        masks = {m.lower() for m in _masks(mapping, "name").values()}
        assert len({m[:4] for m in masks}) == 1, masks

    def test_kyrylo_as_before(self):
        _, mapping = _rt("Петренко Кирило Іванович, Петренка Кирила Івановича, Петренком Кирилом Івановичем")
        masks = {m.lower() for m in _masks(mapping, "name").values()}
        assert len({m[:4] for m in masks}) == 1, masks


class TestFormsOfOneNameWhenTheLetterRunsOut:
    def test_every_form_takes_the_mask_of_the_first(self):
        # Імен на «Ю» мало: з «Юлією» в документі форми «Юліани» шукали маску
        # кожна окремо й діставали різні імена («Юстина», «Олені»)
        text = ("Гнатюк Юліана Тарасівна доповіла.\nВидати квиток Гнатюк Юліани Тарасівни.\n"
                "Разом з Коваль Юлією Петрівною.\nЮліані Тарасівні Гнатюк оголосити подяку.\n"
                "Коваль Юлія Петрівна прибула.\nЮліаною Тарасівною Гнатюк підписано.\n")
        _, mapping = _rt(text)
        masks = _masks(mapping, "name")
        forms = {masks[form][:4].lower() for form in ("Юліана", "Юліани", "Юліані", "Юліаною")}
        assert len(forms) == 1, masks
        assert masks["Юлією"][:4].lower() == masks["Юлія"][:4].lower(), masks

    def test_a_mask_that_is_an_open_word_is_not_reused(self):
        # «Петра» стоїть у тексті окремо (відкритим): маска іншої форми не має з ним збігтися
        text = ("Петренко Павло Іванович прибув.\nКоваль Петро Іванович вибув.\n"
                "not the feminine name Петра\nПетренка Павла Івановича звільнити.\n")
        masked, mapping = _rt(text)
        assert "feminine name Петра" in masked
        assert "Петра" not in {m for m in _masks(mapping, "name").values()}


class TestSecondPersonAfterARank:
    def test_surname_then_another_surname_in_capitals(self):
        masked, mapping = _rt("головного майстер-сержанта Чорновола | МАР'ЯНЕНКА Валентина Георгійовича — у відпустці")
        assert set(_masks(mapping, "surname")) == {"Чорновола", "МАР'ЯНЕНКА"}
        assert "Чорновола" not in _masks(mapping, "name")

    def test_both_surnames_in_capitals(self):
        masked, mapping = _rt("прапорщику КАПУСТІ;Емма КАПУСТА;")
        assert set(_masks(mapping, "surname")) == {"КАПУСТІ", "КАПУСТА"}
        assert "patronymic" not in mapping["mappings"] or not mapping["mappings"]["patronymic"]

    def test_first_name_then_surname_stays(self):
        _, mapping = _rt("сержант Сергій РУДЕНКО\tВасиль ДОРОШЕНКО")
        assert set(_masks(mapping, "name")) == {"Сергій", "Василь"}
        assert set(_masks(mapping, "surname")) == {"РУДЕНКО", "ДОРОШЕНКО"}


class TestTextThatIsNotAName:
    @pytest.mark.parametrize("text", [
        "### Instance Tracking\nEach occurrence is tracked individually:\n",
        "Data Masking System\nGitHub Actions Release Notes\n",
        "Microsoft Word and Windows Server; Python Software Foundation.",
        "ТАЄМНО Головнокомандувачу Збройних Сил",
        "ЦІЛКОМ ТАЄМНО\nКомандувачу Сухопутних військ\n",
        "Начальнику Генерального штабу, Заступнику Міністра",
        "PIB (Прізвище Ім'я По-батькові) — with grammatical case",
    ])
    def test_stays_as_it_is(self, text):
        masked, _ = _rt(text)
        assert masked == text

    def test_latin_name_with_a_known_first_name(self):
        masked, _ = _rt("Petrenko Ivan Petrovych arrived.")
        _gone(masked, "Petrenko", "Ivan")
        masked, _ = _rt("сержант Smith прибув")
        _gone(masked, "Smith")

    def test_person_after_the_marking(self):
        masked, mapping = _rt("ТАЄМНО\nКомандувачу військ\nгенерал-лейтенанту Петренку Івану Петровичу\n")
        assert masked.startswith("ТАЄМНО\nКомандувачу військ\n")
        _gone(masked, "Петренку", "Івану", "Петровичу")


class TestDateRange:
    @pytest.mark.parametrize("text", [
        "відпустка з 01.03 по 10.03.2024",
        "з 01 по 10.03.2024 включно",
        "01.03-10.03.2024",
        "01-10.03.2024",
        "з 25.12 по 05.01.2025",
        "з 5 по 15 березня 2024 року",
        "з «5» по «15» березня 2024 року",
        "5–15 березня 2024",
        "З 5 ПО 15 БЕРЕЗНЯ 2024 РОКУ",
        "від 1 до 28 лютого 2023 року",
        "з 5 по 15 Березня 2024",              # місяць з великої (з 3.3.0)
        "Відпустка З 5 По 15 Березня 2024 Року",
    ])
    def test_the_start_is_masked_with_the_end(self, text):
        masked, mapping = _rt(text)
        (original,) = [key for key in _masks(mapping, "date")]
        assert re.search(r"\d", original).start() == 0 and original in text
        assert masked == text.replace(original, _masks(mapping, "date")[original])
        start = re.match(r"\d{1,2}(?:\.\d{1,2})?", original).group(0)
        new_start = re.match(r"\d{1,2}(?:\.\d{1,2})?", _masks(mapping, "date")[original]).group(0)
        assert (start != new_start
                or _masks(mapping, "date")[original].split()[-2:] != original.split()[-2:]), (original, masked)

    def test_same_shift_for_both_ends(self):
        from datetime import datetime
        _, mapping = _rt("з 01.03 по 10.03.2024")
        ((original, masked),) = _masks(mapping, "date").items()
        start, end = re.match(r"(\d\d\.\d\d) по (\d\d\.\d\d\.\d{4})", masked).groups()
        end_date = datetime.strptime(end, "%d.%m.%Y")
        start_date = datetime.strptime(f"{start}.{end_date.year}", "%d.%m.%Y")
        if start_date > end_date:
            start_date = start_date.replace(year=end_date.year - 1)
        assert (end_date - start_date).days == 9

    @pytest.mark.parametrize("day", range(1, 29))
    def test_two_full_dates_keep_their_order(self, day):
        from datetime import datetime
        text = f"у період з {day:02d}.03.2024 по {day:02d}.04.2024 включно"
        masked, _ = _rt(text)
        first, second = re.findall(r"\d\d\.\d\d\.\d{4}", masked)
        assert datetime.strptime(first, "%d.%m.%Y") < datetime.strptime(second, "%d.%m.%Y"), masked
        assert first != f"{day:02d}.03.2024" and second != f"{day:02d}.04.2024"

    def test_end_has_the_mask_of_the_date_alone(self):
        masked, mapping = _rt("з 01.03 по 10.03.2024 і ще раз 10.03.2024, з 01.03 по 10.03.2024.")
        masks = _masks(mapping, "date")
        assert set(masks) == {"01.03 по 10.03.2024", "10.03.2024"}
        assert masks["01.03 по 10.03.2024"].endswith(masks["10.03.2024"])
        assert mapping["mappings"]["date"]["01.03 по 10.03.2024"]["instances"] == [1, 2]

    @pytest.mark.parametrize("text, kept", [
        ("п. 3.2 до 10.03.2024", "п. 3.2 до "),                       # без «з» — не діапазон
        ("строк до 10.03.2024", "строк до "),
        ("№ 5-10.03.2024", "№ 5-"),                                   # номер
        ("12-10.03.2024", "12-"),                                     # день початку не раніше за кінець
        ("Згідно із Законом України від 01.03.2024 по 10.03.2024", "від 01.03.2024 по "),
    ])
    def test_not_a_range(self, text, kept):
        masked, mapping = _rt(text)
        assert kept in masked
        assert all(" " not in key and "-" not in key for key in _masks(mapping, "date"))

    def test_lines_moved_in_the_masked_text(self):
        lines = [f"з {d:02d}.03 по {d + 9:02d}.03.2024 — зміна {d}" for d in range(1, 15)]
        masked, mapping = mask("\n".join(lines) + "\n")
        moved = "\n".join(masked.rstrip("\n").split("\n")[::-1]) + "\n"
        assert _unmask(moved, mapping) == "\n".join(lines[::-1]) + "\n"


class TestFuzzers:
    """На документах нових генераторів рушій нічого не лишає і все повертає."""

    def test_layout_with_cards(self):
        fuzz = pytest.importorskip("fuzz.layout")
        printed = []
        kinds = fuzz.run(150, 2, out=printed.append)
        assert not (set(kinds) - {"coincidence"}), "\n".join(printed)
        text = "".join(fuzz.document(random.Random(seed)) for seed in range(40))
        assert re.search(r"(?m)^(?:Прізвище|прізвище|ПРІЗВИЩЕ|Дівоче прізвище)(?:: ?|\t| \| | — | - | = |:\t)\S", text)
        assert re.search(r"(?i)звання(?:: ?| \| | — | - | = |:\t)[а-яіїєґ]", text)

    def test_numbers_with_ranges(self):
        fuzz = pytest.importorskip("fuzz.numbers")
        printed = []
        kinds = fuzz.run(150, 2, out=printed.append)
        assert not (set(kinds) - {"coincidence", "leak"}), "\n".join(printed)
        text = "".join(fuzz.make_doc(random.Random(seed))[0] for seed in range(60))
        assert re.search(r"з \d\d\.\d\d по \d\d\.\d\d\.\d{4}", text) and re.search(r"з \d\d по \d\d\.\d\d\.\d{4}", text)
        assert re.search(r"з \d{1,2} по \d{1,2} [а-яі]+ \d{4} року", text)

    def test_morph_has_no_forms_with_different_masks(self):
        fuzz = pytest.importorskip("fuzz.morph")
        printed = []
        kinds = fuzz.run(200, 1, out=printed.append)
        assert not (set(kinds) & {"alternation", "stem", "name-stem", "prefix", "role"}), "\n".join(printed)
