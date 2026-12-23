#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Знахідки сьомого пошуку помилок (після 3.2.1). Наявні фуззери проходили, тож
шукали нові: `python -m fuzz files | edits | morph`.

  files — файли й командний рядок:
    - `--re-mask N`: прохід ланцюга губив позначку «instance_case», і маска,
      що стоїть у тексті і звичайним регістром, і капсом, не відновлювалась;
  edits — замаскований текст редагували перед розмаскуванням:
    - повторене входження маски (понад записані в mapping) лишалось маскою;
    - два різні значення з однією маскою (два звання, два відмінки імені,
      двоє ініціалів, два номери) після перестановки рядків мінялись місцями;
  morph — ширший словник прізвищ, імен і по батькові:
    - «Маргарити», «Микити», «Ренати» бралися за інфінітив, «Пахому» — за
      прикметник, «Серафимо», «Іполите» — за дієслово: ПІБ лишався відкритим;
      ім'я «Ян» було закоротким;
    - «Іван Петренко»: ім'я діставало маску прізвища, а прізвище — імені;
    - «ЮХИМ» і «Юхима» діставали різні імена-маски;
    - маскою могло стати інше написання того самого імені («Сергей» → «Сергій»);
    - форми одного прізвища діставали різні основи: Вовк / Вовка, Сорока /
      Сороці, Гай / Гая, Кравець / Кравця, Сало / Сала, Дорошенко-Ґудзь /
      Дорошенку-Ґудзю.
"""
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from datamasking.masking import cli as mask_cli  # noqa: E402
from datamasking.masking import surname as S  # noqa: E402
from datamasking.masking.context import analyze_number_sign_context, assign_pib_roles, parse_hybrid_line  # noqa: E402
from datamasking.masking.engine import mask_text_context_aware  # noqa: E402
from datamasking.masking.language import is_short_known_name, looks_like_name  # noqa: E402
from datamasking.masking.mask_personal import _merges_cases, _variant_of  # noqa: E402
from datamasking.unmasking import cli as unmask_cli  # noqa: E402
from datamasking.unmasking.engine import _counts_any_case, unmask_chain, unmask_text_v2  # noqa: E402
from datamasking.unmasking.helpers import check_mapping_version, instance_original  # noqa: E402
from tests.test_initials import mask  # noqa: E402

try:
    from datamasking.extras.re_mask import MappingChain, make_empty_masking_dict
except ImportError:      # pragma: no cover
    MappingChain = None  # type: ignore[assignment,misc]


def _unmask_text(masked, mapping):
    return unmask_text_v2(masked, mapping, check_mapping_version(mapping))[0]


def _rt(text):
    masked, mapping = mask(text)
    restored = _unmask_text(masked, mapping)
    assert restored == text, (masked, restored)
    return masked, mapping


def _gone(masked, *words):
    for word in words:
        assert word.lower() not in masked.lower(), (word, masked)


def _masks(mapping, category):
    return {original: info["masked_as"] for original, info in mapping["mappings"][category].items()}


def _shared(mapping):
    """Маски, які мають більш ніж один оригінал (регістр не рахується)."""
    owners = {}
    for entries in mapping["mappings"].values():
        for original, info in entries.items():
            owners.setdefault(str(info["masked_as"]).lower(), set()).add(str(original).lower())
    return {m: sorted(o) for m, o in owners.items() if len(o) > 1}


def _one_stem(masks):
    """Маски відрізняються лише закінченням — у кожній частині подвійного прізвища."""
    parts = [m.lower().split("-") for m in masks]
    assert len({len(p) for p in parts}) == 1, masks
    for column in zip(*parts):
        shortest = min(column, key=len)
        common = next((i for i, ch in enumerate(shortest) if any(w[i] != ch for w in column)), len(shortest))
        if common < max(2, len(shortest) - 2):
            return False
    return True


# ---------------------------------------------------------------------------
# files: --re-mask
# ---------------------------------------------------------------------------

CHAIN_TEXT = ("Шевчук Ольга Андріївна прибула до частини.\n"
              "Разом з ШЕВЧУК Ольгою Андріївною перевірити склад.\n"
              "майор Гнатюк Максим Ігорович прибув до частини.\n"
              "ГНАТЮК МАКСИМ ІГОРОВИЧ, майор за контрактом, заступив на чергування.\n"
              "матросу Віталію Миколайовичу Гнатюку оголосити подяку.\n")


@pytest.mark.skipif(MappingChain is None, reason="re-mask is not available")
class TestReMaskChain:
    def _chain(self, text, passes):
        chain, current = MappingChain(), text
        for _ in range(passes):
            pass_dict, counters = make_empty_masking_dict(), {}
            current = mask_text_context_aware(current, pass_dict, counters)
            pass_dict["instance_tracking"] = counters
            chain.add_pass(pass_dict)
        return current, chain.to_dict()

    def test_pass_keeps_the_counting_rule(self):
        _masked, chain = self._chain(CHAIN_TEXT, 2)
        assert all(p["instance_case"] == "insensitive" for p in chain["passes"])
        assert [p["pass"] for p in chain["passes"]] == [1, 2]

    def test_pass_keeps_keys_it_does_not_know(self):
        chain = MappingChain()
        chain.add_pass({"version": "9.9", "mappings": {}, "future_key": {"a": 1}, "timestamp": "x"})
        entry = chain.passes[0]
        assert entry["future_key"] == {"a": 1} and entry["pass"] == 1 and "timestamp" not in entry
        assert entry["instance_tracking"] == {} and entry["statistics"] == {}

    @pytest.mark.parametrize("passes", [2, 3, 4])
    def test_chain_is_restored(self, passes):
        masked, chain = self._chain(CHAIN_TEXT, passes)
        assert unmask_chain(masked, chain)[0] == CHAIN_TEXT

    @pytest.mark.parametrize("passes", [2, 3])
    def test_chain_written_by_3_2_1_is_restored(self, passes):
        # 3.2.0–3.2.1 рахували входження без урахування регістру, але позначки в прохід не писали
        masked, chain = self._chain(CHAIN_TEXT, passes)
        for entry in chain["passes"]:
            del entry["instance_case"]
            entry["version"] = "3.2.1"
        assert unmask_chain(masked, chain)[0] == CHAIN_TEXT

    def test_counting_rule_of_a_mapping(self):
        assert _counts_any_case({"instance_case": "insensitive"})
        assert not _counts_any_case({"instance_case": "exact", "pass": 1, "version": "3.2.1"})
        assert not _counts_any_case({"version": "3.2.1"})                 # не прохід ланцюга
        assert _counts_any_case({"pass": 1, "version": "3.2.0"})
        assert _counts_any_case({"pass": 2, "version": "v4.0.1"})
        assert not _counts_any_case({"pass": 1, "version": "3.1.21"})
        assert not _counts_any_case({"pass": 1})

    def test_command_line(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "source.txt").write_bytes(CHAIN_TEXT.encode("utf-8"))
        assert mask_cli.main(["-i", "source.txt", "-o", "masked.txt", "--re-mask", "3", "--no-report",
                              "--no-local-config"]) == 0
        chain = next(tmp_path.glob("masking_chain_*.json"))
        assert unmask_cli.main(["masked.txt", "--map", str(chain), "--output", "restored.txt",
                                "--no-local-config"]) == 0
        capsys.readouterr()
        assert (tmp_path / "restored.txt").read_bytes() == CHAIN_TEXT.encode("utf-8")


# ---------------------------------------------------------------------------
# edits: the masked text was edited
# ---------------------------------------------------------------------------

class TestOccurrencesBeyondTheRecordedOnes:
    def test_one_original(self):
        assert instance_original({1: "Петренко", 2: "Петренко"}, 3) == "Петренко"
        assert instance_original({1: "Петренко", 2: "ПЕТРЕНКО"}, 7) == "Петренко"     # регістр — з тексту
        assert instance_original({2: "Іван"}, 1) == "Іван"

    def test_two_originals_cannot_be_told_apart(self):
        assert instance_original({1: "Іван", 2: "Олег"}, 3) is None
        assert instance_original({1: "Іван", 2: "Олег"}, 2) == "Олег"
        assert instance_original({}, 1) is None

    @pytest.mark.parametrize("text", [
        "майор Петренко Іван Петрович прибув, ІПН 1234567890.\nНаказ № 12 від 01.02.2024\n",
        "Коваль І.П. — підпис\nв/ч А1234, військовий квиток АА 123456\n",
        "«05» березня 2024 року, 72 окремої механізованої бригади\n№БР-12/5-К\n",
    ])
    def test_repeated_lines_are_restored(self, text):
        masked, mapping = _rt(text)
        lines, masked_lines = text.split("\n"), masked.split("\n")
        order = [0, 1, 0, 0, 1, 1, 0]
        edited = "\n".join(masked_lines[i] for i in order)
        assert _unmask_text(edited, mapping) == "\n".join(lines[i] for i in order)


DOCUMENTS = [
    # два звання, що мали одну маску
    "капітан-лейтенант Петренко Іван прибув\nмолодший лейтенант Коваль Олег прибув\nстарший лейтенант Мороз\n",
    # відмінки одного імені, що зливались у масці
    "Рапорт Коваль Людмили Іванівни.\nНадати відпустку Коваль Людмилі Іванівні.\nКоваль Людмила Іванівна прибула.\n",
    "Шановний Іване Петровичу!\nНадати відпустку Петренку Івану Петровичу\nПетренко Іван Петрович прибув\n",
    "Шановний Олександре Петровичу!\nмайору Морозу Олександру Петровичу оголосити подяку\n",
    # різні імена й по батькові на одну літеру
    "сержанту Петренку Миколі Петровичу подяку\nсержанту Ковалю Максиму Богдановичу подяку\n"
    "сержанту Морозу Мирону Петровичу подяку\nсержанту Ткачу Михайлу Борисовичу подяку\n",
    "Коваль Тетяна Петрівна\nМороз Тамара Богданівна\nШевчук Таїсія Борисівна\nБондар Тереза Павлівна\n",
    # ініціали
    "І.М. Петренко\nМ.Ю. Коваль\nІ.Ю. Мороз\nМ.І. Шевчук\nЮ.М. Бондар\nЮ.І. Ткач\n",
]


class TestOneMaskOneOriginal:
    """У межах документа різні значення мають різні маски."""

    @pytest.mark.parametrize("text", DOCUMENTS)
    def test_no_shared_masks(self, text):
        _masked, mapping = _rt(text)
        assert _shared(mapping) == {}

    @pytest.mark.parametrize("text", DOCUMENTS)
    def test_lines_in_any_order_are_restored(self, text):
        masked, mapping = _rt(text)
        lines, masked_lines = text.split("\n"), masked.split("\n")
        rng = random.Random(7)
        for _ in range(6):
            order = list(range(len(lines)))
            rng.shuffle(order)
            edited = "\n".join(masked_lines[i] for i in order)
            assert _unmask_text(edited, mapping) == "\n".join(lines[i] for i in order)

    def test_many_order_numbers(self):
        # 300 номерів із трьох цифр: без перевірки збіг масок майже певний
        numbers = random.Random(3).sample(range(100, 1000), 300)
        text = "".join(f"наказ № {n} від сьогодні\n" for n in numbers)
        _masked, mapping = _rt(text)
        masks = list(_masks(mapping, "order_number").values())
        assert len(masks) == 300 and len(set(masks)) == 300

    def test_rank_mask_is_shared_only_when_no_rank_is_free(self):
        _masked, mapping = _rt("капітан-лейтенант Петренко Іван прибув\nмолодший лейтенант Коваль Олег прибув\n")
        masks = list(_masks(mapping, "rank").values())
        assert len(masks) == 2 and len(set(masks)) == 2

    def test_cases_merge_only_if_both_stand_in_the_document(self):
        assert _merges_cases("Любов", "людмила", "female", {"людмили", "людмилі"})
        assert not _merges_cases("Любов", "людмила", "female", {"людмили", "людмилою"})
        assert _merges_cases("Ігор", "іван", "male", {"іване", "івану"})
        assert not _merges_cases("Ігор", "іван", "male", {"іван", "івана", "івану"})
        assert not _merges_cases("Лариса", "людмила", "female", {"людмили", "людмилі", "людмилою"})

    def test_usual_mask_when_the_cases_do_not_meet(self):
        # «Іван» без кличного в документі лишається з маскою на свою літеру
        _masked, mapping = _rt("Надати відпустку Петренку Івану Петровичу")
        assert _masks(mapping, "name")["Івану"].startswith("І")


# ---------------------------------------------------------------------------
# morph: names
# ---------------------------------------------------------------------------

class TestNamesThatLookLikeOtherWords:
    @pytest.mark.parametrize("word", ["Маргарити", "Микити", "Нікіти", "Ренати", "Злати", "Едити", "Аніти",
                                      "Серафимо", "Іполите", "Ян", "ЯН"])
    def test_known_name_is_a_name(self, word):
        assert looks_like_name(word)

    @pytest.mark.parametrize("word", ["Видати", "Надати", "Зарахувати", "Призначити", "Повідомляємо",
                                      "Просимо", "Надаєте", "Як", "На", "Ія", "ян"])
    def test_other_words_are_not(self, word):
        assert not looks_like_name(word)

    def test_short_name(self):
        assert is_short_known_name("Ян") and is_short_known_name("ЯН")
        assert not is_short_known_name("Як") and not is_short_known_name("ян") and not is_short_known_name("Яна")

    @pytest.mark.parametrize("text, words", [
        ("Рапорт Петренко Маргарити Іванівни про відпустку.", ["Петренко", "Маргарити", "Іванівни"]),
        ("Рапорт Коваля Микити Петровича", ["Коваля", "Микити", "Петровича"]),
        ("Надати відпустку Ренаті Коваль", ["Ренаті", "Коваль"]),
        ("сержанту Кучеру Пахому Леонідовичу оголосити подяку", ["Кучеру", "Пахому", "Леонідовичу"]),
        ("Рапорт сержанта Лопати Івана Петровича", ["Лопати", "Івана", "Петровича"]),
        ("Шановна Серафимо Григорівно!", ["Серафимо", "Григорівно"]),
        ("Шановний Іполите Геннадійовичу!", ["Іполите", "Геннадійовичу"]),
        ("генерал-майор Орел Ян Артемович прибув до частини.", ["Орел", " Ян ", "Артемович"]),
        ("Заєць Ян Андрійович доповів капітану роти про виконання.", ["Заєць", " Ян ", "Андрійович"]),
        ("Ян ЛИС прибув", ["Ян ", "ЛИС"]),
        ("ЯН ПЕТРЕНКО", ["ЯН", "ПЕТРЕНКО"]),
    ])
    def test_name_is_masked(self, text, words):
        masked, _mapping = _rt(text)
        _gone(" " + masked + " ", *words)

    @pytest.mark.parametrize("text", ["Як Ян прибув", "На ЯК Петренко", "Видати наказ. Надати відпустку."])
    def test_not_a_name(self, text):
        assert mask(text)[0] == text

    def test_verb_before_a_name_is_kept(self):
        masked, mapping = _rt("Видати Петренку Івану зброю")
        assert masked.startswith("Видати ") and list(_masks(mapping, "surname")) == ["Петренку"]


class TestNameAndSurnameOrder:
    @pytest.mark.parametrize("parts, order", [
        (["Іван", "Петренко"], ["name", "surname"]),
        (["Ренаті", "Коваль"], ["name", "surname"]),
        (["ЮХИМ", "ПЕТРЕНКО"], ["name", "surname"]),
        (["Ян", "Лис"], ["name", "surname"]),
        (["Петренко", "Іван"], ["surname", "name", "patronymic"]),
        (["Богдан", "Іван"], ["surname", "name", "patronymic"]),      # обидва — імена: як і раніше
        (["Коваль", "Мороз"], ["surname", "name", "patronymic"]),
    ])
    def test_roles(self, parts, order):
        assert assign_pib_roles(parts)[3] == order

    def test_one_person_one_pair_of_masks(self):
        _masked, mapping = _rt("Іван Петренко прибув. Петренко Іван вибув")
        assert list(_masks(mapping, "surname")) == ["Петренко"] and list(_masks(mapping, "name")) == ["Іван"]
        assert mapping["mappings"]["surname"]["Петренко"]["instances"] == [1, 2]

    def test_mask_of_a_name_does_not_depend_on_its_letter_case(self):
        _masked, mapping = _rt("ЮХИМ ПЕТРЕНКО прибув. Рапорт Петренка Юхима. Юхиму Петренку подяку")
        names = _masks(mapping, "name")
        assert set(names) == {"ЮХИМ", "Юхима", "Юхиму"}
        assert names["ЮХИМ"].isupper()
        assert _one_stem(list(names.values()))

    @pytest.mark.parametrize("candidate, name, variant", [
        ("Сергій", "сергей", True), ("Данило", "даниїл", True), ("Олекса", "олексій", True),
        ("Олексій", "олександр", False), ("Марина", "марія", False), ("Ігор", "іван", False),
        ("Віктор", "віталій", False), ("Ярослав", "яромир", False),
    ])
    def test_another_spelling_of_the_same_name(self, candidate, name, variant):
        assert _variant_of(candidate, name) is variant

    def test_mask_is_not_another_spelling(self):
        for text, forbidden in [("Рапорт Сергея Петренка", "Сергі"), ("Петренко Даниїл Іванович прибув", "Данил")]:
            masked, _mapping = _rt(text)
            assert forbidden not in masked


class TestNextPersonInTheSameLine:
    @pytest.mark.parametrize("text, words", [
        ("майор Коваль\tМарко КОВАЛЬ-", ["Коваль", "Марко"]),
        ("мастер-сержантом Сорокою | Іванна СОРОКА.", ["Сорок", "Іванна"]),
        ("капітан 2-го рангу Ткач Йосип|Ткачем Йосипом Леонідовичем-", ["Ткач", "Йосип", "Леонідовичем"]),
        ("генералу Скляр Данна,СКЛЯР ДАННИ САВІВНИ,", ["Скляр", "Данна", "ДАННИ", "САВІВНИ"]),
    ])
    def test_nothing_is_left_open_and_roles_are_right(self, text, words):
        masked, mapping = _rt(text)
        _gone(masked, *words)
        surnames = {s.lower() for s in _masks(mapping, "surname")}
        patronymics = set(_masks(mapping, "patronymic"))
        assert not surnames & patronymics, (surnames, patronymics)
        assert all(re.search("ович|івн|ївн", p) for p in patronymics), patronymics

    def test_window(self):
        assert parse_hybrid_line("майор Коваль Марко КОВАЛЬ")[1] == "Коваль"
        assert parse_hybrid_line("капітан Ткач Йосип Ткачем Йосипом Леонідовичем")[1] == "Ткач Йосип"


class TestInitialAfterASlash:
    def test_initials_are_not_the_index_of_the_number(self):
        text = "№БР-174/99-К/П.К. Андріївну 28.12.2027р."
        info = analyze_number_sign_context(text, re.search("№", text))
        assert info["number_part"] == "174/99-К"
        masked, mapping = _rt(text)
        assert list(_masks(mapping, "initials")) == ["П.К."]
        _gone(masked, "Андріївну")


# ---------------------------------------------------------------------------
# morph: surnames
# ---------------------------------------------------------------------------

FAMILIES = [
    ["Коваль", "Коваля", "Ковалю", "Ковалем"],
    ["Бондар", "Бондаря", "Бондарю", "Бондарем"],
    ["Мороз", "Мороза", "Морозу", "Морозом"],
    ["Ткач", "Ткача", "Ткачу", "Ткачем"],
    ["Вовк", "Вовка", "Вовку", "Вовком"],
    ["Гай", "Гая", "Гаю", "Гаєм"],
    ["Палій", "Палія", "Палію", "Палієм"],
    ["Сорока", "Сороки", "Сороці", "Сорокою"],
    ["Шульга", "Шульги", "Шульзі", "Шульгою"],
    ["Хмара", "Хмари", "Хмарі", "Хмарою"],
    ["Зозуля", "Зозулі", "Зозулею"],
    ["Сало", "Сала", "Салу", "Салом"],
    ["Кравець", "Кравця", "Кравцю", "Кравцем"],
    ["Перець", "Перця", "Перцю", "Перцем"],
    ["Заєць", "Зайця", "Зайцю", "Зайцем"],
    ["Орел", "Орла", "Орлу", "Орлом"],
    ["Садок", "Садка", "Садку", "Садком"],
    ["Кисіль", "Киселя", "Киселю", "Киселем"],
    ["Чобіт", "Чобота", "Чоботу", "Чоботом"],
    ["Дорошенко-Ґудзь", "Дорошенка-Ґудзя", "Дорошенку-Ґудзю", "Дорошенком-Ґудзем"],
    ["Нечуй-Левицький", "Нечуя-Левицького", "Нечую-Левицькому", "Нечуєм-Левицьким"],
    ["Квітка-Основ'яненко", "Квітки-Основ'яненка", "Квітці-Основ'яненку", "Квіткою-Основ'яненком"],
    # родини з таблиці закінчень — як і раніше
    ["Шевчук", "Шевчука", "Шевчуку", "Шевчуком"],
    ["Петренко", "Петренка", "Петренку", "Петренком"],
    ["Білий", "Білого", "Білому", "Білим"],
    ["Сидоров", "Сидорова", "Сидорову", "Сидоровим"],
]


def _document(forms, order):
    ranks = ["сержант", "сержанта", "сержанту", "сержантом"]
    return "".join(f"{ranks[i]} {forms[i]} — у списку\n" for i in order)


class TestFormsOfOneSurname:
    """Усі відмінки прізвища мають одну основу маски — в якому б порядку вони не стояли."""

    @pytest.mark.parametrize("forms", FAMILIES, ids=[f[0] for f in FAMILIES])
    def test_any_order(self, forms):
        orders = [list(range(len(forms))), list(reversed(range(len(forms)))),
                  [1, 0] + list(range(2, len(forms))), list(range(1, len(forms))) + [0]]
        nominative_masks = set()
        for order in orders:
            _masked, mapping = _rt(_document(forms, order))
            masks = _masks(mapping, "surname")
            assert set(masks) == set(forms)
            assert _one_stem(list(masks.values())), masks
            assert len(set(masks.values())) == len(forms), masks
            nominative_masks.add(masks[forms[0]])
        # Маска не залежить від порядку форм
        assert len(nominative_masks) == 1, nominative_masks

    @pytest.mark.parametrize("forms", [
        ["Сороки", "Сороці", "Сорокою"],
        ["Бондаря", "Бондарю", "Бондарем"],
        ["Кучера", "Кучеру", "Кучером"],
        ["Кравця", "Кравцю", "Кравцем"],
    ], ids=["Сороки", "Бондаря", "Кучера", "Кравця"])
    def test_without_the_nominative(self, forms):
        ranks = ["сержанта", "сержанту", "сержантом"]
        for order in ([0, 1, 2], [2, 1, 0], [1, 2, 0]):
            text = "".join(f"{ranks[i]} {forms[i]} — у списку\n" for i in order)
            _masked, mapping = _rt(text)
            assert _one_stem(list(_masks(mapping, "surname").values())), _masks(mapping, "surname")

    def test_initials_first(self):
        # Фаза ініціалів маскує прізвище раніше за основний розбір
        _masked, mapping = _rt("капітана Барабаша Б.С. — підпис\nРазом з капітаном Барабашем Болеславом "
                               "Сергійовичем.\nНадати відпустку капітану БАРАБАШУ")
        assert _one_stem(list(_masks(mapping, "surname").values())), _masks(mapping, "surname")

    def test_mask_keeps_the_first_letters_and_hides_the_surname(self):
        for forms in FAMILIES:
            _masked, mapping = _rt(_document(forms, range(len(forms))))
            for original, masked in _masks(mapping, "surname").items():
                assert masked[:2].lower() == original[:2].lower(), (original, masked)
                assert original.lower() not in masked.lower()

    @pytest.mark.parametrize("nominative, form, expected", [
        ("коваль", "ковалю", ("dat", "ю")), ("вовк", "вовка", ("gen", "а")), ("гай", "гаєм", ("ins", "єм")),
        ("сорока", "сороці", ("dat", "і")), ("сорока", "сорокою", ("ins", "ою")), ("сало", "салом", ("ins", "ом")),
        ("кравець", "кравця", ("gen", "я")), ("заєць", "зайцю", ("dat", "ю")), ("орел", "орлом", ("ins", "ом")),
        ("кисіль", "киселя", ("gen", "я")), ("чобіт", "чоботу", ("dat", "у")),
        ("гребінна", "гребінній", ("dat_adj", "ій")), ("гребінна", "гребінної", ("gen_adj", "ої")),
        ("сала", "сало", None), ("сорока", "сорок", None), ("коваль", "ковальов", None),
        # Інша друга літера: з 3.2.4 форма теж зводиться до називного
        ("кіт", "кота", ("gen", "а")), ("швець", "шевцю", ("dat", "ю")), ("котляр", "кота", None),
        ("петренко", "петров", None), ("мороз", "морозенко", None),
    ])
    def test_oblique_case(self, nominative, form, expected):
        assert S._oblique_case(nominative, form) == expected

    @pytest.mark.parametrize("mask, case, ending, soft, expected", [
        ("ковар", "gen", "я", True, "коваря"), ("ковар", "dat", "ю", True, "коварю"),
        ("вобан", "ins", "ом", True, "вобаном"), ("ткак", "ins", "ем", True, "ткаком"),
        ("гарс", "ins", "єм", False, "гарсом"), ("совдка", "dat", "і", False, "совдці"),
        ("совдка", "gen", "и", False, "совдки"), ("саруба", "ins", "ом", False, "сарубою"),
        ("крусець", "gen", "я", True, "крусеця"), ("нейко", "dat", "ю", False, "нейку"),
        ("гребута", "dat_adj", "ій", False, "гребутій"), ("бірасий", "gen", "а", True, None),
        ("гарс", "gen_adj", "ої", False, None),
    ])
    def test_inflect(self, mask, case, ending, soft, expected):
        assert S._inflect(mask, case, ending, soft) == expected

    def test_genitive_is_not_taken_for_a_nominative(self):
        S.set_document_surnames(["Бондарем", "Бондарю", "Бондаря"])
        try:
            assert S._nominative_of("бондарю") is None        # «бондаря» — не називний: є «бондарем»
        finally:
            S.set_document_surnames(())
        S.set_document_surnames(["Гмиря", "Гмирю", "Гмирею"])
        try:
            assert S._nominative_of("гмирю") == ("гмиря", "acc", "ю")
        finally:
            S.set_document_surnames(())
        S.set_document_surnames(["Сала", "Сало", "Салу"])
        try:
            assert S._nominative_of("салу") == ("сало", "dat", "у")
        finally:
            S.set_document_surnames(())

    def test_state_is_cleared_after_a_document(self):
        _rt(_document(FAMILIES[0], range(4)))
        assert S._document_surnames == {} and S._base_masks == {}


# ---------------------------------------------------------------------------
# a mask must not be a word that stays open
# ---------------------------------------------------------------------------

QUOTED_RANKS = '- A rank in quotes lost the spaces inside the quotes (`«сержант »`).\n  (`cтарший лейтенант` with a Latin `c`): only `лейтенант` was taken for the\n  `Шановний Віталію\\nРомановичу!`, the rank in `старшого сержанта\\nПетренка …`.\n- A naval rank after `*` or `/` (`*старший матрос Кравченко …*`) was masked\n  without its first word, and the result (`*старший моряк`) was not restored.\n  so. A feminine form that happens to be in the input (`сержантці`) is still'


class TestMaskIsNotAnOpenWord:
    """Слово, що лишається в документі відкритим, не стає маскою — і тоді,
    коли одразу за ним лапка, «`» чи дефіс."""

    @pytest.mark.parametrize("text", [
        "Ігор Петренко прибув. слово `іван` лишається",
        "слово `іван` лишається. Ігор Петренко прибув",
        "Ігор Петренко прибув. слово іван- лишається, і 'іван'",
        "слово іван-петро. Ігор Петренко прибув",
        "слово `1234567891` і ІПН 1234567890",
        "Олег Лисенко\tКоваль П.П.\n(`Коваль`/`Коваля`/`Ковалем` → `Ковар`/`Коваря`/`Коварем`)",
        "сержант Коваль прибув\nу тексті є 'Ковар' і ‘Ковар’",
    ])
    def test_round_trip(self, text):
        masked, mapping = _rt(text)
        open_words = {"іван", "ковар", "1234567891"}
        masks = {str(info["masked_as"]).lower() for cat in mapping["mappings"].values() for info in cat.values()}
        assert not masks & open_words, masks

    def test_rank_in_quotes_does_not_share_a_mask(self):
        # Звання в лапках маскується після основного проходу: зі спільною
        # маскою номери входжень ішли б не за порядком тексту
        _masked, mapping = _rt(QUOTED_RANKS)
        assert _shared(mapping) == {}

    @pytest.mark.parametrize("text", [
        "Сержанту  СТАРШИЙ", "Сержанту СТАРШИЙ прибув", "сержанту Старший прибув",
        "Сержант Головний Іван прибув. Рапорт Головного Івана",
    ])
    def test_word_of_a_rank_mask_is_not_a_known_surname(self, text):
        # Прізвище «Старший» відоме; «Старшому» в масці звання «Старшому сержанту» — не воно
        masked, mapping = _rt(text)
        assert len(_masks(mapping, "rank")) == 1

    def test_first_word_of_a_rank_is_not_a_surname_with_an_initial(self):
        _masked, mapping = _rt("Н.СТАРШОГО ЛЕЙТЕНАНТА Ґудзь")
        assert list(_masks(mapping, "surname")) == ["Ґудзь"]
        assert mask("Н. Старший прибув")[0] == "Н. Старший прибув"


class TestRepositoryDocuments:
    """Тексти самого репозиторію відновлюються точно. У CHANGELOG — приклади
    всього, що колись ламалось: до 3.2.2 він сам не відновлювався."""

    @pytest.mark.parametrize("name", ["CHANGELOG.md", "docs/README.md", "docs/README_UK.md",
                                      "input_example.txt", "input_example.2.txt"])
    def test_round_trip(self, name):
        path = ROOT / name
        if not path.exists():
            pytest.skip(f"{name} is not in this copy")
        text = path.read_text(encoding="utf-8")
        masked, mapping = mask(text)
        restored = _unmask_text(masked, mapping)
        if restored != text:
            pairs = [(a, b) for a, b in zip(text.split("\n"), restored.split("\n")) if a != b]
            pytest.fail(f"{name}: {len(pairs)} line(s) are not restored, first: {pairs[0]!r}")


class TestWindowsConsoleSetup:
    """На Windows команди перевідкривають консоль у UTF-8. Потік, який
    підставила програма-господар (StringIO без кодування й буфера), лишається
    як є: до 3.2.2 команда на ньому падала ще до розбору аргументів."""

    def test_replaced_streams_are_left_alone(self, monkeypatch):
        import io
        from datamasking import _textio
        out, err = io.StringIO(), io.StringIO()
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(sys, "stdout", out)
        monkeypatch.setattr(sys, "stderr", err)
        _textio.utf8_console()
        assert sys.stdout is out and sys.stderr is err
        monkeypatch.setattr(sys, "stdout", None)        # pythonw: потоків немає зовсім
        _textio.utf8_console()
        assert sys.stdout is None

    def test_console_in_another_encoding_is_reopened(self, monkeypatch):
        import io
        from datamasking import _textio
        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1251")
        utf8 = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(sys, "stdout", console)
        monkeypatch.setattr(sys, "stderr", utf8)
        _textio.utf8_console()
        assert sys.stdout is not console and sys.stdout.encoding.lower().replace("-", "") == "utf8"
        assert sys.stderr is utf8
        print("✅ Петренко", file=sys.stdout)
        sys.stdout.flush()
        assert raw.getvalue().decode("utf-8").startswith("✅ Петренко")

    def test_other_systems_are_not_touched(self, monkeypatch):
        import io
        from datamasking import _textio
        console = io.TextIOWrapper(io.BytesIO(), encoding="cp1251")
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr(sys, "stdout", console)
        _textio.utf8_console()
        assert sys.stdout is console
