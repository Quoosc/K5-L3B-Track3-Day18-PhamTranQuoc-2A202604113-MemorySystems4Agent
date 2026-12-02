from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from typing import Any

from agent_baseline import live_reply, offline_answer, session_key
from config import LabConfig, load_config
from memory_store import (
    PROFILE_FIELDS,
    STABLE_FACT_CONFIDENCE,
    CompactMemoryManager,
    UserProfileStore,
    estimate_tokens,
    extract_profile_candidates,
    merge_profile_updates,
    summary_facts,
)
from model_provider import build_chat_model


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


_PROFILE_TITLE = "# User"
_TIMESTAMP_PREFIX = "<!-- fact-confirmed-at: "
_LIVE_SYSTEM = (
    "Trả lời bằng tiếng Việt. Khi được hỏi về người dùng, ưu tiên hồ sơ hiện hành. "
    "Tóm tắt và tin nhắn cũ là ngữ cảnh; dùng hồ sơ để giải quyết mâu thuẫn. "
    "Nếu thiếu dữ kiện, hãy nói rằng bạn chưa biết, đừng tự đoán."
)


def _read_profile(text: str) -> tuple[dict[str, str], dict[str, int], list[str]]:
    facts, timestamps, notes = {}, {}, []
    for line in text.splitlines():
        if line.startswith(_TIMESTAMP_PREFIX) and line.endswith(" -->"):
            raw = line[len(_TIMESTAMP_PREFIX):-4]
            try:
                metadata = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(metadata, dict):
                timestamps.update(
                    (key, value) for key, value in metadata.items()
                    if key in PROFILE_FIELDS and type(value) is int
                )
            continue
        key, separator, value = line.removeprefix("- ").partition(": ")
        if line.startswith("- ") and separator and key in PROFILE_FIELDS:
            facts[key] = value
        elif line != _PROFILE_TITLE and line.strip():
            notes.append(line)
    return facts, timestamps, notes


def _profile_text(facts: dict[str, str], notes: list[str]) -> str:
    lines = [f"- {key}: {facts[key]}" for key in PROFILE_FIELDS if key in facts]
    if not lines and not notes:
        return ""
    return "\n".join([_PROFILE_TITLE, *notes, *lines]) + "\n"


class AdvancedAgent:
    """Combine current profile facts, a compact summary and recent messages."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            keep_messages=max(1, self.config.compact_keep_messages),
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.thread_sessions: dict[str, set[str]] = {}
        self.decay_seconds = float(os.getenv("PROFILE_DECAY_SECONDS", "0"))
        if not math.isfinite(self.decay_seconds) or self.decay_seconds < 0:
            raise ValueError("PROFILE_DECAY_SECONDS must be finite and nonnegative")
        self.clock = time.time
        self.langchain_agent = (
            self._maybe_build_langchain_agent()
            if self.config.live_mode and not force_offline
            else None
        )

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        key = session_key(user_id, thread_id)
        if self.langchain_agent is None:
            result = self._reply_offline(user_id, key, message)
        else:
            result = self._reply_live(user_id, key, message)
        response = result["response"]
        self.compact_memory.append(key, "assistant", response)
        self.thread_tokens[thread_id] = self.token_usage(thread_id) + estimate_tokens(message) + estimate_tokens(response)
        self.thread_prompt_tokens[thread_id] = self.prompt_token_usage(thread_id) + result["prompt_tokens"]
        self.thread_sessions.setdefault(thread_id, set()).add(key)
        return result

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(self.compact_memory.compaction_count(key) for key in self.thread_sessions.get(thread_id, ()))

    def _accepted_updates(self, message: str) -> dict[str, str]:
        return {
            key: value
            for key, (value, confidence) in extract_profile_candidates(message).items()
            if confidence >= self.config.confidence_threshold
        }

    def _append_user(self, user_id: str, thread_id: str, message: str) -> None:
        updates = self._accepted_updates(message)
        if updates:
            original = self.profile_store.read_text(user_id)
            facts, timestamps, notes = _read_profile(original)
            if self.decay_seconds:
                now = int(self.clock())
                timestamps.update(dict.fromkeys(updates, now))
            else:
                for key in updates:
                    timestamps.pop(key, None)
            merge_profile_updates(facts, updates)
            updated = _profile_text(facts, notes)
            if timestamps:
                updated += _TIMESTAMP_PREFIX + json.dumps(timestamps, sort_keys=True) + " -->\n"
            if updated != original:
                self.profile_store.write_text(user_id, updated)
        self.compact_memory.append(thread_id, "user", message)

    def _current_profile(self, user_id: str) -> tuple[dict[str, str], list[str], set[str]]:
        facts, timestamps, notes = _read_profile(self.profile_store.read_text(user_id))
        expired = set()
        if self.decay_seconds:
            now = self.clock()
            expired = {
                key for key, last_confirmed in timestamps.items()
                if now - last_confirmed >= self.decay_seconds
            }
            for key in expired:
                facts.pop(key, None)
        return facts, notes, expired

    def _prompt_messages(self, user_id: str, thread_id: str) -> list[dict[str, str]]:
        facts, notes, expired = self._current_profile(user_id)
        context = self.compact_memory.context(thread_id)
        messages = []
        if self.langchain_agent is not None:
            messages.append({"role": "system", "content": _LIVE_SYSTEM})
        if profile := _profile_text(facts, notes):
            messages.append({"role": "system", "content": profile})
        summary = context["summary"]
        if expired:
            summary = "\n".join(
                line for line in summary.splitlines()
                if not any(line.startswith(f"- {key}: ") for key in expired)
            )
        if summary:
            messages.append({"role": "system", "content": summary})
        return messages + context["messages"]

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        self._append_user(user_id, thread_id, message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        return {
            "response": self._offline_response(user_id, thread_id, message),
            "prompt_tokens": prompt_tokens,
            "mode": "offline",
        }

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        return sum(estimate_tokens(item["content"]) for item in self._prompt_messages(user_id, thread_id))

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        profile, _, expired = self._current_profile(user_id)
        context = self.compact_memory.context(thread_id)
        facts = {}
        if self.config.confidence_threshold <= STABLE_FACT_CONFIDENCE:
            facts.update(summary_facts(context["summary"]))
        for item in context["messages"]:
            if item["role"] == "user":
                merge_profile_updates(facts, self._accepted_updates(item["content"]))
        facts.update(profile)
        for key in expired:
            facts.pop(key, None)
        return offline_answer(message, facts)

    def _reply_live(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        self._append_user(user_id, thread_id, message)
        messages = self._prompt_messages(user_id, thread_id)
        result = live_reply(self.langchain_agent, messages)
        return {**result, "prompt_tokens": sum(estimate_tokens(item["content"]) for item in messages)}

    def _maybe_build_langchain_agent(self):
        return build_chat_model(self.config.model)
