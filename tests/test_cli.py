import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from raffle import cli
from raffle.storage import Store


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RAFFLE_DATA_DIR", str(tmp_path / "data"))

    def invoke(*args, stdin=None, fail=False):
        stream = io.StringIO(stdin or "")
        stream.isatty = lambda: stdin is None
        monkeypatch.setattr(sys, "stdin", stream)
        code = cli.main(list(args))
        out, err = capsys.readouterr()
        if fail:
            assert code != 0 and not out and err
            return err
        assert code == 0 and not err, err
        return json.loads(out) if "--json" in args else out

    return invoke


def test_headless_entrypoint(tmp_path):
    env = dict(os.environ, RAFFLE_DATA_DIR=str(tmp_path), PYTHONUTF8="1")
    env["PYTHONPATH"] = os.pathsep.join(
        [str(Path(__file__).resolve().parents[1] / "src"), env.get("PYTHONPATH", "")]
    )
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        env.pop(key, None)
    result = subprocess.run(
        [sys.executable, "-m", "raffle", "draw", "--plain"],
        env=env,
        input="王五\n",
        capture_output=True,
        check=True,
        encoding="utf8",
        timeout=15,
    )
    assert result.returncode == 0 and not result.stderr
    assert result.stdout == "王五\n"
    assert not (tmp_path / "raffle.db").exists()


def test_temporary_inputs(run, tmp_path):
    assert run("draw", "张三", "--plain", "--repeat", "-n", "2") == "张三\n张三\n"
    rows = run("draw", "-r", "2", "--json", stdin="张三\n张三\n")
    assert {row["winners"][0]["id"] for row in rows} == {1, 2}
    assert all(row["record_id"] is None for row in rows)
    path = tmp_path / "名单.csv"
    path.write_text("组,姓名\n甲,张三\n乙,王五\n", encoding="utf8")
    opts = ("-f", str(path), "--skip-header", "--layout", "group-first")
    assert run("draw", *opts, "--group", "甲", "--plain") == "张三\n"
    assert "一种来源" in run("draw", "张三", *opts, fail=True)
    run("group", *opts, "--size", "2", "--save", fail=True)
    run("draw", "--manual", "张三", fail=True)
    run("draw", "--json", "--plain", fail=True)
    run("cli", stdin="", fail=True)
    assert not (tmp_path / "data").exists()


def test_excel_source(run, tmp_path):
    from openpyxl import Workbook

    path = tmp_path / "名单.xlsx"
    book = Workbook()
    sheet = book.create_sheet("参赛者")
    sheet.append(["编号", "组名", "姓名"])
    sheet.append([1, "甲", "李四"])
    book.save(path)
    opts = ("--sheet", "参赛者", "--range", "B2:C2", "--layout", "group-first")
    assert run("draw", "-f", str(path), *opts, "--plain") == "李四\n"
    assert not (tmp_path / "data").exists()
    run("import", str(path), *opts)
    assert run("draw", "--group", "甲", "--plain") == "李四\n"


def test_import_draw_history_and_reset(run, tmp_path):
    path = tmp_path / "名单.csv"
    path.write_text(
        "组,姓名\n甲,张三1\n甲,张三1\n甲,王五2\n乙,李四3\n乙,赵六4\n", encoding="utf8"
    )
    opts = (
        "import",
        str(path),
        "--skip-header",
        "--layout",
        "group-first",
        "--dedup",
        "--regex",
        r"(\D+)",
    )
    preview = run(*opts, "--preview", "--json")
    assert preview["duplicates"] == 1 and preview["count"] == 4
    assert not (tmp_path / "data").exists()
    run("list", "create", "一班")
    run(*opts)
    run("draw", "--each-group", "-r", "3", fail=True)
    run("draw", stdin="", fail=True)
    assert run("history", "--json") == []
    rounds = run("draw", "--each-group", "-r", "2", "--json")
    assert [r["remaining"] for r in rounds] == [2, 0]
    assert len({p["id"] for r in rounds for p in r["winners"]}) == 4
    assert all([p["group"] for p in r["winners"]] == ["甲", "乙"] for r in rounds)
    history = run("history", "--search", "张三", "--json")
    assert len(history) == 1
    detail = run("history", "show", "2", "--json")
    assert len(detail["candidates"]) == 2 and detail["settings"]["round"] == 2
    assert detail["list"] == "一班"
    run("draw", fail=True)
    run("reset", stdin="", fail=True)
    assert run("list", "--json")[0]["remaining"] == 0
    run("reset", "--yes")
    assert run("list", "--json")[0]["remaining"] == 4
    assert all(p["count"] == 1 for p in run("stats", "--json"))
    dest = tmp_path / "中奖.json"
    run("export", str(dest))
    assert len(json.loads(dest.read_text(encoding="utf8"))) == 4
    run("export", str(dest), "--log", stdin="", fail=True)
    run("export", str(dest), "--log", "--yes")
    assert len(json.loads(dest.read_text(encoding="utf8"))) == 3


def test_group_and_lock(run, monkeypatch):
    run("list", "create", "甲")
    run("list", "add", "一", "二", "三")
    groups = run("group", "--size", "2", "--json")
    assert list(map(len, groups["groups"])) == [2, 1]
    assert not any(p["group_name"] for p in run("list", "show", "--json"))
    run("group", "-n", "2", "--save")
    assert all(p["group_name"] for p in run("list", "show", "--json"))
    run("group", "-n", "1", "--save", stdin="", fail=True)
    passwords = iter(["密码", "密码", "错误", "密码"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: next(passwords))
    run("list", "lock", "甲")
    run("list", "add", "丙", fail=True)
    run("group", "-n", "2", "--save", "--yes", fail=True)
    run("list", "delete", "甲", "--yes", fail=True)
    run("draw", "-l", "甲")
    run("list", "unlock", "甲", fail=True)
    run("list", "unlock", "甲")
    run("list", "create", "乙")
    run("list", "use", "甲")
    assert run("list", "--json")[0]["current"]
    run("list", "delete", "乙", stdin="", fail=True)
    run("list", "delete", "乙", "--yes")
    assert len(run("list", "--json")) == 1


def test_settings_backup_restore(run, tmp_path):
    run("config", "set", "duration", "3")
    run("config", "set", "volume", "101", fail=True)
    run("config", "set", "duration", "null", fail=True)
    run("list", "add", "甲")
    path = str(tmp_path / "备份.zip")
    run("backup", path)
    run("config", "set", "duration", "0")
    run("import", "-", "--replace", "--yes", stdin="乙\n")
    run("restore", path, stdin="", fail=True)
    assert run("list", "show", "--json")[0]["name"] == "乙"
    info = run("restore", path, "--yes", "--json")
    assert Path(info["backup"]).is_file()
    assert run("config", "--json")["duration"] == 3
    assert run("list", "show", "--json")[0]["name"] == "甲"


def test_interrupted_series_keeps_completed_rounds(run, monkeypatch):
    run("list", "add", "甲", "乙")
    record = Store.record_draw

    def interrupt(store, *args, **kwargs):
        if kwargs["settings"]["round"] == 2:
            raise KeyboardInterrupt
        return record(store, *args, **kwargs)

    monkeypatch.setattr(Store, "record_draw", interrupt)
    run("draw", "-r", "2", "--json", fail=True)
    assert len(run("history", "--json")) == 1
    assert run("list", "--json")[0]["remaining"] == 1


def test_terminal_keys():
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from raffle.terminal import Back, select

    args = cli.parse(["cli", "--no-color"])
    with (
        create_pipe_input() as pipe,
        create_app_session(input=pipe, output=DummyOutput()),
    ):
        pipe.send_text("\x1b[B\r")
        assert select(args, "抽签助手", ["单人", "多人"]) == 1
        pipe.send_text("1")
        assert select(args, "抽签助手", ["单人", "多人"]) == 0
        pipe.send_text("\x1b")
        with pytest.raises(Back):
            select(args, "抽签助手", ["单人"])
