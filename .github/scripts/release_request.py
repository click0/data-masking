#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Перевірка запиту на реліз без тега (release.yml, workflow_dispatch з version).

Тег vX.Y.Z і реліз створює сам пайплайн, тому перед збіркою перевіряємо все,
що раніше гарантував тег, поставлений вручну:

  * запит — саме на ту версію, що в datamasking/_version.py цього коміту;
  * прогін — на основній гілці (тег ставиться на її коміт);
  * тега для цієї версії ще немає (опублікований реліз не перезбираємо);
  * CI цього коміту завершився успішно.

Код виходу: 0 — можна публікувати, 1 — ні (усі причини — в stderr).
"""
import argparse
import sys
from typing import List, Optional


def normalize(requested: str) -> str:
    """«v3.2.2», « 3.2.2 » → «3.2.2»."""
    value = requested.strip()
    return value[1:] if value[:1] in ("v", "V") else value


def problems(requested: str, source_version: str, ref: str, default_branch: str,
             tag_exists: bool, ci_conclusion: str) -> List[str]:
    """Причини, чому версію не можна публікувати з цього прогону (порожньо — можна)."""
    found = []
    wanted = normalize(requested)
    if not wanted:
        found.append("no version was requested")
    elif wanted != source_version:
        found.append(
            f"version {wanted} was requested, but datamasking/_version.py on this commit says "
            f"{source_version}: merge the release commit first"
        )
    if ref != f"refs/heads/{default_branch}":
        found.append(
            f"a release is published from {default_branch} only, and this run is on {ref}: "
            f"run the workflow on {default_branch} (leave the version empty for a dry-run build)"
        )
    if tag_exists:
        found.append(
            f"tag v{source_version} already exists: this version is released, "
            f"a new release needs a new version"
        )
    if ci_conclusion != "success":
        found.append(
            f"CI for this commit is '{ci_conclusion or 'none'}', not 'success': "
            f"wait for the CI run to finish, or fix it"
        )
    return found


def _flag(value: str) -> bool:
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    raise argparse.ArgumentTypeError(f"expected true or false, got {value!r}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--requested", required=True, help="version typed into the workflow form")
    parser.add_argument("--source-version", required=True, help="version in datamasking/_version.py")
    parser.add_argument("--ref", required=True, help="git ref of the run (GITHUB_REF)")
    parser.add_argument("--default-branch", required=True)
    parser.add_argument("--tag-exists", required=True, type=_flag, help="true if tag v<version> exists")
    parser.add_argument("--ci-conclusion", required=True, help="conclusion of the CI run for this commit")
    args = parser.parse_args(argv)

    found = problems(args.requested, args.source_version, args.ref, args.default_branch,
                     args.tag_exists, args.ci_conclusion)
    for problem in found:
        print(f"::error::{problem}", file=sys.stderr)
    if found:
        return 1
    print(f"Release request accepted: v{args.source_version} from {args.ref}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
