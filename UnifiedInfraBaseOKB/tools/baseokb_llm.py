#!/usr/bin/env python3
"""Generate audited BaseOKB scenario proposal drafts with an OpenAI-compatible API."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from tools.baseokb_scenario_proposals import load_context, save_proposal, update_proposal
from tools.mysql_console import quote

PROMPT_VERSION = "baseokb-scenario-proposal-v1"
CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.yaml"
REQUEST_TIMEOUT_SECONDS = 120
SYSTEM_PROMPT = """You create BaseOKB fault scenario proposals.
Return one JSON object only. Do not return Markdown or explanations.
Allowed fields: scenario_id, base_scenario_id, name, description, involved_types, relation_ids.
Use only type IDs and relation IDs from CONTEXT. Type entries are id|Chinese name.
Do not invent IDs or conditions.
scenario_id must start with sc_. base_scenario_id must be null for a new scenario.
Write name and description in Chinese. Keep the scenario specific and verifiable."""


class LlmClient:
    def __init__(self) -> None:
        config = load_llm_config(CONFIG_PATH)
        self.base_url = config.get("base_url", "").rstrip("/")
        self.api_key = config.get("api_key", "")
        self.model = config.get("model", "")

    def available(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    def complete(self, context: str, request: str, current_draft: str = "") -> dict:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"CONTEXT\n{context}\n\nCURRENT_DRAFT\n{current_draft or '(none)'}\n\nUSER_REQUEST\n{request}"},
        ]
        payload = {"model": self.model, "messages": messages, "temperature": 0}
        try:
            import httpx
        except ImportError:
            from urllib.request import Request, urlopen

            request_object = Request(
                f"{self.base_url}/chat/completions",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request_object, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                result = json.loads(response.read().decode("utf-8"))
        else:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
            timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            result = response.json()
        return llm_response(result)

    def request_messages(self, context: str, request: str, current_draft: str = "") -> list[dict[str, str]]:
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"CONTEXT\n{context}\n\nCURRENT_DRAFT\n{current_draft or '(none)'}\n\nUSER_REQUEST\n{request}"},
        ]


def llm_response(result: dict) -> dict:
    usage = result.get("usage") or {}
    content = result["choices"][0]["message"]["content"]
    return {
        "content": content,
        "usage": {
            "total_tokens": usage.get("total_tokens"),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
        },
    }



def mysql(container: str, database: str, sql: str, username: str, password: str) -> str:
    result = subprocess.run(
        ["podman", "exec", "-i", container, "mysql", "--default-character-set=utf8mb4", f"-u{username}", f"-p{password}"],
        input=f"USE `{database}`;\n{sql}",
        text=True,
        capture_output=True,
        check=False,
    )
    errors = [line for line in result.stderr.splitlines() if "Using a password" not in line]
    if result.returncode:
        raise RuntimeError("\n".join(errors).strip())
    return result.stdout


def load_llm_config(path: Path) -> dict:
    if not path.is_file():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    llm = parse_config_section(lines)
    if not isinstance(llm, dict):
        raise RuntimeError("BaseOKB config must contain an llm section")
    return llm


def parse_config_section(lines: list[str]) -> dict[str, str]:
    section: dict[str, str] = {}
    in_llm = False
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line.startswith((" ", "\t")) and stripped.endswith(":"):
            in_llm = stripped == "llm:"
            continue
        if in_llm and ":" in stripped:
            key, _, value = stripped.partition(":")
            section[key.strip()] = value.strip().strip("'\"")
    return section


def compact_context(context: dict) -> str:
    lines = ["TYPES"]
    for l2_type, name in sorted(context["type_names"].items()):
        lines.append(f"{l2_type}|{name}")
    lines.append("")
    lines.append("RELATIONS relation_id|type|from|to")
    for relation_id, relation in sorted(context["relations"].items()):
        lines.append(
            f"{relation_id}|{relation['relation_type']}|{relation['from_type']}|{relation['to_type']}"
        )
    lines.append("")
    lines.append("EXISTING_SCENARIOS")
    lines.extend(sorted(context["scenario_ids"]))
    return "\n".join(lines)


def parse_draft(content: str) -> dict:
    text = content.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(text)


def record_generation(
    container: str,
    database: str,
    snapshot_id: str,
    actor: str,
    prompt: str,
    output: str,
    usage: dict,
    model: str,
    proposal_id: int | None,
    error: str | None,
    username: str,
    password: str,
) -> int:
    prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    output_hash = hashlib.sha256(output.encode("utf-8")).hexdigest()
    sql = (
        "INSERT INTO baseokb_llm_generations("
        "snapshot_id,actor,prompt_version,model,context_sha256,output_sha256,prompt,output,proposal_id,"
        "total_tokens,prompt_tokens,completion_tokens,error"
        ") VALUES ("
        f"{quote(snapshot_id)},{quote(actor)},{quote(PROMPT_VERSION)},{quote(model)},{quote(prompt_hash)},"
        f"{quote(output_hash)},{quote(prompt)},{quote(output)},{proposal_id if proposal_id is not None else 'NULL'},"
        f"{usage.get('total_tokens') or 'NULL'},{usage.get('prompt_tokens') or 'NULL'},"
        f"{usage.get('completion_tokens') or 'NULL'},{quote(error)});\n"
        "SELECT LAST_INSERT_ID();"
    )
    output_result = mysql(container, database, sql, username, password)
    lines = [line for line in output_result.splitlines() if line and line != "LAST_INSERT_ID()"]
    if not lines:
        raise RuntimeError("LLM generation insert did not return generation_id")
    return int(lines[-1])

def record_generation_messages(
    container: str,
    database: str,
    generation_id: int,
    messages: list[dict[str, str]],
    username: str,
    password: str,
) -> None:
    if not messages:
        return
    values = []
    for message in messages:
        values.append(
            f"({generation_id},{quote(message['role'])},{quote(message['content'])})"
        )
    sql = (
        "INSERT INTO baseokb_llm_generation_messages(generation_id,role,content) VALUES "
        + ",".join(values)
        + ";"
    )
    mysql(container, database, sql, username, password)


def generate_proposal(
    container: str,
    database: str,
    snapshot_id: str,
    request: str,
    current_draft: dict | None,
    actor: str,
    username: str,
    password: str,
    client: LlmClient | None = None,
) -> dict:
    if not request.strip():
        raise ValueError("request is required")
    if not client:
        client = LlmClient()
    if not client.available():
        raise RuntimeError("LLM is not configured")

    context = load_context(container, database, snapshot_id, username, password)
    prompt = compact_context(context)
    request_messages = client.request_messages(
        prompt,
        request,
        json.dumps(current_draft or {}, ensure_ascii=False, sort_keys=True),
    )
    output = ""
    usage: dict = {}
    proposal_id = None
    error = None
    try:
        result = client.complete(prompt, request, json.dumps(current_draft or {}, ensure_ascii=False, sort_keys=True))
        output = result["content"]
        usage = result["usage"]
        payload = parse_draft(output)
        payload["origin"] = "ai"
        if current_draft and current_draft.get("proposal_id"):
            saved = update_proposal(
                container,
                database,
                snapshot_id,
                int(current_draft["proposal_id"]),
                payload,
                actor,
                int(current_draft["lock_version"]),
                username,
                password,
            )
        else:
            saved = save_proposal(
                container,
                database,
                snapshot_id,
                payload,
                actor,
                username,
                password,
            )
        proposal_id = saved["proposal_id"]
        generation_id = record_generation(
            container,
            database,
            snapshot_id,
            actor,
            prompt,
            output,
            usage,
            client.model,
            proposal_id,
            None,
            username,
            password,
        )
        record_generation_messages(
            container,
            database,
            generation_id,
            request_messages,
            username,
            password,
        )
        return {
            "status": "generated",
            "generation_id": generation_id,
            **saved,
            "llm": {
                "generation_id": generation_id,
                "model": client.model,
                "prompt_version": PROMPT_VERSION,
                "messages": request_messages,
                "output": output,
                "usage": usage,
            },
        }
    except Exception as exc:
        error = str(exc)
        record_generation(
            container, database, snapshot_id, actor, prompt, output, usage,
            client.model, proposal_id, error, username, password,
        )
        raise
