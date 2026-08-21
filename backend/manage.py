"""单机维护命令：备份、校验与受保护恢复。

Author: Rahab
"""

import argparse
import json
from collections.abc import Sequence

from app.services.backups import (
    create_database_backup,
    inspect_backup_health,
    prune_database_backups,
    restore_database_backup,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="manage.py")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("backup", help="立即生成并校验数据库备份")
    commands.add_parser("check-backup", help="检查最新备份状态")
    restore = commands.add_parser("restore", help="从已校验备份恢复数据库")
    restore.add_argument("path", help=".sql.gz 备份文件路径")
    restore.add_argument(
        "--confirm",
        required=True,
        help="必须完整输入目标数据库名称",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "backup":
        result = {
            "backup": create_database_backup(),
            "retention": prune_database_backups(),
        }
    elif args.command == "check-backup":
        result = inspect_backup_health()
    else:
        result = restore_database_backup(
            args.path,
            confirm_database_name=args.confirm,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
