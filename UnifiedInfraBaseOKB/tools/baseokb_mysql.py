#!/usr/bin/env python3
"""Create and migrate the independent BaseOKB MySQL schema."""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = MODULE_DIR / "migrations"
DEFAULT_DSN = "root:123456@tcp(127.0.0.1:3306)/baseokb"


def parse_dsn(dsn: str) -> tuple[str, str, int, str, str, str]:
    if "@tcp(" not in dsn:
        raise ValueError("DSN must look like user:password@tcp(host:port)/database")
    credentials, rest = dsn.split("@tcp(", 1)
    host_port, remainder = rest.split(")", 1)
    database, params = remainder.lstrip("/").split("?", 1) if "?" in remainder else (remainder.lstrip("/"), "")
    username, password = credentials.split(":", 1)
    host, port = host_port.rsplit(":", 1)
    return username, password, host, int(port), database, params


def mysql_command(container: str, sql: str) -> str:
    result = subprocess.run(
        ["podman", "exec", "-i", container, "mysql", "--default-character-set=utf8mb4", "-uroot", "-p123456"],
        input=sql, text=True, capture_output=True, check=False,
    )
    errors = [line for line in result.stderr.splitlines() if "Using a password" not in line]
    if result.returncode:
        raise RuntimeError("\n".join(errors).strip())
    return result.stdout


def database_exists(container: str, database: str) -> bool:
    output = mysql_command(container, "SHOW DATABASES;")
    return database in output.splitlines()


def fetch_one(container: str, sql: str) -> str | None:
    rows = mysql_command(container, sql + "\n").splitlines()
    for line in rows:
        if line and not line.startswith(("Database", "version", "name")):
            return line.split("\t")[0]
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--container", default=os.getenv("BASEOKB_MYSQL_CONTAINER", "mysql_docker-mysql_1"))
    parser.add_argument("--dsn", default=os.getenv("BASEOKB_MYSQL_DSN", DEFAULT_DSN))
    args = parser.parse_args()

    _, _, _, _, database, _ = parse_dsn(args.dsn)
    if not database_exists(args.container, database):
        mysql_command(args.container, f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
        print(f"created database {database}")
    else:
        print(f"database {database} already exists")

    mysql_command(args.container, f"USE `{database}`;\nCREATE TABLE IF NOT EXISTS baseokb_schema_migrations (version VARCHAR(64) PRIMARY KEY, name VARCHAR(255) NOT NULL, checksum CHAR(64) NOT NULL, applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;")
    applied = set()
    for line in mysql_command(args.container, f"USE `{database}`;\nSELECT version FROM baseokb_schema_migrations;").splitlines():
        if line and not line.startswith("version"):
            applied.add(line)

    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in applied:
            print(f"skip {path.name}")
            continue
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        migration_sql = path.read_text(encoding="utf-8")
        if path.name == "001_init_baseokb.sql":
            start = migration_sql.index("CREATE TABLE baseokb_schema_migrations")
            end = migration_sql.index(";", start) + 1
            migration_sql = migration_sql[:start] + migration_sql[end:]
        sql = f"USE `{database}`;\nSTART TRANSACTION;\n{migration_sql}\nINSERT INTO baseokb_schema_migrations(version, name, checksum) VALUES ('{path.name}', 'init', '{checksum}');\nCOMMIT;"
        mysql_command(args.container, sql)
        print(f"applied {path.name}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
