import sys, json, threading, atexit
from datetime import datetime
try:
    import msvcrt
except ImportError:
    msvcrt = None
from pathlib import Path
import sys
import threading
import subprocess
from PySide6.QtCore import QEvent, Qt, Signal, QObject, QTimer, QThread
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
 QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
 QLabel, QPushButton, QLineEdit, QPlainTextEdit, QTextBrowser,
 QListWidget, QMessageBox,
 QDialog, QDialogButtonBox, QScrollArea, QFrame, QSizePolicy, QTabWidget, QInputDialog, QMenu
)
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from runtime.app import IranRuntime
from core.turn_input import TurnInput
from learning.missions import format_mission_candidate_review

_GUI_LOCK_HANDLE = None

def _acquire_gui_lock():
    global _GUI_LOCK_HANDLE
    if msvcrt is None:
        return True
    lock_path = ROOT / "data" / ".iran_gui.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+")
    try:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        return False
    _GUI_LOCK_HANDLE = handle
    def release():
        try:
            _GUI_LOCK_HANDLE.seek(0)
            msvcrt.locking(_GUI_LOCK_HANDLE.fileno(), msvcrt.LK_UNLCK, 1)
            _GUI_LOCK_HANDLE.close()
        except Exception:
            pass
    atexit.register(release)
    return True

class Worker(QObject):
    done = Signal(str, float)
    fail = Signal(str)
    def __init__(self, runtime, text):
        super().__init__(); self.runtime = runtime; self.text = text
    def run(self):
        import time
        started = time.perf_counter()
        try:
            self.done.emit(str(self.runtime.handle(self.text)), time.perf_counter() - started)
        except Exception as e:
            self.fail.emit(f"خطا در پاسخ: {e}")

class BackgroundJob(QObject):
    done = Signal(str, object)
    failed = Signal(str, str)
    ended = Signal()
    def __init__(self, name, operation):
        super().__init__(); self.name = name; self.operation = operation
    def run(self):
        try: self.done.emit(self.name, self.operation())
        except Exception as exc: self.failed.emit(self.name, type(exc).__name__)
        finally: self.ended.emit()

class ChatWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ایران — معماری شناختی")
        self.resize(1100, 740)
        self.setLayoutDirection(Qt.RightToLeft)
        self.runtime = IranRuntime(ROOT)
        self.last_answer = ""; self.messages = []; self._display_start = 0; self.busy = False
        self._jobs = {}
        self._job_callbacks = {}
        self._closing = False
        self.thread = None; self.worker = None
        self._chat_cancelled = False
        self._cancelled_jobs = set()
        self.autonomy_busy = False
        self.chatgpt_review_busy = False
        from core.offline_voice import create_offline_voice
        self.voice, self.voice_unavailable = create_offline_voice(ROOT)
        self._pending_voice_answer = ""
        self._reply_audio_requested = False
        self.build(); self.load_session()
        QTimer.singleShot(0, self.input.setFocus)
        self.autonomy_timer = QTimer(self)
        self.autonomy_timer.timeout.connect(self.run_autonomous_learning)
        self.autonomy_timer.start(300000)
        self.chatgpt_review_timer = QTimer(self)
        self.chatgpt_review_timer.timeout.connect(self.run_chatgpt_review_once)
        # Keep external reviewer manual in the GUI process. Network review can
        # temporarily allocate hundreds of MB; running it on a timer made the
        # desktop app balloon past 1 GB. The existing review button still runs
        # exactly one governed review on demand.
        self.chatgpt_review_timer.setInterval(30000)
        QTimer.singleShot(300000, self.run_autonomous_learning)
    def build(self):
        root = QWidget(); self.setCentralWidget(root)
        outer = QVBoxLayout(root); outer.setContentsMargins(18, 16, 18, 16); outer.setSpacing(12)

        header = QFrame(); header.setObjectName("header")
        top = QHBoxLayout(header); top.setContentsMargins(16, 10, 16, 10); top.setSpacing(12)
        titles = QVBoxLayout(); titles.setSpacing(1)
        title = QLabel("ایران"); title.setObjectName("title")
        sub = QLabel("دستیار شناختی فارسی"); sub.setObjectName("subtitle")
        titles.addWidget(title); titles.addWidget(sub)
        top.addLayout(titles); top.addStretch()
        self.status = QLabel("آماده"); self.status.setObjectName("statusPill"); self.status.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed); top.addWidget(self.status)
        self.assistant_state = QLabel("صدا: تنظیم شده" if self.voice is not None else "صدا: غیرفعال")
        self.assistant_state.setToolTip(self.voice_unavailable or "برای گفت‌وگوی صوتی میکروفون را بزنید؛ پیام متنی به‌طور پیش‌فرض بی‌صداست.")
        self.assistant_state.setObjectName("hint"); top.addWidget(self.assistant_state)
        self.internet_button = QPushButton(); self.internet_button.setObjectName("internetButton")
        self.internet_button.clicked.connect(self.toggle_internet); top.addWidget(self.internet_button)
        outer.addWidget(header)

        self.main_tabs = QTabWidget(); self.main_tabs.setObjectName("mainTabs")
        self.main_tabs.addTab(self.chat_panel(), "گفت‌وگو")
        self.main_tabs.addTab(self.rightbar(), "یادگیری و مدیریت")
        outer.addWidget(self.main_tabs, 1)
        self.refresh_internet()

    def chat_panel(self):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(12, 12, 12, 12); l.setSpacing(10)
        # One continuous conversation; do not imply that changing a cosmetic mode
        # enables deep reasoning or that clearing the view deletes memory.
        self.sessions = QListWidget(w); self.sessions.setObjectName("sessions")
        self.sessions.addItem("گفت‌وگوی پیوسته"); self.sessions.hide()
        toolbar = QHBoxLayout()
        label = QLabel("گفت‌وگوی پیوسته"); label.setObjectName("sectionTitle")
        toolbar.addWidget(label); toolbar.addStretch()
        self.chat_menu_button = QPushButton("گزینه‌های گفت‌وگو")
        self.chat_menu_button.setObjectName("chatMenuButton")
        self.chat_menu = QMenu(self.chat_menu_button)
        self.chat_menu_button.setMenu(self.chat_menu)
        toolbar.addWidget(self.chat_menu_button); l.addLayout(toolbar)
        self.copybtn = self.chat_menu.addAction("کپی آخرین پاسخ", self.copy_response)
        self.savebtn = self.chat_menu.addAction("ذخیره گفت‌وگو", self.save_chat)
        self.search_action = self.chat_menu.addAction("جست‌وجو در گفت‌وگو", self.show_chat_search)
        self.newbtn = self.chat_menu.addAction("پاک‌کردن نمایش (حفظ حافظه)", self.new_chat)
        self.chat_menu.addSeparator()
        self.autocopy = self.chat_menu.addAction("کپی خودکار پاسخ")
        self.autocopy.setCheckable(True)
        self.voice_read = self.chat_menu.addAction("خواندن خودکار پاسخ پیام‌های متنی")
        self.voice_read.setObjectName("voiceRead")
        self.voice_read.setCheckable(True)
        self.voice_read.setEnabled(self.voice is not None)
        self.voice_read.setChecked(False)
        self.play_answer = self.chat_menu.addAction("پخش صوتی آخرین پاسخ", self.play_last_answer)
        self.play_answer.setEnabled(False)

        self.search_row = QWidget(w); search_layout = QHBoxLayout(self.search_row)
        search_layout.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit(); self.search.setPlaceholderText("جست‌وجو در این گفت‌وگو")
        self.search.returnPressed.connect(self.search_chat); search_layout.addWidget(self.search, 1)
        q = QPushButton("یافتن بعدی"); q.clicked.connect(self.search_chat); search_layout.addWidget(q)
        close = QPushButton("بستن جست‌وجو"); close.clicked.connect(self.search_row.hide); search_layout.addWidget(close)
        l.addWidget(self.search_row); self.search_row.hide()
        self.chat = QTextBrowser(); self.chat.setObjectName("chatView"); self.chat.setOpenExternalLinks(False)
        l.addWidget(self.chat, 1)
        composer = QFrame(); composer.setObjectName("composer")
        bottom = QVBoxLayout(composer); bottom.setContentsMargins(10, 10, 10, 10); bottom.setSpacing(6)
        self.input = QPlainTextEdit(); self.input.setPlaceholderText("پیامت را بنویس…")
        self.input.setFixedHeight(86)
        option = self.input.document().defaultTextOption()
        option.setTextDirection(Qt.RightToLeft)
        self.input.document().setDefaultTextOption(option)
        self.input.installEventFilter(self); bottom.addWidget(self.input)
        actions = QHBoxLayout(); actions.setSpacing(8)
        self.send = QPushButton("ارسال"); self.send.setObjectName("sendButton")
        self.send.clicked.connect(self.send_message); actions.addWidget(self.send)
        self.voice_button = QPushButton("میکروفون")
        self.voice_button.setObjectName("voiceButton")
        self.voice_button.setEnabled(self.voice is not None)
        self.voice_button.setToolTip(self.voice_unavailable or "گفت‌وگوی صوتی آفلاین؛ فقط وقتی این دکمه را بزنید گوش می‌دهد.")
        self.voice_button.clicked.connect(self.start_voice_input); actions.addWidget(self.voice_button)
        self.stopbtn = QPushButton("توقف"); self.stopbtn.setEnabled(False); self.stopbtn.hide()
        self.stopbtn.clicked.connect(self.stop_operation); actions.addWidget(self.stopbtn)
        actions.addStretch()
        hint = QLabel("Enter: ارسال   |   Shift+Enter: خط جدید"); hint.setObjectName("hint")
        actions.addWidget(hint); bottom.addLayout(actions)
        l.addWidget(composer)
        return w

    def show_chat_search(self):
        self.search_row.show(); self.search.setFocus()

    def play_last_answer(self):
        if self.last_answer and self.voice is not None and "voice_listen" not in self._jobs:
            self._speak_answer(self.last_answer)

    def _set_stop_state(self, active):
        self.stopbtn.setEnabled(active)
        self.stopbtn.setVisible(active)

    def rightbar(self):
        outer = QWidget(); layout = QVBoxLayout(outer); layout.setContentsMargins(12, 12, 12, 12)
        tabs = QTabWidget(); tabs.setObjectName("adminTabs"); layout.addWidget(tabs)

        learning = QScrollArea(); learning.setWidgetResizable(True); learning.setObjectName("learningScroll")
        learning_body = QWidget(); ll = QVBoxLayout(learning_body); ll.setSpacing(8); ll.setContentsMargins(10, 10, 10, 10)
        learning.setWidget(learning_body)
        ll.addWidget(QLabel("یادگیری و بازبینی", objectName="sectionTitle"))
        ll.addWidget(QLabel("مأموریت‌های یادگیری", objectName="sectionTitle"))
        self.mission_rows = QListWidget(); self.mission_rows.setObjectName("learningMissions"); self.mission_rows.setMinimumHeight(90); self.mission_rows.setMaximumHeight(120)
        ll.addWidget(self.mission_rows)
        self.mission_status = QLabel("مأموریتی ثبت نشده است."); self.mission_status.setObjectName("metric"); self.mission_status.setWordWrap(True)
        ll.addWidget(self.mission_status)
        ll.addWidget(QLabel("درس‌های در صف یادگیری", objectName="sectionTitle"))
        self.learning_queue_rows = QListWidget(); self.learning_queue_rows.setObjectName("learningQueueRows"); self.learning_queue_rows.setMinimumHeight(130); self.learning_queue_rows.setMaximumHeight(180)
        self.learning_queue_rows.currentItemChanged.connect(self.update_lesson_action_buttons)
        ll.addWidget(self.learning_queue_rows)
        lesson_buttons = QHBoxLayout()
        self.lesson_view_button = QPushButton("مشاهده درس")
        self.lesson_review_button = QPushButton("فرستادن برای ناظر")
        self.lesson_approve_button = QPushButton("تأیید همین درس")
        self.lesson_reject_button = QPushButton("رد همین درس")
        self.lesson_view_button.clicked.connect(self.view_selected_lesson)
        self.lesson_review_button.clicked.connect(self.review_selected_lesson)
        self.lesson_approve_button.clicked.connect(self.approve_selected_lesson)
        self.lesson_reject_button.clicked.connect(self.reject_selected_lesson)
        for button in (self.lesson_view_button, self.lesson_review_button, self.lesson_approve_button, self.lesson_reject_button):
            lesson_buttons.addWidget(button)
        ll.addLayout(lesson_buttons)
        self.lesson_finish_all_button = QPushButton("تکمیل درس‌های باقی‌مانده")
        self.lesson_finish_all_button.setObjectName("primaryButton")
        self.lesson_finish_all_button.clicked.connect(self.finish_remaining_lessons)
        ll.addWidget(self.lesson_finish_all_button)
        self.learning_queue_status = QLabel("صف درس‌ها هنوز بارگذاری نشده است."); self.learning_queue_status.setObjectName("metric"); self.learning_queue_status.setWordWrap(True)
        ll.addWidget(self.learning_queue_status)
        ll.addWidget(QLabel("نتیجه‌های ناظر", objectName="sectionTitle"))
        self.reviewer_result_rows = QListWidget(); self.reviewer_result_rows.setObjectName("reviewerResultRows"); self.reviewer_result_rows.setMinimumHeight(100); self.reviewer_result_rows.setMaximumHeight(150)
        ll.addWidget(self.reviewer_result_rows)
        self.reviewer_result_status = QLabel("هنوز نتیجه‌ای از ناظر ثبت نشده است."); self.reviewer_result_status.setObjectName("metric"); self.reviewer_result_status.setWordWrap(True)
        ll.addWidget(self.reviewer_result_status)
        mission_buttons = QHBoxLayout()
        self.mission_pause_button = QPushButton("توقف مأموریت")
        self.mission_resume_button = QPushButton("ادامه مأموریت")
        self.mission_lesson_button = QPushButton("درس / ثبت ارزیابی")
        self.mission_pause_button.clicked.connect(self.pause_selected_mission)
        self.mission_resume_button.clicked.connect(self.resume_selected_mission)
        self.mission_lesson_button.clicked.connect(self.assess_selected_mission)
        mission_buttons.addWidget(self.mission_pause_button); mission_buttons.addWidget(self.mission_resume_button)
        mission_buttons.addWidget(self.mission_lesson_button)
        ll.addLayout(mission_buttons)
        self.experience_xp = QLabel("XP تأییدشده: ۰"); self.experience_xp.setWordWrap(True); ll.addWidget(self.experience_xp)
        self.chatgpt_pending = QLabel("درخواست‌های بازبینی ناظر: ۰")
        self.online_review_status = QLabel("ناظر آنلاین: —"); self.duplicate_warning = QLabel("ورودی تکراری: —")
        self.cooldown_status = QLabel("خنک‌سازی: —"); self.queue_status = QLabel("صف: —")
        self.review_rows_detail = QLabel("صف بازبینی: —"); self.human_pending = QLabel("در انتظار انسان: —")
        self.review_accepted = QLabel("تأیید شده: —"); self.review_rejected = QLabel("رد شده: —"); self.review_errors = QLabel("خطاهای بازبینی: —")
        for x in (self.chatgpt_pending, self.online_review_status, self.duplicate_warning, self.cooldown_status, self.queue_status, self.review_rows_detail, self.human_pending, self.review_accepted, self.review_rejected, self.review_errors):
            x.setObjectName("metric"); x.setWordWrap(True); ll.addWidget(x)
        self.review_next_button = QPushButton("بازبینی مورد بعدی"); self.review_next_button.setObjectName("primaryButton"); self.review_next_button.clicked.connect(self.run_chatgpt_review_once); ll.addWidget(self.review_next_button)
        review_actions = QHBoxLayout()
        for text, fn in (("بازبینی موارد آمادهٔ تأیید", self.review_pending_learning), ("درس‌های تأییدشده", self.show_learned_lessons)):
            b=QPushButton(text); b.clicked.connect(fn); review_actions.addWidget(b)
        bulk = QPushButton("عملیات گروهی")
        bulk_menu = QMenu(bulk)
        bulk_menu.addAction("تأیید همه یادگیری‌ها", self.approve_all_learning_ui)
        bulk_menu.addAction("رد موارد صف یادگیری", self.clear_all_learning_ui)
        bulk.setMenu(bulk_menu); review_actions.addWidget(bulk)
        ll.addLayout(review_actions)
        ll.addStretch(); tabs.addTab(learning, "یادگیری")

        system = QWidget(); sl = QVBoxLayout(system); sl.setSpacing(8)
        sl.addWidget(QLabel("وضعیت شناختی", objectName="sectionTitle"))
        self.conf = QLabel("اطمینان: —"); self.quality = QLabel("کیفیت: —"); self.intent = QLabel("هدف: —"); self.elapsed = QLabel("زمان: —")
        self.integrity_status = QLabel("یکپارچگی: —"); self.recovery_status = QLabel("بازیابی: —"); self.input_fabric_json = QLabel("ورودی‌ها: —")
        for x in (self.conf, self.quality, self.intent, self.elapsed, self.integrity_status, self.recovery_status, self.input_fabric_json):
            x.setObjectName("metric"); x.setWordWrap(True); sl.addWidget(x)
        sl.addSpacing(8); sl.addWidget(QLabel("آخرین رویدادها", objectName="sectionTitle"))
        self.events = QListWidget(); sl.addWidget(self.events, 1)
        system_scroll = QScrollArea(); system_scroll.setWidgetResizable(True); system_scroll.setWidget(system)
        tabs.addTab(system_scroll, "سیستم")

        tools = QWidget(); tl = QVBoxLayout(tools); tl.setSpacing(8)
        tl.addWidget(QLabel("ابزارها", objectName="sectionTitle"))
        for text, fn in (("حافظه", self.show_memory), ("ردیابی پاسخ", self.show_trace), ("وضعیت ناظر آنلاین", self.show_chatgpt_reviews), ("آزمون بنچمارک", self.run_benchmark), ("تنظیمات", self.show_settings)):
            b=QPushButton(text); b.clicked.connect(fn); tl.addWidget(b)
        tl.addStretch(); tools_scroll = QScrollArea(); tools_scroll.setWidgetResizable(True); tools_scroll.setWidget(tools)
        tabs.addTab(tools_scroll, "ابزارها")
        return outer
    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
                self.send_message(); return True
        return super().eventFilter(obj, event)
    def add(self, who, text):
        text = str(text); safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
        self.chat.append(f"<b>{who}</b><br>{safe}<br>")
        self.messages.append({"who": who, "text": text, "time": datetime.now().isoformat(timespec="seconds")})
        if who == "ایران":
            self.last_answer = text
            self.play_answer.setEnabled(bool(text.strip()) and self.voice is not None)
        self.update_title_stats()
    def start_voice_input(self):
        if self.voice is None or self._closing: return
        if self.busy or self._jobs:
            self.status.setText("ابتدا عملیات جاری تمام شود یا توقف را بزن")
            return
        self.voice.prepare()
        self.voice_button.setEnabled(False)
        self.send.setEnabled(False)
        self.status.setText("در حال شنیدن فارسی… چند ثانیه صحبت کن")
        self._start_job("voice_listen", self.voice.listen, self._on_voice_input)

    def _on_voice_input(self, result):
        if self._closing: return
        text = str(result.get("text", "") or "")
        if not result.get("ok") or not text.strip():
            self.status.setText("گفتاری تشخیص داده نشد؛ دوباره میکروفون را بزن" if
                                result.get("reason") == "no_speech" else "ورودی صوتی آماده نشد: " + str(result.get("reason", "")))
            return
        # A transcript is its own turn, never a replacement for a typed draft.
        self._submit_turn(TurnInput(text, "voice", "audio"))

    def _speak_answer(self, text):
        if self.voice is None or self._closing or not str(text).strip(): return
        if "voice_speak" in self._jobs:
            self.voice.cancel()
            self._pending_voice_answer = text
            return
        self.voice.prepare()
        self._start_job("voice_speak", lambda: self.voice.speak(text),
                        self._on_voice_output)

    def _on_voice_output(self, result):
        if result.get("ok"):
            self.status.setText("پخش پاسخ صوتی پایان یافت")
        else:
            self.status.setText("پخش صدا انجام نشد: " + str(result.get("reason", "")))

    def send_message(self):
        if self.busy or self._closing or "autonomy" in self._jobs or "voice_listen" in self._jobs:
            return
        request = TurnInput(self.input.toPlainText(), "typed",
                            "audio" if self.voice_read.isChecked() else "text")
        if not request.text: return
        # A new typed turn supersedes old requested playback; manual/opt-in
        # reading of the new answer remains possible.
        if "voice_speak" in self._jobs and self.voice is not None:
            self._pending_voice_answer = ""
            self.voice.cancel()
            self._cancelled_jobs.add("voice_speak")
        if self._submit_turn(request):
            self.input.clear()

    def _submit_turn(self, request):
        if self.busy or self._closing or "autonomy" in self._jobs or not request.text:
            return False
        self._reply_audio_requested = request.reply_mode == "audio"
        self.add("شما", request.raw_text); self.busy = True; self.send.setEnabled(False); self.status.setText("در حال پردازش...")
        self._chat_cancelled = False; self._set_stop_state(True)
        self.thread = QThread(self)
        self.worker = Worker(self.runtime, request)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.thread.finished.connect(self._chat_finished)
        self.thread.finished.connect(self.thread.deleteLater)
        self.worker.done.connect(self.on_done)
        self.worker.fail.connect(self.on_fail)
        self.worker.done.connect(self._finish_worker)
        self.worker.fail.connect(self._finish_worker)
        self.thread.start()
        return True
    def on_done(self, text, elapsed):
        if self._chat_cancelled or self._closing: return
        self.add("ایران", text); self.elapsed.setText(f"زمان: {elapsed:.3f} ثانیه")
        trace = self.runtime.cognitive_system.last_trace
        self.conf.setText(f"اطمینان: {trace.confidence:.0%}" if trace is not None else "اطمینان: —")
        self.quality.setText(f"بررسی پاسخ: {trace.verification_status}" if trace is not None else "بررسی پاسخ: —")
        self.status.setText("آماده")
        language_status = getattr(self.runtime.cognitive_system.pipeline, "last_language_status", "not_used")
        if language_status == "unavailable":
            self.quality.setText("موتور گفت‌وگوی محلی در دسترس نیست؛ پاسخ پایه")
        elif language_status == "ready":
            self.quality.setText("پاسخ با موتور گفت‌وگوی آفلاین")
        if self.thread is None:
            self.busy = False; self.send.setEnabled(True)
        self.refresh_events(); self.refresh_learning_stats(); self.persist_session()
        if self.autocopy.isChecked(): self.copy_response()
        self.queue_chatgpt_review(text); self.refresh_chatgpt_count()
        if self._reply_audio_requested: self._speak_answer(text)
        self._reply_audio_requested = False
    def on_fail(self, text):
        if self._chat_cancelled or self._closing: return
        self._reply_audio_requested = False
        self.add("خطا", text); self.status.setText("خطا"); self.persist_session()
        if self.thread is None:
            self.busy = False; self.send.setEnabled(True)
    def _finish_worker(self, *args):
        # Keep ownership and busy state until this thread actually finishes.
        if self.worker is not None: self.worker.deleteLater()
        if self.thread is not None: self.thread.quit()
    def _chat_finished(self):
        self.thread = None; self.worker = None
        self.busy = False
        self.send.setEnabled(not self._closing and "voice_listen" not in self._jobs)
        self._set_stop_state(bool(self._jobs) and not self._closing)
        if self._chat_cancelled and not self._closing:
            self._reply_audio_requested = False
            self.status.setText("عملیات متوقف شد؛ نتیجه نمایش داده نشد")
        if self._closing and not self._jobs: QTimer.singleShot(0, self.close)
    def stop_operation(self):
        # Never terminate a thread inside a durable transaction. Let its current
        # atomic operation finish, suppress presentation and further review.
        self._chat_cancelled = True
        self._cancelled_jobs.update(self._jobs)
        self._pending_voice_answer = ""
        if self.voice is not None: self.voice.cancel()
        try: self.runtime.internet_access.disable()
        except OSError: pass  # Permission manager already fails closed.
        self.refresh_internet()
        self._set_stop_state(False)
        self.status.setText("توقف درخواست شد؛ در انتظار پایان امن عملیات جاری…")
    def _start_job(self, name, operation, on_result=None):
        if self._closing or name in self._jobs: return False
        self._cancelled_jobs.discard(name)
        self._set_stop_state(True)
        if on_result is not None: self._job_callbacks[name] = on_result
        thread = QThread(self); thread.setObjectName(name)
        worker = BackgroundJob(name, operation); worker.moveToThread(thread)
        self._jobs[name] = (thread, worker)
        thread.started.connect(worker.run)
        worker.done.connect(self._job_result, Qt.QueuedConnection)
        worker.failed.connect(self._job_error, Qt.QueuedConnection)
        worker.ended.connect(thread.quit)
        worker.ended.connect(worker.deleteLater)
        thread.finished.connect(self._job_finished)
        thread.finished.connect(thread.deleteLater)
        thread.start(); return True

    def _job_result(self, name, result):
        callback = self._job_callbacks.pop(name, None)
        if self._closing or name in self._cancelled_jobs: return
        if callback is not None: callback(result)
        if name == "review":
            reason = result.get("reason", "")
            self.status.setText("ناظر: " + reason)
        elif name == "benchmark":
            self._dialog("نتیجه ارزیابی", str(result))
        self.refresh_chatgpt_count(); self.refresh_learning_stats(); self.refresh_events()

    def _job_error(self, name, reason):
        callback = self._job_callbacks.pop(name, None)
        if self._closing or name in self._cancelled_jobs: return
        if callback is not None: callback({"ok": False, "reason": reason})
        self.status.setText(f"خطا در {name}: {reason}")

    def _job_finished(self):
        name = self.sender().objectName()
        self._jobs.pop(name, None)
        self._cancelled_jobs.discard(name)
        if name == "voice_listen":
            self.voice_button.setEnabled(self.voice is not None and not self._closing)
            self.send.setEnabled(not self.busy and not self._closing)
        if name == "voice_speak" and self._pending_voice_answer and not self._closing:
            pending, self._pending_voice_answer = self._pending_voice_answer, ""
            self._speak_answer(pending)
        self._set_stop_state((self.busy or bool(self._jobs)) and not self._closing)
        if self._closing and not self._jobs and not self.busy:
            QTimer.singleShot(0, self.close)

    def run_chatgpt_review_once(self):
        # Do not create a background thread when the reviewer is cooling down or
        # there is nothing to review. The old 1-second polling loop caused
        # needless thread churn, file reads and UI refreshes.
        try:
            status = self.runtime.chatgpt_review_status()
            if int(status.get("pending", 0) or 0) <= 0:
                return False
            if status.get("cooldown"):
                return False
        except Exception:
            return False
        return self._start_job("review", self.runtime.process_one_chatgpt_learning_review)

    def refresh_internet(self):
        enabled = self.runtime.internet_access.status()["enabled"]
        self.internet_button.setText("اینترنت: روشن — خاموش کن" if enabled else "اینترنت: خاموش — روشن کن")

    def toggle_internet(self):
        access = self.runtime.internet_access
        try:
            access.disable() if access.status()["enabled"] else access.enable()
        except OSError as exc:
            self.refresh_internet()
            self.status.setText(f"خطا در ذخیره تنظیم اینترنت؛ اتصال خاموش ماند: {exc}")
            return
        self.refresh_internet()
        self.run_chatgpt_review_once()

    def _dialog(self, title, text):
        d=QDialog(self); d.setWindowTitle(title); d.resize(850,550)
        layout=QVBoxLayout(d); view=QPlainTextEdit(); view.setReadOnly(True)
        view.setPlainText(text); layout.addWidget(view)
        button=QPushButton("بستن");button.clicked.connect(d.accept);layout.addWidget(button)
        d.exec()

    def approve_all_learning_ui(self):
        try:
            stats = self.runtime.learning_status()
            pending = int(stats.get("pending", 0))
            if pending == 0:
                QMessageBox.information(self, "یادگیری", "درخواستی برای تایید وجود ندارد.")
                return
            answer = QMessageBox.question(
                self, "تایید همه یادگیری‌ها",
                f"تعداد {pending:,} درخواست یادگیری در صف است. همه تایید شوند؟",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self._start_job("approve_all", lambda: self.runtime.approve_all_learning(
                                max(5000, pending), human_confirmed=True, source="gui_bulk"),
                            lambda result: self.status.setText(f"یادگیری‌های تأییدشده: {result.get('approved', 0)}"))
        except Exception as e:
            QMessageBox.warning(self, "خطا", str(e))

    def clear_all_learning_ui(self):
        answer = QMessageBox.question(
            self, "حذف کامل صف یادگیری",
            "همه درخواست‌های در انتظار رد و از صف فعال خارج شوند؟\n\n"
            "موارد ردشده حفظ می‌شوند. تاریخچه برای جلوگیری از یادگیری تکراری حفظ می‌شود.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._start_job(
                "reject_all",
                lambda: self.runtime.reject_all_learning(100000),
                lambda result: self.status.setText(
                    f"درخواست‌های ردشده: {result.get('rejected', 0)} | "
                    f"ردنشده: {len(result.get('skipped', []))}"
                ),
            )
        except Exception as e:
            QMessageBox.warning(self, "خطا در پاک‌سازی", str(e))

    def _dedupe_human_pending_rows(self, rows):
        """Hide Gate shadows for candidates already approved by the human."""
        try:
            from persistence import load_critical_json
            reviews = load_critical_json(self.runtime._chatgpt_review_path(), [])
            approved_gate_ids = {
                row.get("gate_proposal_id")
                for row in reviews
                if row.get("source") == "learning_candidate"
                and row.get("status") == "approved"
                and row.get("gate_proposal_id")
            }
        except Exception:
            approved_gate_ids = set()
        visible = []
        seen = set()
        for row in rows or []:
            proposal_id = row.get("proposal_id")
            if proposal_id in approved_gate_ids:
                continue
            payload = row.get("payload", {}) or {}
            stable_key = (
                row.get("source"), row.get("kind"),
                payload.get("mission_id"), payload.get("unit_id"),
                payload.get("unit_title"), proposal_id,
            )
            if stable_key in seen:
                continue
            seen.add(stable_key)
            visible.append(row)
        return visible

    def review_pending_learning(self, rows_override=None):
        """نمایش درخواست‌های یادگیری در انتظار تأیید؛ می‌تواند به درس‌های آماده محدود شود."""
        try:
            rows = list(rows_override) if rows_override is not None else self._dedupe_human_pending_rows(self.runtime.human_learning_pending(50))
        except Exception as e:
            QMessageBox.warning(self, "بازبینی یادگیری", f"خطا: {e}")
            return
        if not rows:
            stats = self.runtime.learning_status()
            QMessageBox.information(self, "بازبینی یادگیری", f"درخواست در انتظار تأیید وجود ندارد.\n\nکل درخواست‌ها: {stats.get('total', 0):,}\nتأییدشده: {stats.get('approved', 0):,}\nردشده: {stats.get('rejected', 0):,}\nXP کل: {stats.get('xp', 0):,}")
            self.refresh_learning_stats()
            return
        d = QDialog(self)
        d.setWindowTitle(f"بازبینی یادگیری — {len(rows)} درخواست")
        d.resize(980, 720)
        d.setLayoutDirection(Qt.RightToLeft)
        outer = QVBoxLayout(d)
        outer.addWidget(QLabel(f"درخواست‌های در انتظار: {len(rows):,} | XP پس از ارزیابی اثر ثبت می‌شود"))
        tabs = QTabWidget()
        outer.addWidget(tabs, 1)
        for index, row in enumerate(rows, 1):
            page = QWidget()
            l = QVBoxLayout(page)
            payload = row.get("payload", {}) or {}
            goal = str(payload.get("goal", row.get("summary", "هدف مشخص نشده")))
            action = str(payload.get("action", ""))
            result = str(payload.get("result", ""))
            lesson = str(payload.get("lesson", ""))
            kind = str(row.get("kind", ""))
            proposal_id = str(row.get("proposal_id", ""))
            review = self.runtime.chatgpt_learning_review_status(proposal_id).get("row", {})
            try:
                chatgpt = json.loads(str(review.get("review", "{}")))
            except Exception:
                chatgpt = {}
            l.addWidget(QLabel(f"درخواست {index} از {len(rows)} | نوع: {kind} | شناسه: {proposal_id}"))
            box = QPlainTextEdit()
            box.setReadOnly(True)
            from security.review_privacy import DOCUMENT_PREMISE_KIND
            if kind==DOCUMENT_PREMISE_KIND:
                detail=("بازبینی ساختاری آفلاین؛ صحت واقعی گزاره بررسی نشده.\n"
                        "تأیید فقط اجازهٔ استفاده به عنوان فرض مشروط را می‌دهد.\n"
                        f"قاعده: {payload.get('statement','')}\n"
                        f"منبع: {payload.get('scope','')}، سطر {payload.get('line','')}\n"
                        f"رسید بازبینی: {json.dumps(review.get('local_review',{}),ensure_ascii=False,indent=2)}\n")
            elif payload.get("mission_id") or payload.get("candidate_type"):
                detail = format_mission_candidate_review(row, chatgpt)
            else:
                detail = (f"هدف:\n{goal}\n\nعمل انجام‌شده:\n{action}\n\nنتیجه:\n{result}\n\nدرس استخراج‌شده:\n{lesson}\n\n"
                          f"نظر ناظر: {chatgpt.get('answer', '')}\nدلیل ناظر: {chatgpt.get('reason', '')}\n"
                          f"اعتماد ناظر: {chatgpt.get('confidence', '?')}\nوضعیت: {review.get('status', '—')}\n")
            detail += (f"\nزمان بررسی: {review.get('reviewed_at', '—')}"
                       f"\nاصلاحات پیشنهادی: {chatgpt.get('corrections', [])}"
                       f"\nمنبع: {review.get('source', 'learning_gate')}"
                       f"\n\nمحتوای کامل و منابع:\n{json.dumps(payload, ensure_ascii=False, indent=2)}")
            box.setPlainText(detail)
            l.addWidget(box, 1)
            buttons = QHBoxLayout()
            copy = QPushButton("کپی درخواست")
            reject = QPushButton("رد کردن")
            approve = QPushButton("تأیید فرض مشروط" if kind==DOCUMENT_PREMISE_KIND else "تأیید یادگیری")
            next_item = QPushButton("مورد بعدی")
            buttons.addWidget(copy); buttons.addWidget(reject); buttons.addWidget(approve); buttons.addWidget(next_item); l.addLayout(buttons)
            copy.clicked.connect(lambda checked=False, text=box.toPlainText(): (QApplication.clipboard().setText(text), self.status.setText("درخواست کپی شد")))
            pid = proposal_id
            def finish_decision(result, page=page, approve=approve, reject=reject):
                approve.setEnabled(True); reject.setEnabled(True)
                if not result.get("ok"):
                    self.status.setText("ثبت تصمیم ناموفق: " + str(result.get("reason", "unknown")))
                    return
                self.status.setText("تصمیم ثبت شد؛ XP فقط پس از ارزیابی اثر ثبت می‌شود")
                tab_index = tabs.indexOf(page)
                if tab_index >= 0: tabs.removeTab(tab_index)
                if tabs.count() == 0: d.accept()
            def do_approve(checked=False, proposal_id=pid, approve=approve, reject=reject, finish=finish_decision):
                if self._start_job("decision:" + proposal_id,
                                   lambda: self.runtime.approve_learning(
                                       proposal_id, human_confirmed=True, source="gui"), finish):
                    approve.setEnabled(False); reject.setEnabled(False)
            def do_reject(checked=False, proposal_id=pid, approve=approve, reject=reject, finish=finish_decision):
                if self._start_job("decision:" + proposal_id,
                                   lambda: self.runtime.reject_learning(proposal_id), finish):
                    approve.setEnabled(False); reject.setEnabled(False)
            approve.clicked.connect(do_approve); reject.clicked.connect(do_reject)
            next_item.clicked.connect(lambda checked=False, index=index: tabs.setCurrentIndex(min(index, tabs.count() - 1)))
            tabs.addTab(page, f"درخواست {index}")
        close = QPushButton("بستن")
        close.clicked.connect(d.reject)
        outer.addWidget(close)
        d.exec()

    def show_learned_lessons(self):
        try:
            rows = self.runtime.learning.learned_lesson_rows(100)
        except Exception as e:
            QMessageBox.warning(self, "درس‌های یادگرفته‌شده", f"خطا: {e}")
            return
        d=QDialog(self); d.setWindowTitle(f"درس‌های یادگرفته‌شده — {len(rows)} مورد"); d.resize(1050,760); d.setLayoutDirection(Qt.RightToLeft)
        l=QVBoxLayout(d)
        l.addWidget(QLabel(f"درس‌های پایدار استخراج‌شده از تجربه‌های واقعی: {len(rows):,}"))
        box=QPlainTextEdit(); box.setReadOnly(True)
        if rows:
            blocks=[]
            for i,row in enumerate(rows,1):
                blocks.append(f"درس {i}\nموضوع: {row.get('goal','')}\nعمل: {row.get('action','')}\nامتیاز: {row.get('score','')} | تکرار/شواهد: {row.get('samples',1)}\n\n{row.get('lesson','')}")
            box.setPlainText("\n\n────────────────────\n\n".join(blocks))
        else:
            box.setPlainText("هنوز درس پایدار ثبت نشده است. ابتدا یک تجربه را تأیید کنید.")
        l.addWidget(box,1); close=QPushButton("بستن"); close.clicked.connect(d.accept); l.addWidget(close); d.exec()

    def queue_chatgpt_review(self, answer):
        try:
            self.runtime.sync_chatgpt_learning_reviews()
        except Exception as exc:
            self.status.setText(f"خطا در صف ناظر: {exc}")

    def refresh_chatgpt_count(self):
        try:
            status = self.runtime.chatgpt_review_status()
            pending = int(status.get("pending", 0) or 0)
            try:
                human_pending = len(self._dedupe_human_pending_rows(self.runtime.human_learning_pending(100000)))
            except Exception:
                human_pending = int(status.get("human_pending", 0) or 0)
            waiting = int(status.get("waiting", 0) or 0)
            if status.get("state") == "ERROR":
                self.chatgpt_pending.setText(
                    f"ناظر: خطا در داده‌های ذخیره‌شده | {status.get('last_error', 'نامشخص')}"
                )
            elif status.get("state") == "UNINITIALIZED":
                self.chatgpt_pending.setText(
                    f"ناظر: وضعیت بازبینی هنوز ثبت نشده | صف: {pending:,} | بازبینی انسانی: {human_pending:,}"
                )
            else:
                self.chatgpt_pending.setText(
                    f"درخواست‌های بازبینی ناظر: {pending:,} | بازبینی انسانی: {human_pending:,}"
                )
            providers = status.get("providers", [])
            provider_text = ", ".join(
                f"{row.get('provider', 'ناظر')}: {row.get('state', 'نامشخص')}"
                for row in providers
            ) or "بدون ارائه‌دهنده"
            self.online_review_status.setText(f"ناظر آنلاین: {provider_text}")
            self.queue_status.setText(f"صف آنلاین: {pending:,} | منتظر ناظر: {waiting:,} | محلی بدون ارسال: {int(status.get('local_only_pending',0) or 0):,}")
            self.human_pending.setText(f"در انتظار انسان: {human_pending:,}")
            cooldown = int(status.get("cooldown_seconds", 0) or 0)
            self.cooldown_status.setText(
                f"خنک‌سازی: {cooldown} ثانیه" if cooldown else "خنک‌سازی: آماده"
            )
            error = status.get("last_error")
            failed_state = status.get("state") == "ERROR" or bool(error)
            if failed_state:
                self.integrity_status.setText(f"یکپارچگی: خطا — {error or 'داده ناظر نامعتبر'}")
            elif status.get("state") == "UNINITIALIZED":
                self.integrity_status.setText("یکپارچگی: وضعیت اولیه؛ هنوز داده‌ای ثبت نشده")
            else:
                self.integrity_status.setText("یکپارچگی: سالم")
            recovered = status.get("last_success_at")
            if recovered:
                self.recovery_status.setText(f"بازیابی: آخرین موفقیت {recovered}")
            elif status.get("state") == "UNINITIALIZED":
                self.recovery_status.setText("بازیابی: وضعیت ناظر هنوز ثبت نشده")
            else:
                self.recovery_status.setText("بازیابی: هنوز موفقیتی ثبت نشده")
            self.review_rows_detail.setText(
                f"رکوردها: {int(status.get('total', 0) or 0):,} | ردشده در بازبینی: {int(status.get('rejected', 0) or 0):,}"
            )
            gate = self.runtime.learning_gate.stats()
            self.review_accepted.setText(f"تأیید انسانی: {gate.get('approved', 0):,}")
            self.review_rejected.setText(f"رد انسانی: {gate.get('rejected', 0):,}")
            self.review_errors.setText(f"خطاهای بازبینی: {error or 'ندارد'}")
            fabric = self.runtime.input_fabric_status()
            self.duplicate_warning.setText(
                f"ورودی تکراری: {int(fabric.get('duplicates', 0) or 0):,}"
            )
            self.input_fabric_json.setText(
                f"ورودی‌ها: {int(fabric.get('ingested', 0) or 0):,} | واحدها: {int(fabric.get('units', 0) or 0):,}"
            )
        except Exception as exc:
            self.chatgpt_pending.setText("درخواست‌های بازبینی ناظر: خطا")
            self.integrity_status.setText(f"یکپارچگی: خطا — {type(exc).__name__}")
            self.review_errors.setText(f"خطاهای بازبینی: {type(exc).__name__}")

    def show_chatgpt_reviews(self):
        # Pending candidate content is private until the external review accepts it.
        try:
            status = self.runtime.chatgpt_review_status()
        except Exception as exc:
            self._dialog("وضعیت ناظر آنلاین", f"خطا در خواندن وضعیت ناظر: {exc}")
            return
        reasons = {'credentials_disallowed': 'این ناظر به کلید یا حساب نیاز دارد؛ طبق تنظیمات مجاز نیست'}
        health = "\n".join(f"{p['provider']}: {p['state']} — {reasons.get(p['reason'], p['reason'])}" for p in status.get("providers", []))
        self._dialog("وضعیت ناظر آنلاین", f"صف: {status.get('pending',0)}\nدر انتظار ناظر: {status.get('waiting',0)}\nآماده بازبینی شما: {status.get('human_pending',0)}\nآخرین خطا: {status.get('last_error') or '—'}\n\n{health}")

    def paste_clipboard(self):
        self.input.insertPlainText(QApplication.clipboard().text()); self.input.setFocus()
    def copy_response(self):
        if self.last_answer.strip(): QApplication.clipboard().setText(self.last_answer.strip()); self.status.setText("پاسخ کپی شد")
    def copy_selection(self):
        text = self.chat.textCursor().selectedText().strip()
        if text: QApplication.clipboard().setText(text); self.status.setText("متن انتخاب‌شده کپی شد")
        else: self.status.setText("متنی انتخاب نشده است")
    def update_title_stats(self): self.setWindowTitle(f"ایران — معماری شناختی | {len(self.messages)} پیام")

    def closeEvent(self, event):
        self._closing = True
        self._chat_cancelled = True
        self._cancelled_jobs.update(self._jobs)
        self._pending_voice_answer = ""
        if self.voice is not None: self.voice.cancel()
        try: self.runtime.internet_access.disable()
        except OSError: pass
        self.autonomy_timer.stop(); self.chatgpt_review_timer.stop()
        if self._jobs or self.busy:
            self.status.setText("در انتظار پایان عملیات برای بستن امن…")
            event.ignore(); return
        self.persist_session(); self.runtime.close(); event.accept()

    def persist_session(self):
        try:
            logs = ROOT / "logs"
            logs.mkdir(parents=True, exist_ok=True)
            (logs / "current_session.json").write_text(
                json.dumps(self.messages, ensure_ascii=False, indent=2), encoding="utf-8")
            (logs / "current_session_view.json").write_text(
                json.dumps({"display_start": int(getattr(self, "_display_start", 0))}),
                encoding="utf-8")
        except Exception: pass
    def load_session(self):
        try:
            p = ROOT / "logs" / "current_session.json"
            if p.exists():
                self.messages = json.loads(p.read_text(encoding="utf-8"))
                view = ROOT / "logs" / "current_session_view.json"
                self._display_start = max(0, min(len(self.messages),
                    int(json.loads(view.read_text(encoding="utf-8")).get("display_start", 0))
                    if view.exists() else 0))
                for m in self.messages[self._display_start:]:
                    safe = str(m.get("text", "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
                    self.chat.append(f"<b>{m.get('who','')}</b><br>{safe}<br>")
                for m in reversed(self.messages[self._display_start:]):
                    if m.get("who") == "ایران": self.last_answer = str(m.get("text", "")); break
        except Exception: pass
        self.play_answer.setEnabled(bool(self.last_answer.strip()) and self.voice is not None)
        self.update_title_stats(); self.refresh_learning_stats(); self.refresh_chatgpt_count()
    def clear_display(self):
        if self.busy:
            self._chat_cancelled = True
            self._set_stop_state(False)
        self.chat.clear()
        self.last_answer = ""
        self.play_answer.setEnabled(False)
        self._display_start = len(self.messages)
        self.update_title_stats()
        self.persist_session()
        self.status.setText("نمایش پاک شد؛ سابقه و حافظهٔ گفتگو حفظ شد")
    def new_chat(self):
        # One continuous assistant conversation: this control only clears the view.
        self.clear_display()
    def search_chat(self):
        q = self.search.text().strip()
        if q: self.chat.find(q); self.status.setText(f"نتایج جست‌وجو: {self.chat.toPlainText().lower().count(q.lower())}")
    def save_chat(self):
        d = ROOT / "logs"; d.mkdir(exist_ok=True); p = d / f"conversation_{datetime.now():%Y%m%d_%H%M%S}.txt"
        p.write_text(self.chat.toPlainText(), encoding="utf-8"); self.status.setText(f"ذخیره شد: {p.name}")
    def run_autonomous_learning(self):
        if self.busy or self._jobs: return
        self._start_job("autonomy", self.runtime.maintenance_step)

    def queue_autonomous_review(self, request):
        self.runtime.sync_chatgpt_learning_reviews()
        self.refresh_chatgpt_count()

    def refresh_learning_stats(self):
        try:
            stats = self.runtime.learning_status()
            self.experience_xp.setText(
                f"درخواست: {stats.get('total', 0):,} | در انتظار: {stats.get('pending', 0):,} | "
                f"تأیید: {stats.get('approved', 0):,} | رد: {stats.get('rejected', 0):,} | "
                f"XP کل: {stats.get('xp', 0):,} | انتقال: {stats.get('transfer_passed', 0):,}/{stats.get('transfer_total', 0):,} | "
                f"بهبود: {stats.get('improved_cases', 0):,}/{stats.get('improvement_cases', 0):,} | "
                f"میانگین بهبود: {stats.get('mean_improvement', 0):.3f} | "
                f"یادگیری اثرگذار: {stats.get('effect_validated', 0):,} | "
                f"درس‌های واقعی: {stats.get('verified_lessons', 0):,} | "
                f"قواعد یادگرفته‌شده: {len(getattr(self.runtime.learning, 'learned_rules', []) or []):,}"
            )
            self.refresh_missions()
            self.refresh_learning_queue()
            self.refresh_reviewer_results()
        except Exception as e:
            self.experience_xp.setText(f"یادگیری: خطا در دریافت وضعیت — {e}")

    def refresh_reviewer_results(self):
        try:
            from persistence import load_critical_json
            rows = load_critical_json(self.runtime._chatgpt_review_path(), [])
            reviewed = []
            for row in rows:
                payload = row.get("payload", {}) or {}
                if row.get("source") != "learning_candidate":
                    continue
                if row.get("review_status") != "reviewed":
                    continue
                reviewed.append(row)
            reviewed.sort(key=lambda r: str(r.get("reviewed_at", "")), reverse=True)
            self.reviewer_result_rows.clear()
            learn_count = reject_count = 0
            for row in reviewed[:50]:
                payload = row.get("payload", {}) or {}
                decision = row.get("chatgpt_decision")
                if decision == "learn": learn_count += 1
                elif decision == "reject": reject_count += 1
                label = "LEARN — منتظر تأیید تو" if row.get("status") == "human_pending" else ("LEARN — تأییدشده" if decision == "learn" else "REJECT — رد ناظر")
                subject = payload.get("mission_title", payload.get("goal", "—"))
                title = payload.get("unit_title", payload.get("lesson", "—"))
                model = row.get("model") or "—"
                self.reviewer_result_rows.addItem(f"{subject} | {title} | {label} | {model}")
            status = self.runtime.chatgpt_review_status()
            error = status.get("last_error") or "ندارد"
            self.reviewer_result_status.setText(
                f"نتیجه ناظر: {len(reviewed)} | LEARN: {learn_count} | REJECT: {reject_count} | "
                f"منتظر تأیید تو: {int(status.get('human_pending', 0) or 0)} | آخرین خطا: {error}")
        except Exception as exc:
            self.reviewer_result_rows.clear()
            self.reviewer_result_status.setText(f"خطا در نمایش نتیجه ناظر: {type(exc).__name__}")

    def _remaining_lesson_count(self):
        try:
            from persistence import load_critical_json
            rows = load_critical_json(self.runtime._chatgpt_review_path(), [])
            return sum(
                1 for row in rows
                if row.get("source") == "learning_candidate"
                and (row.get("payload", {}) or {}).get("source") == "direct_user_requested_teaching_100_batch"
                and row.get("review_status", "not_reviewed") == "not_reviewed"
                and row.get("status", "pending") in {"pending", "WAITING_FOR_REVIEWER"}
            )
        except Exception:
            return 0

    def finish_remaining_lessons(self):
        remaining = self._remaining_lesson_count()
        ready = len(self._ready_lesson_rows(100000))
        if remaining <= 0:
            if ready > 0:
                self.approve_all_ready_lessons_ui()
            else:
                QMessageBox.information(self, "درس‌ها", "همه درس‌ها بررسی شده‌اند و درس آماده‌ای برای تأیید باقی نمانده است.")
            return
        answer = QMessageBox.question(
            self, "تکمیل درس‌های باقی‌مانده",
            f"{remaining} درس هنوز منتظر ناظر است. ناظر جداگانه اجرا شود و همه درس‌های باقی‌مانده را تا جای ممکن بررسی کند؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.lesson_finish_all_button.setEnabled(False)
        self.lesson_finish_all_button.setText(f"در حال بررسی {remaining} درس باقی‌مانده…")

        def run_batch():
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            completed = subprocess.run(
                [sys.executable, str(ROOT / "lesson_review_batch.py")],
                cwd=str(ROOT), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=930,
                creationflags=flags
            )
            last = {}
            for line in completed.stdout.splitlines():
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if row.get("event") in {"progress", "done"}:
                    last = row
            return {"returncode": completed.returncode, "last": last,
                    "stderr": completed.stderr[-1000:]}

        def finish(result):
            self.lesson_finish_all_button.setEnabled(True)
            self.refresh_learning_stats()
            remaining_now = self._remaining_lesson_count()
            ready_now = len(self._ready_lesson_rows(100000))
            self.lesson_finish_all_button.setText(f"تکمیل درس‌های باقی‌مانده ({remaining_now})")
            self.status.setText(
                f"ناظر تمام شد | باقی‌مانده: {remaining_now} | آماده تأیید: {ready_now}"
            )
            if ready_now > 0:
                QTimer.singleShot(0, self.approve_all_ready_lessons_ui)
            elif remaining_now > 0:
                QMessageBox.information(
                    self, "وضعیت درس‌ها",
                    f"فعلاً {remaining_now} درس به‌دلیل محدودیت ناظر باقی مانده؛ دوباره همین دکمه را بزن تا ادامه دهد."
                )

        self._start_job("finish_remaining_lessons", run_batch, finish)

    def _ready_lesson_rows(self, limit=100000):
        rows = self._dedupe_human_pending_rows(self.runtime.human_learning_pending(limit))
        result = []
        for row in rows:
            payload = row.get("payload", {}) or {}
            if row.get("source") != "learning_candidate":
                continue
            if payload.get("source") != "direct_user_requested_teaching_100_batch":
                continue
            if row.get("status") not in {"pending", "human_pending"}:
                continue
            review = self.runtime.chatgpt_learning_review_status(row.get("proposal_id")).get("row", {})
            if review.get("chatgpt_decision") != "learn" or review.get("status") != "human_pending":
                continue
            result.append(row)
        return result

    def review_ready_lessons(self):
        try:
            rows = self._ready_lesson_rows(100000)
        except Exception as exc:
            QMessageBox.warning(self, "بازبینی درس‌ها", str(exc))
            return
        if not rows:
            QMessageBox.information(self, "بازبینی درس‌ها", "فعلاً درس آماده‌ای برای تأیید وجود ندارد.")
            return
        # Reuse the existing detailed human-review dialog, but feed it only the
        # governed ready-lesson subset.
        self.review_pending_learning(rows_override=rows)

    def approve_all_ready_lessons_ui(self):
        try:
            rows = self._ready_lesson_rows(100000)
        except Exception as exc:
            QMessageBox.warning(self, "تأیید درس‌ها", str(exc))
            return
        if not rows:
            QMessageBox.information(self, "تأیید درس‌ها", "فعلاً هیچ درس آماده‌ای برای تأیید وجود ندارد.")
            return
        count = len(rows)
        answer = QMessageBox.question(
            self, "تأیید همه درس‌های آماده",
            f"{count} درس توسط ناظر LEARN شده و منتظر تأیید توست. همه همین {count} درس تأیید شوند؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        proposal_ids = [row.get("proposal_id") for row in rows if row.get("proposal_id")]
        def approve_ready():
            approved = failed = 0
            failures = []
            for proposal_id in proposal_ids:
                result = self.runtime.approve_learning(
                    proposal_id, human_confirmed=True, source="gui_lessons_bulk")
                if result.get("ok"):
                    approved += 1
                else:
                    failed += 1
                    failures.append({"proposal_id": proposal_id, "reason": result.get("reason")})
            return {"approved": approved, "failed": failed, "failures": failures}
        def finish(result):
            self.status.setText(
                f"درس‌های تأییدشده: {result.get('approved', 0)} | ناموفق: {result.get('failed', 0)}")
            self.refresh_learning_stats()
        self._start_job("approve_ready_lessons", approve_ready, finish)

    def _selected_lesson_row(self):
        item = self.learning_queue_rows.currentItem() if hasattr(self, "learning_queue_rows") else None
        if item is None:
            return None
        proposal_id = item.data(Qt.UserRole)
        if not proposal_id:
            return None
        try:
            from persistence import load_critical_json
            rows = load_critical_json(self.runtime._chatgpt_review_path(), [])
            return next((row for row in rows if row.get("proposal_id") == proposal_id), None)
        except Exception:
            return None

    def update_lesson_action_buttons(self, *args):
        row = self._selected_lesson_row()
        status = (row or {}).get("status")
        has_row = row is not None
        self.lesson_view_button.setEnabled(has_row)
        self.lesson_review_button.setEnabled(status in {"pending", "WAITING_FOR_REVIEWER"})
        self.lesson_approve_button.setEnabled(status == "human_pending" and (row or {}).get("chatgpt_decision") == "learn")
        self.lesson_reject_button.setEnabled(status == "human_pending")

    def view_selected_lesson(self):
        row = self._selected_lesson_row()
        if not row:
            return
        payload = row.get("payload", {}) or {}
        lines = [
            f"موضوع: {payload.get('mission_title', '—')}",
            f"درس: {payload.get('unit_title', '—')}",
            f"وضعیت: {row.get('status', '—')}",
            f"شناسه: {row.get('proposal_id', '—')}",
            "",
            f"هدف: {payload.get('learning_objective', '—')}",
            f"محتوا: {payload.get('lesson', payload.get('claim', '—'))}",
            f"مثال‌ها: {payload.get('examples', [])}",
            f"تمرین: {payload.get('practice_result', '—')}",
            f"اثر مورد انتظار: {payload.get('expected_effect', '—')}",
            "",
            f"تصمیم ناظر: {row.get('chatgpt_decision', '—')}",
            f"مدل ناظر: {row.get('model', '—')}",
            f"نظر ناظر: {row.get('review', '—')}",
        ]
        self._dialog("جزئیات درس", "\n".join(str(x) for x in lines))

    def review_selected_lesson(self):
        row = self._selected_lesson_row()
        if not row or row.get("status") not in {"pending", "WAITING_FOR_REVIEWER"}:
            return
        proposal_id = row.get("proposal_id")
        # Target the selected durable ID without changing global queue order.
        self._start_job("lesson_review:" + str(proposal_id),
                        lambda: self.runtime.process_one_chatgpt_learning_review(proposal_id=proposal_id),
                        lambda result: self.refresh_learning_stats())
        self.update_lesson_action_buttons()

    def approve_selected_lesson(self):
        row = self._selected_lesson_row()
        if not row or row.get("status") != "human_pending" or row.get("chatgpt_decision") != "learn":
            return
        proposal_id = row.get("proposal_id")
        answer = QMessageBox.question(self, "تأیید درس", "همین درس تأیید و وارد یادگیری شود؟", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._start_job("lesson_approve:" + str(proposal_id),
                        lambda: self.runtime.approve_learning(proposal_id, human_confirmed=True, source="gui_lesson"),
                        lambda result: self.refresh_learning_stats())
        self.update_lesson_action_buttons()

    def reject_selected_lesson(self):
        row = self._selected_lesson_row()
        if not row or row.get("status") != "human_pending":
            return
        proposal_id = row.get("proposal_id")
        answer = QMessageBox.question(self, "رد درس", "همین درس رد شود؟", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._start_job("lesson_reject:" + str(proposal_id),
                        lambda: self.runtime.reject_learning(proposal_id),
                        lambda result: self.refresh_learning_stats())
        self.update_lesson_action_buttons()

    def refresh_learning_queue(self):
        try:
            from persistence import load_critical_json
            rows = load_critical_json(self.runtime._chatgpt_review_path(), [])
            lesson_rows = []
            for row in rows:
                payload = row.get("payload", {}) or {}
                if row.get("source") != "learning_candidate":
                    continue
                if payload.get("source") != "direct_user_requested_teaching_100_batch":
                    continue
                if payload.get("mission_title") not in {"پایتون", "انگلیسی", "فارسی"}:
                    continue
                lesson_rows.append(row)
            selected_id = self.learning_queue_rows.currentItem().data(Qt.UserRole) if self.learning_queue_rows.currentItem() else None
            self.learning_queue_rows.clear()
            # Put items the user can act on or has just approved at the top.
            # Keep the pending backlog visible after those, while preserving all 100 lessons.
            status_order = {"human_pending": 0, "approved": 1, "rejected": 2,
                            "pending": 3, "waiting_for_reviewer": 3, "WAITING_FOR_REVIEWER": 3}
            lesson_rows.sort(key=lambda row: (status_order.get(row.get("status"), 9),
                                               str((row.get("payload") or {}).get("mission_title", "")),
                                               int((row.get("payload") or {}).get("sequence", 0) or 0)))
            labels = {"pending": "منتظر ناظر", "waiting_for_reviewer": "منتظر ناظر",
                      "WAITING_FOR_REVIEWER": "منتظر ناظر",
                      "human_pending": "منتظر تأیید انسان", "approved": "یادگرفته‌شده",
                      "rejected": "ردشده"}
            for row in lesson_rows:
                payload = row.get("payload", {}) or {}
                subject = payload.get("mission_title", "—")
                title = payload.get("unit_title", payload.get("lesson", "—"))
                sequence = payload.get("sequence")
                prefix = f"{int(sequence):02d}. " if isinstance(sequence, (int, float)) else ""
                state = labels.get(row.get("status"), str(row.get("status", "—")))
                self.learning_queue_rows.addItem(f"{subject} | {prefix}{title} | {state}")
                item = self.learning_queue_rows.item(self.learning_queue_rows.count() - 1)
                item.setData(Qt.UserRole, row.get("proposal_id"))
                if row.get("proposal_id") == selected_id:
                    self.learning_queue_rows.setCurrentItem(item)
            counts = {}
            for row in lesson_rows:
                counts[row.get("status", "unknown")] = counts.get(row.get("status", "unknown"), 0) + 1
            waiting_count = (counts.get("pending", 0)
                             + counts.get("waiting_for_reviewer", 0)
                             + counts.get("WAITING_FOR_REVIEWER", 0))
            self.learning_queue_status.setText(
                f"کل ۱۰۰ درس: {len(lesson_rows)} | منتظر ناظر: {waiting_count} | "
                f"منتظر تأیید تو: {counts.get('human_pending', 0)} | یادگرفته‌شده: {counts.get('approved', 0)} | ردشده: {counts.get('rejected', 0)}")
            remaining_count = self._remaining_lesson_count()
            ready_count = int(counts.get('human_pending', 0) or 0)
            self.lesson_finish_all_button.setText(
                f"تکمیل درس‌های باقی‌مانده ({remaining_count})"
            )
            self.lesson_finish_all_button.setEnabled((remaining_count + ready_count) > 0)
            if self.learning_queue_rows.currentItem() is None and self.learning_queue_rows.count():
                self.learning_queue_rows.setCurrentRow(0)
            self.update_lesson_action_buttons()
        except Exception as exc:
            self.learning_queue_rows.clear()
            self.learning_queue_status.setText(f"خطا در نمایش صف درس‌ها: {type(exc).__name__}")

    def refresh_missions(self):
        try:
            rows = self.runtime.learning_missions_status()
            selected = self.mission_rows.currentItem().data(Qt.UserRole) if self.mission_rows.currentItem() else None
            self.mission_rows.clear()
            for mission in rows:
                current = next((u for u in mission.get("units", []) if u.get("unit_id") == mission.get("current_unit")), None)
                review_wait = sum(x.get("status") == "waiting_for_reviewer" for x in mission.get("candidate_history", []))
                human_wait = sum(x.get("status") == "human_pending" for x in mission.get("candidate_history", []))
                text = (f"{mission.get('title')} | {mission.get('progress_percent', 0)}٪ | "
                        f"{mission.get('current_level', '—')} | {current.get('title', 'پایان‌یافته') if current else 'پایان‌یافته'} | "
                        f"ناظر: {review_wait}، انسان: {human_wait} | بعدی: {mission.get('next_action', '—')}")
                self.mission_rows.addItem(text)
                item = self.mission_rows.item(self.mission_rows.count() - 1)
                item.setData(Qt.UserRole, mission.get("mission_id"))
                if mission.get("mission_id") == selected: self.mission_rows.setCurrentItem(item)
            self.mission_status.setText(
                " | ".join(f"{m.get('title')}: نقاط ضعف {len(m.get('weak_units', []))}; "
                           f"گام بعدی {m.get('next_action', '—')}" for m in rows) or "مأموریتی ثبت نشده است.")
        except Exception as exc:
            self.mission_status.setText(f"وضعیت مأموریت‌ها در دسترس نیست: {type(exc).__name__}")

    def _selected_mission_id(self):
        item = self.mission_rows.currentItem() if hasattr(self, "mission_rows") else None
        return item.data(Qt.UserRole) if item else None

    def pause_selected_mission(self):
        mission_id = self._selected_mission_id()
        if mission_id:
            self._start_job("mission_pause", lambda: self.runtime.learning_missions.pause(mission_id),
                            lambda result: self.refresh_missions())

    def resume_selected_mission(self):
        mission_id = self._selected_mission_id()
        if mission_id:
            self._start_job("mission_resume", lambda: self.runtime.learning_missions.resume(mission_id),
                            lambda result: self.refresh_missions())

    def assess_selected_mission(self):
        mission_id = self._selected_mission_id()
        if not mission_id: return
        lesson = self.runtime.prepare_mission_lesson(mission_id)
        if not lesson:
            self._dialog("مأموریت", "درس جاری پیدا نشد."); return
        if lesson.get("ok") is False:
            self._dialog("پیش‌نیاز", f"این درس تا تکمیل پیش‌نیاز قابل شروع نیست: {lesson.get('missing', [])}"); return
        self._dialog("درس مأموریت", json.dumps(lesson, ensure_ascii=False, indent=2))
        evidence, accepted = QInputDialog.getMultiLineText(
            self, "ثبت شواهد ارزیابی", "شرح تمرین، پاسخ و شاهد قابل بررسی:")
        if not accepted or not evidence.strip(): return
        score, accepted = QInputDialog.getDouble(
            self, "نتیجه ارزیابی", "نمره ارزیابی (۰ تا ۱):", .8, 0.0, 1.0, 2)
        if not accepted: return
        transfer = QMessageBox.question(
            self, "آزمون انتقال", "آیا یک مثال تازه/انتقالی را با موفقیت حل کردید؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes
        self._start_job("mission_assessment", lambda: self.runtime.submit_mission_assessment(
            mission_id, lesson["unit_id"], score, evidence, evidence, transfer),
            lambda result: (self.status.setText("candidate در صف داوری قرار گرفت" if result.get("candidate") else
                                                "ارزیابی ثبت شد؛ بخش نیازمند تمرین مجدد است" if result.get("remediation") else
                                                "ارزیابی ثبت نشد: " + str(result.get("reason", "نامشخص"))),
                            self.refresh_missions()))

    def refresh_events(self):
        try:
            self.events.clear()
            event_names = {
                "runtime_ready": "آماده‌سازی هسته", "language_analysis": "تحلیل زبان",
                "cognitive_cycle": "چرخه شناختی", "plan_created": "ساخت برنامه",
                "reflection": "بازتاب", "learning_update": "به‌روزرسانی یادگیری",
                "response_generated": "تولید پاسخ", "canonical_cognitive_turn": "نوبت شناختی اصلی",
                "learning_goal_created": "ایجاد هدف یادگیری", "self_correction_snapshot": "وضعیت خوداصلاحی"
            }
            for e in self.runtime.events.recent(10):
                event = event_names.get(str(e.get("event", "")), str(e.get("event", "رویداد")))
                stage = str(e.get("stage", "—")); status = str(e.get("status", "—"))
                status_fa = {"completed": "تکمیل شد", "failed": "ناموفق", "running": "در حال اجرا"}.get(status, status)
                self.events.addItem(f"{event} | مرحله: {stage} | وضعیت: {status_fa}")
        except Exception: pass
    def show_memory(self):
        try: text = "\n".join(map(str, self.runtime.memory.recent(30))) or "حافظه‌ای برای نمایش نیست"
        except Exception as e: text = f"خطا: {e}"
        QMessageBox.information(self, "حافظه", text)
    def show_trace(self):
        try:
            rows = self.runtime.events.recent(50)
            if not rows:
                text = "ردیابی‌ای برای نمایش نیست"
            else:
                labels = {
                    "time": "زمان", "event": "رویداد", "turn_id": "شناسه نوبت",
                    "stage": "مرحله", "status": "وضعیت", "duration_ms": "مدت (میلی‌ثانیه)",
                    "data": "جزئیات", "intent": "هدف/نیت", "confidence": "اطمینان",
                    "goal": "هدف", "topic": "موضوع", "reference": "مرجع",
                    "reasoning_status": "وضعیت استدلال", "answer_status": "وضعیت پاسخ",
                    "verification_status": "وضعیت راستی‌آزمایی", "verification_reasons": "دلایل راستی‌آزمایی",
                    "memory_count": "تعداد حافظه", "knowledge_count": "تعداد دانش",
                    "elapsed_ms": "زمان پردازش", "verified": "تأییدشده", "score": "امتیاز",
                    "route": "مسیر پاسخ", "mode": "حالت پاسخ", "canonical": "مسیر اصلی"
                }
                def render(value, level=0):
                    if isinstance(value, dict):
                        return "\n".join(f"{labels.get(str(k), str(k))}: {render(v, level + 1)}" for k, v in value.items())
                    if isinstance(value, list):
                        return " | ".join(render(v, level + 1) for v in value)
                    if isinstance(value, bool):
                        return "بله" if value else "خیر"
                    return str(value)
                blocks = []
                for i, row in enumerate(rows, 1):
                    blocks.append(f"ردیابی {i}\n{render(row)}")
                text = "\n\n────────────────────\n\n".join(blocks)
        except Exception as e:
            text = f"خطا در ردیابی پاسخ: {e}"
        d = QDialog(self); d.setWindowTitle("ردیابی پاسخ"); d.resize(1000, 720); d.setLayoutDirection(Qt.RightToLeft)
        l = QVBoxLayout(d); box = QPlainTextEdit(); box.setReadOnly(True); box.setPlainText(text); l.addWidget(box, 1)
        close = QPushButton("بستن"); close.clicked.connect(d.accept); l.addWidget(close); d.exec()
    def run_benchmark(self):
        if not self.busy and not self._jobs:
            self._start_job("benchmark", self.runtime.roadmap_benchmark)
    def show_settings(self):
        d = QDialog(self); d.setWindowTitle("تنظیمات"); d.setLayoutDirection(Qt.RightToLeft); l = QVBoxLayout(d)
        l.addWidget(QLabel("هسته: IRAN Symbolic Core")); l.addWidget(QLabel("حالت: کاملاً محلی و نمادین"))
        l.addWidget(QLabel("یادگیری اینترنتی: فقط با تأیید کاربر"))
        z = QDialogButtonBox(QDialogButtonBox.Ok); z.accepted.connect(d.accept); l.addWidget(z); d.exec()

    def bulk_review_refresh(self):
        try:
            from persistence import load_critical_json
            path = self.runtime.root / "data/chatgpt_review.json" if hasattr(self.runtime, "root") else Path("data/chatgpt_review.json")
            rows = load_critical_json(path, [])
            accepted = sum(1 for row in rows if row.get("status") == "approved" or row.get("human_decision") == "approved")
            rejected = sum(1 for row in rows if row.get("status") == "rejected" or row.get("human_decision") == "rejected")
            errors = sum(1 for row in rows if row.get("status") == "error")
            self.review_accepted.setText(f"تأیید شده: {accepted}")
            self.review_rejected.setText(f"رد شده: {rejected}")
            self.review_errors.setText(f"خطاهای بازبینی: {errors}")
        except Exception as exc:
            self.review_errors.setText(f"خطاهای بازبینی: خواندن ناموفق (.bak recovery فعال) | {exc}")



if __name__ == "__main__":
    if not _acquire_gui_lock():
        sys.exit(0)
    app = QApplication(sys.argv); app.setLayoutDirection(Qt.RightToLeft); app.setFont(QFont("Tahoma", 10))
    app.setStyleSheet("""
    QWidget { background:#0b1017; color:#eef2f7; font-family:'Tahoma','Segoe UI','Arial'; font-size:10.5pt; }
    QMainWindow { background:#0b1017; }
    QFrame#header, QFrame#sidebar, QFrame#composer { background:#111923; border:1px solid #223044; border-radius:12px; }
    QLabel { background:transparent; }
    QLabel#title { font-size:20pt; font-weight:800; color:#ffffff; }
    QLabel#subtitle, QLabel#hint { color:#8fa0b5; }
    QLabel#sectionTitle { font-size:12pt; font-weight:700; color:#dbe7f5; padding:4px 0; }
    QLabel#statusPill { background:#142235; color:#b9d7ff; border:1px solid #29405f; border-radius:12px; padding:6px 12px; font-weight:700; }
    QLabel#metric { background:#101823; border:1px solid #202d3e; border-radius:9px; padding:8px 10px; color:#d8e2ee; }
    QLineEdit,QPlainTextEdit,QTextBrowser,QListWidget,QComboBox { background:#0f1721; border:1px solid #253246; border-radius:10px; padding:9px; selection-background-color:#2f6fb5; }
    QTextBrowser#chatView { font-size:11.5pt; padding:18px; border:1px solid #223044; }
    QListWidget#sessions { outline:0; }
    QListWidget::item { padding:8px; border-radius:7px; }
    QListWidget::item:selected { background:#1d3048; color:#ffffff; }
    QPushButton { background:#182332; border:1px solid #2a3b52; border-radius:9px; padding:8px 12px; min-height:20px; }
    QPushButton:hover { background:#213149; border-color:#3a5575; }
    QPushButton:pressed { background:#132033; }
    QPushButton#primaryButton, QPushButton#sendButton { background:#2563a9; border-color:#2e78c8; color:white; font-weight:700; }
    QPushButton#primaryButton:hover, QPushButton#sendButton:hover { background:#2d72bd; }
    QPushButton#internetButton { min-width:135px; }
    QMenu { background:#182332; border:1px solid #2a3b52; padding:5px; }
    QMenu::item { padding:8px 18px; }
    QMenu::item:selected { background:#29405f; }
    QTabWidget::pane { border:1px solid #223044; border-radius:10px; background:#0d141d; top:-1px; }
    QTabBar::tab { background:#111923; border:1px solid #223044; padding:9px 18px; margin-left:4px; border-top-left-radius:8px; border-top-right-radius:8px; }
    QTabBar::tab:selected { background:#1b2a3d; color:#ffffff; border-bottom-color:#1b2a3d; }
    QScrollArea { border:0; }
    QScrollBar:vertical { background:#0d141d; width:10px; margin:0; }
    QScrollBar::handle:vertical { background:#2b3b50; min-height:30px; border-radius:5px; }
    #learningHeader { font-size:16pt; font-weight:700; padding:4px; }
    #sourceLabel { font-weight:700; color:#cbd5e1; }
    """)
    window = ChatWindow(); window.show(); sys.exit(app.exec())
