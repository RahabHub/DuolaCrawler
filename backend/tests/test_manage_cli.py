"""单机维护命令入口测试。

Author: Rahab
"""

import json

import manage


def test_restore_command_forwards_explicit_database_confirmation(
    monkeypatch,
    capsys,
):
    captured = {}

    def fake_restore(path, *, confirm_database_name):
        captured.update(path=path, confirmation=confirm_database_name)
        return {"status": "restored", "database": "duola"}

    monkeypatch.setattr(manage, "restore_database_backup", fake_restore)

    exit_code = manage.main([
        "restore",
        "backups/duola.sql.gz",
        "--confirm",
        "duola",
    ])

    assert exit_code == 0
    assert captured == {
        "path": "backups/duola.sql.gz",
        "confirmation": "duola",
    }
    assert json.loads(capsys.readouterr().out)["status"] == "restored"
