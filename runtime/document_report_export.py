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
    selected: dict | None = None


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
    if intent.complete_observation:return _linked_preview(runtime,intent)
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
    if isinstance(preview,dict) and preview.get("version")==2:return _linked_confirm(runtime,intent,preview)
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


def _linked_snapshot(runtime,gid,task,scope):
    from runtime.plan_report_criterion import ready,evidence_text
    parent,params,problem,context,name=ready(runtime,gid,task,scope)
    checked,body,_,direct=_snapshot(runtime,gid,scope)
    if checked!=context:raise ValueError("رسید برنامه یا پیشرفت تغییر کرده است.")
    if direct:
        body=body.replace("این تصویر وضعیت از اطلاعات اعلام‌شده توسط کاربر است؛ سند یا منبع مستقلی بررسی نشده.",
                          "برنامه اولیه از اطلاعات اعلام‌شده توسط کاربر است؛ منشأ مستقل برای اطلاعات اولیه تأیید نشده. مشاهده‌های بعدی جداگانه ثبت شده‌اند.",1)
    body+=("\nگزارشِ معیار تکمیل کار «"+name+"»؛ تصویر تاریخی پیش از ثبت تکمیل همین کار. "
           "این گزارش وضعیت و نتایج ثبت‌شده را بازتاب می‌دهد؛ تأیید حقیقت داده یا تازگی فایل منبع نیست.\n"
           "نتایج معیارهای مستقل قبلی (بدون بازخوانی تازه):\n"+evidence_text(runtime,parent,params)+"\n")
    data=body.encode("utf-8")
    if not 1<=len(data)<=MAX_BYTES:raise ValueError("گزارش از محدوده اندازه مجاز خارج است.")
    return parent,params,problem,context,name,body,data


def _linked_pending(b,nonce):
    bound={"version":2,"binding":b,"nonce":nonce}
    return {**bound,"token":_digest(bound)[:32]}


def _linked_preview(runtime,intent):
    from runtime.plan_report_criterion import binding
    _,_,_,context,name,body,data=_linked_snapshot(runtime,intent.goal_id,intent.subject,intent.scope)
    intro=(f"پیش‌نمایش گزارش تکمیل کار «{name}»؛ هیچ فایلی ساخته یا تغییر داده نشده است.\n"
           f"مسیر در پروژه: {intent.scope}\nمحتوای دقیق فایل (UTF-8):\n\n{body}")
    if not runtime.policy.allows("report_export",explicit=True):
        return ReportResult(intro+"\nذخیره مجاز نیست: مجوز مستقل security.allow_report_exports فعال نیست.","NOT_EXECUTED")
    directory=directory_binding(runtime.root,intent.scope)
    b=binding(context,name,intent.scope,data,directory)
    pending=_linked_pending(b,secrets.token_hex(16))
    return ReportResult(intro+f"\nSHA-256: {b['content_digest']}\n"
                        "معیار کامل همین کار ذخیره همین نسخه و تأیید مستقل بازخوانی است. "
                        "فقط فایل جدید یا محتوای یکسان؛ هیچ فایل متفاوتی بازنویسی نمی‌شود.\n"
                        f"برای ذخیره همین نسخه تایپ کن: «تایید ذخیره گزارش {pending['token']}».","NOT_EXECUTED",pending)


def _linked_confirm(runtime,intent,preview):
    from runtime.plan_report_criterion import binding,commit
    if (set(preview)!={"version","binding","nonce","token"} or type(preview["version"]) is not int
            or not isinstance(preview["binding"],dict) or not isinstance(preview["nonce"],str)
            or len(preview["nonce"])!=32 or any(c not in "0123456789abcdef" for c in preview["nonce"])
            or intent.query!=preview["token"]):
        return ReportResult("پیش‌نمایش فعال یا کد تأیید معتبر نیست؛ دوباره پیش‌نمایش بگیر.","NOT_EXECUTED")
    if not runtime.policy.allows("report_export",explicit=True):
        return ReportResult("مجوز مستقل ذخیره گزارش فعال نیست؛ هیچ فایلی نساختم.","NOT_EXECUTED")
    b=preview["binding"]
    parent,params,problem,context,name,body,data=_linked_snapshot(runtime,b["plan_id"],b["task"],b["scope"])
    directory=directory_binding(runtime.root,b["scope"])
    current=binding(context,name,b["scope"],data,directory)
    if _linked_pending(current,preview["nonce"])!=preview:
        return ReportResult("رسید، پیشرفت، مسیر یا متن گزارش تغییر کرده؛ دوباره پیش‌نمایش بگیر.","NOT_EXECUTED")
    try:
        receipt=publish(runtime.root,b["scope"],data,directory)
        # The publisher read the bytes back, but parent could have changed during writing.
        # Recheck complete snapshot and permission; CAS is a separate guard.
        if (not runtime.policy.allows("report_export",explicit=True)
                or _linked_snapshot(runtime,b["plan_id"],b["task"],b["scope"])!=(parent,params,problem,context,name,body,data)
                or directory_binding(runtime.root,b["scope"])!=directory):
            raise ValueError("progress or directory changed")
        if not verify_published(runtime.root,b["scope"],data,directory):
            raise OSError("fresh readback mismatch")
        proof,selected=commit(runtime,parent,params,problem,current,body,receipt)
    except FileExistsError:
        return ReportResult("نام فایل از قبل با محتوای متفاوت موجود است؛ چیزی بازنویسی نکردم.","NOT_EXECUTED")
    except (OSError,ValueError,TypeError,KeyError,ArithmeticError,StateCorruptionError):
        return ReportResult("ذخیره یا ثبت تکمیل مستقل قابل تأیید نیست؛ ممکن است فایل ایجاد شده باشد. "
                            "فایل قبلی بازنویسی نشده؛ وضعیت برنامه را بررسی کن. برای ادامه پیش‌نمایش و اجازه تازه لازم است.","UNKNOWN")
    label=("فایل جدید ساخته و با بازخوانی تأیید شد" if receipt.status=="CREATED_VERIFIED" else
           "فایل یکسان از قبل وجود داشت؛ بدون تغییر با بازخوانی تأیید شد")
    return ReportResult(f"{label}: {receipt.scope}\nحجم: {receipt.size} بایت\nSHA-256: {receipt.digest}\n"
                        f"معیار صریح تکمیل همین کار با رسید مستقل ثبت شد؛ گزارش تکمیل {proof['observation_id']}. "
                        "این گزارش تصویر پیش از تکمیل همین کار است، نه ادعای تازگی فعلی فایل یا انجام کار دیگر.\n"
                        f"برای بازیابی: «وضعیت گزارش تکمیل {proof['observation_id']}».","PASS",receipt=proof,selected=selected)


def transition(runtime, intent, preview):
    try:
        if intent.action=="document_report_export_status":
            from runtime.plan_report_criterion import status
            receipt=status(runtime,intent.goal_id)
            label="معیار تکمیل مستقل فعال است." if receipt["completion_active"] else "معیار تاریخی، تکمیل فعال نیست."
            return ReportResult(f"رسید تاریخی گزارش {intent.goal_id} بدون خواندن تازه: {receipt['scope']}\n"
                                f"کار «{receipt['task']}» | حجم {receipt['size']} بایت | SHA-256: {receipt['digest']}\n"
                                +label+" تازگی یا وجود فعلی فایل بررسی نشده است.","PASS",receipt=receipt)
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
