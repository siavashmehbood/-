"""Typed read-only goal capabilities consumed by one planner/runner/lifecycle."""
from dataclasses import dataclass
from fractions import Fraction
from core.inspection_goal import valid_scope,valid_csv_scope,valid_column,valid_text_scope,valid_text_query
from core.verification import verify_read_result

@dataclass(frozen=True)
class ReadStage:
    source: int
    derive: bool
    baseline: int  # one-based evidence key for the first observation

@dataclass(frozen=True)
class Workflow:
    kind:str
    strategy:str
    first:str
    check:str
    change_reason:str
    preview:str
    stages:tuple[ReadStage,...]=(ReadStage(0,True,1),ReadStage(0,False,1),ReadStage(0,False,1))

    def sources(self,goal):
        return (goal["scope"],goal["parameters"]["second_scope"]) if self.kind=="csv_comparison" else (goal["scope"],)

    def source_for(self,goal,index):
        return self.sources(goal)[self.stages[index].source]

    def accepts(self,goal):
        if goal.get("kind")!=self.kind:return False
        if self.kind=="scoped_inventory":return valid_scope(goal.get("scope"))
        p=goal.get("parameters")
        if self.kind=="text_evidence":
            return valid_text_scope(goal.get("scope")) and isinstance(p,dict) and set(p)=={"query"} and valid_text_query(p["query"])
        expected={"column","group","second_scope"} if self.kind=="csv_comparison" else {"column","group"}
        if self.kind=="csv_comparison" and (not isinstance(p,dict) or not valid_csv_scope(p.get("second_scope"))
                or not isinstance(goal.get("scope"),str) or p["second_scope"].casefold()==goal["scope"].casefold()):
            return False
        return (valid_csv_scope(goal.get("scope")) and isinstance(p,dict) and set(p)==expected
                and valid_column(p["column"]) and isinstance(p["group"],str)
                and (not p["group"] or valid_column(p["group"])) and p["column"]!=p["group"])

    def plan(self,planner,goal):
        if self.kind=="scoped_inventory":return planner.build_scoped_inventory(goal["scope"])
        if self.kind=="text_evidence":return planner.build_text_evidence(goal["scope"],**goal["parameters"])
        if self.kind=="csv_comparison":return planner.build_csv_comparison(goal["scope"],**goal["parameters"])
        return planner.build_csv_analysis(goal["scope"],**goal["parameters"])

    def params(self,goal):
        if self.kind=="text_evidence":return {"query":goal["parameters"]["query"]}
        return {} if self.kind=="scoped_inventory" else {k:goal["parameters"][k] for k in ("column","group")}

    def identity_args(self,goal):
        # Existing inventory receipts retain their exact identity from v1.
        return goal["scope"] if self.kind=="scoped_inventory" else [goal["scope"],goal["parameters"]]

    def bound_sources(self):
        return self.kind in {"csv_comparison","text_evidence","linked_csv_analysis"}

    def valid_summary(self,value,goal,index=None):
        if self.bound_sources():
            if (index is None or not isinstance(value,dict) or set(value)!={"scope","observation"}
                    or value["scope"]!=self.source_for(goal,index)):return False
            value=value["observation"]
        if not verify_read_result(self.check,value)[0]:return False
        return self.kind=="scoped_inventory" or all(value.get(k)==v for k,v in self.params(goal).items())

    def aggregate(self,result):
        if self.kind=="text_evidence":
            from tools.scoped_text import summarize
            return {"scope":result["scope"],"observation":summarize(result["observation"])}
        if self.bound_sources():
            from tools.scoped_csv import summarize
            return {"scope":result["scope"],"observation":summarize(result["observation"])}
        if self.kind=="scoped_inventory":
            from tools.scoped_inventory import summarize
        else:
            from tools.scoped_csv import summarize
        return summarize(result)

    def valid_evidence(self,evidence,goal,index):
        if not isinstance(evidence,dict) or set(evidence)!={str(i+1) for i in range(index)}:return False
        for i in range(index):
            stage=self.stages[i]
            if not self.valid_summary(evidence.get(str(i+1)),goal,i):return False
            if not stage.derive and evidence[str(i+1)]!=evidence.get(str(stage.baseline)):return False
        return True

    def format_completed(self,gid,goal,evidence):
        if self.kind=="text_evidence":
            s=evidence[str(len(self.stages))]["observation"]
            lines=[f"هدف {gid} | تطابق واژگانی تأییدشده در فایل {goal['scope']}",
                   f"واژه‌ها: {s['query']} | تعداد سطرهای منطبق: {s['match_count']} از {s['line_count']}"]
            lines.extend(f"• سطر {m['line']}: {m['text']}" for m in s["matches"])
            if not s["matches"]:lines.append("شاهدی نیافتم؛ نبود تطابق واژگانی به معنی نبود پاسخ یا حقیقت نیست.")
            if s["match_count"]>len(s["matches"]):lines.append("فقط ۸ سطر اول منطبق نمایش داده شده‌اند.")
            lines.extend(["نقل مستقیم دادهٔ فایل، نه نتیجه‌گیری معنایی یا تأیید حقیقت؛ سه مشاهده سازگار، آخرین مشاهدهٔ ثبت‌شده.",
                          "شناسهٔ شاهد: "+s["digest"][:16]])
            return "\n".join(lines)
        if self.kind=="csv_comparison":
            first,second=(evidence[str(i)]["observation"] for i in (5,6))
            return self.format_comparison(gid,goal,first,second)
        summary=evidence[str(len(self.stages))]
        if self.kind=="linked_csv_analysis":summary=summary["observation"]
        return self.format_report(gid,goal["scope"],summary)

    def format_comparison(self,gid,goal,first,second):
        a,b=Fraction(first["overall"]["total"]),Fraction(second["overall"]["total"])
        sources=self.sources(goal)
        lines=[f"هدف {gid} | مقایسهٔ تأییدشدهٔ ستون {first['column']}",
               f"اول: {sources[0]} | دوم: {sources[1]}",
               f"جمع اول: {a} | جمع دوم: {b} | اختلاف دوم − اول: {b-a}",
               f"تعداد سطرهای اول: {first['overall']['count']} | دوم: {second['overall']['count']}"]
        groups_a,groups_b=first["groups"],second["groups"]
        if first["group"]:
            lines.append(f"به تفکیک ستون {first['group']}:")
            reconciled=Fraction()
            for label in sorted(groups_a.keys()|groups_b.keys()):
                x=Fraction(groups_a[label]["total"]) if label in groups_a else None
                y=Fraction(groups_b[label]["total"]) if label in groups_b else None
                reconciled+=(y if y is not None else 0)-(x if x is not None else 0)
                if x is None:lines.append(f"• {label}: فقط در فایل دوم، جمع {y}")
                elif y is None:lines.append(f"• {label}: فقط در فایل اول، جمع {x}")
                else:lines.append(f"• {label}: {x} → {y} | اختلاف: {y-x}")
            if reconciled!=b-a:raise ValueError("unreconciled_comparison")
            lines.append("گروه غایب به معنی مقدار صفر یا علت اختلاف نیست.")
        lines.extend(["سه مشاهدهٔ سازگار برای هر فایل؛ گزارش آخرین مشاهده‌هاست، نه یک عکس هم‌زمان. هیچ‌کدام تغییر داده نشد.",
                      f"شاهد اول: {first['digest'][:16]} | شاهد دوم: {second['digest'][:16]}"])
        return "\n".join(lines)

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
 "text_evidence":Workflow("text_evidence","verified-text-evidence","scoped_text_lines","scoped_text_evidence",
    "text_changed_replan","فقط متن فایل TXT/MD مشخص خوانده می‌شود؛ همهٔ واژه‌ها باید در یک سطر باشند. حداکثر ۸ شاهد؛ هیچ دستوری از فایل اجرا نمی‌شود."),

 "scoped_inventory":Workflow("scoped_inventory","verified-scoped-inventory","scoped_project_inventory","scoped_project_summary",
    "inventory_changed_replan","فقط اندازه و مسیر نسبی فایل‌های غیرمخفی؛ پوشه‌های داخلی نادیده گرفته می‌شوند. هیچ محتوایی از پوشه خوانده یا فایل‌های آن تغییر نمی‌کند."),
 "csv_analysis":Workflow("csv_analysis","verified-csv-analysis","scoped_csv_rows","scoped_csv_summary",
    "csv_changed_replan","فقط همین فایل CSV و ستون‌های مشخص خوانده می‌شوند؛ سطر نامعتبر باعث توقف می‌شود. هیچ فایلی تغییر نمی‌کند."),
 "csv_comparison":Workflow("csv_comparison","verified-csv-comparison","scoped_csv_rows","scoped_csv_summary",
    "csv_changed_replan","فقط دو فایل CSV نام‌برده و ستون‌های مشخص؛ هیچ فایلی تغییر نمی‌کند. گروه غایب جدا گزارش می‌شود.",
    (ReadStage(0,True,1),ReadStage(1,True,2),ReadStage(0,False,1),ReadStage(1,False,2),
     ReadStage(0,False,1),ReadStage(1,False,2)))
}

# Reserved synthetic view used only by the consent-bound plan observation.
# The persisted linked row uses a different kind, never a generic goal.
LINKED_CSV=Workflow("linked_csv_analysis","verified-csv-analysis","scoped_csv_rows","scoped_csv_summary",
                    "csv_changed_replan","فقط فایل و ستون‌های صریح؛ سه مشاهدهٔ سازگار.")

def workflow_for(goal):
    spec=LINKED_CSV if goal.get("kind")==LINKED_CSV.kind else WORKFLOWS.get(goal.get("kind"))
    return spec if spec and spec.accepts(goal) else None
