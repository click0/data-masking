#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
The whole path of a user: a file on disk -> `data-mask` -> `data-unmask` ->
a file. The other fuzzers call the engine with a string; this one runs both
command lines (in this process) on generated documents written as files:

  - line ends: LF, CRLF, CR, mixed; with and without a final one; UTF-8 BOM;
  - encodings: UTF-8, and with a configuration cp1251 and UTF-16 (auto);
  - a .json document with the text in its values;
  - `--encrypt`, `--re-mask N`, `--only` / `--exclude`, with and without the report.

Findings:
  crash:<step>       a command raised instead of returning an exit code
  traceback:<step>   a traceback in the output of a command
  exit:<step>        a command that had to succeed returned 1 or 2
  roundtrip          the restored file is not the original, byte for byte
                     (for .json: not the same data)
  plaintext          `--encrypt` left a readable mapping next to the .enc
  mode               the mapping file is readable by other users
  excluded           a type switched off with `--only` / `--exclude` is in the mapping
  unmasked           nothing at all was masked in a document with personal data
"""
import contextlib
import io
import json
import os
import random
import stat
import tempfile
import traceback
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import common as F
from . import glue, numbers, soup
from datamasking.masking import cli as mask_cli
from datamasking.masking import constants as C
from datamasking.unmasking import cli as unmask_cli

# Selective type -> categories of the mapping it fills
CATEGORIES = {
    "ipn": ["ipn"],
    "passport": ["passport_id"],
    "military_id": ["military_id"],
    "surname": ["surname"],
    "name": ["name"],
    "patronymic": ["patronymic"],
    "military_unit": ["military_unit"],
    "order_number": ["order_number", "order_number_with_letters"],
    "br_number": ["br_number", "br_number_slash", "br_number_complex"],
    "rank": ["rank"],
    "brigade": ["brigade_number"],
    "date": ["date", "date_text"],
    "phone": ["phone"],
    "iban": ["iban"],
    "email": ["email"],
}
TYPES = sorted(CATEGORIES)
GROUPS = ["names", "ids", "military", "documents"]
PASSWORD = "Fuzz-password-1"


def _has_yaml() -> bool:
    try:
        import yaml  # noqa: F401
    except ImportError:
        return False
    return True


def _has_crypto() -> bool:
    try:
        from datamasking.extras.security import is_encryption_available
    except ImportError:
        return False
    return bool(is_encryption_available())


def _text(rng) -> Tuple[str, bool]:
    """(document with LF line ends, it certainly has personal data)."""
    k = rng.random()
    if k < 0.4:
        text, secrets, _plain, _nl = F.make_doc(rng)
        return text.replace("\r\n", "\n"), bool(secrets)
    if k < 0.6:
        text, secrets, _nl = numbers.make_doc(rng)
        return text.replace("\r\n", "\n"), bool(secrets)
    if k < 0.85:
        text, _lines, per_line = glue.make_doc(rng)
        return text, any(per_line)
    return soup.soup(rng), False


def _json_document(rng, text: str) -> Any:
    """A JSON document with the lines of *text* in its values."""
    lines = [line for line in text.split("\n") if line.strip()] or [text]
    shape = rng.randint(0, 3)
    if shape == 0:
        return {"text": "\n".join(lines)}
    if shape == 1:
        return {"lines": lines, "count": len(lines), "final": True, "note": None}
    if shape == 2:
        return [{"id": i + 1, "value": line, "score": round(rng.random(), 3)} for i, line in enumerate(lines)]
    half = len(lines) // 2
    return {"document": {"header": {"title": lines[0], "page": 1},
                         "body": [{"paragraph": line} for line in lines[1:half + 1]],
                         "rest": lines[half + 1:]},
            "meta": {"lines": len(lines), "tags": ["наказ", "витяг"]}}


def make_case(rng) -> Dict[str, Any]:
    """One document as a file and the options of the two commands."""
    text, personal = _text(rng)
    case: Dict[str, Any] = {"personal": personal, "kind": "text", "encoding": "utf-8", "config": None}
    if rng.random() < 0.15:
        case["kind"] = "json"
        case["data"] = _json_document(rng, text)
        payload = json.dumps(case["data"], ensure_ascii=rng.random() < 0.2, indent=rng.choice([None, 2, 4]))
    else:
        k = rng.random()
        if k < 0.2:
            text = text.replace("\n", "\r\n")
        elif k < 0.27:
            text = text.replace("\n", "\r")
        elif k < 0.37:
            text = "".join(ch if ch != "\n" else rng.choice(["\n", "\r\n", "\n", "\r"]) for ch in text)
        k = rng.random()
        if k < 0.2:
            text = text.rstrip("\r\n")
        elif k < 0.3:
            text += rng.choice(["\n", "\n\n", "\r\n", " \n", "\t"])
        payload = text
    if rng.random() < 0.1:
        payload = "\ufeff" + payload
    case["payload"] = payload

    if _has_yaml() and rng.random() < 0.25:
        k = rng.random()
        if k < 0.45:
            case["encoding"], case["config"] = "cp1251", "system:\n  encoding: auto\n"
        elif k < 0.6:
            case["encoding"] = "cp1251"
            case["config"] = "system:\n  encoding: cp1251\nvalidation:\n  allowed_encodings: [utf-8, cp1251]\n"
        elif k < 0.8:
            case["encoding"], case["config"] = "utf-16", "system:\n  encoding: auto\n"
        else:
            case["encoding"], case["config"] = "utf-8", "system:\n  encoding: auto\n"
        if case["encoding"] == "utf-16":
            # The codec writes its own byte order mark; a second one is not a JSON document
            payload = case["payload"] = payload.lstrip("\ufeff")
        try:
            payload.encode(case["encoding"])
        except UnicodeEncodeError:
            case["encoding"], case["config"] = "utf-8", None
        else:
            # A cp1251 file that is also valid UTF-8 would be read as UTF-8 by "auto"
            if case["encoding"] == "cp1251" and "auto" in case["config"]:
                try:
                    payload.encode("cp1251").decode("utf-8")
                except UnicodeDecodeError:
                    pass
                else:
                    case["encoding"], case["config"] = "utf-8", None

    options: List[str] = []
    case["encrypt"] = _has_crypto() and rng.random() < 0.25
    if case["encrypt"]:
        options.append("--encrypt")
    case["passes"] = rng.choice([2, 2, 3, 4]) if rng.random() < 0.2 else 0
    if case["passes"]:
        options += ["--re-mask", str(case["passes"])]
    case["off"] = []
    k = rng.random()
    if k < 0.12:
        chosen = rng.sample(TYPES, rng.randint(1, 5))
        options += ["--only"] + (chosen if rng.random() < 0.5 else [",".join(chosen)])
        case["off"] = [t for t in TYPES if t not in chosen]
    elif k < 0.24:
        chosen = rng.sample(TYPES, rng.randint(1, 4))
        options += ["--exclude"] + chosen
        case["off"] = chosen
    if rng.random() < 0.7:
        options.append("--no-report")
    case["options"] = options
    return case


def document(rng) -> str:
    """The case as text: the options in the first line, then the file as it is written."""
    case = make_case(rng)
    return f"# kind={case['kind']} encoding={case['encoding']} options={case['options']} config={case['config']!r}\n{case['payload']}"


def _call(main: Callable[[List[str]], int], argv: List[str]) -> Tuple[Optional[int], str]:
    """(exit code or None if the command raised, everything it printed)."""
    out = io.StringIO()
    code: Optional[int]
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = main(argv)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
        except BaseException:  # noqa: BLE001
            out.write(traceback.format_exc())
            code = None
    return code, out.getvalue()


def _tail(output: str, lines: int = 6) -> str:
    return "\n      ".join(output.strip().split("\n")[-lines:])


def check(case: Dict[str, Any], directory: Path) -> List[Tuple[str, str]]:
    """Runs both commands for *case* in *directory*; [(kind, details)] of what went wrong."""
    found: List[Tuple[str, str]] = []
    suffix = ".json" if case["kind"] == "json" else ".txt"
    source = directory / ("source" + suffix)
    masked = directory / ("masked" + suffix)
    restored = directory / ("restored" + suffix)
    original = case["payload"].encode(case["encoding"])
    source.write_bytes(original)
    common = ["--no-local-config", "--log-level", "CRITICAL"]
    if case["config"]:
        config = directory / "fuzz_config.yaml"
        config.write_text(case["config"], encoding="utf-8")
        common += ["--config", str(config)]

    code, output = _call(mask_cli.main, ["-i", str(source), "-o", str(masked)] + case["options"] + common)
    if code is None:
        return [("crash:mask", _tail(output))]
    if "Traceback (most recent call last)" in output:
        found.append(("traceback:mask", _tail(output)))
    if code != 0 or not masked.exists():
        return found + [("exit:mask", f"exit code {code}\n      {_tail(output)}")]

    maps = sorted(p for p in directory.iterdir() if p.name.startswith(("masking_map_", "masking_chain_")))
    readable = [p for p in maps if p.suffix == ".json"]
    encrypted = [p for p in maps if p.suffix == ".enc"]
    if case["encrypt"] and readable:
        found.append(("plaintext", f"{[p.name for p in maps]}"))
    wanted = encrypted if case["encrypt"] else readable
    if len(wanted) != 1:
        return found + [("exit:mask", f"mapping files: {[p.name for p in maps]}")]
    mapping_path = wanted[0]
    if os.name == "posix" and stat.S_IMODE(mapping_path.stat().st_mode) & 0o077:
        found.append(("mode", f"{mapping_path.name}: {oct(stat.S_IMODE(mapping_path.stat().st_mode))}"))

    if not case["encrypt"] and not case["passes"]:
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        categories = mapping.get("mappings", {})
        for kind in case["off"]:
            # A number with a series («АА 123456») is also an old passport: with
            # passports on it is masked, and it is kept in the military_id category
            if kind == "military_id" and "passport" not in case["off"]:
                continue
            filled = [c for c in CATEGORIES[kind] if categories.get(c)]
            if filled:
                found.append(("excluded", f"{kind} is switched off, but the mapping has {filled}: "
                                          f"{list(categories[filled[0]])[:3]}"))
        if case["personal"] and not case["off"] and not any(categories.values()):
            found.append(("unmasked", "nothing was masked"))

    code, output = _call(unmask_cli.main, [str(masked), "--map", str(mapping_path), "--output", str(restored)] + common)
    if code is None:
        return found + [("crash:unmask", _tail(output))]
    if "Traceback (most recent call last)" in output:
        found.append(("traceback:unmask", _tail(output)))
    if code != 0 or not restored.exists():
        return found + [("exit:unmask", f"exit code {code}\n      {_tail(output)}")]

    result = restored.read_bytes()
    if case["kind"] == "json":
        try:
            same = json.loads(result.decode(case["encoding"]).lstrip("\ufeff")) == case["data"]
        except (UnicodeDecodeError, ValueError) as e:
            same = False
            found.append(("roundtrip", f"the restored file is not JSON in {case['encoding']}: {e}"))
        else:
            if not same:
                found.append(("roundtrip", "the restored JSON has other data"))
    elif result != original:
        text, back = original.decode(case["encoding"]), result.decode(case["encoding"], errors="replace")
        lines, back_lines = text.splitlines(keepends=True), back.splitlines(keepends=True)
        where = next(((a, b) for a, b in zip(lines, back_lines) if a != b), None)
        if where is None:
            where = (repr(text[-40:]), repr(back[-40:])) if len(lines) == len(back_lines) else \
                    (f"{len(lines)} lines", f"{len(back_lines)} lines")
        masked_text = masked.read_bytes().decode(case["encoding"], errors="replace")
        found.append(("roundtrip", f"O {where[0]!r}\n      R {where[1]!r}\n      masked file starts {masked_text[:80]!r}"))
    return found


def run(n: int, seed: int, cap: int = 10, out: Callable[[str], None] = print) -> Counter:
    rng = random.Random(seed)
    report = F.Report(cap, out)
    # The command lines change module-level settings (switches, encoding); put them back after each case
    saved = {name: getattr(C, name) for name in dir(C) if name.isupper()}
    cwd = os.getcwd()
    environment = os.environ.get("DATA_MASKING_PASSWORD")
    os.environ["DATA_MASKING_PASSWORD"] = PASSWORD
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
                report.add(kind, f"[{kind} doc{i}] kind={case['kind']} encoding={case['encoding']} "
                                 f"options={case['options']} config={case['config']!r}\n      {details}")
    finally:
        if environment is None:
            os.environ.pop("DATA_MASKING_PASSWORD", None)
        else:
            os.environ["DATA_MASKING_PASSWORD"] = environment
    return report.kinds
