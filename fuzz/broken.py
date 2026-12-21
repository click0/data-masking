#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Input that is wrong: a damaged mapping, a masked file that is not text,
arguments that make no sense. Whatever the commands are given, they answer
with an exit code — 0 (done), 1 (error) or 2 (wrong usage) — and a message,
never with a traceback.

  mapping   a valid mapping with keys removed, values of another type,
            cut off, not JSON at all, an encrypted one cut off or with
            another password
  masked    the masked file empty, binary, in another encoding
  args      random arguments of `data-mask` and `data-unmask`: missing files,
            a directory instead of a file, unknown types, impossible numbers

Findings:
  crash:<what>      a command raised instead of returning an exit code
  traceback:<what>  a traceback in the output of a command
  code:<what>       an exit code other than 0, 1 or 2
  silent:<what>     exit code 0 for input that cannot be right, and nothing restored
"""
import copy
import json
import os
import random
import tempfile
import traceback
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from . import common as F
from . import files
from datamasking.masking import cli as mask_cli
from datamasking.masking import constants as C
from datamasking.unmasking import cli as unmask_cli

TEXT = ("майор Петренко Іван Петрович, ІПН 1234567890, паспорт 123456789.\n"
        "Наказ № 12 від 01.02.2024 по в/ч А1234, військовий квиток АА 123456.\n"
        "Сержант Коваль Марія Іванівна прибула «05» березня 2024 року.\n")
COMMON = ["--no-local-config", "--log-level", "CRITICAL"]
JUNK: List[Any] = [None, True, 0, -1, 3.5, "", "x", [], {}, [1, 2], {"a": 1}, "9" * 400, ["masked_as"]]


def _damage_json(rng, mapping: Dict) -> Tuple[str, bytes]:
    """(what was done, the bytes of the damaged mapping)."""
    data = copy.deepcopy(mapping)
    raw = json.dumps(data, ensure_ascii=False, indent=2)
    k = rng.randint(0, 11)
    if k == 0:
        return "cut off", raw[:rng.randrange(len(raw))].encode("utf-8")
    if k == 1:
        return "not json", rng.choice([b"", b"\x00\xff\xfe", b"[]", b"null", b"42", b'"text"', b"{", b"\xef\xbb\xbf{}"])
    if k == 2:
        key = rng.choice(list(data))
        del data[key]
        return f"without {key!r}", json.dumps(data, ensure_ascii=False).encode("utf-8")
    if k == 3:
        key = rng.choice(list(data))
        data[key] = rng.choice(JUNK)
        return f"{key!r} is {data[key]!r:.30}", json.dumps(data, ensure_ascii=False).encode("utf-8")
    categories = data.get("mappings", data.get("passes", [{}])[0].get("mappings", {}))
    filled = [c for c, entries in categories.items() if entries]
    if not filled:
        return "empty mappings", json.dumps(data).encode("utf-8")
    category = rng.choice(filled)
    original = rng.choice(list(categories[category]))
    entry = categories[category][original]
    if k == 4:
        categories[category] = rng.choice(JUNK)
        what = f"category {category} is {categories[category]!r:.30}"
    elif k == 5:
        categories[category][original] = rng.choice(JUNK)
        what = f"entry is {categories[category][original]!r:.30}"
    elif k == 6:
        entry["masked_as"] = rng.choice(JUNK)
        what = f"masked_as is {entry['masked_as']!r:.30}"
    elif k == 7:
        entry["instances"] = rng.choice(JUNK + [["1"], [0], [-3], [10 ** 9], [1.5], [None]])
        what = f"instances is {entry['instances']!r:.30}"
    elif k == 8:
        entry.pop(rng.choice(list(entry)), None)
        what = "entry without a key"
    elif k == 9:
        data["version"] = rng.choice(JUNK + ["0.0", "99.0.0", "v2", "abc", "2.0", "1.0.0"])
        what = f"version is {data['version']!r:.30}"
    elif k == 10:
        entry["exact"] = rng.choice(JUNK + [{"1": 5}, {"x": "y"}, {"1": None}])
        what = f"exact is {entry['exact']!r:.30}"
    else:
        categories["unknown_category"] = {"x": {"masked_as": "y", "instances": [1]}}
        categories[category][""] = {"masked_as": "", "instances": [1]}
        what = "unknown category and empty values"
    return what, json.dumps(data, ensure_ascii=False).encode("utf-8")


def _random_args(rng, directory: Path) -> Tuple[str, Callable[[List[str]], int], List[str]]:
    """(command, its main, arguments): nonsense that must be answered with 1 or 2."""
    existing = str(directory / "source.txt")
    paths = [existing, str(directory / "no_such_file.txt"), str(directory), "", str(directory / "masked.txt"),
             str(directory / "sub" / "deep" / "out.txt"), existing + "/x", "\x00bad" if rng.random() < 0.1 else "-"]
    values = ["0", "1", "2", "11", "-1", "abc", "", "3.5", "99999999999999999999"]
    types = ["surname", "name,ipn", "nothing", "", "all", "names", "date date", ",", "прізвище", "rank,,"]
    if rng.random() < 0.5:
        options = [["-i", rng.choice(paths)], ["-o", rng.choice(paths)], ["--re-mask", rng.choice(values)],
                   ["--only", rng.choice(types)], ["--exclude", rng.choice(types)], ["--encrypt"],
                   ["--password", rng.choice(["", "x", "p" * 300])], ["--password-env", rng.choice(["NO_SUCH_VAR", ""])],
                   ["--config", rng.choice(paths)], ["--log-level", rng.choice(["DEBUG", "nothing"])], ["--force"],
                   ["--list-types"], ["--no-report"], ["--debug"], ["--log-file", rng.choice(paths)]]
        chosen = [arg for option in rng.sample(options, rng.randint(0, 5)) for arg in option]
        return "mask", mask_cli.main, chosen + ["--no-local-config"]
    options = [[rng.choice(paths)], ["--map", rng.choice(paths)], ["--output", rng.choice(paths)],
               ["--to-version", rng.choice(values)], ["--chain-info"], ["--password", rng.choice(["", "x"])],
               ["--password-env", "NO_SUCH_VAR"], ["--config", rng.choice(paths)], ["--force"],
               ["--log-level", rng.choice(["DEBUG", "nothing"])], ["--log-file", rng.choice(paths)]]
    chosen = [arg for option in rng.sample(options, rng.randint(0, 5)) for arg in option]
    return "unmask", unmask_cli.main, chosen + ["--no-local-config"]


def make_case(rng) -> Dict[str, Any]:
    kind = rng.choice(["mapping", "mapping", "mapping", "masked", "args", "args"])
    return {"kind": kind, "seed": rng.getrandbits(32), "chain": rng.random() < 0.25,
            "encrypt": files._has_crypto() and rng.random() < 0.2}


def document(rng) -> str:
    case = make_case(rng)
    return f"# {case}\n{TEXT}"


def check(case: Dict[str, Any], directory: Path) -> List[Tuple[str, str]]:
    rng = random.Random(case["seed"])
    source, masked, restored = directory / "source.txt", directory / "masked.txt", directory / "restored.txt"
    source.write_bytes(TEXT.encode("utf-8"))

    def judge(what: str, code, output: str, wrong_input: bool) -> List[Tuple[str, str]]:
        tail = files._tail(output, 5)
        if code is None:
            return [(f"crash:{what}", tail)]
        found = []
        if "Traceback (most recent call last)" in output:
            found.append((f"traceback:{what}", tail))
        if code not in (0, 1, 2):
            found.append((f"code:{what}", f"exit code {code}\n      {tail}"))
        if wrong_input and code == 0 and restored.exists() and restored.read_bytes() == masked.read_bytes() \
                and "⚠️" not in output and "Warning" not in output:
            found.append((f"silent:{what}", f"exit code 0, the file came back unchanged, no warning\n      {tail}"))
        return found

    if case["kind"] == "args":
        what, main, argv = _random_args(rng, directory)
        code, output = files._call(main, argv)
        return [(kind, f"{what} {argv}\n      {details}") for kind, details in judge("args", code, output, False)]

    options = (["--re-mask", "2"] if case["chain"] else []) + (["--encrypt"] if case["encrypt"] else [])
    code, output = files._call(mask_cli.main, ["-i", str(source), "-o", str(masked), "--no-report"] + options + COMMON)
    maps = sorted(p for p in directory.iterdir() if p.name.startswith(("masking_map_", "masking_chain_")))
    if code != 0 or len(maps) != 1:
        return [("crash:setup", f"exit code {code}, mapping files {[p.name for p in maps]}\n      {files._tail(output)}")]
    mapping_path = maps[0]

    if case["kind"] == "masked":
        k = rng.randint(0, 4)
        what = ["empty", "binary", "utf-16", "one long line", "another document"][k]
        masked.write_bytes([b"", bytes(rng.randrange(256) for _ in range(300)), TEXT.encode("utf-16"),
                            ("слово " * 200000).encode("utf-8"), "Зовсім інший текст без масок.\n".encode("utf-8")][k])
        wrong = k == 4
    elif mapping_path.suffix == ".enc":
        raw = mapping_path.read_bytes()
        k = rng.randint(0, 3)
        what = ["enc cut off", "enc with a changed byte", "enc empty", "enc is text"][k]
        if k == 1:
            position = rng.randrange(len(raw))
            raw = raw[:position] + bytes([raw[position] ^ 0x55]) + raw[position + 1:]
        mapping_path.write_bytes([raw[:rng.randrange(len(raw))], raw, b"", b'{"mappings": {}}'][k])
        wrong = False
    else:
        what, damaged = _damage_json(rng, json.loads(mapping_path.read_text(encoding="utf-8")))
        mapping_path.write_bytes(damaged)
        wrong = False
    code, output = files._call(unmask_cli.main, [str(masked), "--map", str(mapping_path), "--output", str(restored)] + COMMON)
    return [(kind, f"{what} ({mapping_path.suffix}{', chain' if case['chain'] else ''})\n      {details}")
            for kind, details in judge(case["kind"], code, output, wrong)]


def run(n: int, seed: int, cap: int = 8, out: Callable[[str], None] = print) -> Counter:
    rng = random.Random(seed)
    report = F.Report(cap, out)
    saved = {name: getattr(C, name) for name in dir(C) if name.isupper()}
    cwd = os.getcwd()
    environment = os.environ.get("DATA_MASKING_PASSWORD")
    os.environ["DATA_MASKING_PASSWORD"] = files.PASSWORD
    try:
        for i in range(n):
            case = make_case(rng)
            with tempfile.TemporaryDirectory(prefix="dm_fuzz_") as tmp:
                os.chdir(tmp)
                try:
                    found = check(case, Path(tmp))
                except Exception:  # noqa: BLE001
                    found = [("crash:fuzzer", traceback.format_exc())]
                finally:
                    os.chdir(cwd)
                    for name, value in saved.items():
                        setattr(C, name, value)
            for kind, details in found:
                report.add(kind, f"[{kind} doc{i}] {details}")
    finally:
        if environment is None:
            os.environ.pop("DATA_MASKING_PASSWORD", None)
        else:
            os.environ["DATA_MASKING_PASSWORD"] = environment
    return report.kinds
