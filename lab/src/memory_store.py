from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile

from vi_text import normalize_text, split_sentences

PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}

_PERSON = r"(?:mình|tôi|tớ|em|anh|chị)"
_PATTERNS = {
    "name": (
        rf"{_PERSON} tên (?:là )?(?P<value>.+)",
        rf"tên (?:của )?{_PERSON} là (?P<value>.+)",
    ),
    "location": (
        rf"{_PERSON} (?:vẫn |đang |hiện(?: tại)? |mới |đã |vừa )*"
        r"(?:(?:chuyển (?:sang|đến|tới|về) )?(?:sống |sinh sống )?ở"
        r"|chuyển (?:đến|tới|về)) (?P<value>.+)",
        rf"(?:nơi ở|chỗ ở)(?: hiện tại)? (?:của )?{_PERSON} là (?P<value>.+)",
        r"(?<!\w)hiện ở (?P<value>.+)",
    ),
    "profession": (
        rf"{_PERSON} (?:đang |hiện(?: tại)? |vẫn )*làm (?:nghề )?(?P<value>.+)",
        r"(?:và |giờ )đang làm (?:nghề )?(?P<value>.+)",
        r"(?:nghề(?: nghiệp)?|công việc)(?: (?:của mình|của tôi|hiện tại))* (?:thì )?(?:vẫn )?là (?P<value>.+)",
        r"(?:giờ|nay|bây giờ) (?:mình |tôi )?chuyển sang(?: làm)? (?!sống\b|sinh sống\b|ở\b)(?P<value>.+)",
    ),
    "response_style": (
        rf"{_PERSON} (?:vẫn )?(?:muốn (?:(?:bạn|câu) )?(?:style )?trả lời|thích cách (?:giải thích|trình bày)) (?P<value>.+)",
        r"(?:hãy|nên) trả lời (?P<value>.+)",
        r"câu trả lời theo dạng (?P<value>.+)",
        r"cách (?:giải thích|trình bày) (?P<value>(?:ngắn gọn|dạng bullet|theo bullet).+)",
    ),
    "interests": (
        rf"{_PERSON} (?:vẫn |còn |đang )*(?:thích|quan tâm(?: nhiều)? (?:đến|tới)) (?P<value>.+)",
    ),
    "favorite_drink": (r"(?:đồ uống|thức uống) yêu thích(?: của \w+)? là (?P<value>.+)",),
    "favorite_food": (r"món ăn yêu thích(?: của \w+)? là (?P<value>.+)",),
    "pet": (
        rf"{_PERSON} (?:đang |có )?nuôi (?P<value>.+)",
        r"thú cưng(?: của \w+)? là (?P<value>.+)",
    ),
}
_FACT_PATTERNS = {
    key: tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)
    for key, patterns in _PATTERNS.items()
}
_QUESTION = re.compile(
    r"\b(?:là gì|làm nghề gì|tên gì|ở đâu|là ai|phải không|nhớ lại|nhắc lại)\b", re.IGNORECASE
)
_NOISE = re.compile(
    r"\b(?:giả sử|ví dụ (?:như|cũ)|nói đùa|câu đùa|đùa rằng|chỉ là nơi|đi họp|công tác|tạm thời|hay là chuyển)\b",
    re.IGNORECASE,
)
_NEGATION = re.compile(
    r"\b(?:không(?: còn| đang)?|chưa|đừng)\s+(?:muốn|thích|nuôi|làm|ở|sống|chuyển)\b",
    re.IGNORECASE,
)
_CORRECTION = re.compile(
    r"\s*(?:[,;:]|\bnhưng\b)\s*(?=(?:nhưng\s+)?(?:thực ra|giờ|bây giờ|hiện tại|nghề(?: nghiệp)?|công việc)\b)",
    re.IGNORECASE,
)
_SHORT_VISIT = re.compile(
    r"\b(?:để (?:dự|tham dự|đi|gặp|họp)|ghé qua|đang ghé|trong ngày|"
    r"(?:vài|mấy|một|hai|\d+)\s+(?:giờ|buổi|ngày|hôm))\b", re.IGNORECASE
)
_TIME_OF_VISIT = re.compile(
    r"\b(?:hôm nay|sáng nay|trưa nay|chiều nay|tối nay|cuối tuần này|tuần này)\b",
    re.IGNORECASE,
)
_RESIDENCE_CUE = re.compile(
    r"\b(?:sống ở|chuyển (?:sang|đến|tới|về)|nơi ở|chỗ ở)\b", re.IGNORECASE
)
_TAILS = {
    "name": r"\s*(?:,|\bvà\s+(?:mình|tôi|đang|hiện)\b)",
    "location": r"\s*(?:,|\b(?:chứ|dù|nhưng|trong giai đoạn|trong năm|để)\b|\bvà\s+(?:đang|làm|mình|tôi)\b)",
    "profession": r"\s*(?:,|\b(?:cho|chứ|nhưng|để|nữa nhé)\b)",
    "response_style": r"\s*\b(?:khi nói về|như mình|thay vì|hơn là)\b",
    "interests": r"\s*(?:\bvà\s+(?:cách|cà phê|trà|đồ uống|món ăn)\b|,\s*(?:và\s+)?cách\b)",
}
_HEDGED = re.compile(r"\b(?:có lẽ|hình như|có vẻ|chắc là)\b", re.IGNORECASE)
_SUMMARY_FACT = re.compile(r"- ([a-z_]+): (.+)")
_MAX_FACT_CHARS = 160
_NOTE_WORDS = 10
STABLE_FACT_CONFIDENCE = 0.9
_BRIEF_STYLE = re.compile(r"\b(?:ngắn(?: gọn)?|súc tích|gọn gàng|gọn)\b", re.IGNORECASE)
_VERBOSE_STYLE = re.compile(r"\b(?:dài(?: hơn)?|chi tiết|đầy đủ)\b", re.IGNORECASE)


def estimate_tokens(text: str) -> int:
    """Estimate one token per four characters, rounding up."""
    return (len(text.strip()) + 3) // 4


@dataclass
class UserProfileStore:
    """Read and write one UTF-8 Markdown file per user."""

    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        encoded_id = user_id.encode("utf-8")
        if not encoded_id or len(encoded_id) > 120 or any(c in user_id for c in "/\\:\0"):
            raise ValueError("Invalid profile user ID")
        if user_id in {".", ".."}:
            raise ValueError("Invalid profile user ID")

        root = self.root_dir.resolve()
        path = root / f"u-{encoded_id.hex()}" / "User.md"
        if path.resolve() != path:
            raise ValueError("Profile path must not redirect")
        return path

    def read_text(self, user_id: str) -> str:
        try:
            return self.path_for(user_id).read_bytes().decode("utf-8")
        except FileNotFoundError:
            return ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temporary_path = Path(temp.name)
        try:
            temporary_path.write_bytes(content.encode("utf-8"))
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        content = self.read_text(user_id)
        if not search_text or search_text not in content:
            return False
        self.write_text(user_id, content.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        try:
            return self.path_for(user_id).stat().st_size
        except FileNotFoundError:
            return 0


def extract_profile_candidates(message: str) -> dict[str, tuple[str, float]]:
    """Find positive first-person assertions and score hedged phrasing lower."""
    facts = {}
    for sentence in split_sentences(message):
        if sentence.endswith("?") or _QUESTION.search(sentence):
            continue
        for clause in _CORRECTION.split(sentence):
            clause = re.split(r"\s+chứ\s+(?=không\b)", clause, maxsplit=1, flags=re.IGNORECASE)[0]
            if _NOISE.search(clause) or _NEGATION.search(clause):
                continue
            score = 0.55 if _HEDGED.search(clause) else STABLE_FACT_CONFIDENCE
            for key, patterns in _FACT_PATTERNS.items():
                for pattern in patterns:
                    match = pattern.search(clause)
                    if match is None:
                        continue
                    if key == "location" and (
                        (_SHORT_VISIT.search(clause) or _TIME_OF_VISIT.search(clause))
                        and not _RESIDENCE_CUE.search(clause[match.start():match.start("value")])
                    ):
                        continue
                    value = match["value"].strip(" .!?;,:")
                    value = re.split(_TAILS.get(key, r"\s*;"), value, maxsplit=1, flags=re.IGNORECASE)[0]
                    value = normalize_text(value).strip(" .!?;,:")
                    if key == "profession" and re.match(r"việc\b", value, re.IGNORECASE):
                        continue
                    if value and len(value) <= _MAX_FACT_CHARS and not _NEGATION.search(value):
                        facts[key] = (value, score)
                        break
    return facts


def extract_profile_updates(message: str) -> dict[str, str]:
    """Return high-confidence stable assertions from a user message."""
    return {
        key: value
        for key, (value, score) in extract_profile_candidates(message).items()
        if score >= STABLE_FACT_CONFIDENCE
    }


def merge_profile_updates(facts: dict[str, str], updates: dict[str, str]) -> None:
    """Retain a brevity preference when a new style only adds another preference."""
    facts_style = facts.get("response_style", "")
    new_style = updates.get("response_style")
    facts.update(updates)
    if not new_style or _VERBOSE_STYLE.search(new_style):
        return
    if _BRIEF_STYLE.search(new_style):
        facts["response_style"] = _BRIEF_STYLE.sub("ngắn gọn", new_style)
    elif _BRIEF_STYLE.search(facts_style):
        facts["response_style"] = "ngắn gọn, " + new_style


def summary_facts(summary: str) -> dict[str, str]:
    facts = {}
    for line in summary.splitlines():
        match = _SUMMARY_FACT.fullmatch(line)
        if match and match[1] in PROFILE_FIELDS:
            facts[match[1]] = match[2]
    return facts


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Carry forward stable facts and keep a bounded set of abbreviated notes."""
    facts = {}
    notes = []
    for message in messages:
        role, content = message["role"], message["content"]
        if role == "summary":
            facts.update(summary_facts(content))
            notes.extend(line for line in content.splitlines() if line.startswith("- Ghi chú: "))
        elif role == "user":
            updates = extract_profile_updates(content)
            merge_profile_updates(facts, updates)
            if not updates and (text := normalize_text(content)):
                excerpt = " ".join(text.split(maxsplit=_NOTE_WORDS)[:_NOTE_WORDS])
                notes.append(f"- Ghi chú: {excerpt[:_MAX_FACT_CHARS]}")
    unique_notes = list(dict.fromkeys(reversed(notes)))
    recent_notes = list(reversed(unique_notes[:max(0, max_items)]))
    lines = [f"- {key}: {value}" for key, value in facts.items()]
    return "\n".join(lines + recent_notes)


@dataclass
class CompactMemoryManager:
    """Keep recent messages and roll older context into a per-thread summary."""

    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        context = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = context["messages"]
        messages.append({"role": role, "content": content})
        keep = max(0, self.keep_messages)
        if len(messages) <= keep:
            return
        tokens = estimate_tokens(context["summary"]) + sum(
            estimate_tokens(message["content"]) for message in messages
        )
        if tokens <= self.threshold_tokens:
            return

        split_at = len(messages) - keep
        older = [{"role": "summary", "content": context["summary"]}] + messages[:split_at]
        context["summary"] = summarize_messages(older)
        context["messages"] = messages[split_at:]
        context["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        context = self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})
        return {**context, "messages": [message.copy() for message in context["messages"]]}

    def compaction_count(self, thread_id: str) -> int:
        return self.context(thread_id)["compactions"]
