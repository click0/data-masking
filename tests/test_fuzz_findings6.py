#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Знахідки шостого пошуку помилок (після 3.2.1), фуззери — `python -m fuzz`.

  - «№430Петру Сергійовичу»: ім'я впритул до номера входило в номер, далі
    маскувалось як ім'я, і unmask не знаходив маску номера;
  - звання, перше слово якого приклеєне до сусіднього («2047/старший матрос»,
    «М.О.—старшим матросом»), маскувалось без цього слова, і unmask його не
    відновлював; так само — звання, слова якого стоять у різних клітинках
    («капітану 2-го|рангу»), і звання в кінці рядка перед іншим званням;
  - слово звання з кількох слів бралось у ПІБ («Морозу Головному
    майстер-сержанту»);
  - після звання з одним прізвищем наступне повне ПІБ розбиралось зі зсувом
    («старший матрос Хмара, Мельник Сергій Іванович»): по батькові лишалось
    відкритим;
  - «Ім'я ПРІЗВИЩЕ» в лапках і в рядках «Згідно…», «Відповідно…», «На
    підставі…» лишалось відкритим (ім'я — завжди, прізвище — якщо більше
    ніде не траплялось);
  - слово з великої в назві бригади («5 Бригади») маскувалось як прізвище,
    і номер бригади не відновлювався;
  - unmask знаходив маску всередині слова з апострофом («Любов'ю»);
  - звання «капітан 1 рангу» (без «-го», як у законі) лишалось відкритим.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from datamasking.masking.context import (  # noqa: E402
    analyze_number_sign_context, looks_like_pib_line, parse_hybrid_line, separate_glued,
)
from datamasking.masking.engine import _widen_rank  # noqa: E402
from datamasking.masking.language import looks_like_name  # noqa: E402
from datamasking.unmasking.engine import unmask_text_v2  # noqa: E402
from datamasking.unmasking.helpers import check_mapping_version  # noqa: E402
from tests.test_initials import mask  # noqa: E402


def _rt(text):
    masked, mapping = mask(text)
    restored, _ = unmask_text_v2(masked, mapping, check_mapping_version(mapping))
    assert restored == text, (masked, restored)
    return masked, mapping


def _unmask(masked, mappings):
    mapping = {"version": "3.2.2", "instance_case": "insensitive", "mappings": mappings}
    return unmask_text_v2(masked, mapping, check_mapping_version(mapping))[0]


def _gone(masked, *words):
    for word in words:
        assert word.lower() not in masked.lower(), (word, masked)


def _number(text):
    import re
    return analyze_number_sign_context(text, re.search("№", text))


class TestNameGluedToNumber:
    """Літерний індекс номера — лише великими або лише малими літерами."""

    @pytest.mark.parametrize("text, number", [
        ("№430Петру Сергійовичу", "430"),
        ("№718Петра Сергійовича", "718"),
        ("наказ № 15Іванову Петру", "15"),
        ("№ 12/Петру Сергійовичу", "12"),
    ])
    def test_name_is_not_an_index(self, text, number):
        assert _number(text)["number_part"] == number
        masked, mapping = _rt(text)
        assert number in mapping["mappings"]["order_number"]
        _gone(masked, "Сергійович", "Петру ", "Петра ")

    @pytest.mark.parametrize("text, number", [
        ("№ 12/ОКП від 01.02.2024", "12/ОКП"),
        ("№123дск", "123дск"),
        ("№ 45-ОС", "45-ОС"),
        ("№ 45ос", "45ос"),
        ("№ 7-к", "7-к"),
        ("№ 957/ШТАБ", "957/ШТАБ"),
    ])
    def test_index_is_still_part_of_the_number(self, text, number):
        assert _number(text)["number_part"] == number
        _rt(text)

    @pytest.mark.parametrize("text, number", [
        ("№БР-7/5-К", "7/5-К"),
        ("№БР7-К/Ярославу Поліщук", "7-К"),
        ("№бр-12/Петру", "12"),
        ("№БР57-К/І.Литвина", "57-К"),
        ("№БР908-К/Б. Василівну", "908-К"),
        ("№БР-12/К. Наказую", "12"),
        ("№БР-12-К. Наказую", "12-К"),
    ])
    def test_br_number(self, text, number):
        assert _number(text)["number_part"] == number
        _rt(text)

    @pytest.mark.parametrize("text, words", [
        ("№БР7-К/Ярославу Поліщук", ["Ярославу", "Поліщук"]),
        ("№БР57-К/І.Литвина", ["Литвина"]),
        ("№БР908-К/Б. Василівну", ["Василівну"]),
        ("наказ № 12/Петренку Івану Петровичу", ["Петренку", "Івану", "Петровичу"]),
    ])
    def test_name_after_a_slash_is_masked(self, text, words):
        masked, _mapping = _rt(text)
        _gone(masked, *words)

    def test_index_after_a_slash_is_not_split(self):
        assert separate_glued("№ 957/ШТАБ Марію") == "№ 957/ШТАБ Марію"
        assert separate_glued("№ 12/дск") == "№ 12/дск"
        assert separate_glued("№ 12/Петру") == "№ 12/ Петру"


class TestRankIsTheLongestForm:
    """Звання — найдовша форма, яку на цьому місці знайде unmask."""

    @pytest.mark.parametrize("text, rank", [
        ("2047/старший моряк/Дмитрівни", "старший моряк"),
        ("старшого моряка Шевчук М.О.—старшим моряком Шевчуком-", "старший моряк"),
        ("1/СТАРШИМ МАТРОСОМ Петренком", "старший матрос"),
        ("12/головний майстер-сержант Петренко Іван", "головний майстер-сержант"),
        ("(підпис)—молодший лейтенант Коваль Олег Петрович", "молодший лейтенант"),
    ])
    def test_first_word_glued_to_its_neighbour(self, text, rank):
        _masked, mapping = _rt(text)
        assert list(mapping["mappings"]["rank"]) == [rank]

    def test_widen(self):
        line = "М.О.—старшим моряком Шевчуком"
        start = line.index("моряком")
        rank, span = _widen_rank(line, "моряком", (start, start + len("моряком"), []))
        assert rank == "старшим моряком"
        assert line[span[0]:span[1]] == "старшим моряком" and span[2] == [" "]

    @pytest.mark.parametrize("line, rank", [
        ("наш моряком Шевчуком", "моряком"),            # «наш моряк» — не звання
        ("пів-старшим моряком Шевчуком", "моряком"),    # дефіс між літерами: не початок звання
        ("старшим, моряком Шевчуком", "моряком"),       # між словами звання — лише пробіли
    ])
    def test_widen_only_to_a_real_rank(self, line, rank):
        start = line.index("моряком")
        assert _widen_rank(line, "моряком", (start, start + len("моряком"), []))[0] == rank

    @pytest.mark.parametrize("text", [
        "старший капітан Петренко Іван",
        "молодший майор Петренко Іван",
        "головний капітан Коваль Олег Петрович прибув",
        "Старший майор Петренко та старший лейтенант Коваль Олег",
    ])
    def test_mask_does_not_join_the_word_before_it(self, text):
        # «старший» + маска «лейтенант» дали б інше звання, якого в mapping немає
        _rt(text)


class TestRankNotationWithoutSuffix:
    """«капітан 1 рангу» — те саме звання, що й «капітан 1-го рангу»."""

    @pytest.mark.parametrize("text, base, written", [
        ("капітан 1 рангу Петренко Іван", "капітан 1-го рангу", "капітан 1 рангу"),
        ("КАПІТАНУ 2 РАНГУ ПЕТРЕНКУ ІВАНУ ПЕТРОВИЧУ", "капітан 2-го рангу", "КАПІТАНУ 2 РАНГУ"),
        ("згідно з рапортом капітана 3 рангу Петренка", "капітан 3-го рангу", "капітана 3 рангу"),
        ("капітана 3  рангу Коваля", "капітан 3-го рангу", "капітана 3 рангу"),
    ])
    def test_rank_is_masked_and_restored_as_written(self, text, base, written):
        masked, mapping = _rt(text)
        entry = mapping["mappings"]["rank"][base]
        assert entry["exact"] == {"1": written}
        assert not masked.lower().startswith(written.lower())
        _gone(masked, "Петренк", "Коваля")

    def test_both_notations_in_one_document(self):
        _masked, mapping = _rt("Капітан 1 рангу Петренко та капітан 1-го рангу Коваль Олег")
        entry = mapping["mappings"]["rank"]["капітан 1-го рангу"]
        assert entry["instances"] == [1, 2] and entry["exact"] == {"1": "Капітан 1 рангу"}

    @pytest.mark.parametrize("text", [
        "корабель 1 рангу «Гетьман Сагайдачний»",
        "капітан 4 рангу Петренко Іван",        # такого звання немає: маскується «капітан»
        "капітан 1 ранг Петренко Іван",
    ])
    def test_not_this_rank(self, text):
        _masked, mapping = _rt(text)
        assert not any("рангу" in key for key in mapping["mappings"]["rank"])

    def test_rank_left_open_is_not_used_as_a_mask(self):
        # Відкрите «капітан 2 рангу» unmask бачить як «капітан»: маска майора — не «капітан»
        masked, mapping = _rt("за участю капітана 2 рангу. майор Петренко Іван прибув")
        assert mapping["mappings"]["rank"]["майор"]["masked_as"] != "капітан"
        assert masked.startswith("за участю капітана 2 рангу.")


class TestRankWordsInDifferentCells:
    def test_rank_split_by_a_cell_border_is_not_masked(self):
        masked, mapping = _rt("капітану 2-го|рангу Олексійовичу")
        assert mapping["mappings"]["rank"] == {}
        assert masked.startswith("капітану 2-го|рангу ")

    @pytest.mark.parametrize("text", [
        "старший\tсержант Петренко Іван",
        "старший сержант Петренко Іван",
        "старший  сержант Петренко Іван",
    ])
    def test_rank_with_other_white_space_is_masked(self, text):
        masked, mapping = _rt(text)
        assert list(mapping["mappings"]["rank"]) == ["старший сержант"]
        _gone(masked, "Петренко")


class TestRankAtTheEndOfALine:
    def test_second_rank_is_not_a_surname(self):
        assert parse_hybrid_line("капітана 3-го рангу СТАРШОГО ЛЕЙТЕНАНТА") == (None, None, None)
        masked, mapping = _rt("капітана 3-го рангу СТАРШОГО ЛЕЙТЕНАНТА\nкапітаном Ковалю")
        assert "СТАРШОГО ЛЕЙТЕНАНТА" in masked
        assert list(mapping["mappings"]["surname"]) == ["Ковалю"]

    @pytest.mark.parametrize("text", [
        "Петренко Іван Петрович, майор",
        "прибув майор\nПетренко Іван Петрович",
        "Коваль Олег — старший сержант",
    ])
    def test_name_next_to_a_rank_at_the_end(self, text):
        masked, _mapping = _rt(text)
        _gone(masked, "Петренко", "Коваль")


class TestOneServicePhrase:
    def test_second_service_phrase_is_kept(self):
        masked, _mapping = _rt("ПІДПОЛКОВНИКУ МЕДИЧНОЇ СЛУЖБИ ЮСТИЦІЇ Мар'яну")
        assert "МЕДИЧНОЇ СЛУЖБИ" in masked

    @pytest.mark.parametrize("text, kept", [
        ("майор медичної служби запасу Петренко Іван", "медичної служби запасу"),
        ("капітан юстиції у відставці Коваль Олег", "юстиції у відставці"),
        ("підполковник медичної служби Коваль", "медичної служби"),
    ])
    def test_service_and_status(self, text, kept):
        masked, _mapping = _rt(text)
        assert kept in masked
        _gone(masked, "Петренко", "Коваль")


class TestRankWordsAreNotNameWords:
    @pytest.mark.parametrize("text, kept", [
        ("Івановича Морозу Головному майстер-сержанту ГОЛОВНИЙ МАЙСТЕР-СЕРЖАНТ Галині", "Головному майстер-сержанту"),
        ("Статті ГОЛОВНИМ МАЙСТЕР-СЕРЖАНТОМ головному майстер-сержанту/Руденко", "ГОЛОВНИМ МАЙСТЕР-СЕРЖАНТОМ"),
        ("Петренко Іван Старшому лейтенанту доповів", "Старшому лейтенанту"),
    ])
    def test_word_of_a_rank_stays(self, text, kept):
        masked, _mapping = _rt(text)
        assert kept in masked

    def test_one_word_rank_can_still_be_a_surname(self):
        masked, mapping = _rt("капітан Майор Іван Іванович прибув")
        assert "Майор" in mapping["mappings"]["surname"]
        _gone(masked, "Майор", "Іванович")


class TestLoneSurnameThenFullName:
    """Після звання з одним прізвищем — інша особа повним ПІБ."""

    @pytest.mark.parametrize("text, words", [
        ("старший моряк Хмара,Мельник Сергій Іванович,", ["Хмара", "Мельник", "Сергій", "Іванович"]),
        ("старший сержант ГНАТЮК | БІЛИЙ Ярослав Дмитрович.", ["ГНАТЮК", "БІЛИЙ", "Ярослав", "Дмитрович"]),
        ("моряк Коваль | Коваль Ольгою Андріївною,", ["Коваль", "Ольгою", "Андріївною"]),
        ("солдата КОВАЛЬСЬКОЇ\tКОВАЛЬСЬКОЇ Оксани Юріївни — (підпис)", ["КОВАЛЬСЬКОЇ", "Оксани", "Юріївни"]),
        ("мастер-сержанта Савчука | Савчуку Дмитру Андрійовичу!", ["Савчука", "Савчуку", "Дмитру", "Андрійовичу"]),
        ("генерал-майору Руденку\nРуденка Ярослава Сергійовича; — у відпустці",
         ["Руденку", "Руденка", "Ярослава", "Сергійовича"]),
    ])
    def test_nothing_is_left_open(self, text, words):
        masked, mapping = _rt(text)
        _gone(masked, *words)
        # Ім'я й по батькові дістались іменам, а не прізвищу
        assert not any(word in mapping["mappings"]["name"] for word in ("Мельник", "БІЛИЙ", "Коваль", "Руденка"))

    def test_roles(self):
        assert parse_hybrid_line("старший моряк Хмара Мельник Сергій Іванович") == ("старший моряк", "Хмара", None)
        # Без четвертого слова-по батькові — як і раніше, одне ПІБ
        assert parse_hybrid_line("старший моряк Хмара Іван Петрович")[1] == "Хмара Іван Петрович"
        assert parse_hybrid_line("майор Петро Іванович Петренко прибув")[1] == "Петро Іванович Петренко"

    def test_name_and_surname_in_capitals_after_a_full_name(self):
        masked, mapping = _rt("молодшого сержанта Дорошенко-Ґудзь Максим\tМаксим ДОРОШЕНКО-ҐУДЗЬ-")
        _gone(masked, "Дорошенко", "Ґудзь", "Максим")
        assert mapping["mappings"]["patronymic"] == {}


class TestNameAndSurnameInCapitals:
    """«Ім'я ПРІЗВИЩЕ» — уже повне ПІБ: слово перед ним до нього не належить."""

    @pytest.mark.parametrize("text, before", [
        ("Доповів Юлія ПЕТРЕНКО,", "Доповів"),
        ("Виконавець Олег КОВАЛЬ", "Виконавець"),
        ("Склав Іван ПЕТРЕНКО 12.03.2024", "Склав"),
    ])
    def test_word_before_is_kept(self, text, before):
        masked, mapping = _rt(text)
        assert masked.startswith(before + " ")
        assert mapping["mappings"]["patronymic"] == {}
        assert len(mapping["mappings"]["surname"]) == 1 and len(mapping["mappings"]["name"]) == 1
        _gone(masked, "ПЕТРЕНКО", "КОВАЛЬ", "Юлія", "Олег", "Іван")

    def test_full_name_with_patronymic_in_capitals_is_one_name(self):
        _masked, mapping = _rt("Петренко Іван ПЕТРОВИЧ прибув")
        assert list(mapping["mappings"]["surname"]) == ["Петренко"]
        assert list(mapping["mappings"]["patronymic"]) == ["петрович"]

    @pytest.mark.parametrize("text", [
        'Доповів "Юлія ПЕТРЕНКО",',
        "відповідальний „Галина ПЕТРЕНКО“/ — у відпустці",
        "Доповів ‘Роман ЛИТВИН’",
        "«Ярослав ПЕТРЕНКО»- (підпис)",
        "“Максим КОВАЛЬСЬКИЙ”,",
        "відповідальний «Роман ЯРОШЕНКО»:",
        "Доповів 'Петро ЛИСЕНКО';",
    ])
    def test_in_quotes(self, text):
        assert looks_like_pib_line(text)
        masked, mapping = _rt(text)
        _gone(masked, "ПЕТРЕНКО", "ЛИТВИН", "КОВАЛЬСЬКИЙ", "ЯРОШЕНКО", "ЛИСЕНКО",
              "Юлія", "Галина", "Роман", "Ярослав", "Максим", "Петро")
        assert masked.split()[0] == text.split()[0] or text[0] in "«“"
        assert mapping["mappings"]["patronymic"] == {}

    @pytest.mark.parametrize("text", [
        "нагороджений орденом «Золота Зірка»",
        "газета «Голос України» від сьогодні",
        "операція «Північний ВІТЕР» триває",
        "програма «Власний ДІМ» діє",
    ])
    def test_title_in_quotes_is_not_a_name(self, text):
        assert mask(text)[0] == text


class TestLinesStartingWithAccordingTo:
    """«Згідно…», «Відповідно…», «На підставі…» з відомим іменем — це особа."""

    @pytest.mark.parametrize("text, words", [
        ("згідно з рапортом **Любов ЗІНЧЕНКО**,", ["Любов", "ЗІНЧЕНКО"]),
        ("згідно з рапортом «Олена СИДОРОВА»…", ["Олена", "СИДОРОВА"]),
        ("згідно з рапортом [Андрій САВЧУК]…", ["Андрій", "САВЧУК"]),
        ("Згідно з рапортом Петренка Івана про відпустку", ["Петренка", "Івана"]),
        ("Відповідно до рапорту Коваль Тетяни надати відпустку", ["Коваль", "Тетяни"]),
        ("На підставі заяви Олега Петренка від сьогодні", ["Олега", "Петренка"]),
        ("Згідно з поясненням Іван Петренко був відсутній", ["Іван", "Петренко"]),
    ])
    def test_person_is_masked(self, text, words):
        assert looks_like_pib_line(text)
        masked, _mapping = _rt(text)
        _gone(masked, *words)

    @pytest.mark.parametrize("text", [
        "Згідно з Указом Президента України про мобілізацію",
        "Відповідно до Статуту внутрішньої служби Збройних Сил України",
        "На підставі Положення про проходження військової служби",
        "Згідно з Постановою Кабінету Міністрів України",
        "Відповідно до вимог Міністерства Оборони України",
        "Згідно з планом. Іван прибув",
    ])
    def test_legal_preamble_is_not_touched(self, text):
        assert not looks_like_pib_line(text)
        assert mask(text)[0] == text


class TestDashAfterPunctuation:
    def test_glue(self):
        assert separate_glued("Мороз Д.Д.—Дмитро МОРОЗ") == "Мороз Д.Д.— Дмитро МОРОЗ"
        assert separate_glued("(Петренко Іван)–Коваль Олег") == "(Петренко Іван)– Коваль Олег"
        assert separate_glued("2020–2021 рр.") == "2020–2021 рр."

    @pytest.mark.parametrize("text, words", [
        ("генерал-майора Мороз Д.Д.—Дмитро МОРОЗ — (підпис)", ["Дмитро", "Мороз"]),
        ("(Петренко Іван)—Коваль Олег Петрович", ["Петренко", "Іван", "Коваль", "Олег", "Петрович"]),
    ])
    def test_name_after_the_dash(self, text, words):
        masked, _mapping = _rt(text)
        _gone(masked, *words)


class TestBrigadeWordWithACapitalLetter:
    @pytest.mark.parametrize("text, kept", [
        ("у складі 5 Бригади Василю Петровичу", "Бригади"),
        ("2\n\nБРИГАДИ ВАСИЛЬОВИЧУ", "БРИГАДИ"),
        ("1999 Бригади ДОРОШЕНКУ", "Бригади"),
        ("72 Окремої Механізованої Бригади Петренко Іван Петрович", "Окремої Механізованої Бригади"),
    ])
    def test_brigade_number_is_restored(self, text, kept):
        masked, mapping = _rt(text)
        assert kept in masked
        assert len(mapping["mappings"]["brigade_number"]) == 1
        assert not any("ригад" in key.lower() for cat in ("surname", "name", "patronymic")
                       for key in mapping["mappings"][cat])

    def test_name_after_the_brigade_is_masked(self):
        masked, _mapping = _rt("у складі 5 Бригади Василю Петровичу")
        _gone(masked, "Василю", "Петровичу")
        masked, _mapping = _rt("12 бригади Петренку Івану")
        _gone(masked, "Петренку", "Івану")
        assert "___" not in masked


class TestNumberWithIndexLeftOpen:
    """Маска номера з літерами не збігається з таким самим відкритим числом."""

    @pytest.mark.parametrize("text", [
        "3-го №4-го",
        "капітану 3-го рангу, наказ № 4-го",
        "81-ОС та № 12-ОС",
        "див. 06/ОКП, а також наказ № 12/ОКП",
    ])
    def test_round_trip(self, text):
        masked, mapping = _rt(text)
        open_part = text.split("№")[0]
        assert masked.startswith(open_part)
        masks = [info["masked_as"] for cat in mapping["mappings"].values() for info in cat.values()]
        # Маска БР-номера містить «№»: відкрите «06/ОКП» без знака з нею не збігається
        assert masks and all(m.lower() not in open_part.lower() for m in masks)


class TestUnmaskWordWithAnApostrophe:
    def test_mask_inside_a_word_is_not_restored(self):
        mappings = {"name": {"Литвина": {"masked_as": "Любов", "instances": [1]}}}
        assert _unmask("Любов'ю та Любов прибула", mappings) == "Любов'ю та Литвина прибула"
        assert _unmask("з Любов’ю, Любов", mappings) == "з Любов’ю, Литвина"
        assert _unmask("д'Любов і Любов", mappings) == "д'Любов і Литвина"

    def test_quotes_around_a_mask_are_not_part_of_a_word(self):
        mappings = {"surname": {"Петренко": {"masked_as": "Пебоженко", "instances": [1, 2]}}}
        assert _unmask("'Пебоженко' і ‘Пебоженко’", mappings) == "'Петренко' і ‘Петренко’"

    def test_mask_with_its_own_apostrophe(self):
        mappings = {"surname": {"О'Коннор": {"masked_as": "О'Кегус", "instances": [1]}}}
        assert _unmask("майор О'Кегус прибув", mappings) == "майор О'Коннор прибув"

    def test_rank_inside_a_word(self):
        mappings = {"rank": {"майор": {"masked_as": "капітан", "instances": [1]}}}
        assert _unmask("капітан'ю і капітан Пебоженко", mappings) == "капітан'ю і майор Пебоженко"

    def test_document(self):
        text = "Максима: Любов'ю (Петренку Івану Петровичу)\nЛитвина Любов Іванівна прибула"
        _rt(text)


class TestInitialsAndApostrophe:
    def test_surname_is_not_cut_at_an_apostrophe(self):
        text = "Ю.Мар'яниВасильович"
        assert mask(text)[0] == text

    @pytest.mark.parametrize("text, surname", [
        ("Ю. Мар'яненко прибув", "Мар'яненко"),
        ("І.П. Пилип'юк", "Пилип'юк"),
        ("Пилип'юк І.П.", "Пилип'юк"),
    ])
    def test_surname_with_an_apostrophe(self, text, surname):
        _masked, mapping = _rt(text)
        assert list(mapping["mappings"]["surname"]) == [surname]


class TestRankWordAfterUnrecognisedRank:
    def test_word_of_a_rank_is_not_a_surname(self):
        # «р.КАПІТАНОМ» — одне слово, звання цілим не розпізнано
        assert not looks_like_name("РАНГУ") and not looks_like_name("Рангу")
        masked, mapping = _rt("р.КАПІТАНОМ 1-ГО РАНГУ Зінченка\nмайором Сидоровою")
        assert masked.startswith("р.КАПІТАНОМ 1-ГО РАНГУ Зінченка\n")
        assert list(mapping["mappings"]["surname"]) == ["Сидоровою"]


class TestClosingFormula:
    def test_word_before_initials_is_not_a_surname(self):
        assert not looks_like_name("ПОВАГОЮ") and not looks_like_name("Повагою")
        masked, mapping = _rt("З ПОВАГОЮ М.І. БОНДАР Генерал")
        assert masked.startswith("З ПОВАГОЮ ")
        assert list(mapping["mappings"]["surname"]) == ["БОНДАР"]

    @pytest.mark.parametrize("text", [
        "З повагою\nМ.І. БОНДАР",
        "З повагою М.І. Бондар",
        "З повагою,\nкомандир частини М.І. Бондар",
    ])
    def test_signature_after_the_formula(self, text):
        masked, _mapping = _rt(text)
        _gone(masked, "Бондар")
        assert "повагою" in masked
