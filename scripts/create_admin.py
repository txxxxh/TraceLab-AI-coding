"""Provision the first TraceLab administrator from a trusted local terminal."""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException  # noqa: E402
from app import bootstrap_admin  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Create the first administrator")
    parser.add_argument("username")
    parser.add_argument("--name", default="系统管理员")
    args = parser.parse_args()
    password = getpass.getpass("管理员密码: ")
    if password != getpass.getpass("再次输入密码: "):
        parser.error("两次密码不一致")
    try:
        bootstrap_admin(args.username, args.name, password)
    except HTTPException as error:
        parser.error(error.detail)
    print(f"管理员 {args.username} 已创建，请通过 /login 登录。")


if __name__ == "__main__":
    main()
