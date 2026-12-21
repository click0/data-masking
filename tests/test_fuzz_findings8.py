#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Знахідки після 3.2.2: перевірка wheel показала ім'я, яке лишилось відкритим,
і новий фуззер `python -m fuzz layout` (ПІБ як у таблицях і формах) розкрив
решту.

  - ПІБ упритул після числа («№430Петру  Сергійовичу», «12Петренко<таб>Іван»)
    лишався відкритим, щойно між його словами стояв не один пробіл, а
    табуляція, кілька пробілів, нерозривний пробіл, риска таблиці чи перенос;
  - «№5ХМАРИ ВІТАЛІЯ БОГДАНОВИЧА»: прізвище капсом упритул до номера входило
    в номер як літерний індекс, і unmask його не повертав;
  - «№123ДСК Міністерства оборони»: справжній індекс маскувався ще й як
    прізвище, і unmask не повертав ні номера, ні слова; «ДСК Міністерства»
    маскувалось як ПІБ і без номера;
  - наступний рядок, що починається власним ім'ям і по батькові, склеювався
    з останнім словом попереднього: прізвище одного з рядків лишалось
    відкритим, а слово наступного рядка ставало «по батькові»;
  - «Білого Олександра»: ім'я, яке в одному роді — називний, а в іншому —
    родовий, відкидало весь ПІБ;
  - дві дати одного місяця чи дві бригади документа діставали одну маску
    (`python -m fuzz edits`), і після перестановки рядків замаскованого
    тексту unmask міняв їх місцями.
"""
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from datamasking.masking.context import (  # noqa: E402
    analyze_number_sign_context, glued_capitals_start_a_name, roles_plausible, separate_glued,
)
from datamasking.masking.engine import _next_line_has_its_own_name, _pib_crosses_break, locate_words  # noqa: E402
from datamasking.masking.language import looks_like_name  # noqa: E402
from datamasking.unmasking.engine import unmask_text_v2  # noqa: E402
from datamasking.unmasking.helpers import check_mapping_version  # noqa: E402
from tests.test_initials import mask  # noqa: E402


def _rt(text):
    masked, mapping = mask(text)
    restored = unmask_text_v2(masked, mapping, check_mapping_version(mapping))[0]
    assert restored == text, (masked, restored)
    return masked, mapping


def _gone(masked, *words):
    """Слова не стоять у тексті окремим словом (цифра перед словом його не ховає)."""
    for word in words:
        found = re.search(r"(?<![^\W\d])" + re.escape(word) + r"(?![\w'’ʼ])", masked, re.IGNORECASE)
        assert found is None, (word, masked)


def _letters(text):
    return re.sub(r"\d+", "", text)


class TestNameRightAfterANumber:
    @pytest.mark.parametrize("text, words", [
        ("№430Петру  Сергійовичу", ["Петру", "Сергійовичу"]),
        ("12Петренко\tІван\tПетрович", ["Петренко", "Іван", "Петрович"]),
        ("№5Петренко | Іван | Петрович", ["Петренко", "Іван", "Петрович"]),
        ("№5Петренко|Іван|Петрович", ["Петренко", "Іван", "Петрович"]),
        ("08.05.2024Петренка\u00a0Івана\u00a0Петровича", ["Петренка", "Івана", "Петровича"]),
        ("2024Шевчука   Юрія", ["Шевчука", "Юрія"]),
        ("3)Ковалем \t Тарасом \t Дмитровичем;", ["Ковалем", "Тарасом", "Дмитровичем"]),
        ("1234567890Руденко  Дмитро прибув", ["Руденко", "Дмитро"]),
        ("п.3майору медичної служби|КОВАЛЮ|ТАРАСУ|ДМИТРОВИЧУ прибув", ["КОВАЛЮ", "ТАРАСУ", "ДМИТРОВИЧУ"]),
    ])
    def test_wide_separators_after_a_number(self, text, words):
        masked, _ = _rt(text)
        _gone(masked, *words)

    def test_name_broken_by_a_line_end(self):
        masked, _ = _rt("наказ №430Петру Сергійовичу\nШЕВЧУК Ольга Андріївна прибула\n")
        _gone(masked, "Петру", "Сергійовичу", "ШЕВЧУК", "Ольга", "Андріївна")

    def test_patronymic_on_the_next_line(self):
        masked, _ = _rt("22.10.2004Іванов Петро\n  Іванович прибув\n")
        _gone(masked, "Іванов", "Петро", "Іванович")

    def test_one_space_still_works(self):
        masked, _ = _rt("№430Петру Сергійовичу, 12Петренко Іван Петрович")
        _gone(masked, "Петру", "Сергійовичу", "Петренко", "Іван", "Петрович")

    def test_phrase_is_found_after_a_digit_but_not_inside_a_word(self):
        assert locate_words("№430Петру  Сергійовичу", "Петру Сергійовичу") == (4, 22, ["  "])
        assert locate_words("12Петренко\tІван", "Петренко Іван") == (2, 15, ["\t"])
        # Усередині довшого слова й після дефіса чи апострофа фрази немає
        assert locate_words("НеПетренко  Іван", "Петренко Іван") is None
        assert locate_words("Сидоренко-Петренко  Іван", "Петренко Іван") is None
        assert locate_words("п'Петренко  Іван", "Петренко Іван") is None

    def test_word_inside_a_longer_word_stays(self):
        masked, _ = _rt("Петренко Іван Петрович\nекс-Петренко заявив; Петренко-молодший, НеПетренко\n")
        assert "екс-Петренко" in masked and "Петренко-молодший" in masked and "НеПетренко" in masked


class TestCapitalWordGluedToANumber:
    @pytest.mark.parametrize("text, words", [
        ("№5ХМАРИ ВІТАЛІЯ БОГДАНОВИЧА — підпис", ["ХМАРИ", "ВІТАЛІЯ", "БОГДАНОВИЧА"]),
        ("№430МОРОЗ | Ользі,", ["МОРОЗ", "Ользі"]),
        ("№430БІЛА ЮЛІЯ", ["БІЛА", "ЮЛІЯ"]),
        ("№430ЛЮБОВ\tСЕРГІЇВНА\tМЕЛЬНИК прибула", ["ЛЮБОВ", "СЕРГІЇВНА", "МЕЛЬНИК"]),
        ("№5КОВАЛЬ Іван", ["КОВАЛЬ", "Іван"]),
    ])
    def test_a_name_in_capitals_is_not_an_index(self, text, words):
        masked, mapping = _rt(text)
        _gone(masked, *words)
        for category in ("order_number", "order_number_with_letters"):
            for original in mapping["mappings"].get(category, {}):
                assert original.isdigit(), (category, original)

    @pytest.mark.parametrize("text", [
        "наказ №123ДСК Міністерства оборони України",
        "наказ №123ДСК Міністра оборони",
        "№12ВИХ Начальнику штабу",
        "лист №345НОКР Начальника Генерального штабу",
        "№ 71ОКП Міністерства оборони України",
        "вх. №123ДСК Головного управління",
        "№45АГЧ Командира частини",
        "наказ №45ОС Командира частини",
        "№12/ВИХ Начальнику штабу",
        "наказ №123-ДСК Міністерства оборони",
    ])
    def test_an_index_is_not_a_surname(self, text):
        masked, _ = _rt(text)
        assert _letters(masked) == _letters(text)
        assert masked != text  # номер замасковано

    def test_index_then_a_name(self):
        masked, _ = _rt("№123АБВ Іван Петренко прибув")
        assert "АБВ " in masked
        _gone(masked, "Іван", "Петренко")
        masked, _ = _rt("наказ №123ДСК Петренку Івану Петровичу")
        assert "ДСК " in masked
        _gone(masked, "Петренку", "Івану", "Петровичу")

    @pytest.mark.parametrize("text, rank", [
        ("№5майор Коваль прибув", "майор"),
        ("№5МАЙОР КОВАЛЬ ІВАН", "МАЙОР"),
        ("№430майор\tКоваль\tІван\tПетрович", "майор"),
        ("№5солдат Коваль", "солдат"),
    ])
    def test_a_rank_right_after_the_number_is_masked(self, text, rank):
        masked, _ = _rt(text)
        _gone(masked, rank, "Коваль")

    def test_the_rule(self):
        assert glued_capitals_start_a_name("ХМАРИ", " ВІТАЛІЯ БОГДАНОВИЧА")
        assert glued_capitals_start_a_name("МОРОЗ", " | Ользі,")
        assert glued_capitals_start_a_name("ЛЮБОВ", "\tСЕРГІЇВНА")
        assert not glued_capitals_start_a_name("ДСК", " Івана")            # без голосної й закоротке
        assert not glued_capitals_start_a_name("АБВ", " Іван Петренко")    # три літери — індекс
        assert not glued_capitals_start_a_name("НОКР", " Начальника штабу")
        assert not glued_capitals_start_a_name("МОРОЗ", " прибув")
        assert not glued_capitals_start_a_name("МОРОЗ", "")

    def test_number_and_parser_agree(self):
        # Номер бере літери як індекс — розбір ПІБ їх не бачить окремим словом
        line = "наказ №123ДСК Міністерства оборони"
        match = re.search("№", line)
        assert analyze_number_sign_context(line, match)["number_part"] == "123ДСК"
        assert "№123ДСК " in separate_glued(line)
        # … і навпаки
        line = "№430МОРОЗ | Ользі"
        assert analyze_number_sign_context(line, re.search("№", line))["number_part"] == "430"
        assert "№430 МОРОЗ" in separate_glued(line)
        # Без «№» число — не номер: слово відділяється, як і раніше
        assert "1991 старшого" in separate_glued("1991старшого матроса")

    def test_abbreviation_without_a_vowel_is_not_a_name(self):
        for word in ("ДСК", "ДШВ", "МВС", "ВЧ", "Дск"):
            assert not looks_like_name(word), word
        for word in ("Щерба", "Гнат", "Ян", "Smith", "Ґедз"):
            assert looks_like_name(word), word
        masked, _ = _rt("наказ ДСК Міністерства оборони України")
        assert masked == "наказ ДСК Міністерства оборони України"
        masked, _ = _rt("Доповідаю: ДШВ Петренко Іван прибув.")
        assert "ДШВ" in masked
        _gone(masked, "Петренко", "Іван")


class TestNextLineHasItsOwnName:
    @pytest.mark.parametrize("text, words", [
        # Наступний рядок — інша форма того самого ПІБ, а не по батькові
        ("12Мельнику\tЮрію\nМельнику \t Юрію;\n", ["Мельнику", "Юрію"]),
        ("Гнатюком Віталієм\nГнатюк | Віталій\n", ["Гнатюком", "Віталієм", "Гнатюк", "Віталій"]),
        # Попередній рядок закінчується «Прізвище Ім'я»
        ("п.3Литвин Віталій\nВіталія Сергійовича Литвина\n", ["Литвин", "Віталій", "Віталія", "Сергійовича", "Литвина"]),
        ("п.3ХМАРА  ЮЛІЯ\nЮлії   Юріївни   Хмари,\n", ["ХМАРА", "ЮЛІЯ", "Юлії", "Юріївни", "Хмари"]),
        # Звання чи прізвище попереднього рядка — в іншому відмінку
        ("1234567890молодшим сержантом\u00a0Савчук\nЯрославу  Дмитровичу  Поліщуку,\n",
         ["Савчук", "Ярославу", "Дмитровичу", "Поліщуку"]),
        ("командир роти капітан Петренко\nІвану Івановичу Шевчуку оголосити подяку\n",
         ["Петренко", "Івану", "Івановичу", "Шевчуку"]),
        # Прізвище наступного рядка видно з запису
        ("капітаном медичної служби Поліщук\nІрині|Петрівні|ЛИТВИН\t12\n", ["Поліщук", "Ірині", "Петрівні", "ЛИТВИН"]),
        ("капітаном Поліщук\nІрині Петрівні ЛИТВИН прибула\n", ["Поліщук", "Ірині", "Петрівні", "ЛИТВИН"]),
    ])
    def test_each_line_keeps_its_own_name(self, text, words):
        masked, _ = _rt(text)
        _gone(masked, *words)

    @pytest.mark.parametrize("text, words, kept", [
        # Перенесений ПІБ склеюється, як і раніше
        ("нагородити капітана Петренка\nІвана Івановича медаллю\n", ["Петренка", "Івана", "Івановича"], "медаллю"),
        ("Петренка Івана\nІвановича нагородити\n", ["Петренка", "Івана", "Івановича"], "нагородити"),
        ("843114 генерал-майора Ковальської\nСвітлани Андріївни Дата народження\n",
         ["Ковальської", "Світлани", "Андріївни"], "Дата народження"),
        ("квиток АА 928517 молодшого сержанта Ярошенка\nМаксима Олександровича Підстава: рапорт\n",
         ["Ярошенка", "Максима", "Олександровича"], "Підстава: рапорт"),
        # Звання наприкінці рядка належить ПІБ наступного
        ("З ПОВАГОЮ НАКАЗУЮ:\nмайору медичної служби\nВасилю Романовичу Білому\n",
         ["майору", "Василю", "Романовичу", "Білому"], "З ПОВАГОЮ НАКАЗУЮ:"),
        ("№ 109 старшому моряку\nВасилю\tСергійовичу\tДОРОШЕНКУ\n", ["моряку", "Василю", "Сергійовичу", "ДОРОШЕНКУ"], "№"),
    ])
    def test_wrapped_names_are_still_joined(self, text, words, kept):
        masked, _ = _rt(text)
        _gone(masked, *words)
        assert kept in masked

    def test_the_decision(self):
        own = _next_line_has_its_own_name
        assert own("п.3Литвин Віталій", "Віталія Сергійовича Литвина")
        assert own("молодшим сержантом Савчук", "Ярославу Дмитровичу Поліщуку,")
        assert own("Савчук", "Ярославу Дмитровичу")              # давальний був би «Савчуку»
        assert own("Шевченко", "Івана Івановича")                # родовий був би «Шевченка»
        assert own("Хмара", "Юлії Юріївни")                      # родовий був би «Хмари»
        assert own("Поліщук", "Ірині|Петрівні|Литвин")
        assert own("Поліщук", "Ірині Петрівні ЛИТВИН")
        assert not own("Поліщук", "Ірині Петрівні Литвин")       # жіноче прізвище не відмінюється
        assert not own("Петренка", "Івана Івановича медаллю")
        assert not own("Ковалем", "Іваном Івановичем")
        assert not own("Ковальської", "Світлани Андріївни Дата народження")
        assert not own("Ярошенка", "Максима Олександровича Підстава: рапорт")
        assert not own("ПЕТРЕНКО", "Івана Івановича")            # капсом прізвище часто пишуть у називному
        assert not own("Петренка", "прибув Іван Іванович")       # рядок не починається іменем і по батькові

    def test_a_patronymic_must_be_one(self):
        assert _pib_crosses_break("Петренка Івана", "Івановича нагородити")
        assert _pib_crosses_break("старшого сержанта", "Петренка Івана Івановича")
        assert not _pib_crosses_break("12Мельнику\tЮрію", "Мельнику \t Юрію;")
        assert not _pib_crosses_break("### Instance Tracking", "Each occurrence is tracked individually:")

    def test_open_words_of_the_next_line_stay(self):
        # До 3.2.3 «Each» і «Кожне» маскувались як по батькові рядка над ними
        for heading, line in (("### Instance Tracking", "Each occurrence is tracked individually:"),
                              ("### Відстеження входжень", "Кожне входження відстежується окремо:")):
            masked, _ = _rt(heading + "\n" + line + "\n")
            assert masked.split("\n")[1] == line


class TestNameFormOfEitherGender:
    @pytest.mark.parametrize("text, words", [
        ("1.БІЛОГО   Олександра\t12", ["БІЛОГО", "Олександра"]),
        ("Білого Олександра нагородити", ["Білого", "Олександра"]),
        ("Білого Валерія нагородити", ["Білого", "Валерія"]),
        ("Білому Валерію подяка", ["Білому", "Валерію"]),
    ])
    def test_adjective_surname_with_such_a_name(self, text, words):
        masked, _ = _rt(text)
        _gone(masked, *words)

    def test_roles(self):
        assert roles_plausible(["Білого", "Олександра"])
        assert roles_plausible(["Білого", "Валерія"])
        # Жіноче ім'я лише в називному з таким прізвищем — не ПІБ, як і раніше
        assert not roles_plausible(["Білого", "Ольга"])
        assert not roles_plausible(["Старшого", "Марія"])

    def test_the_mask_is_a_male_name_in_the_same_case(self):
        _, mapping = _rt("Білого Олександра нагородити")
        (mask_of_name,) = [info["masked_as"] for info in mapping["mappings"]["name"].values()]
        # Родовий чоловічого імені: не «Ольга» (називний жіночого)
        assert mask_of_name.endswith(("а", "я")) and mask_of_name not in ("Ольга", "Олена")
        _, mapping = _rt("Білому Валерію подяка")
        (mask_of_name,) = [info["masked_as"] for info in mapping["mappings"]["name"].values()]
        assert mask_of_name.endswith(("у", "ю", "ові", "еві"))


def _shared(mapping):
    """Маски, які мають більш ніж один оригінал (регістр не рахується)."""
    owners = {}
    for entries in mapping["mappings"].values():
        for original, info in entries.items():
            owners.setdefault(str(info["masked_as"]).lower(), set()).add(str(original).lower())
    return {m: sorted(group) for m, group in owners.items() if len(group) > 1}


class TestDatesAndBrigadesKeepDifferentMasks:
    """Дата зсувається на кілька тижнів, номер бригади береться з 1–160: дві
    дати одного місяця чи дві бригади легко діставали одну маску (до 3.2.3 —
    у третині документів із вісьмома датами одного місяця). Розрізняв їх лише
    номер входження, тож після перестановки рядків unmask міняв їх місцями."""

    def test_dates_of_one_month(self):
        rng = random.Random(5)
        for _ in range(60):
            days = rng.sample(range(1, 29), 8)
            text = "".join(f"Наказ від {d:02d}.03.2024 про відпустку.\n" for d in days)
            _, mapping = _rt(text)
            assert len(mapping["mappings"]["date"]) == 8
            assert not _shared(mapping), (text, _shared(mapping))

    def test_text_dates(self):
        months = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня"]
        rng = random.Random(6)
        for _ in range(60):
            day = rng.randint(1, 28)
            text = "".join(f"Лист від {day} {m} {y} року.\n" for m in months for y in (2022, 2023))
            _, mapping = _rt(text)
            assert len(mapping["mappings"]["date_text"]) == 16
            assert not _shared(mapping), (text, _shared(mapping))

    def test_the_two_dates_the_fuzzer_found(self):
        _, mapping = _rt('"11" липня 2021 року\nЗгідно 11 лютого 2022 року, 08.01.2028 та 08.01.2028.\n')
        assert not _shared(mapping)

    def test_brigades(self):
        rng = random.Random(3)
        for _ in range(40):
            numbers = rng.sample(range(1, 160), 12)
            text = "".join(f"Особовий склад {n} окремої механізованої бригади прибув.\n" for n in numbers)
            _, mapping = _rt(text)
            assert len(mapping["mappings"]["brigade_number"]) == 12
            assert not _shared(mapping), (text, _shared(mapping))

    def test_lines_moved_in_the_masked_text(self):
        # Те, заради чого маски різні: рядки замаскованого тексту переставлено
        days = [3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 23, 25]
        lines = [f"Наказ від {d:02d}.03.2024 № {d} по {d + 30} окремій механізованій бригаді." for d in days]
        masked, mapping = mask("\n".join(lines) + "\n")
        moved = masked.rstrip("\n").split("\n")[::-1]
        restored = unmask_text_v2("\n".join(moved) + "\n", mapping, check_mapping_version(mapping))[0]
        assert restored == "\n".join(lines[::-1]) + "\n"

    def test_one_date_keeps_one_mask(self):
        masked, mapping = _rt("Наказ від 07.03.2024.\nДив. наказ від 07.03.2024 і лист від 7 березня 2024 року.\n")
        assert len(mapping["mappings"]["date"]) == 1
        (info,) = mapping["mappings"]["date"].values()
        assert masked.count(info["masked_as"]) == 2


class TestLayoutFuzzer:
    """Сам фуззер: на його документах рушій нічого не лишає і все повертає."""

    def test_nothing_found(self):
        fuzz = pytest.importorskip("fuzz.layout")
        printed = []
        kinds = fuzz.run(120, 1, out=printed.append)
        assert not (set(kinds) - {"coincidence"}), "\n".join(printed)

    def test_documents_have_what_the_fuzzer_is_about(self):
        fuzz = pytest.importorskip("fuzz.layout")
        rng = random.Random(3)
        text = "".join(fuzz.document(rng) for _ in range(40))
        assert re.search(r"\d[А-ЯІЇЄҐ][а-яіїєґ']+[\t|\u00a0 ]{1,3}[А-ЯІЇЄҐ]", text)   # ПІБ упритул після числа
        assert "\t" in text and "|" in text and "\u00a0" in text
        assert re.search(r"№ ?\d+[/-]?(?:ДСК|ОС|ВИХ|НОКР) [А-ЯІЇЄҐ]", text)             # індекс перед словом з великої
