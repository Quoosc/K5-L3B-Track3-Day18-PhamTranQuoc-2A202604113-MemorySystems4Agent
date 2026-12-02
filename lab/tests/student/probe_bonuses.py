"""SOL's standalone B1/B2 comparisons. Run directly with Python."""
from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lab/src"))

from agent_advanced import AdvancedAgent
from config import LabConfig
from model_provider import ProviderConfig

_USER = "synthetic-user"


def make_offline_config(state_dir: Path) -> LabConfig:
    model = ProviderConfig("ollama", "unused-offline", 0.0)
    return LabConfig(ROOT, ROOT / "lab/raw-data", state_dir, 96, 2, model, model)


def check_confidence(state_dir: Path) -> None:
    message = "Tôi tên là Gia Hân. Có lẽ tôi thích leo núi."
    noise = "Đà Lạt chỉ là nơi đi họp. Quản lý chỉ là câu đùa."
    question = "Mình tên gì, ở đâu, làm nghề gì và có sở thích gì?"
    print("Same synthetic statements and recall question for both runs.")
    for threshold, stores_hobby in ((0.50, True), (0.70, False)):
        config = replace(make_offline_config(state_dir / str(threshold)), confidence_threshold=threshold)
        agent = AdvancedAgent(config, force_offline=True)
        agent.reply(_USER, "teach", message)
        agent.reply(_USER, "teach", noise)
        text = agent.profile_store.read_text(_USER)
        reopened = AdvancedAgent(config, force_offline=True)
        answer = reopened.reply(_USER, "fresh", question)["response"]
        print(f"threshold={threshold:.2f}, profile={text.splitlines()[1:]}")
        print(f"reopened recall: {answer}")
        for source in (text, answer):
            folded = source.casefold()
            assert "gia hân" in folded
            assert ("leo núi" in folded) is stores_hobby
            assert "đà lạt" not in folded and "quản lý" not in folded
    print("PASS confidence threshold changes persistence and recall after restart.")


def check_decay(state_dir: Path) -> None:
    question = "Mình tên gì và ở đâu?"
    for lifetime in (0, 60):
        config = make_offline_config(state_dir / str(lifetime))
        with patch.dict("os.environ", {"PROFILE_DECAY_SECONDS": str(lifetime)}):
            now = 0

            def restart():
                agent = AdvancedAgent(config, force_offline=True)
                agent.clock = lambda: now
                return agent

            agent = restart()
            agent.reply(_USER, "study", "Tôi tên là Gia Hân. Tôi đang sống ở Pleiku.")
            now = 10
            agent.reply(_USER, "study", "Tôi không còn ở Pleiku, giờ tôi chuyển sang sống ở Tuy Hòa.")
            now = 50
            agent.reply(_USER, "study", "Tôi tên là Gia Hân.")
            print(f"lifetime_seconds={lifetime}, name last confirmed at t=50, correction at t=10")
            for now in (69, 70):
                reopened = restart()
                answer = reopened.reply(_USER, "fresh", question)["response"]
                folded = answer.casefold()
                print(f"t={now} after restart: {answer}")
                assert "gia hân" in folded and "pleiku" not in folded
                assert ("tuy hòa" in folded) is (lifetime == 0 or now == 69)
            folded = agent.reply(_USER, "study", question)["response"].casefold()
            assert "pleiku" not in folded
            assert ("tuy hòa" in folded) is (lifetime == 0)
            print(f"t=70 original thread: {folded}")
    print("PASS the age boundary hides an old fact even after restart and in the original thread.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", choices=("confidence", "decay"))
    selection = parser.parse_args().comparison
    with TemporaryDirectory(prefix="day18-bonus-probe-") as directory:
        with patch.dict("os.environ", {"PROFILE_DECAY_SECONDS": "0"}):
            {"confidence": check_confidence, "decay": check_decay}[selection](Path(directory))
