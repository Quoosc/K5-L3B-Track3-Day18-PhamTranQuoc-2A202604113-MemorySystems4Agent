"""Standalone CP1–CP4 API checks prepared by SOL."""
from __future__ import annotations

import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from probe_bonuses import make_offline_config
from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from benchmark import heuristic_quality, recall_points, run_agent_benchmark
from memory_store import CompactMemoryManager, UserProfileStore, estimate_tokens, extract_profile_updates

def check_memory(config):
    for text in ("", "  ", "ữ", "Một ghi chú."):
        count = estimate_tokens(text)
        assert type(count) is int
        assert count == estimate_tokens(text) and (count > 0) == bool(text.strip())
    store = UserProfileStore(config.state_dir / "profiles")
    assert isinstance(store.read_text("pilot-a"), str)
    path = store.write_text("pilot-a", "Pleiku và Pleiku")
    assert path == store.path_for("pilot-a") and path.name == "User.md"
    assert path.resolve().is_relative_to(store.root_dir.resolve())
    assert store.write_text("pilot-b", "Tuy Hòa") != path
    assert store.edit_text("pilot-a", "Pleiku", "Buôn Hồ") is True
    assert store.edit_text("pilot-a", "Vắng", "x") is False
    reopened = UserProfileStore(store.root_dir)
    assert reopened.read_text("pilot-a") == "Buôn Hồ và Pleiku"
    assert reopened.read_text("pilot-b") == "Tuy Hòa"
    assert reopened.file_size("pilot-a") == len("Buôn Hồ và Pleiku".encode("utf-8"))
    for user in ("../outside", "..\\outside", str(config.state_dir.resolve() / "outside")):
        try:
            candidate = store.path_for(user)
        except ValueError:
            continue
        assert candidate.resolve().is_relative_to(store.root_dir.resolve())
    assert extract_profile_updates("Mình còn ở Pleiku không?") == {}
    assert "pleiku" in " ".join(extract_profile_updates("Mình đang sống ở Pleiku.").values()).casefold()

    manager = CompactMemoryManager(threshold_tokens=90, keep_messages=2)
    older = ["Tôi tên là Gia Hân."]
    older.extend(("Ghi chú kỹ thuật dài để đo ngữ cảnh. " * 12) + str(i) for i in range(12))
    for message in older:
        manager.append("training", "user", message)
    context = manager.context("training")
    assert context["compactions"] == manager.compaction_count("training") >= 2
    assert "gia hân" in context["summary"].casefold()
    assert context["messages"] == [{"role": "user", "content": message} for message in older[-2:]]
    previous = sum(map(estimate_tokens, older[:-2]))
    summary = estimate_tokens(context["summary"])
    assert 0 < summary < previous
    assert manager.compaction_count("fresh") == 0 and manager.context("fresh")["messages"] == []
    print(f"CP1 PASS estimator, UTF-8 CRUD, isolation, paths and extraction. Summary {summary}/{previous} tokens, {context['compactions']} compactions.")


def run_baseline(agent):
    messages = ("Tôi tên là Gia Hân.", "Mình tên gì?")
    history = []
    answers = []
    total_turn = total_prompt = 0
    assert agent.token_usage("absent") == agent.prompt_token_usage("absent") == 0
    for message in messages:
        history.append(message)
        total_prompt += sum(map(estimate_tokens, history))
        result = agent.reply("a", "main", message)
        answer = result["response"]
        history.append(answer)
        answers.append(answer)
        total_turn += estimate_tokens(message) + estimate_tokens(answer)
        assert agent.token_usage("main") == total_turn
        assert agent.prompt_token_usage("main") == total_prompt
    assert "gia hân" in answers[-1].casefold()
    assert "gia hân" not in agent.reply("a", "fresh", "Mình tên gì?")["response"].casefold()
    assert "gia hân" not in agent.reply("b", "main", "Mình tên gì?")["response"].casefold()
    assert agent.memory_file_size("a") == 0 and not list(agent.config.state_dir.rglob("User.md"))
    return answers, total_turn, total_prompt

def check_baseline(config):
    observed = run_baseline(BaselineAgent(config, force_offline=True))
    assert observed == run_baseline(BaselineAgent(config, force_offline=True))
    print("CP2 PASS same-thread recall, fresh-thread and cross-user isolation, no User.md")
    print(f"CP2 PASS per-turn accounting and replay: {observed[1]} conversation tokens, {observed[2]} prompt tokens")


def check_advanced(config):
    agent = AdvancedAgent(config, force_offline=True)
    total = 0
    for message in (
        "Tôi tên là Gia Hân. Tôi đang sống ở Pleiku. Tôi làm kiểm thử phần mềm.",
        "Tôi không còn ở Pleiku, giờ tôi chuyển sang sống ở Tuy Hòa.",
        "Huế chỉ là nơi đi họp. Giám đốc chỉ là câu đùa.",
        "Mình có sống ở Pleiku không?",
    ):
        result = agent.reply("a", "training", message)
        total += estimate_tokens(message) + estimate_tokens(result["response"])
        assert agent.token_usage("training") == total
    agent.reply("b", "training", "Tôi tên là Khánh Ly. Tôi đang sống ở Trà Vinh. Tôi làm thiết kế.")
    reopened = AdvancedAgent(config, force_offline=True)
    question = "Mình tên gì, ở đâu và làm nghề gì?"
    answer = reopened.reply("a", "fresh", question)
    folded = answer["response"].casefold()
    for text in ("gia hân", "tuy hòa", "kiểm thử phần mềm"):
        assert text in folded, answer
    for text in ("pleiku", "huế", "giám đốc", "trà vinh", "khánh ly"):
        assert text not in folded, answer
    profile = reopened.profile_store.read_text("a")
    assert "Tuy Hòa" in profile and "Pleiku" not in profile
    assert "trà vinh" in reopened.reply("b", "fresh", question)["response"].casefold()
    assert answer["prompt_tokens"] == estimate_tokens(profile) + estimate_tokens(question)
    print("CP3 PASS reload, same thread names across users, correction, questions and noise")
    print("Reopened A:", answer["response"])
    print(f"Fresh prompt: {answer['prompt_tokens']} tokens including persistent profile and current question")
    base = BaselineAgent(config, force_offline=True)
    for index in range(24):
        message = ("Bối cảnh dài để kiểm tra tải prompt ở các lượt kế tiếp. " * 13) + str(index)
        base.reply("a", "long", message)
        reopened.reply("a", "long", message)
    compact = reopened.compaction_count("long")
    before = base.prompt_token_usage("long")
    after = reopened.prompt_token_usage("long")
    assert compact >= 2 and 0 < after < before
    print(f"CP3 PASS equal long inputs: Baseline {before}, Advanced {after}, {compact} compactions")

def check_benchmark(config):
    class SpyAgent:
        def __init__(self):
            self.calls = []
            self.threads = set()
            self.learned = {}

        def reply(self, user, thread, message):
            assert isinstance(message, str)
            self.calls.append((user, thread, message))
            assert thread not in self.threads
            self.threads.add(thread)
            if message.startswith("teach"):
                self.learned[user] = message.partition("-")[2]
            return {"response": self.learned.get(user, "")}

        def memory_file_size(self, user):
            return len(self.learned.get(user, "").encode("utf-8"))

        def token_usage(self, thread):
            return 7 if thread in self.threads else 0

        def prompt_token_usage(self, thread):
            return 11 if thread in self.threads else 0

        def compaction_count(self, thread):
            return int(thread in self.threads)

    items = [
        {"user_id": "a", "turns": ["teach-Pleiku"], "recall_questions": [
            {"question": "r1", "expected_contains": ["Pleiku"]},
            {"question": "r2", "expected_contains": ["Pleiku"]},
        ]},
        {"user_id": "a", "turns": ["teach-Tuy Hòa"], "recall_questions": [
            {"question": "r3", "expected_contains": ["Tuy Hòa"]},
        ]},
    ]
    spy = SpyAgent()
    row = run_agent_benchmark("Spy", spy, items, config)
    assert [call[2] for call in spy.calls] == ["teach-Pleiku", "r1", "r2", "teach-Tuy Hòa", "r3"]
    assert (row.agent_tokens_only, row.prompt_tokens_processed, row.compactions) == (35, 55, 5)
    assert row.recall_score == 1 and row.memory_growth_bytes == len("Tuy Hòa".encode("utf-8"))
    assert recall_points(unicodedata.normalize("NFD", "HUẾ"), ["huế"]) == 1
    assert recall_points("Huế", ["huế", "python"]) == 0.5
    assert recall_points("Huế", []) == recall_points("Huế", ["python"]) == 0
    assert heuristic_quality("Huế", ["huế", "python"]) == 3
    assert heuristic_quality("Huế", ["huế"]) == 5
    print("CP4 PASS fresh recall threads, interleaved training and recall, counters include all threads, NFC and score bounds.")


if __name__ == "__main__":
    with patch.dict("os.environ", {"PROFILE_DECAY_SECONDS": "0"}):
        for check in (check_memory, check_baseline, check_advanced, check_benchmark):
            with TemporaryDirectory(prefix="day18-api-probe-") as directory:
                check(make_offline_config(Path(directory)))
