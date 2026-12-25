#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Обмеження, що лишались відкритими після 3.2.4:

  - скорочені звання через дефіс і з крапкою («к-н», «л-та», «п/п-к», «ст.
    л-т», «серж.», «ген.-майор») званнями не вважались: звання лишалось
    відкритим, а одне прізвище після нього не маскувалось;
  - у діапазоні з місяцем з великої літери («з 5 по 15 Березня 2024»)
    маскувався лише кінець (тести — у test_fuzz_findings9.TestDateRange);
  - маска імені чи по батькові могла бути справжнім іменем іншої особи того
    самого документа («Іван» → «Ігор», «Ігор» → «Іван»), а два схожі імені
    («Юлія», «Юліана») ділили одну маску.
"""
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from datamasking.masking import surname as S  # noqa: E402
from datamasking.masking.context import expand_short_rank, fold_rank_spelling, has_short_rank, parse_hybrid_line  # noqa: E402
from datamasking.masking.declension import analyze_name, analyze_patronymic  # noqa: E402
from datamasking.masking.engine import _pib_crosses_break  # noqa: E402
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


class TestShortRank:
    @pytest.mark.parametrize("text, rank, words", [
        ("к-н Коваль О.П. прибув", "капітан", ["Коваль"]),
        ("к-на Петренка Івана Петровича нагородити", "капітан", ["Петренка", "Івана", "Петровича"]),
        ("л-ту Шевчуку подяка", "лейтенант", ["Шевчуку"]),
        ("з м-ром Бондарем Іваном", "майор", ["Бондарем", "Іваном"]),
        ("п/п-к Бондар І.І.", "підполковник", ["Бондар"]),
        ("підп-к Сидоренко", "підполковник", ["Сидоренко"]),
        ("п-к Мороз Петро Іванович", "полковник", ["Мороз", "Петро"]),
        ("ст. л-т Мороз Петро Іванович", "старший лейтенант", ["Мороз", "Петро"]),
        ("мол. с-нт Шевчук Ігор", "молодший сержант", ["Шевчук", "Ігор"]),
        ("ст. с-т Коваль", "старший сержант", ["Коваль"]),
        ("гол. с-том Бондарем", "головний сержант", ["Бондарем"]),
        ("пр-ку Ткаченку", "прапорщик", ["Ткаченку"]),
        ("серж. Петренко прибув", "сержант", ["Петренко"]),
        ("прап. Коваль Олег", "прапорщик", ["Коваль", "Олег"]),
        ("ген.-майор Петренко", "генерал-майор", ["Петренко"]),
        ("ген.-л-та Коваля Івана Петровича", "генерал-лейтенант", ["Коваля", "Івана"]),
        ("к-н медичної служби Петренко Іван", "капітан", ["Петренко", "Іван"]),
        ("л-т запасу Коваль", "лейтенант", ["Коваль"]),
        ("К-н Коваль прибув", "капітан", ["Коваль"]),
        ("1234567890п-ка Мороз — підпис", "полковник", ["Мороз"]),
    ])
    def test_rank_and_the_name_after_it(self, text, rank, words):
        masked, mapping = _rt(text)
        assert list(_masks(mapping, "rank")) == [rank], _masks(mapping, "rank")
        for word in words:
            assert word not in masked, (word, masked)
        # У масці звання повне: скорочення в тексті не лишається
        assert not re.search(r"(?i)(?<![\w/])(?:к-н|л-т|м-р|п-к|п/п-к|підп-к|с-н?т|пр-к)(?:а|у|ом)?(?![\w-])", masked), masked

    def test_two_people(self):
        masked, mapping = _rt("прап. Коваль Олег та солд. Шевчук, к-н Мороз і капітан Бондар")
        assert set(_masks(mapping, "rank")) == {"прапорщик", "солдат", "капітан"}
        assert mapping["mappings"]["rank"]["капітан"]["instances"] == [1, 2]
        assert set(_masks(mapping, "surname")) == {"Коваль", "Шевчук", "Мороз", "Бондар"}

    def test_rank_at_the_end_of_a_line(self):
        masked, mapping = _rt("призначити к-на\nПетренка Івана Петровича на посаду\n")
        assert list(_masks(mapping, "rank")) == ["капітан"] and "Петренка" not in masked
        assert _pib_crosses_break("призначити к-на", "Петренка Івана Петровича")

    @pytest.mark.parametrize("text", [
        "див. ряд. 5 таблиці", "п-к. 3 наказу", "с-т", "рах. к-н 5", "ген.-план міста", "м-р-н Сихів",
        "е-пошта, і-нет, р-н Печерський",
    ])
    def test_not_a_rank(self, text):
        masked, mapping = _rt(text)
        assert not _masks(mapping, "rank")

    def test_the_rule(self):
        assert expand_short_rank("к-н") == "капітан" and expand_short_rank("к-на") == "капітана"
        assert expand_short_rank("л-ту") == "лейтенанту" and expand_short_rank("м-ром") == "майором"
        assert expand_short_rank("п/п-к") == "підполковник" and expand_short_rank("с-нт") == "сержант"
        assert expand_short_rank("К-Н") == "капітан"
        assert expand_short_rank("серж", dotted=True) == "сержант" and expand_short_rank("серж") is None
        assert expand_short_rank("ген.-майора") == "генерал-майора" and expand_short_rank("ген.-м-р") == "генерал-майор"
        assert expand_short_rank("ген.-план") is None and expand_short_rank("р-н") is None
        assert expand_short_rank("к-ни") is None
        assert fold_rank_spelling("ст. л-та") == "старшого лейтенанта"
        assert fold_rank_spelling("мол. с-нт") == "молодший сержант"
        assert has_short_rank("к-н Петренко") and has_short_rank("серж. Коваль") and not has_short_rank("наказ № 5")
        assert parse_hybrid_line("ст. л-т Мороз Петро Іванович")[0] == "ст. л-т"
        assert parse_hybrid_line("серж. Петренко прибув")[:2] == ("серж.", "Петренко")


def _lemmas(masks, analyse):
    return {analyse(mask) for mask in masks}


class TestNameMaskIsNotARealNameOfTheDocument:
    def test_two_people_do_not_swap_names(self):
        text = "Коваль Ігор Петрович прибув.\nПетренко Іван Іванович вибув.\nШевчук Олег Ігорович.\n"
        masked, mapping = _rt(text)
        originals = {"ігор", "іван", "олег"}
        for mask_ in _masks(mapping, "name").values():
            assert analyze_name(mask_).nominative not in originals, _masks(mapping, "name")
        real_patronymics = {"петрович", "іванович", "ігорович"}
        for mask_ in _masks(mapping, "patronymic").values():
            assert analyze_patronymic(mask_).nominative not in real_patronymics, _masks(mapping, "patronymic")

    def test_many_people(self):
        rng = random.Random(11)
        male = ["Іван", "Ігор", "Ілля", "Олег", "Олександр", "Олексій", "Петро", "Павло", "Сергій", "Степан",
                "Андрій", "Артем", "Микола", "Михайло", "Максим", "Василь", "Віктор", "Володимир", "Дмитро", "Денис"]
        patronymics = ["Іванович", "Ігорович", "Олегович", "Петрович", "Павлович", "Сергійович", "Андрійович",
                       "Миколайович", "Васильович", "Дмитрович"]
        for _ in range(15):
            people = rng.sample(male, 8)
            fathers = [rng.choice(patronymics) for _ in people]
            text = "".join(f"солдат Прізвищенко{chr(1072 + i)} {name} {father} прибув.\n"
                           for i, (name, father) in enumerate(zip(people, fathers)))
            masked, mapping = _rt(text)
            real = {name.lower() for name in people}
            masks = _masks(mapping, "name")
            assert set(masks) == set(people)
            for name, mask_ in masks.items():
                assert mask_.lower() not in real, (name, mask_, masks)
            assert len(set(masks.values())) == len(masks)
            real_fathers = {father.lower() for father in fathers}
            for mask_ in _masks(mapping, "patronymic").values():
                assert mask_.lower() not in real_fathers, _masks(mapping, "patronymic")

    def test_every_case_form_of_a_name_keeps_one_mask(self):
        text = ("Коваль Ігор Петрович прибув.\nПетренко Іван Іванович вибув.\nКоваля Ігоря Петровича звільнити.\n"
                "Петренку Івану Івановичу подяка.\nКовалем Ігорем Петровичем підписано.\nПетренком Іваном Івановичем.\n")
        _, mapping = _rt(text)
        masks = _masks(mapping, "name")
        assert len({masks[form][:3].lower() for form in ("Ігор", "Ігоря", "Ігорем")}) == 1, masks
        assert len({masks[form][:3].lower() for form in ("Іван", "Івану", "Іваном")}) == 1, masks
        assert masks["Ігор"][:3].lower() != masks["Іван"][:3].lower()

    def test_one_person_keeps_the_first_letter(self):
        # Без інших імен у документі маска, як і раніше, на ту саму літеру
        _, mapping = _rt("Петренко Іван Петрович прибув.")
        assert _masks(mapping, "name")["Іван"][0] == "І"

    def test_document_names_are_reset(self):
        mask("Коваль Ігор Петрович прибув.\nПетренко Іван Іванович вибув.\n")
        assert S.document_names() == set()

    def test_two_similar_names_get_different_masks(self):
        text = ("Гнатюк Юліана Тарасівна доповіла.\nРазом з Коваль Юлією Петрівною.\nЮліані Тарасівні Гнатюк подяка.\n"
                "Коваль Юлія Петрівна прибула.\nВидати квиток Гнатюк Юліани Тарасівни.\n")
        _, mapping = _rt(text)
        masks = _masks(mapping, "name")
        first = {masks[form][:4].lower() for form in ("Юліана", "Юліані", "Юліани")}
        second = {masks[form][:4].lower() for form in ("Юлією", "Юлія")}
        assert len(first) == 1 and len(second) == 1 and first != second, masks

    def test_lines_moved_in_the_masked_text(self):
        lines = ["Гнатюк Юліана Тарасівна доповіла.", "Разом з Коваль Юлією Петрівною.", "Коваль Ігор Петрович прибув.",
                 "Петренко Іван Іванович вибув.", "Юліані Тарасівні Гнатюк подяка.", "Коваль Юлія Петрівна прибула."]
        masked, mapping = mask("\n".join(lines) + "\n")
        moved = "\n".join(masked.rstrip("\n").split("\n")[::-1]) + "\n"
        assert _unmask(moved, mapping) == "\n".join(lines[::-1]) + "\n"


class TestFuzzers:
    def test_layout_with_short_ranks(self):
        fuzz = pytest.importorskip("fuzz.layout")
        printed = []
        kinds = fuzz.run(150, 3, out=printed.append)
        assert not (set(kinds) - {"coincidence"}), "\n".join(printed)
        text = "".join(fuzz.document(random.Random(seed)) for seed in range(60))
        assert re.search(r"(?:к-н|л-т|м-р|п-к|с-т|пр-к)(?:а|у|ом)?[ \t|\u00a0]", text)
        assert fuzz.short_rank("капітан", "genitive") == "к-на" and fuzz.short_rank("рядовий", "dative") == ""

    def test_numbers_with_contacts(self):
        fuzz = pytest.importorskip("fuzz.numbers")
        printed = []
        kinds = fuzz.run(200, 4, out=printed.append)
        assert not (set(kinds) - {"coincidence", "leak"}), "\n".join(printed)
        text = "".join(fuzz.make_doc(random.Random(seed))[0] for seed in range(80))
        assert "@" in text and re.search(r"UA\d{2}", text) and re.search(r"\(0\d{2}\) \d{3}-\d{2}-\d{2}", text)

    def test_morph_has_no_real_names_among_the_masks(self):
        fuzz = pytest.importorskip("fuzz.morph")
        printed = []
        kinds = fuzz.run(200, 2, out=printed.append)
        assert not (set(kinds) & {"real-name", "name-stem", "stem", "alternation", "role"}), "\n".join(printed)
