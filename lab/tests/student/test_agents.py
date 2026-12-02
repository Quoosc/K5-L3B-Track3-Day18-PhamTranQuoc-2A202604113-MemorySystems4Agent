from __future__ import annotations

from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import LabConfig
from memory_store import CompactMemoryManager, UserProfileStore
from model_provider import ProviderConfig


def make_config(tmp_path: Path) -> LabConfig:
    root = Path(__file__).resolve().parents[3]
    model = ProviderConfig("ollama", "unused-offline", 0.0)
    return LabConfig(
        base_dir=root,
        data_dir=root / "lab/raw-data",
        state_dir=tmp_path / "state",
        compact_threshold_tokens=120,
        compact_keep_messages=2,
        model=model,
        judge_model=model,
    )


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    root = make_config(tmp_path).state_dir / "profiles"
    store = UserProfileStore(root)
    path = store.write_text("user-a", "Đà Lạt và Đà Lạt")
    store.write_text("user-b", "Trà Vinh")
    reopened = UserProfileStore(root)
    assert path.read_bytes().decode("utf-8") == "Đà Lạt và Đà Lạt"
    assert reopened.read_text("user-a") == "Đà Lạt và Đà Lạt"
    assert reopened.edit_text("user-a", "Đà Lạt", "Tuy Hòa") is True
    assert reopened.edit_text("user-a", "Nơi không có trong hồ sơ", "x") is False
    assert reopened.read_text("user-a") == "Tuy Hòa và Đà Lạt"
    assert reopened.read_text("user-b") == "Trà Vinh"


def test_compact_trigger(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    manager = CompactMemoryManager(config.compact_threshold_tokens, config.compact_keep_messages)
    messages = [{"role": "user", "content": "Mình tên là Mai An."}]
    for i in range(8):
        messages.append({"role": "user", "content": f"Ghi chú {i}. " + "Nội dung dài để tạo tải prompt. " * 20})
    assert manager.compaction_count("learn") == 0
    for message in messages:
        manager.append("learn", message["role"], message["content"])
    context = manager.context("learn")
    assert context["compactions"] == manager.compaction_count("learn") >= 2
    assert "Mai An" in context["summary"]
    assert context["messages"] == messages[-config.compact_keep_messages:]
    assert manager.compaction_count("other") == 0


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    learned = "Mình tên là Mai An. Mình đang sống ở Đà Lạt."
    question = "Nhắc lại tên và nơi mình đang sống."
    for agent in (baseline, advanced):
        agent.reply("user", "learn", learned)
    same_thread = baseline.reply("user", "learn", question)["response"]
    fresh_thread = baseline.reply("user", "fresh", question)["response"]
    assert "Mai An" in same_thread and "Đà Lạt" in same_thread
    assert "Mai An" not in fresh_thread and "Đà Lạt" not in fresh_thread
    assert baseline.memory_file_size("user") == 0
    reopened = AdvancedAgent(config, force_offline=True)
    recalled = reopened.reply("user", "fresh", question)["response"]
    assert "Mai An" in recalled and "Đà Lạt" in recalled
    assert reopened.memory_file_size("user") > 0


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for i in range(24):
        message = f"Lượt {i}. " + "Đo lượng ngữ cảnh trên cùng một chuỗi hội thoại. " * 18
        for agent in (baseline, advanced):
            agent.reply("user", "long", message)
    assert advanced.compaction_count("long") > 0
    assert 0 < advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")


def test_transient_trip_does_not_replace_residence(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    writer = AdvancedAgent(config, force_offline=True)
    writer.reply("resident", "learn", "Mình đang sống ở Huế.")
    writer.reply("resident", "learn", "Hôm nay mình ở Hội An để dự họp một buổi.")

    question = "Hiện tại mình sống ở đâu?"
    reopened = AdvancedAgent(config, force_offline=True)
    profile = reopened.profile_store.read_text("resident")
    answer = reopened.reply("resident", "fresh", question)["response"]
    for evidence in (profile, answer):
        assert "Huế" in evidence and "Hội An" not in evidence

    reopened.reply("resident", "learn", "Chiều nay mình ở Hải Phòng gặp đối tác.")
    assert reopened.profile_store.read_text("resident") == profile
    reopened.reply("resident", "learn", "Hôm nay mình đã chuyển đến sống ở Tuy Hòa.")
    reopened.reply("resident", "learn", "Mình từng sống ở Huế phải không?")
    reopened.reply("other-user", "learn", "Mình đang sống ở Trà Vinh.")
    again = AdvancedAgent(config, force_offline=True)
    current = again.profile_store.read_text("resident")
    recall = again.reply("resident", "fresh", question)["response"]
    for evidence in (current, recall):
        assert "Tuy Hòa" in evidence
        assert all(city not in evidence for city in ("Huế", "Hội An", "Hải Phòng", "Trà Vinh"))
    other = again.reply("other-user", "fresh", question)["response"]
    assert "Trà Vinh" in other and "Tuy Hòa" not in other
