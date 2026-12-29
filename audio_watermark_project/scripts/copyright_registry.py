"""版权登记与媒体检测命令行入口。"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.database.registry import Registry, DuplicateRegistration
from src.database.detection import inspect_media
from src.video import FFmpegError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data/registry/works.sqlite3")
    subs = parser.add_subparsers(dest="command", required=True)
    register = subs.add_parser("register")
    register.add_argument("identifier")
    for field in ("title", "holder", "source-name"):
        register.add_argument("--" + field, required=True)
    register.add_argument("--algorithm", default="cross_frame@30ba001")
    register.add_argument("--notes", default="")
    subs.add_parser("lookup").add_argument("identifier")
    subs.add_parser("list")
    subs.add_parser("detect").add_argument("media", type=Path)
    args = parser.parse_args()
    code = 0
    try:
        db = Registry(args.db)
        if args.command == "register":
            result = db.register(args.identifier, args.title, args.holder, args.source_name,
                                 args.algorithm, args.notes)
        elif args.command == "list":
            result = db.list_works()
        elif args.command == "lookup":
            record = db.lookup(args.identifier)
            result = dict(status="registered" if record else "unregistered", record=record)
        else:
            result = inspect_media(args.media, db)
    except DuplicateRegistration as exc:
        result, code = dict(status="duplicate", message=str(exc)), 2
    except (ValueError, OSError, sqlite3.Error, FFmpegError) as exc:
        result, code = dict(status="error", message=str(exc)), 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
