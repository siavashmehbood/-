"""Report preview and one-shot explicitly authorized local export.

The full displayed body is generated from the same validated historical or
user-declared receipt as plan status. Neither confirmation nor file receipt marks tasks
complete. A changed source/progress/directory/body requires a new preview.
"""
from dataclasses import asdict, dataclass
import hashlib
import secrets

from core.report_export import valid_report_path
from persistence import StateCorruptionError
from runtime.document_progress import _context_from_row, _load, _format, _digest, _is_user
from tools.scoped_report import MAX_BYTES, directory_binding, publish, ExportReceipt, verify_published


@dataclass(frozen=True)
class ReportResult:
    answer: str
    verification: str
    pending: dict | None = None
    receipt: dict | None = None


def _snapshot(runtime, gid, scope):
    if type(gid) is not int or gid < 1 or not valid_report_path(scope):
        raise ValueError("شناسه برنامه یا مسیر گزارش معتبر نیست.")
    rows = [r for r in runtime.goals.list() if r.get("id") == gid]
    if len(rows) != 1:
        raise ValueError("برنامه مستند یکتایی با این شناسه وجود ندارد.")
    row = rows[0]
    context = _context_from_row(runtime, row)
    if context is None:
        raise ValueError("برنامهٔ فعال و قابل تأیید نیست.")
    params, problem, result = _load(runtime, row)
    direct=_is_user(params["receipt"])
    title="# گزارش برنامه اعلام‌شده کاربر ایران" if direct else "# گزارش تاریخی برنامه مستند ایران"
    caveat=("این تصویر وضعیت از اطلاعات اعلام‌شده توسط کاربر است؛ سند یا منبع مستقلی بررسی نشده."
            if direct else "این تصویر وضعیت از رسید تاریخی است؛ فایل‌های منبع فعلی دوباره خوانده نشده‌اند.")
    body = (title+"\n\n"
            + _format(row, params, problem, result, runtime=runtime)
            + "\n\n"+caveat
            + "\nرسید کامل برنامه: " + context["receipt_proof"]
            + "\nرسید وضعیت گزارش‌شده: " + context["progress_proof"] + "\n")
    data = body.encode("utf-8")
    if not 1 <= len(data) <= MAX_BYTES:
        raise ValueError("گزارش از محدوده اندازه مجاز خارج است.")
    return context, body, data, direct


def _pending(context, scope, data, directory, nonce):
    bound = {"version": 1, "context": context, "scope": scope,
             "content_digest": hashlib.sha256(data).hexdigest(),
             "directory": directory, "nonce": nonce}
    return {**bound, "token": _digest(bound)[:32]}


def _preview(runtime, intent):
    context, body, data, _ = _snapshot(runtime, intent.goal_id, intent.scope)
    intro = ("پیش‌نمایش گزارش برنامه؛ هیچ فایلی ساخته یا تغییر داده نشده است.\n"
             f"مسیر در پروژه: {intent.scope}\nمحتوای دقیق فایل (UTF-8):\n\n{body}")
    if not runtime.policy.allows("report_export", explicit=True):
        return ReportResult(intro + "\nذخیره فایل مجاز نیست: مجوز مستقل security.allow_report_exports فعال نیست. "
                "حالت امن و مجوزهای عمومی دست‌نخورده‌اند.", "NOT_EXECUTED", None)
    try:
        directory = directory_binding(runtime.root, intent.scope)
    except (OSError, ValueError):
        return ReportResult(intro + "\nپوشه reports باید از قبل در همین پروژه موجود، معمولی و بدون پیوند باشد؛ "
                "ذخیره قابل آماده‌سازی نیست.", "NOT_EXECUTED", None)
    pending = _pending(context, intent.scope, data, directory, secrets.token_hex(16))
    return ReportResult(intro + f"\nSHA-256: {pending['content_digest']}\n"
            "فقط فایل جدید؛ اگر فایل یکسان از قبل باشد دست‌نخورده می‌ماند، محتوای متفاوت بازنویسی نمی‌شود.\n"
            f"برای ذخیره همین نسخه تایپ کن: «تایید ذخیره گزارش {pending['token']}».", "NOT_EXECUTED", pending)


def _confirm(runtime, intent, preview):
    if (not isinstance(preview, dict) or set(preview) !=
            {"version", "context", "scope", "content_digest", "directory", "nonce", "token"}
            or type(preview["version"]) is not int or preview["version"] != 1
            or not isinstance(preview["nonce"], str) or len(preview["nonce"]) != 32
            or any(c not in "0123456789abcdef" for c in preview["nonce"])
            or intent.query != preview["token"] or not isinstance(preview["context"], dict)):
        return ReportResult("پیش‌نمایش فعال یا کد تأیید معتبر نیست؛ دوباره پیش‌نمایش بگیر.", "NOT_EXECUTED")
    if not runtime.policy.allows("report_export", explicit=True):
        return ReportResult("مجوز مستقل ذخیره گزارش فعال نیست؛ هیچ فایلی نساختم.", "NOT_EXECUTED")
    context, _, data, direct = _snapshot(runtime, preview["context"].get("goal_id"), preview["scope"])
    directory = directory_binding(runtime.root, preview["scope"])
    current = _pending(context, preview["scope"], data, directory, preview["nonce"])
    if current != preview:
        return ReportResult("رسید، پیشرفت، مسیر یا متن گزارش تغییر کرده؛ دوباره پیش‌نمایش بگیر.", "NOT_EXECUTED")
    try:
        receipt = publish(runtime.root, preview["scope"], data, directory)
        if not verify_published(runtime.root, preview["scope"], data, directory):
            raise OSError("fresh readback mismatch")
    except FileExistsError:
        return ReportResult("نام فایل از قبل موجود است؛ چیزی بازنویسی نکردم. برای بررسی یا نام تازه دوباره پیش‌نمایش بگیر.", "NOT_EXECUTED")
    except (OSError, ValueError):
        return ReportResult("ذخیره‌سازی یا بازخوانی قابل تأیید نیست؛ موفقیت گزارش نمی‌شود. "
                "ممکن است فایل تازه ایجاد شده باشد؛ فایل قبلی بازنویسی نشده. قبل از تلاش دوباره مسیر را بررسی کن.", "UNKNOWN", None)
    expected = ExportReceipt(receipt.status, preview["scope"], current["content_digest"], len(data)) if isinstance(receipt, ExportReceipt) else None
    if (expected is None or receipt != expected or receipt.status not in {"CREATED_VERIFIED", "EXISTING_UNCHANGED"}):
        return ReportResult("رسید خروجی قابل تأیید نیست؛ موفقیت گزارش نمی‌شود.", "UNKNOWN")
    label = ("فایل جدید ساخته و با بازخوانی تأیید شد" if receipt.status == "CREATED_VERIFIED"
             else "فایل یکسان از قبل وجود داشت؛ بدون تغییر با بازخوانی تأیید شد")
    return ReportResult(f"{label}: {receipt.scope}\nحجم: {receipt.size} بایت\nSHA-256: {receipt.digest}\n"
            "این تأیید فایل است، نه تأیید مستقل اجرای کارهای برنامه.", "PASS",
            receipt={**asdict(receipt), "goal_id": context["goal_id"],
                     ("source_proof" if direct else "historical_proof"): context["receipt_proof"],
                     "progress_proof": context["progress_proof"]})


def transition(runtime, intent, preview):
    try:
        if intent.action == "document_report_export_preview":
            return _preview(runtime, intent)
        if intent.action == "document_report_export_confirm":
            return _confirm(runtime, intent, preview)
        return ReportResult("مسیر و دستور را دقیق بنویس: «پیش نمایش گزارش برنامه ۴ در فایل reports/plan.md» "
                "و فقط کد تأیید نمایش‌داده‌شده را تایپ کن.", "NOT_EXECUTED", None)
    except ValueError as exc:
        return ReportResult(str(exc), "NOT_EXECUTED")
    except (ArithmeticError, TypeError, KeyError, OSError, StateCorruptionError):
        return ReportResult("رسید برنامه، پوشه یا پیش‌نمایش قابل تأیید نیست؛ موفقیت گزارش نمی‌شود.", "UNKNOWN")
