"""Shared by the pipeline tests: a model with fixed answers and the contract check command."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from backend.pipeline.model import Answer
from backend.pipeline.inputs import REPO_ROOT

EXAMPLES = REPO_ROOT / "contracts" / "examples"
EXAMPLE_NORAD = 99999


class FixedModel:
    """Stands in for the model. Gives the prepared answers in order and remembers the questions."""

    provider = "test-provider"
    name = "fixed-test-model"
    effort = "test-effort"

    def __init__(self, answers: list[dict[str, Any]]) -> None:
        self.answers = list(answers)
        self.questions: list[str] = []

    def ask(self, instructions: str, question: str) -> Answer:
        self.questions.append(question)
        if not self.answers:
            raise AssertionError(f"the pipeline asked more often than the test prepared for: {question}")
        return Answer(data=self.answers.pop(0), total_tokens=None)


def run_contract_check(norad: int, folder: Path) -> subprocess.CompletedProcess[str]:
    """Runs `python -m backend.check <norad>` on the data and results folders inside `folder`."""
    environment = {
        **os.environ,
        "ROSETTA_DATA_DIR": str(folder / "data"),
        "ROSETTA_RESULTS_DIR": str(folder / "results"),
    }
    return subprocess.run(
        [sys.executable, "-m", "backend.check", str(norad)],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def checked_files(done: subprocess.CompletedProcess[str]) -> dict[str, str]:
    """File name -> `ok`, `absent` or `FAIL`, read from the output of the check command."""
    lines = [line.split() for line in done.stdout.splitlines() if line[:4] in ("ok  ", "abse", "FAIL")]
    return {Path(parts[1]).name: parts[0] for parts in lines}
