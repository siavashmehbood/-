"""Bind user-selected cited lines to the existing proof engine."""
from runtime.document_answers import completed_snapshot
from core.document_logic import CitedPremise,parse_selected,reason_cited,format_cited

def handle_document_logic(runtime,intent):
    if intent.action=="document_logic_invalid":
        return "شناسه و سطر هر فرض و نتیجه را دقیق بنویس: «استنتاج مستند از هدف ۱ سطر ۱ و هدف ۲ سطر ۲: آیا آوا یک نوا است؟»","NOT_EXECUTED"
    if intent.action!="document_logic":return None
    try:
        snapshots={};premises=[]
        for gid,line in intent.line_refs:
            if gid not in snapshots:snapshots[gid]=completed_snapshot(runtime,gid)
            s=snapshots[gid]
            if s.count!=len(s.lines):
                raise ValueError(f"شاهد هدف {gid} محدود شده؛ جستجوی دقیق‌تری لازم است.")
            source_lines=dict(s.lines)
            if line not in source_lines:raise ValueError(f"سطر {line} در شاهد هدف {gid} موجود نیست.")
            text=source_lines[line]
            premises.append(CitedPremise(gid,s.scope,s.digest,line,text,parse_selected(text)))
        result,witness=reason_cited(tuple(premises),intent.query)
        return format_cited(result,witness,premises,intent.query),("PASS" if result.status in {"ENTAILED","REFUTED"} else "UNKNOWN")
    except ValueError as exc:return str(exc),"NOT_EXECUTED"
    except (ArithmeticError,KeyError,TypeError):return "استنتاج با بررسی مستقل تأیید نشد؛ نتیجه‌ای اعلام نمی‌کنم.","UNKNOWN"
