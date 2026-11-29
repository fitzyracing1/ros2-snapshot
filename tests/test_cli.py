import importlib.util
import json

import pytest

from ros2_snapshot.cli import main
from ros2_snapshot.snapshot import dump


@pytest.fixture
def files(tmp_path, snap, snap2):
    a, b, c = tmp_path / "a.yaml", tmp_path / "b.yaml", tmp_path / "c.yaml"
    snap2["nodes"]["/talker"]["parameters"]["rate"] = 10.0
    dump(snap, str(a))
    dump(snap2, str(b))
    dump(snap, str(c))
    return str(a), str(b), str(c)


def test_diff_exit_codes(files, capsys):
    a, b, c = files
    assert main(["diff", a, c]) == 0
    assert "No differences." in capsys.readouterr().out
    assert main(["diff", a, b]) == 1
    assert "/talker param rate: 1.0 -> 10.0" in capsys.readouterr().out


def test_diff_json_and_markdown(files, capsys):
    a, b, _ = files
    assert main(["diff", "--format", "json", a, b]) == 1
    assert json.loads(capsys.readouterr().out)["summary"] == {"parameter": 1}
    assert main(["diff", "-f", "markdown", a, b]) == 1
    assert "### Parameters" in capsys.readouterr().out


def test_diff_ignore(files, capsys):
    a, b, _ = files
    assert main(["diff", a, b, "--ignore", "param:/talker:rate"]) == 0


def test_diff_missing_file(tmp_path, files, capsys):
    a, _, _ = files
    assert main(["diff", a, str(tmp_path / "nope.yaml")]) == 2
    assert "error:" in capsys.readouterr().err


def test_diff_bad_file(tmp_path, files, capsys):
    a, _, _ = files
    bad = tmp_path / "bad.yaml"
    bad.write_text("snapshot_version: 7\n")
    assert main(["diff", a, str(bad)]) == 2


@pytest.mark.skipif(importlib.util.find_spec("rclpy") is not None, reason="rclpy is available")
def test_save_without_ros_explains(tmp_path, capsys):
    assert main(["save", str(tmp_path / "x.yaml")]) == 2
    assert "rclpy is not importable" in capsys.readouterr().err


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "ros2-snapshot" in capsys.readouterr().out
