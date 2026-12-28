"""Regression for historical Persian conversation acceptance on fresh state."""
import json
import shutil
from pathlib import Path

from runtime.app import IranRuntime
from self.persian_conversation_benchmark import PersianConversationBenchmark


def make_runtime(root):
    config = json.loads((Path(__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"] = False
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return IranRuntime(root)


def test_elliptical_why_uses_current_subject_only(tmp_path):
    runtime = make_runtime(tmp_path)
    try:
        runtime.handle("پایتون چیه؟")
        answer = runtime.handle("چرا محبوبه؟")
        assert "پایتون" in answer and "خوانایی" in answer and "UNKNOWN" not in answer
        runtime.handle("حافظه چیه؟")
        answer = runtime.handle("چرا محبوبه؟")
        assert "پایتون" not in answer and "UNKNOWN" in answer
    finally:
        runtime.close()


def test_corrected_subject_stays_active_for_later_followups_and_restart(tmp_path):
    runtime = make_runtime(tmp_path)
    try:
        runtime.handle("پایتون چیه؟")
        runtime.handle("نه، منظورم حافظه بود")
        for query in ("همون قبلی رو ادامه بده", "بیشتر توضیح بده", "همون قبلی رو ادامه بده"):
            answer = runtime.handle(query)
            assert "حافظه" in answer and "پایتون" not in answer
    finally:
        runtime.close()
    runtime = IranRuntime(tmp_path)
    try:
        answer = runtime.handle("همون قبلی رو ادامه بده")
        assert "حافظه" in answer and "پایتون" not in answer
    finally:
        runtime.close()


def test_direct_user_turn_recall_is_not_a_general_knowledge_question(tmp_path):
    runtime = make_runtime(tmp_path)
    try:
        runtime.handle("من برنامه‌نویسی را دوست دارم")
        answer = runtime.handle("من چه چی گفتم؟")
        assert "برنامه‌نویسی" in answer and "UNKNOWN" not in answer
        runtime.handle("من موسیقی را دوست دارم")
        answer = runtime.handle("من چی گفتم؟")
        assert "موسیقی" in answer and "برنامه‌نویسی" not in answer
    finally:
        runtime.close()


def test_historical_benchmark_starts_with_empty_private_state():
    root = PersianConversationBenchmark()._root()
    try:
        assert (root / "data").is_dir()
        assert not list((root / "data").iterdir())
        config = json.loads((root / "config.json").read_text(encoding="utf-8"))
        assert config["language_engine"]["enabled"] is False
    finally:
        shutil.rmtree(root)
