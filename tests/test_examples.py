"""The README's example output must be what the code actually prints."""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(*args, cwd=ROOT):
    return subprocess.run([sys.executable, "-m", "ros2_snapshot", *args], cwd=cwd, capture_output=True, text=True)


def readme():
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
        return fh.read()


def test_readme_text_example_is_real():
    res = run("diff", "examples/before.yaml", "examples/after.yaml")
    assert res.returncode == 1
    assert res.stdout in readme()


def test_readme_markdown_example_is_real():
    res = run("diff", "before.yaml", "after.yaml", "--ignore", "qos:*", "--ignore", "node:/status_talker", "-f", "markdown",
              cwd=os.path.join(ROOT, "examples"))
    assert res.returncode == 1
    assert res.stdout in readme()


def test_example_snapshot_is_self_identical():
    assert run("diff", "examples/before.yaml", "examples/before.yaml").returncode == 0
