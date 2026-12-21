#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fuzz/ — фуззери рушія (python -m fuzz). Тут — не пошук помилок, а перевірка
самих фуззерів: вони запускаються, той самий seed дає ті самі документи,
мінімізатор і звіт працюють. Заодно на кількох документах кожного генератора
рушій не має падати, зависати чи давати різні маски.
"""
import json
import random
import signal
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "fuzz" / "__main__.py").exists():
    # Розпакований sdist (CI-джоба package) не містить fuzz/ — і не має
    pytest.skip("the fuzzers are not part of the sdist", allow_module_level=True)
sys.path.insert(0, str(ROOT))

from fuzz import broken, common, edits, files, flags, glue, layout, morph, numbers, people, soup, tools  # noqa: E402
from fuzz.__main__ import DEFAULT_SIZES, main  # noqa: E402

# Скільки документів у цьому тесті: щоб увесь файл ішов кілька секунд
SIZES = {"people": 25, "numbers": 25, "glue": 25, "soup": 40, "dense": 1, "mutate": 20, "flags": 20,
         "morph": 25, "edits": 30, "files": 12, "broken": 25, "layout": 30}
# Чого рушій не має робити на жодному вході
NEVER = ("exception", "recursion", "timeout", "nondet", "crash", "traceback")


def _run(name, n, seed, out):
    if name in soup.GENERATORS:
        return soup.run(name, n, seed, out=out)
    modules = {"people": people, "numbers": numbers, "glue": glue, "flags": flags,
               "morph": morph, "edits": edits, "files": files, "broken": broken, "layout": layout}
    return modules[name].run(n, seed, out=out)


class TestFuzzersRun:
    def test_every_command_has_a_size_here(self):
        assert set(SIZES) == set(DEFAULT_SIZES)

    @pytest.mark.parametrize("name", sorted(SIZES))
    def test_runs_and_the_engine_survives(self, name):
        printed = []
        kinds = _run(name, SIZES[name], 1, printed.append)
        assert isinstance(kinds, Counter)
        broken = [kind for kind in kinds if kind.startswith(NEVER)]
        assert not broken, "\n".join(printed)

    def test_flags_are_put_back(self):
        from datamasking.masking import constants
        before = {name: getattr(constants, name) for name in flags.FLAGS}
        flags.run(10, 3, out=lambda _line: None)
        assert {name: getattr(constants, name) for name in flags.FLAGS} == before

    def test_files_leave_the_process_as_it_was(self, monkeypatch):
        # Командні рядки міняють перемикачі й каталог; після фуззера — як до нього
        import os
        from datamasking.masking import constants
        monkeypatch.setenv("DATA_MASKING_PASSWORD", "kept")
        before = {name: getattr(constants, name) for name in dir(constants) if name.isupper()}
        cwd = os.getcwd()
        files.run(8, 2, out=lambda _line: None)
        assert os.getcwd() == cwd and os.environ["DATA_MASKING_PASSWORD"] == "kept"
        assert {name: getattr(constants, name) for name in dir(constants) if name.isupper()} == before


class TestGenerators:
    @pytest.mark.parametrize("make", [
        lambda rng: common.make_doc(rng)[0],
        lambda rng: numbers.make_doc(rng)[0],
        lambda rng: glue.make_line(rng, [common.person(rng) for _ in range(3)])[0],
        soup.soup, soup.dense, soup.mutate,
        morph.document, edits.make_doc, files.document, broken.document, layout.document,
    ], ids=["people", "numbers", "glue", "soup", "dense", "mutate", "morph", "edits", "files", "broken", "layout"])
    def test_same_seed_same_documents(self, make):
        first = [make(random.Random(11)) for _ in range(2)]
        assert first[0] == first[1]
        assert isinstance(first[0], str) and first[0]
        assert make(random.Random(12)) != first[0]

    def test_secrets_are_in_the_document(self):
        rng = random.Random(5)
        for _ in range(30):
            text, secrets, _plain, _nl = common.make_doc(rng)
            for secret in secrets:
                assert secret in text


class TestCheckAndMinimize:
    def test_good_text_passes(self):
        assert common.check("майор Петренко Іван Петрович прибув до частини.") == ""

    def test_engine_error_is_a_kind_not_a_crash(self, monkeypatch):
        def boom(_text):
            raise ValueError("x")
        monkeypatch.setattr(common, "roundtrip", boom)
        assert common.check("text") == "exception:ValueError"

    def test_not_restored_is_roundtrip(self, monkeypatch):
        monkeypatch.setattr(common, "roundtrip", lambda text: (text, {}, text + "!"))
        assert common.check("text") == "roundtrip"

    def test_minimize_keeps_only_what_fails(self, monkeypatch):
        # «Помилка» — коли в тексті є і «майор», і «№7»
        monkeypatch.setattr(common, "check",
                            lambda text, limit=20: "roundtrip" if "майор" in text and "№7" in text else "")
        small = common.minimize("Наказ №7 від 01.02.2024: майор Петренко Іван Петрович прибув до частини.", "roundtrip")
        assert "майор" in small and "№7" in small
        assert len(small) <= len("№7майор") + 2

    @pytest.mark.skipif(not hasattr(signal, "SIGALRM"), reason="no SIGALRM on this platform")
    def test_time_limit(self):
        with pytest.raises(common.Timeout):
            with common.time_limit(1):
                while True:
                    pass
        # Обробник сигналу повернуто
        with common.time_limit(5):
            pass


class TestReport:
    def test_counts_everything_prints_up_to_cap(self):
        printed = []
        report = common.Report(cap=2, out=printed.append)
        calls = []
        for i in range(5):
            report.add("leak", lambda i=i: calls.append(i) or f"leak {i}")
        report.add("coincidence")
        assert report.kinds == Counter(leak=5, coincidence=1)
        assert printed == ["leak 0", "leak 1"]
        assert calls == [0, 1], "a message must not be built when it is not printed"
        assert report.lines() == ["coincidence: 1", "leak: 5"]


class TestTools:
    def test_show(self):
        printed = []
        assert tools.show("майор Петренко", printed.append) is True
        assert printed[0] == "O 'майор Петренко'"
        assert any("surname: 'Петренко'" in line for line in printed)
        assert "Петренко" not in printed[1]

    def test_corpus_documents(self):
        documents = tools.corpus_documents(generated=6)
        names = [name for name, _text in documents]
        assert len(names) == len(set(names))
        assert "input_example.txt" in names and "people0" in names and "numbers0" in names
        assert documents == tools.corpus_documents(generated=6)

    def test_corpus_diff(self, tmp_path):
        old = {"a": ["майор Петренко", "капітан Пебоженко", True], "b": ["x", "x", True]}
        new = {"a": ["майор Петренко", "капітан Певоженко", True], "b": ["x", "x", True]}
        (tmp_path / "old.json").write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
        (tmp_path / "new.json").write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
        printed = []
        assert tools.corpus_diff(str(tmp_path / "old.json"), str(tmp_path / "old.json"), out=printed.append) == 0
        assert tools.corpus_diff(str(tmp_path / "old.json"), str(tmp_path / "new.json"), out=printed.append) == 1
        assert any("Пебоженко" in line and "Певоженко" in line for line in printed)

    def test_bench(self):
        best = tools.bench(lines=30, people=5, repeat=1, out=lambda _line: None)
        assert set(best) == {"mask", "unmask"} and all(value > 0 for value in best.values())


class TestCommandLine:
    def test_one_fuzzer(self, capsys):
        assert main(["glue", "-n", "3", "--seed", "2"]) == 0
        assert "=== summary ===" in capsys.readouterr().out

    def test_all_scaled_down(self, capsys):
        assert main(["all", "--scale", "0.001"]) == 0
        out = capsys.readouterr().out
        for name in DEFAULT_SIZES:
            assert f"=== {name}: 1 documents" in out

    @pytest.mark.parametrize("name", sorted(SIZES))
    def test_dump_prints_the_document_of_a_finding(self, name, capsys):
        assert main([name, "--seed", "4", "--dump", "2"]) == 0
        first = capsys.readouterr().out
        assert first.strip()
        assert main([name, "--seed", "4", "--dump", "2"]) == 0
        assert capsys.readouterr().out == first
        assert "=== summary ===" not in first

    def test_dump_is_the_document_the_fuzzer_checks(self, capsys):
        # Документ №2 із --dump — той самий, що третій документ генератора
        rng = random.Random(4)
        expected = [glue.make_doc(rng)[0] for _ in range(3)][2]
        assert main(["glue", "--seed", "4", "--dump", "2"]) == 0
        assert capsys.readouterr().out == expected

    def test_show(self, capsys):
        assert main(["show", r"майор Петренко\nІПН 1234567890"]) == 0
        out = capsys.readouterr().out
        assert "O 'майор Петренко\\nІПН 1234567890'" in out and "ipn: '1234567890'" in out

    def test_minimize_a_good_file(self, tmp_path, capsys):
        path = tmp_path / "doc.txt"
        path.write_text("майор Петренко Іван Петрович\n", encoding="utf-8")
        assert main(["minimize", str(path)]) == 0
        assert "nothing to minimize" in capsys.readouterr().out

    def test_unknown_command_is_wrong_usage(self, capsys):
        with pytest.raises(SystemExit) as exc:
            main(["nothing"])
        assert exc.value.code == 2
        capsys.readouterr()
