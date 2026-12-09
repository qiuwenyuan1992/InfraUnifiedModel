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
MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
DEFAULT_DSN = "root:@tcp(127.0.0.1:3306)/baseokb"
MIGRATION_LEDGER_DDL = """CREATE TABLE IF NOT EXISTS baseokb_schema_migrations (
  version VARCHAR(64) PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  checksum CHAR(64) NOT NULL,
  applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"""

# Some 2026-12-08 local ledgers recorded the 002 checksum for 003. The required
# procedure exists, so repair only this known historical entry.
HISTORICAL_CHECKSUM_FIXES = {
    "003_review_transition_guard.sql": (
        "3c9e130f1a16b0183205fa5b1a23394e6fa463d01a14b1cad6f5ab81cf85848c",
        "baseokb_assert_review_transition",
    )
}


def migration_checksum(container: str, database: str, version: str, username: str, password: str) -> str | None:
    output = mysql_command(
        container,
        f"USE `{database}`;\nSELECT checksum FROM baseokb_schema_migrations WHERE version='{version}';",
        username,
        password,
    )
    for line in output.splitlines():
        if line and line != "checksum":
            return line
    return None

def mysql_object_exists(container: str, database: str, object_name: str, username: str, password: str) -> bool:
    sql = (
        f"USE `{database}`;\n"
        "SELECT COUNT(*) FROM information_schema.routines "
        f"WHERE routine_schema=DATABASE() AND routine_name='{object_name}';"
    )
    output = mysql_command(container, sql, username, password)
    for line in output.splitlines():
        if line.isdigit():
            return int(line) == 1
    return False


def parse_dsn(dsn: str) -> tuple[str, str, int, str, str, str]:
    if "@tcp(" not in dsn:
        raise ValueError("DSN must look like user:password@tcp(host:port)/database")
    credentials, rest = dsn.split("@tcp(", 1)
    host_port, remainder = rest.split(")", 1)
    database, params = remainder.lstrip("/").split("?", 1) if "?" in remainder else (remainder.lstrip("/"), "")
    username, password = credentials.split(":", 1)
    host, port = host_port.rsplit(":", 1)
    return username, password, host, int(port), database, params


def mysql_command(container: str, sql: str, username: str, password: str) -> str:
    result = subprocess.run(
        ["podman", "exec", "-i", container, "mysql", "--default-character-set=utf8mb4", f"-u{username}", f"-p{password}"],
        input=sql, text=True, capture_output=True, check=False,
    )
    errors = [line for line in result.stderr.splitlines() if "Using a password" not in line]
    if result.returncode:
        raise RuntimeError("\n".join(errors).strip())
    return result.stdout


def database_exists(container: str, database: str, username: str, password: str) -> bool:
    output = mysql_command(container, "SHOW DATABASES;", username, password)
    return database in output.splitlines()


def remove_ledger_ddl(migration_sql: str) -> str:
    marker = "CREATE TABLE baseokb_schema_migrations"
    if marker not in migration_sql:
        return migration_sql
    start = migration_sql.index(marker)
    end = migration_sql.index(";", start) + 1
    return migration_sql[:start] + migration_sql[end:]

def strip_migration_delimiters(migration_sql: str) -> str:
    lines = [line for line in migration_sql.splitlines() if line.strip() not in ("DELIMITER $$", "DELIMITER ;")]
    return "\n".join(lines).replace("END$$", "END;")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--container", default=os.getenv("BASEOKB_MYSQL_CONTAINER", "mysql_docker-mysql_1"))
    parser.add_argument("--dsn", default=os.getenv("BASEOKB_MYSQL_DSN", DEFAULT_DSN))
    args = parser.parse_args()

    username, password, _, _, database, _ = parse_dsn(args.dsn)
    if not database_exists(args.container, database, username, password):
        mysql_command(args.container, f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;", username, password)
        print(f"created database {database}")
    else:
        print(f"database {database} already exists")

    mysql_command(args.container, f"USE `{database}`;\n{MIGRATION_LEDGER_DDL}", username, password)
    applied = set()
    for line in mysql_command(args.container, f"USE `{database}`;\nSELECT version FROM baseokb_schema_migrations;", username, password).splitlines():
        if line and not line.startswith("version"):
            applied.add(line)

    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in applied:
            checksum = hashlib.sha256(path.read_bytes()).hexdigest()
            recorded = migration_checksum(args.container, database, path.name, username, password)
            if recorded != checksum:
                historical_fix = HISTORICAL_CHECKSUM_FIXES.get(path.name)
                if (
                    historical_fix is None
                    or recorded != historical_fix[0]
                    or not mysql_object_exists(args.container, database, historical_fix[1], username, password)
                ):
                    raise RuntimeError(f"migration checksum mismatch for {path.name}")
                mysql_command(
                    args.container,
                    f"USE `{database}`;\n"
                    f"UPDATE baseokb_schema_migrations SET checksum='{checksum}' WHERE version='{path.name}';",
                    username,
                    password,
                )
                print(f"repaired checksum for {path.name}")
            print(f"skip {path.name}")
            continue
        migration_sql = path.read_text(encoding="utf-8")
        migration_sql = remove_ledger_ddl(migration_sql)
        migration_sql = strip_migration_delimiters(migration_sql)
        sql = f"USE `{database}`;\n{migration_sql}\nINSERT INTO baseokb_schema_migrations(version, name, checksum) VALUES ('{path.name}', '{path.stem}', '{checksum}');"
        mysql_command(args.container, sql, username, password)
        print(f"applied {path.name}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
