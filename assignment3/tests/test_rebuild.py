"""The local command line: exit codes and output."""

import shutil
import subprocess
import sys
import uuid

import pytest
from conftest import PROJECT

SPEC = "tests/fixtures/sample_spec.json"


@pytest.fixture
def out():
    """The command only writes inside the project, so the test uses its own folder there and removes it."""
    folder = f"rebuilt/test-{uuid.uuid4().hex[:8]}"
    yield folder
    shutil.rmtree(PROJECT / folder, ignore_errors=True)


def run(out, *arguments):
    command = [sys.executable, "rebuild.py", "--out", out, *arguments]
    return subprocess.run(command, cwd=PROJECT, capture_output=True, text=True, encoding="utf-8")


def test_exit_code_follows_the_checks(out):
    good = run(out, "--spec", SPEC, "--sample")
    assert good.returncode == 0 and "status: passed" in good.stdout and "SKIP  coverage" in good.stdout
    assert "1 measured examples executed" in good.stdout
    small = run(out, "--spec", SPEC)  # the sample is not a full deck
    assert small.returncode == 1 and "FAIL  coverage.slide_count" in small.stdout
    outside = run(out, "--spec", "../README.md")
    assert outside.returncode == 1 and "status: rejected_path" in outside.stdout
