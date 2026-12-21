#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Command line of the fuzzers: python -m fuzz --help"""
import argparse
import sys
import time
from collections import Counter
from typing import Dict, List, Optional

# Fuzzer -> documents in `all` (about a minute each)
DEFAULT_SIZES = {"people": 600, "numbers": 600, "glue": 600, "soup": 1200, "dense": 20, "mutate": 600, "flags": 500,
                 "morph": 800, "edits": 800, "files": 500, "broken": 600, "layout": 800}


def _run(name: str, n: int, seed: int, cap: Optional[int]) -> Counter:
    from . import broken, edits, files, flags, glue, layout, morph, numbers, people, soup
    extra = {} if cap is None else {"cap": cap}
    if name in soup.GENERATORS:
        return soup.run(name, n, seed, **extra)
    modules = {"people": people, "numbers": numbers, "glue": glue, "flags": flags,
               "morph": morph, "edits": edits, "files": files, "broken": broken, "layout": layout}
    return modules[name].run(n, seed, **extra)


def _document(name: str, number: int, seed: int) -> str:
    """Document *number* (as in «[leak doc17]») of a fuzzer run with *seed*."""
    import random
    from . import broken, common, edits, files, flags, glue, layout, morph, numbers, soup

    def edited(rng) -> str:
        # edits.run draws the edit right after the document: keep the generator in step
        text = edits.make_doc(rng)
        edits.edit(rng, len(text.split("\n")))
        return text

    make = {
        "people": lambda rng: common.make_doc(rng)[0],
        "numbers": lambda rng: numbers.make_doc(rng)[0],
        "glue": lambda rng: glue.make_doc(rng)[0],
        "flags": flags.document,
        "morph": morph.document,
        "edits": edited,
        "files": files.document,
        "broken": broken.document,
        "layout": layout.document,
        **soup.GENERATORS,
    }[name]
    rng = random.Random(seed)
    text = ""
    for _ in range(number + 1):
        text = make(rng)
    return text


def _summary(results: Dict[str, Counter]) -> None:
    print("\n=== summary ===")
    for name, kinds in results.items():
        print(f"{name:8} " + (", ".join(f"{k}: {v}" for k, v in sorted(kinds.items())) or "nothing found"))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m fuzz",
        description="Fuzzers of the masking engine. DM_REPO=<path> runs them against another checkout.",
        epilog="A finding becomes a test in tests/test_fuzz_findings*.py together with its fix; see fuzz/README.md.",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    helps = {
        "people": "documents the way they are written: round trip, leaks, over-masking",
        "numbers": "numbers of every kind: round trip, leaks",
        "glue": "people behind bullets, labels, quotes, without spaces: leaks, round trip",
        "soup": "random tokens of the engine's vocabulary: crash, hang, round trip",
        "dense": "many small numbers and people in one document: collisions of masks",
        "mutate": "the example documents with random edits: crash, hang, round trip",
        "flags": "random combinations of the masking switches: crash, round trip",
        "morph": "every kind of surname, name and patronymic in every case: leaks, roles, one mask per person",
        "edits": "masked text with lines deleted, moved, repeated, marked up: every mask still restored",
        "files": "data-mask and data-unmask on files: line ends, encodings, JSON, --encrypt, --re-mask, --only",
        "broken": "damaged mappings, files that are not text, nonsense arguments: an exit code, never a traceback",
        "layout": "names right after a number, with tabs, wide spaces or table bars between the words: leaks, round trip",
    }
    for name, text in helps.items():
        p = sub.add_parser(name, help=text)
        p.add_argument("-n", type=int, default=DEFAULT_SIZES[name], help="documents (default: %(default)s)")
        p.add_argument("--seed", type=int, default=1, help="the same seed gives the same documents (default: 1)")
        p.add_argument("--cap", type=int, default=None, help="findings of one kind to print")
        p.add_argument("--dump", type=int, default=None, metavar="DOC",
                       help="print document DOC of this seed (the number from «[leak doc17]») and exit")

    p = sub.add_parser("all", help="every fuzzer, then a summary")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--scale", type=float, default=1.0, help="multiplies the number of documents (default: 1)")
    p.add_argument("--cap", type=int, default=5, help="findings of one kind to print (default: %(default)s)")

    p = sub.add_parser("show", help="one text: its mask, the restored text and the mapping")
    p.add_argument("text", nargs="+", help=r"text; \n and \t are understood")

    p = sub.add_parser("minimize", help="the smallest part of a file that still fails")
    p.add_argument("file")

    p = sub.add_parser("bench", help="time of masking and unmasking one large document")
    p.add_argument("-n", type=int, default=2000, help="lines (default: %(default)s)")
    p.add_argument("--people", type=int, default=300)

    p = sub.add_parser("corpus", help="mask a fixed corpus and save the result (to compare two versions)")
    p.add_argument("output")

    p = sub.add_parser("corpus-diff", help="compare two files written by `corpus`")
    p.add_argument("old")
    p.add_argument("new")

    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    if args.command in helps:
        if args.dump is not None:
            sys.stdout.write(_document(args.command, args.dump, args.seed))
            return 0
        kinds = _run(args.command, args.n, args.seed, args.cap)
        _summary({args.command: kinds})
        return 0
    if args.command == "all":
        results = {}
        for name, size in DEFAULT_SIZES.items():
            n = max(1, int(size * args.scale))
            print(f"\n=== {name}: {n} documents, seed {args.seed} ===", flush=True)
            started = time.time()
            results[name] = _run(name, n, args.seed, args.cap)
            print(f"({time.time() - started:.0f}s)", flush=True)
        _summary(results)
        return 0

    from . import common, tools
    if args.command == "show":
        ok = True
        for text in args.text:
            ok = tools.show(text.replace("\\n", "\n").replace("\\t", "\t")) and ok
        return 0 if ok else 1
    if args.command == "minimize":
        with open(args.file, encoding="utf-8", newline="") as f:
            text = f.read()
        kind = common.check(text, 60)
        if not kind:
            print("the file is masked and restored exactly: nothing to minimize")
            return 0
        small = common.minimize(text, kind, budget=2000)
        print(f"[{kind}] {small!r}")
        if not kind.startswith(("exception", "recursion", "timeout")):
            tools.show(small)
        return 1
    if args.command == "bench":
        tools.bench(args.n, args.people)
        return 0
    if args.command == "corpus":
        tools.corpus(args.output)
        return 0
    return 1 if tools.corpus_diff(args.old, args.new) else 0


if __name__ == "__main__":
    sys.exit(main())
