"""Typed read-only goal capabilities consumed by one planner/runner/lifecycle."""
from dataclasses import dataclass
from core.inspection_goal import valid_scope,valid_csv_scope,valid_column
from core.verification import verify_read_result

@dataclass(frozen=True)
class Workflow:
    kind:str
    strategy:str
    first:str
    check:str
    change_reason:str
    preview:str

    def accepts(self,goal):
        if goal.get("kind")!=self.kind:return False
        if self.kind=="scoped_inventory":return valid_scope(goal.get("scope"))
        p=goal.get("parameters")
        return (valid_csv_scope(goal.get("scope")) and isinstance(p,dict) and set(p)=={"column","group"}
                and valid_column(p["column"]) and isinstance(p["group"],str)
                and (not p["group"] or valid_column(p["group"])) and p["column"]!=p["group"])

    def plan(self,planner,goal):
        if self.kind=="scoped_inventory":return planner.build_scoped_inventory(goal["scope"])
        return planner.build_csv_analysis(goal["scope"],**goal["parameters"])

    def params(self,goal):
        return {} if self.kind=="scoped_inventory" else goal["parameters"]

    def identity_args(self,goal):
        # Existing inventory receipts retain their exact identity from v1.
        return goal["scope"] if self.kind=="scoped_inventory" else [goal["scope"],goal["parameters"]]

    def valid_summary(self,value,goal):
        if not verify_read_result(self.check,value)[0]:return False
        return self.kind=="scoped_inventory" or all(value.get(k)==v for k,v in self.params(goal).items())

    def aggregate(self,result):
        if self.kind=="scoped_inventory":
            from tools.scoped_inventory import summarize
        else:
            from tools.scoped_csv import summarize
        return summarize(result)

    def format_report(self,gid,scope,summary):
        if self.kind=="scoped_inventory":
            lines=[f"هدف {gid} | گزارش تأییدشدهٔ پوشه {scope} (آخرین مشاهده)",
                   f"تعداد فایل‌ها: {summary['files']} | حجم کل: {summary['bytes']} بایت",
                   "پسوندها: "+("، ".join(f"{k}: {v}" for k,v in summary["by_extension"].items()) or "بدون فایل"),
                   "بزرگ‌ترین فایل‌ها:"]
            lines.extend(f"• {row['path']}: {row['bytes']} بایت" for row in summary["largest"])
            lines += ["هر سه مرحله با مشاهدهٔ سازگار تأیید شدند؛ فایل‌های مخفی و پوشه‌های داخلی خارج از گزارش‌اند. محتوای پوشه خوانده یا فایل‌های آن تغییر نکرد."]
        else:
            def metric(m):return f"تعداد: {m['count']} | جمع: {m['total']} | میانگین: {m['mean']} | کمینه: {m['min']} | بیشینه: {m['max']}"
            lines=[f"هدف {gid} | تحلیل تأییدشدهٔ فایل {scope}، ستون {summary['column']}",
                   metric(summary["overall"])]
            if summary["groups"]:
                lines.append("به تفکیک ستون "+summary["group"]+":")
                lines.extend(f"• {k}: {metric(v)}" for k,v in summary["groups"].items())
            lines.append("همهٔ سطرها معتبر بودند؛ هر سه مشاهده سازگار و محاسبات دقیق‌اند. عدد کسری به صورت صورت/مخرج نمایش داده می‌شود؛ فایل تغییر نکرد.")
        return "\n".join(lines+["شناسهٔ شاهد: "+summary["digest"][:16]])

WORKFLOWS={
 "scoped_inventory":Workflow("scoped_inventory","verified-scoped-inventory","scoped_project_inventory","scoped_project_summary",
    "inventory_changed_replan","فقط اندازه و مسیر نسبی فایل‌های غیرمخفی؛ پوشه‌های داخلی نادیده گرفته می‌شوند. هیچ محتوایی از پوشه خوانده یا فایل‌های آن تغییر نمی‌کند."),
 "csv_analysis":Workflow("csv_analysis","verified-csv-analysis","scoped_csv_rows","scoped_csv_summary",
    "csv_changed_replan","فقط همین فایل CSV و ستون‌های مشخص خوانده می‌شوند؛ سطر نامعتبر باعث توقف می‌شود. هیچ فایلی تغییر نمی‌کند.")
}

def workflow_for(goal):
    spec=WORKFLOWS.get(goal.get("kind"))
    return spec if spec and spec.accepts(goal) else None
