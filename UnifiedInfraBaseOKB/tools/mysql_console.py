"""Shared helpers for invoking the local MySQL CLI."""

from __future__ import annotations

import subprocess


def mysql(container: str, sql: str, username: str, password: str) -> str:
    result = subprocess.run(
        ["podman", "exec", "-i", container, "mysql", "--default-character-set=utf8mb4", f"-u{username}", f"-p{password}"],
        input=sql,
        text=True,
        capture_output=True,
        check=False,
    )
    errors = [line for line in result.stderr.splitlines() if "Using a password" not in line]
    if result.returncode:
        raise RuntimeError("\n".join(errors).strip())
    return result.stdout


def parse_tabular(output: str, columns: list[str]) -> list[dict]:
    lines = [line for line in output.splitlines() if line]
    if not lines:
        return []
    if lines[0].split("\t") == columns:
        lines = lines[1:]
    return [dict(zip(columns, line.split("\t"))) for line in lines]


def quote(value: object | None) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    return "'" + text.replace("\\", "\\\\").replace("'", "''").replace("\r", "\\r").replace("\n", "\\n") + "'"
