from __future__ import annotations

import argparse
import json
import sys
import time
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


_AGENTS = (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent))
_SUITES = (
    ("Standard benchmark", "conversations.json"),
    ("Long-context stress benchmark", "advanced_long_context.json"),
)


def load_conversations(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["conversations"] if isinstance(data, dict) else data


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _matched_count(answer: str, expected: list[str]) -> int:
    normalized = _fold(answer)
    return sum(bool(text) and _fold(text) in normalized for text in expected)


def recall_points(answer: str, expected: list[str]) -> float:
    matched = _matched_count(answer, expected)
    if not matched:
        return 0.0
    return 1.0 if matched == len(expected) else 0.5


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """Reward coverage and an answer between one and forty words."""
    matched = _matched_count(answer, expected)
    if not matched:
        return 0.0
    return 4 * matched / len(expected) + int(1 <= len(answer.split()) <= 40)


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = {conversation["user_id"] for conversation in conversations}
    before = sum(agent.memory_file_size(user) for user in users)
    threads = []
    recall = []
    quality = []
    for index, conversation in enumerate(conversations):
        user = conversation["user_id"]
        training = f"conversation-{index}"
        threads.append(training)
        for message in conversation["turns"]:
            agent.reply(user, training, message)
        for question_index, question in enumerate(conversation["recall_questions"]):
            thread = f"{training}-recall-{question_index}"
            threads.append(thread)
            answer = agent.reply(user, thread, question["question"])["response"]
            recall.append(recall_points(answer, question["expected_contains"]))
            quality.append(heuristic_quality(answer, question["expected_contains"]))
    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=sum(agent.token_usage(thread) for thread in threads),
        prompt_tokens_processed=sum(agent.prompt_token_usage(thread) for thread in threads),
        recall_score=sum(recall) / len(recall) if recall else 0.0,
        response_quality=sum(quality) / len(quality) if quality else 0.0,
        memory_growth_bytes=sum(agent.memory_file_size(user) for user in users) - before,
        compactions=sum(agent.compaction_count(thread) for thread in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    lines = [
        "| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            f"| {row.agent_name} | {row.agent_tokens_only} | {row.prompt_tokens_processed} | "
            f"{row.recall_score:.4f} | {row.response_quality:.4f} | "
            f"{row.memory_growth_bytes} | {row.compactions} |"
        )
    return "\n".join(lines)


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix="day18-offline-") as directory:
        isolated = Path(directory)
        config = replace(load_config(isolated), base_dir=root, data_dir=root / "lab/raw-data")
        for index, (title, filename) in enumerate(_SUITES):
            conversations = load_conversations(config.data_dir / filename)
            rows = []
            for agent_name, agent_type in _AGENTS:
                settings = replace(config, state_dir=isolated / str(index) / agent_name)
                agent = agent_type(settings, force_offline=True)
                rows.append(run_agent_benchmark(agent_name, agent, conversations, settings))
            print(title)
            print(format_rows(rows))
            print()


def _safe_field(value: Any, secrets: tuple[str, ...]) -> str:
    text = str(value)
    for secret in secrets:
        text = text.replace(secret, "[REDACTED]")
    return " ".join(text.split())


def _bonus_live() -> int:
    root = Path(__file__).resolve().parents[2]
    try:
        config = load_config(root)
        if not config.live_mode:
            print("B3 PENDING: live mode requires an explicitly configured provider with credentials.")
            return 1
        secrets = tuple(secret for secret in (config.model.api_key, config.judge_model.api_key) if secret)
        print("Provider:", _safe_field(config.model.provider, secrets))
        print("Model:", _safe_field(config.model.model_name, secrets))
        print("Python:", sys.version.split()[0])
        prompts = (
            "Tôi tên là Gia Hân. Tôi đang sống ở Pleiku.",
            "Tôi không còn ở Pleiku, giờ tôi chuyển sang sống ở Tuy Hòa.",
            "Mình tên gì và hiện tại đang ở đâu?",
        )
        with TemporaryDirectory(prefix="day18-bonus-live-") as directory:
            for mode in ("offline", "live"):
                for name, agent_type in _AGENTS:
                    settings = replace(config, state_dir=Path(directory) / mode / name)
                    agent = agent_type(settings, force_offline=(mode == "offline"))
                    for index, prompt in enumerate(prompts):
                        thread = "training" if index < 2 else "fresh-recall"
                        start = time.perf_counter()
                        result = agent.reply("synthetic-user", thread, prompt)
                        latency = time.perf_counter() - start
                        if result.get("mode") != mode:
                            print(f"B3 PENDING: unexpected mode for {name}.")
                            return 1
                        print(f"{mode} {name} {thread} ({latency:.3f}s)")
                        print("  Prompt:", prompt)
                        print("  Response:", _safe_field(result["response"], secrets))
                        print(
                            "  Tokens: estimate prompt =", result["prompt_tokens"],
                            "| provider input =", result.get("provider_input_tokens"),
                            "| provider output =", result.get("provider_output_tokens"),
                        )
                        if index == 2:
                            print("  Fresh recall:", recall_points(result["response"], ["Gia Hân", "Tuy Hòa"]))
                            print("  Superseded location present:", "pleiku" in _fold(result["response"]))
    except Exception as error:
        print(f"B3 PENDING: live comparison interrupted ({type(error).__name__}).")
        return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Day18 memory benchmark")
    parser.add_argument("--bonus-live", action="store_true", help="compare true live and offline replies")
    if parser.parse_args().bonus_live:
        raise SystemExit(_bonus_live())
    main()
