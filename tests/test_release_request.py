#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
.github/scripts/release_request.py — перевірка запиту на реліз без тега.

Реліз можна випустити запуском release.yml з версією: тег і реліз створює
пайплайн. Усе, що раніше гарантував тег, поставлений вручну, перевіряється
до збірки: версія, гілка, відсутність тега, зелений CI.
"""
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

_SCRIPT = ROOT / ".github" / "scripts" / "release_request.py"
if not _SCRIPT.exists():
    # Розпакований sdist (CI-джоба package) не містить .github/ — і не має
    pytest.skip("release tooling is not part of the sdist", allow_module_level=True)
_spec = importlib.util.spec_from_file_location("release_request", _SCRIPT)
assert _spec and _spec.loader
rr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rr)

OK = dict(requested="3.2.2", source_version="3.2.2", ref="refs/heads/main",
          default_branch="main", tag_exists=False, ci_conclusion="success")


def _problems(**changes):
    return rr.problems(**{**OK, **changes})


class TestProblems:
    def test_good_request_has_no_problems(self):
        assert _problems() == []

    @pytest.mark.parametrize("requested", ["v3.2.2", "V3.2.2", " 3.2.2 ", "3.2.2\n"])
    def test_version_may_have_a_v_or_spaces(self, requested):
        assert _problems(requested=requested) == []

    def test_other_version_is_refused(self):
        found = _problems(requested="3.2.3")
        assert len(found) == 1
        assert "3.2.3" in found[0] and "3.2.2" in found[0]

    @pytest.mark.parametrize("requested", ["", "  ", "v"])
    def test_empty_version_is_refused(self, requested):
        assert len(_problems(requested=requested)) == 1

    @pytest.mark.parametrize("ref", [
        "refs/heads/claude/refactor-data-masking-lIcWN",
        "refs/heads/main2",
        "refs/tags/main",
        "main",
    ])
    def test_only_the_default_branch_releases(self, ref):
        found = _problems(ref=ref)
        assert len(found) == 1 and "main only" in found[0]

    def test_default_branch_name_is_not_fixed(self):
        assert _problems(ref="refs/heads/master", default_branch="master") == []
        assert len(_problems(ref="refs/heads/main", default_branch="master")) == 1

    def test_released_version_is_refused(self):
        found = _problems(tag_exists=True)
        assert len(found) == 1 and "v3.2.2 already exists" in found[0]

    @pytest.mark.parametrize("ci", ["failure", "cancelled", "in_progress", "queued", "none", "", "skipped"])
    def test_ci_must_be_green(self, ci):
        found = _problems(ci_conclusion=ci)
        assert len(found) == 1 and "CI" in found[0]

    def test_every_problem_is_reported(self):
        found = _problems(requested="9.9.9", ref="refs/heads/dev", tag_exists=True, ci_conclusion="failure")
        assert len(found) == 4


class TestCli:
    ARGS = ["--requested", "3.2.2", "--source-version", "3.2.2", "--ref", "refs/heads/main",
            "--default-branch", "main", "--tag-exists", "false", "--ci-conclusion", "success"]

    def _args(self, **changes):
        args = list(self.ARGS)
        for flag, value in changes.items():
            args[args.index("--" + flag.replace("_", "-")) + 1] = value
        return args

    def test_accepted(self, capsys):
        assert rr.main(self._args()) == 0
        assert "v3.2.2" in capsys.readouterr().out

    def test_refused_with_reasons_as_workflow_errors(self, capsys):
        assert rr.main(self._args(tag_exists="true", ref="refs/heads/dev")) == 1
        errors = [line for line in capsys.readouterr().err.splitlines() if line.startswith("::error::")]
        assert len(errors) == 2

    def test_tag_exists_must_be_true_or_false(self, capsys):
        # «yes», порожнє значення тощо — помилка виклику, а не «тега немає»
        for value in ("yes", "", "0"):
            with pytest.raises(SystemExit) as exc:
                rr.main(self._args(tag_exists=value))
            assert exc.value.code == 2
        capsys.readouterr()


class TestWorkflow:
    """release.yml справді перевіряє запит і публікує лише після перевірки."""

    WORKFLOW = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    def test_request_is_checked_with_every_argument(self):
        call = re.search(r"python \.github/scripts/release_request\.py(.*?)PUBLISH=true", self.WORKFLOW, re.S)
        assert call, "release.yml no longer calls release_request.py before PUBLISH=true"
        for flag in ("--requested", "--source-version", "--ref", "--default-branch",
                     "--tag-exists", "--ci-conclusion"):
            assert flag in call.group(1), flag

    def test_publish_job_runs_only_for_a_checked_request_or_a_tag(self):
        yaml = pytest.importorskip("yaml")
        workflow = yaml.safe_load(self.WORKFLOW)
        jobs = workflow["jobs"]
        assert jobs["publish"]["if"] == "needs.build-python.outputs.publish == 'true'"
        assert set(jobs["publish"]["needs"]) == {"build-python", "build-windows"}
        assert jobs["build-python"]["outputs"]["publish"] == "${{ steps.version.outputs.publish }}"
        steps = [step.get("name") for step in jobs["build-python"]["steps"]]
        # Запит перевіряється до тестів і збірки
        assert steps.index("Extract and verify version") < steps.index("Run tests (release gate)")
        # PyYAML читає ключ `on` як True
        inputs = workflow.get("on", workflow.get(True))["workflow_dispatch"]["inputs"]
        assert inputs["version"]["default"] == "" and not inputs["version"]["required"]

    def test_script_is_plain_stdlib(self):
        source = _SCRIPT.read_text(encoding="utf-8")
        imports = set(re.findall(r"^(?:import|from) (\w+)", source, re.M))
        assert imports <= {"argparse", "sys", "typing"}
        assert sys.version_info >= (3, 9)
