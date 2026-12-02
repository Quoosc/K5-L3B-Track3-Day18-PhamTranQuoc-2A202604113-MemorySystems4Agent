from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from config import LabConfig, load_config
from memory_store import PROFILE_FIELDS, estimate_tokens, extract_profile_updates, merge_profile_updates
from model_provider import build_chat_model, input_tokens_from_usage, message_text
from vi_text import normalize_text


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


_RECALL_FIELDS = {
    "name": r"\b(?:tên|mình là ai)\b",
    "location": (
        r"\b(?:nơi (?:(?:mình|tôi|tớ|em|bạn) )?"
        r"(?:đang |hiện(?: tại)? )?(?:ở|sống|sinh sống)"
        r"|chỗ ở|ở đâu|sống (?:ở|tại)|còn ở|đang ở)\b"
    ),
    "profession": r"\b(?:nghề(?: nghiệp)?|công việc|làm gì|làm nghề)\b",
    "response_style": r"\b(?:style|phong cách|kiểu trả lời|cách (?:giải thích|trả lời|trình bày))\b",
    "interests": r"\b(?:mối quan tâm|quan tâm|sở thích)\b",
    "favorite_drink": r"\b(?:(?:đồ|thức) uống|uống gì)\b",
    "favorite_food": r"\b(?:món ăn|ăn gì)\b",
    "pet": r"\b(?:thú cưng|nuôi (?:con|bé|gì))\b",
}
_RECALL_REQUEST = re.compile(r"\b(?:nhắc lại|nhớ lại|tóm tắt|nhắc ngắn gọn)\b")
_NO_FACTS = "Mình chưa có thông tin đó."
_ACKNOWLEDGEMENT = "Mình đã ghi nhận."


def session_key(user_id: str, thread_id: str) -> str:
    """Use an unambiguous key even when user and thread contain punctuation."""
    return f"{len(user_id)}:{user_id}{thread_id}"


def history_facts(messages: list[dict[str, str]]) -> dict[str, str]:
    facts = {}
    for message in messages:
        if message["role"] == "user":
            merge_profile_updates(facts, extract_profile_updates(message["content"]))
    return facts


def offline_answer(message: str, facts: dict[str, str]) -> str:
    inquiry = normalize_text(message).casefold()
    if "?" not in inquiry and not _RECALL_REQUEST.search(inquiry):
        return _ACKNOWLEDGEMENT
    fields = [key for key, pattern in _RECALL_FIELDS.items() if re.search(pattern, inquiry)]
    if not fields and "về mình" in inquiry:
        fields = list(PROFILE_FIELDS)
    answer = [f"{PROFILE_FIELDS[key]}: {facts[key]}" for key in fields if key in facts]
    if answer:
        return ". ".join(answer) + "."
    return _NO_FACTS


def live_reply(model, messages: list[dict[str, str]]) -> dict[str, Any]:
    result = model.invoke([(message["role"], message["content"]) for message in messages])
    answer = message_text(result)
    if not answer.strip():
        raise RuntimeError("Live provider returned an empty response")
    usage = getattr(result, "usage_metadata", None) or {}
    return {
        "response": answer,
        "mode": "live",
        "provider_input_tokens": input_tokens_from_usage([result]),
        "provider_output_tokens": usage.get("output_tokens"),
    }


class BaselineAgent:
    """Keep full conversational context in RAM for each user and thread."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self.thread_sessions: dict[str, set[str]] = {}
        self.langchain_agent = (
            self._maybe_build_langchain_agent()
            if self.config.live_mode and not force_offline
            else None
        )

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        key = session_key(user_id, thread_id)
        session = self.sessions.setdefault(key, SessionState())
        messages = [*session.messages, {"role": "user", "content": message}]
        prompt_tokens = sum(estimate_tokens(item["content"]) for item in messages)
        if self.langchain_agent is None:
            result = self._reply_offline(key, message)
        else:
            result = live_reply(self.langchain_agent, messages)
        response = result["response"]
        session.messages = [*messages, {"role": "assistant", "content": response}]
        session.token_usage += estimate_tokens(message) + estimate_tokens(response)
        session.prompt_tokens_processed += prompt_tokens
        self.thread_sessions.setdefault(thread_id, set()).add(key)
        return {**result, "prompt_tokens": prompt_tokens}

    def token_usage(self, thread_id: str) -> int:
        return sum(self.sessions[key].token_usage for key in self.thread_sessions.get(thread_id, ()))

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(
            self.sessions[key].prompt_tokens_processed
            for key in self.thread_sessions.get(thread_id, ())
        )

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        facts = history_facts(self.sessions[thread_id].messages)
        merge_profile_updates(facts, extract_profile_updates(message))
        return {"response": offline_answer(message, facts), "mode": "offline"}

    def _maybe_build_langchain_agent(self):
        return build_chat_model(self.config.model)
