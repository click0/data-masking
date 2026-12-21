#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tools around the fuzzers: look at one text, time the engine, compare the
masks of two versions on a fixed corpus.
"""
import json
import random
import time
from pathlib import Path
from typing import Callable, Dict, List

from . import common as F
from . import numbers

ROOT = Path(__file__).resolve().parent.parent


def show(text: str, out: Callable[[str], None] = print) -> bool:
    """Prints the text, its mask, the restored text and the mapping. True if restored exactly."""
    masked, mapping, restored = F.roundtrip(text)
    out(f"O {text!r}")
    out(f"M {masked!r}")
    out(f"R {restored!r}" + ("" if restored == text else "   <<< DIFFERS"))
    for category, entries in mapping["mappings"].items():
        for original, info in entries.items():
            extra = f" exact={info['exact']}" if "exact" in info else ""
            out(f"    {category}: {original!r} -> {info['masked_as']!r} {info.get('instances')}{extra}")
    out(f"    counters: {mapping.get('instance_tracking')}")
    return restored == text


def bench(lines: int = 2000, people: int = 300, repeat: int = 3, out: Callable[[str], None] = print) -> Dict[str, float]:
    """Best wall-clock time of masking and unmasking one large document."""
    rng = random.Random(3)
    persons = [F.person(rng) for _ in range(people)]
    text = "\n".join(F.person_line(rng, rng.choice(persons))[0] if rng.random() < .6 else rng.choice(F.FILLER)
                     for _ in range(lines))
    best = {"mask": float("inf"), "unmask": float("inf")}
    for _ in range(repeat):
        t0 = time.perf_counter()
        masked, mapping = F.mask(text)
        t1 = time.perf_counter()
        restored = F.unmask(masked, mapping)
        t2 = time.perf_counter()
        if restored != text:
            out("WARNING: the document was not restored exactly")
        best = {"mask": min(best["mask"], t1 - t0), "unmask": min(best["unmask"], t2 - t1)}
    out(f"lines={lines} people={people} mask={best['mask']:.2f}s unmask={best['unmask']:.2f}s (best of {repeat})")
    return best


def corpus_documents(generated: int = 600) -> List[List[str]]:
    """[name, text] of a fixed corpus: the repository's own texts and generated documents."""
    paths = sorted(ROOT.glob("input_example*.txt")) + sorted(ROOT.glob("tests/fixtures/**/*.txt"))
    # The changelog quotes every text that once went wrong: the hardest document of the repository
    paths += sorted(ROOT.glob("docs/**/*.md")) + [ROOT / "README.md", ROOT / "CHANGELOG.md"]
    documents = []
    for path in paths:
        try:
            documents.append([path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8")])
        except (OSError, UnicodeDecodeError):
            pass
    rng = random.Random(77)
    for i in range(generated * 2 // 3):
        documents.append([f"people{i}", F.make_doc(rng)[0]])
    for i in range(generated - generated * 2 // 3):
        documents.append([f"numbers{i}", numbers.make_doc(rng)[0]])
    return documents


def corpus(path: str, out: Callable[[str], None] = print) -> int:
    """Masks the corpus with the engine in use (DM_REPO) and saves
    {name: [text, masked, restored exactly]} as JSON."""
    result = {}
    for name, text in corpus_documents():
        try:
            masked, _mapping, restored = F.roundtrip(text)
        except Exception as e:  # noqa: BLE001
            masked, restored = "EXCEPTION " + repr(e), ""
        result[name] = [text, masked, restored == text]
    Path(path).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    failed = sum(1 for value in result.values() if not value[2])
    out(f"{len(result)} documents masked with {F.REPO}; not restored exactly: {failed}; saved to {path}")
    return len(result)


def corpus_diff(old_path: str, new_path: str, cap: int = 20, out: Callable[[str], None] = print) -> int:
    """Compares two files written by `corpus`: documents masked differently, line by line."""
    old = json.loads(Path(old_path).read_text(encoding="utf-8"))
    new = json.loads(Path(new_path).read_text(encoding="utf-8"))
    different = 0
    for name in sorted(set(old) | set(new)):
        if name not in old or name not in new:
            out(f"[{name}] only in {'the new' if name in new else 'the old'} file")
            different += 1
            continue
        if old[name][0] != new[name][0]:
            out(f"[{name}] the source text differs: the files were made from different corpora")
            different += 1
            continue
        if old[name][1:] == new[name][1:]:
            continue
        different += 1
        if different > cap:
            continue
        out(f"[{name}] restored exactly: {old[name][2]} -> {new[name][2]}")
        for source, a, b in zip(old[name][0].split("\n"), old[name][1].split("\n"), new[name][1].split("\n")):
            if a != b:
                out(f"  O   {source!r}\n  old {a!r}\n  new {b!r}")
    out(f"documents: {len(set(old) | set(new))}, masked differently: {different}")
    return different
