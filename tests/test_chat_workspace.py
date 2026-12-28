"""Exercise the user's actual Qt chat controls rather than merely source markers."""
import json
import time
from pathlib import Path

import pytest
QtWidgets = pytest.importorskip('PySide6.QtWidgets')
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
import gui
import core.offline_voice


class Voice:
    def __init__(self):
        self.spoken = []
    def prepare(self): pass
    def cancel(self): pass
    def listen(self): return {'ok': True, 'text': '۲ + ۳ چند میشه؟'}
    def speak(self, text):
        self.spoken.append(text)
        return {'ok': True, 'played': True}


def wait(app, window):
    deadline = time.monotonic() + 5
    while window.busy or window._jobs:
        assert time.monotonic() < deadline
        app.processEvents()
        time.sleep(.005)
    app.processEvents()


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    cfg = json.loads((Path(__file__).parents[1] / 'config.json').read_text(encoding='utf-8-sig'))
    cfg['language_engine']['enabled'] = False
    (tmp_path / 'config.json').write_text(json.dumps(cfg), encoding='utf-8')
    voice = Voice()
    monkeypatch.setattr(core.offline_voice, 'create_offline_voice', lambda root: (voice, ''))
    monkeypatch.setattr(gui, 'ROOT', tmp_path)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    win = gui.ChatWindow()
    win.autonomy_timer.stop(); win.chatgpt_review_timer.stop()
    win.resize(1024, 650); win.show(); app.processEvents()
    try:
        yield app, win, voice
    finally:
        wait(app, win); win.close(); app.processEvents()


def test_text_default_is_silent_mic_is_spoken_and_next_text_stays_silent(workspace):
    app, win, voice = workspace
    assert not win.voice_read.isChecked()
    win.input.setPlainText('۷ + ۴ چند میشه؟')
    QTest.mouseClick(win.send, Qt.MouseButton.LeftButton)
    wait(app, win)
    assert win.last_answer == '11' and voice.spoken == []
    QTest.mouseClick(win.voice_button, Qt.MouseButton.LeftButton)
    wait(app, win)
    assert win.last_answer == '5' and voice.spoken == ['5']
    win.input.setPlainText('۸ + ۹ چند میشه؟')
    QTest.keyClick(win.input, Qt.Key.Key_Return)
    wait(app, win)
    assert win.last_answer == '17' and voice.spoken == ['5']
    assert '17' in win.chat.toPlainText()
    win.play_answer.trigger(); wait(app, win)
    assert voice.spoken == ['5', '17']
    win.voice_read.setChecked(True)
    win.input.setPlainText('۱۰ + ۱ چند میشه؟'); QTest.mouseClick(win.send, Qt.MouseButton.LeftButton)
    wait(app, win)
    assert voice.spoken[-1] == '11'
    win.voice_read.setChecked(False)
    win.input.setPlainText('۱ + ۱ چند میشه؟'); QTest.mouseClick(win.send, Qt.MouseButton.LeftButton)
    wait(app, win)
    assert win.last_answer == '2' and voice.spoken[-1] == '11'


def test_simple_chat_controls_and_management_separation(workspace):
    app, win, voice = workspace
    assert win.main_tabs.currentIndex() == 0
    assert not win.stopbtn.isVisible() and not win.search_row.isVisible()
    visible = {b.text() for b in win.main_tabs.widget(0).findChildren(QtWidgets.QPushButton) if b.isVisible()}
    assert visible == {'ارسال', 'میکروفون', 'گزینه‌های گفت‌وگو'}, visible
    assert not win.findChildren(QtWidgets.QComboBox)  # previous cosmetic answer mode did nothing
    win.search_action.trigger(); app.processEvents(); assert win.search_row.isVisible()
    win.search_row.hide()
    win.add('ایران', 'پاسخ نمونه'); assert win.play_answer.isEnabled()
    win.newbtn.trigger(); assert not win.play_answer.isEnabled()
    assert any(row['text'] == 'پاسخ نمونه' for row in win.messages)
    win.main_tabs.setCurrentIndex(1); app.processEvents()
    assert win.lesson_review_button.isVisible() and win.review_next_button.isVisible()
