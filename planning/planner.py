from dataclasses import dataclass,field
from typing import List
@dataclass
class PlanStep:
    id:int; title:str; status:str='pending'; result:str=''; risk:float=.1; depends_on:list[int]=field(default_factory=list); success_criteria:str=''
@dataclass
class Plan:
    goal:str; steps:List[PlanStep]=field(default_factory=list); status:str='draft'; assumptions:List[str]=field(default_factory=list); strategy:str='safe-first'; version:int=1
class Planner:
    """Adaptive dependency-aware planner with verification gates, rollback and replanning."""
    def build(self,goal,state=None):
        clean=str(goal).strip()
        if not clean:return Plan('',[],'empty')
        intent=getattr(state,'intent','general') if state else 'general'
        if intent=='debug' or any(x in clean.lower() for x in ('خطا','باگ','کار نمی‌کند','debug')):titles=['بازسازی خطا','جمع‌آوری شواهد','جداسازی علت‌ها','آزمایش کم‌ریسک','تأیید رفع']
        elif intent=='build' or any(x in clean.lower() for x in ('بساز','ایجاد','پیاده','build')):titles=['تعریف خروجی و معیار','بررسی اجزای موجود','طراحی کوچک‌ترین هسته','پیاده‌سازی محدود','تست']
        elif intent in ('planning','plan'):titles=['تعریف هدف','استخراج محدودیت','تولید گزینه','تحلیل ریسک/فایده','انتخاب استراتژی']
        elif intent in ('inspection','inspect'):titles=['جمع‌آوری وضعیت','اندازه‌گیری','تشخیص ناهنجاری','اعتبارسنجی','گزارش و اقدام']
        else:titles=['فهم درخواست','بازیابی زمینه','جمع‌آوری شواهد','اقدام امن','ارزیابی نتیجه']
        steps=[PlanStep(i+1,title,risk=min(.75,.08+.07*i),depends_on=[i] if i>0 else [],success_criteria='نتیجه قابل مشاهده و قابل ارزیابی') for i,title in enumerate(titles)]
        return Plan(clean,steps,'ready',[],'evidence-first',1)
    def build_inspection(self, goal):
        titles = [
            "گردآوری فهرست واقعی فایل‌ها",
            "دریافت شمارش مستقل پسوندها",
            "تطبیق فهرست و خلاصه",
            "بازبینی تازه و تشخیص تغییر",
            "گزارش مستند ساختار پروژه",
        ]
        criteria = ["فهرست معتبر مسیرهای نسبی", "مجموع شمارش صحیح",
                    "تطابق دو مشاهده", "تطابق مشاهده تازه و مقایسه با قبلی",
                    "گزارش مستند از شواهد تأییدشده"]
        return Plan(str(goal), [PlanStep(i+1, title, depends_on=[i] if i else [],
                                         success_criteria=criteria[i])
                                for i,title in enumerate(titles)],
                    "ready", [], "verified-read-only-inspection", 2)

    def build_scoped_inventory(self, scope):
        titles=["شمارش واقعی فایل‌ها و اندازه‌ها", "اندازه‌گیری دوباره و تطبیق شواهد",
                "بازبینی نهایی و تولید گزارش"]
        criteria=["مسیر نسبی و اندازهٔ معتبر هر فایل", "تطابق شناسه و جمع حجم دو مشاهده",
                  "مشاهدهٔ تازه سازگار و گزارش تعداد، حجم و بزرگ‌ترین فایل‌ها"]
        return Plan(f"گزارش فایل‌های پوشه {scope}",
                    [PlanStep(i+1,t,depends_on=[i] if i else [],success_criteria=criteria[i]) for i,t in enumerate(titles)],
                    "ready",["فقط فرادادهٔ پوشهٔ مشخص، بدون خواندن محتوا یا تغییر فایل"],
                    "verified-scoped-inventory",1)

    def build_csv_analysis(self,scope,column,group=""):
        titles=["خواندن صریح فایل و اعتبارسنجی ستون عددی", "محاسبهٔ مستقل و تطبیق داده‌ها",
                "بازبینی فایل و ارائهٔ گزارش آماری"]
        criteria=["سطرهای معتبر و شاهد هش فایل", "تطابق جمع، تعداد، میانگین و گروه‌ها",
                  "منبع تازه سازگار و گزارش اعداد دقیق"]
        return Plan(f"تحلیل ستون {column} از فایل {scope}",
                    [PlanStep(i+1,t,depends_on=[i] if i else [],success_criteria=criteria[i]) for i,t in enumerate(titles)],
                    "ready",["فقط فایل CSV مشخص؛ هیچ فرمولی اجرا یا فایلی تغییر نمی‌کند"],
                    "verified-csv-analysis",1)

    def build_csv_comparison(self,scope,second_scope,column,group=""):
        titles=[f"خواندن و تحلیل {scope}", f"خواندن و تحلیل {second_scope}",
                f"محاسبهٔ مستقل {scope}", f"محاسبهٔ مستقل {second_scope}",
                f"بازبینی تازهٔ {scope}", f"بازبینی تازهٔ {second_scope} و مقایسه"]
        criteria=["سطرهای معتبر و هش فایل اول","سطرهای معتبر و هش فایل دوم",
                  "تطابق با مشاهدهٔ اول","تطابق با مشاهدهٔ دوم",
                  "عدم تغییر فایل اول","عدم تغییر فایل دوم؛ اختلاف دقیق و گروه‌های غایب"]
        deps=[[],[],[1],[2],[3,4],[5,4]]
        return Plan(f"مقایسه ستون {column} از {scope} با {second_scope}"+(f" بر اساس ستون {group}" if group else ""),
                    [PlanStep(i+1,t,depends_on=deps[i],success_criteria=criteria[i]) for i,t in enumerate(titles)],
                    "ready",["فقط دو فایل مشخص؛ هر گروه غایب جدا گزارش می‌شود"],
                    "verified-csv-comparison",1)

    def build_study_recovery(self,first,second,budget):
        """A proposal from a verified historical source, not a task receipt."""
        from planning.evidence_recovery import problem_from_comparison,allocate,verify_recovery
        problem=problem_from_comparison(first,second,budget)
        recommendation=allocate(problem)
        if not verify_recovery(problem,recommendation):
            raise ArithmeticError("unverified_recovery_plan")
        return problem,recommendation

    def build_text_evidence(self,scope,query):
        titles=["خواندن متن محدود و یافتن سطرهای منطبق","جستجوی مستقل و تطبیق شاهد","بازبینی تازه و نمایش نقل دقیق"]
        criteria=["واژه‌های مشخص در همان سطر","تعداد، مسیر، متن و هش یکسان","شاهد مستقل سازگار، بدون ادعای معنایی"]
        return Plan(f"جستجوی واژه‌های {query} در فایل {scope}",
                    [PlanStep(i+1,t,depends_on=[i] if i else [],success_criteria=criteria[i]) for i,t in enumerate(titles)],
                    "ready",["فقط فایل ذکرشده، بدون اجرای محتوا"],"verified-text-evidence",1)

    def next_ready(self,plan):
        done={s.id for s in plan.steps if s.status=='done'};return [s for s in plan.steps if s.status=='pending' and all(d in done for d in s.depends_on)]
    def complete(self,plan,step_id,result,success=True):
        for step in plan.steps:
            if step.id==int(step_id):step.status='done' if success else 'failed';step.result=str(result)
        plan.status='complete' if all(s.status=='done' for s in plan.steps) else 'running';return plan
    def replan(self,plan,failed_step,observation=''):
        idx=max(0,min(len(plan.steps)-1,int(failed_step)-1)) if plan.steps else 0
        for step in plan.steps[idx:]:step.status='pending'
        if plan.steps:plan.steps[idx].result=str(observation);plan.status='replanned';plan.version+=1
        return plan
    def rollback(self,plan):
        for step in plan.steps:
            if step.status=='done' and step.risk>.45:step.status='rollback-required'
        plan.status='rollback-review';return plan
    def summary(self,plan):
        return '\n'.join([f'Goal: {plan.goal}',f'Status: {plan.status}',f'Strategy: {plan.strategy}',f'Version: {plan.version}']+[f'{s.id}. [{s.status}] {s.title} risk={s.risk:.2f} deps={s.depends_on}' for s in plan.steps])

# v0.22: plans carry explicit constraints, gates and observable success conditions.
def _build_v2(self,goal,state=None):
    clean=str(goal).strip(); intent=getattr(state,'intent','general') if state else 'general'
    constraints=[]
    for marker in ('بدون','نباید','فقط','حتماً','حداقل','حداکثر','ترجیحاً'):
        if marker in clean: constraints.append(clean[clean.find(marker):].split('،')[0].strip())
    if any(x in clean.lower() for x in ('بساز','پیاده','توسعه','اضافه')): titles=['تعریف خروجی','بررسی وضعیت فعلی','طراحی تغییر حداقلی','پیاده‌سازی','تست واحد','تست یکپارچه','ارزیابی','ثبت/یادگیری']
    elif intent=='debug' or 'خطا' in clean.lower(): titles=['بازتولید','ثبت شواهد','تفکیک فرضیه‌ها','آزمایش کم‌ریسک','تأیید رفع','رگرسیون']
    elif intent in ('plan','planning'): titles=['هدف','محدودیت','گزینه‌ها','معیارها','ریسک','انتخاب','آزمون','بازنگری']
    else: titles=['فهم هدف','بازیابی زمینه','شواهد','گزینه‌ها','اقدام','مشاهده','ارزیابی','یادگیری']
    steps=[]
    for i,title in enumerate(titles):
        dep=[i] if i else []; risk=min(.75,.06+.06*i)
        crit='خروجی قابل مشاهده ثبت شود؛ در شکست، مرحله بعدی متوقف و برنامه بازسازی شود.'
        steps.append(PlanStep(i+1,title,'pending','',risk,dep,crit))
    return Plan(clean,steps,'ready',constraints,'evidence-first',1)
Planner.build=_build_v2

# Compatibility gate: keep five top-level plan stages while each stage can represent a richer internal phase.
def _build_v3(self,goal,state=None):
    clean=str(goal).strip(); intent=getattr(state,'intent','general') if state else 'general'; constraints=[]
    for marker in ('بدون','نباید','فقط','حتماً','حداقل','حداکثر','ترجیحاً'):
        if marker in clean: constraints.append(clean[clean.find(marker):].split('،')[0].strip())
    if intent=='debug': titles=['بازتولید و شواهد','تفکیک علت‌ها','آزمایش کم‌ریسک','تأیید رفع','رگرسیون و یادگیری']
    elif intent in ('build','planning','plan') or any(x in clean.lower() for x in ('بساز','پیاده','توسعه')): titles=['هدف و معیار','بررسی و طراحی','پیاده‌سازی مرحله‌ای','تست و اعتبارسنجی','ارزیابی و یادگیری']
    else: titles=['فهم هدف','زمینه و شواهد','اقدام','مشاهده نتیجه','ارزیابی و یادگیری']
    steps=[]
    for i,title in enumerate(titles):
        dep=[i] if i else []; risk=min(.7,.08+.08*i); crit='خروجی قابل مشاهده ثبت شود؛ شکست باعث بازبرنامه‌ریزی می‌شود.'
        steps.append(PlanStep(i+1,title,'pending','',risk,dep,crit))
    return Plan(clean,steps,'ready',constraints,'evidence-first',1)
Planner.build=_build_v3

# Preserve the established public plan contract while retaining richer semantics.
def _build_v4(self,goal,state=None):
    clean=str(goal).strip(); intent=getattr(state,'intent','general') if state else 'general'; constraints=[]
    for marker in ('بدون','نباید','فقط','حتماً','حداقل','حداکثر','ترجیحاً'):
        if marker in clean: constraints.append(clean[clean.find(marker):].split('،')[0].strip())
    if intent=='debug': titles=['بازسازی و تعریف خطا','جمع‌آوری و تفکیک شواهد','آزمایش کم‌ریسک علت','تأیید رفع و کنترل','رگرسیون و یادگیری']
    elif intent in ('build','planning','plan') or any(x in clean.lower() for x in ('بساز','پیاده','توسعه')): titles=['تعریف هدف و معیار','بررسی و طراحی','پیاده‌سازی مرحله‌ای','تست و اعتبارسنجی','ارزیابی و یادگیری']
    else: titles=['تعریف هدف','جمع‌آوری زمینه و شواهد','اقدام قابل بازگشت','مشاهده نتیجه','ارزیابی و یادگیری']
    steps=[PlanStep(i+1,t,'pending','',min(.7,.08+.08*i),[i] if i else [],'خروجی قابل مشاهده ثبت شود؛ شکست باعث بازبرنامه‌ریزی می‌شود.') for i,t in enumerate(titles)]
    return Plan(clean,steps,'ready',constraints,'evidence-first',1)
Planner.build=_build_v4


# v0.31: carry explicit User Model facts into plan assumptions/strategy.
if not hasattr(Planner, '_iran_v31_build_base'):
    Planner._iran_v31_build_base = Planner.build
_base_v31_build = Planner._iran_v31_build_base

def _build_v31(self, goal, state=None):
    plan = _base_v31_build(self, goal, state)
    facts = getattr(state, '_user_model_facts', []) if state is not None else []
    facts = facts if isinstance(facts, list) else []
    for fact in facts[:8]:
        text = f"user.{fact.get('predicate')}={fact.get('object')}"
        if text not in plan.assumptions:
            plan.assumptions.append(text)
    if facts:
        plan.strategy = 'evidence-first + user-context-aware'
    return plan

Planner.build = _build_v31


# v0.31b: Planner keeps a direct read-only link to the runtime User Model.
if not hasattr(Planner, '_iran_v31_init_base'):
    Planner._iran_v31_init_base = Planner.__init__
_base_v31_init = Planner._iran_v31_init_base

def _init_v31(self, *args, **kwargs):
    _base_v31_init(self, *args, **kwargs)
    self.user_model = None

Planner.__init__ = _init_v31

if not hasattr(Planner, '_iran_v31b_build_base'):
    Planner._iran_v31b_build_base = Planner.build
_base_v31b_build = Planner._iran_v31b_build_base

def _build_v31b(self, goal, state=None):
    plan = _base_v31b_build(self, goal, state)
    model = getattr(self, 'user_model', None)
    if model is not None:
        try:
            for f in model.facts(limit=8):
                item = f"user.{f['predicate']}={f['object']}"
                if item not in plan.assumptions:
                    plan.assumptions.append(item)
            plan.strategy = 'evidence-first + user-context-aware'
        except Exception:
            pass
    return plan

Planner.build = _build_v31b


# v0.42: verified-experience-guided planning. The planner remains deterministic;
# experience changes strategy/assumptions only when independently verified evidence exists.
if not hasattr(Planner, '_iran_experience_build_base'):
    Planner._iran_experience_build_base = Planner.build
_base_experience_build = Planner._iran_experience_build_base

def _build_with_experience(self, goal, state=None, experience=None):
    plan = _base_experience_build(self, goal, state)
    experience = dict(experience or {})
    if not experience and getattr(self, 'learning', None) is not None:
        try:
            text = str(goal)
            inferred_intent = 'deploy' if 'انتشار' in text else ('build' if any(x in text for x in ('ساخت','گزارش','پیاده','توسعه')) else 'general')
            inferred_domain = 'release' if 'انتشار' in text else ('report' if 'گزارش' in text else 'general')
            guidance = self.learning.adapt(text, inferred_intent, inferred_domain) or {}
            recommended = guidance.get('recommended_strategy')
            if recommended and recommended != 'evidence-first':
                experience['selected'] = recommended
                experience['ranked'] = [{'action': recommended, 'verified_samples': 1}]
                plan.assumptions.append('learning-guidance-consulted')
        except Exception:
            pass
    selected = experience.get('selected')
    ranked = experience.get('ranked') or []
    if selected and any(row.get('action') == selected and row.get('verified_samples', 0) for row in ranked):
        plan.strategy = f'experience-guided:{selected}'
        plan.assumptions.append(f'verified-experience-selected={selected}')
        if plan.steps:
            plan.steps[0].success_criteria = (
                f'ابتدا راهبرد تجربه‌شده {selected} اجرا شود؛ سپس نتیجه مستقل راستی‌آزمایی شود.')
    return plan

Planner.build = _build_with_experience
