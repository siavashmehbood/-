import shlex
import time
import json
from planning.planner import Planner
from core.reasoning import Reasoner
from core.tool_router import ToolRouter
from core.agent_loop import AgentLoop
from core.intelligence import Intelligence
from core.cognition import Cognition
from core.metrics import Metrics
from core.language_engine import PersianLanguageEngine

class Orchestrator:
    """Executive coordinator: cognition -> tools/plans -> local response -> evidence."""
    def __init__(self,agent,memory,events,registry=None,policy=None,goals=None,evaluator=None):
        self.agent,self.memory,self.events=agent,memory,events; self.registry=registry; self.policy=policy; self.goals=goals
        self.planner,self.reasoner=Planner(),Reasoner(); self.router,self.intelligence=ToolRouter(),Intelligence(); self.cognition=Cognition(); self.metrics=Metrics(); self.evaluator=evaluator
        self.language=getattr(getattr(agent,'brain',None),'language',PersianLanguageEngine()); self.loop=AgentLoop(self,max_attempts=3)
        self._user_model = getattr(agent, "_user_model", None)

    def run_tool(self,name,**kwargs):
        stage='lookup'
        try:
            tool=self.registry.get(name) if self.registry else None
            if not tool: raise KeyError(f'unknown tool: {name}')
            stage='permission'
            if self.policy and not self.policy.allows(tool.permission): raise PermissionError(f'permission denied: {tool.permission}')
            stage='execution'
            result=self.registry.run(name,**kwargs)
        except Exception as exc:
            try:
                self.metrics.record('tool_failed')
            except Exception:
                pass
            try:
                self.events.emit('tool_failed',{
                    'tool':name,
                    'ok':False,
                    'error':type(exc).__name__,
                    'stage':stage,
                })
            except Exception:
                pass
            raise
        try:
            self.events.emit('tool_executed',{'tool':name,'ok':True})
        except Exception:
            pass
        try:
            self.metrics.record('tool')
        except Exception:
            pass
        return result

    def _parse_tool(self,text):
        parts=shlex.split(text)
        if len(parts)<2: raise ValueError('usage: /tool NAME [key=value ...]')
        kwargs={}
        for item in parts[2:]:
            if '=' not in item: raise ValueError(f'argument must use key=value: {item}')
            k,v=item.split('=',1); kwargs[k]=int(v) if v.isdigit() else v
        return parts[1],kwargs

    def _parse_verified_run(self, text):
        """Parse an explicit, permission-gated verified task request.

        Syntax: /run GOAL --tool NAME --expected VALUE [--alternative NAME]
        [--arg key=value ...].  Plain /run keeps the legacy agent loop.
        """
        parts=shlex.split(text)
        if len(parts)<2 or '--tool' not in parts:
            return None
        try:
            tool=parts[parts.index('--tool')+1]
            expected=parts[parts.index('--expected')+1]
        except (ValueError, IndexError) as exc:
            raise ValueError('usage: /run GOAL --tool NAME --expected VALUE [--alternative NAME] [--arg key=value]') from exc
        alternative=None
        if '--alternative' in parts:
            index=parts.index('--alternative')
            try: alternative=parts[index+1]
            except IndexError as exc: raise ValueError('missing value for --alternative') from exc
        tool_index=parts.index('--tool')
        goal=' '.join(parts[1:tool_index]).strip()
        kwargs={}
        i=0
        while i < len(parts):
            if parts[i]=='--arg':
                if i+1>=len(parts) or '=' not in parts[i+1]:
                    raise ValueError('--arg requires key=value')
                key,value=parts[i+1].split('=',1)
                kwargs[key]=int(value) if value.isdigit() else value
                i+=2
                continue
            i+=1
        if not goal: raise ValueError('verified run requires a goal')
        return {'goal':goal,'primary':tool,'alternative':alternative,
                'expected_effect':expected,'kwargs':kwargs}

    def _format_verified_result(self, result):
        task=result.get('task') or {}
        status=task.get('status','unknown') if isinstance(task,dict) else 'unknown'
        verified=result.get('alternative') or result.get('primary') or {}
        return (f"task={status}; verified={bool(verified.get('success'))}; "
                f"reason={verified.get('reason','unknown')}; "
                f"task_id={task.get('task_id','unknown') if isinstance(task,dict) else 'unknown'}")

    def _auto_tool_outcome(self,text,*,read_intent=None,calculation_intent=None):
        """Return a typed receipt; action execution stays with ComputerUse."""
        from core.read_intent import classify_read
        read=read_intent if read_intent is not None else classify_read(text)
        if read.kind=="request":
            # A supplied packet is an optimization, not a capability token.
            # Check the exact scope against this invocation before observing.
            if read_intent is not None and classify_read(text).candidate()!=read.candidate():return None
            name,kwargs=read.candidate()
        else:
            if calculation_intent is not None:
                name,kwargs=calculation_intent.candidate()
                if name is not None:
                    from core.calculation_intent import classify_calculation
                    if classify_calculation(text).candidate()!=(name,kwargs):return None
            else:
                name,kwargs=self.router.choose(text)
            # A router suggestion alone cannot inspect local data. The
            # existing calculator is pure; all observation calls require
            # the exact bounded read intent above.
            if name!="calculate":return None
        if name not in {"calculate","time_now","system_info","project_summary","project_files","memory_search","get_battery"}:return None
        try:
            result=self.run_tool(name,**kwargs)
        except (ZeroDivisionError, ValueError) as exc:
            if name != 'calculate':
                raise
            if isinstance(exc, ZeroDivisionError) or 'تقسیم بر صفر' in str(exc):
                answer='تقسیم بر صفر تعریف نشده است؛ نتیجه عددی ندارد.'
            else:
                answer=f'محاسبه انجام نشد: {exc}'
            return {"name":name,"arguments":kwargs,"answer":answer,"success":False}
        labels={'time_now':'زمان سیستم','project_summary':'خلاصه پروژه','system_info':'مشخصات سیستم',
                'project_files':'فایل‌های پروژه','memory_search':'حافظه مرتبط','get_battery':'وضعیت باتری'}
        if name=="system_info" and kwargs.get("section")=="ram":
            total=result.get("total_bytes") if isinstance(result,dict) and result.get("available") is True else None
            answer=(f"رم کل سیستم: {total/(1024**3):.2f} گیگابایت (GiB)." if type(total) is int and total>0
                    else "رم کل سیستم: اندازهٔ واقعی در دسترس قرار نگرفت.")
        elif name=="system_info" and kwargs.get("section")=="cpu":
            model=result.get("model") if isinstance(result,dict) else None
            answer=f"مدل پردازنده: {model}." if model else "مدل پردازنده از سیستم در دسترس قرار نگرفت."
            count=result.get("logical_cores") if isinstance(result,dict) else None
            if type(count) is int and count>0:answer+=f" تعداد پردازندهٔ منطقی: {count}."
        elif name=="get_battery":
            percent=result.get("percent") if isinstance(result,dict) and result.get("available") is True else None
            if type(percent) in {int,float} and 0<=percent<=100:
                answer=f"وضعیت باتری: {percent:g} درصد."
                plugged=result.get("plugged")
                if type(plugged) is bool:answer+=" وضعیت اتصال به برق: متصل." if plugged else " وضعیت اتصال به برق: قطع."
            else:answer="وضعیت باتری: اطلاعات باتری در دسترس قرار نگرفت."
        else:
            answer=str(result) if name == "calculate" else f"{labels[name]}: {result}"
        return {"name":name,"arguments":kwargs,"answer":answer,"success":True}

    def _auto_tool(self,text):
        """Legacy presentation adapter without execution authority of its own."""
        receipt=Orchestrator._auto_tool_outcome(self,text)
        return receipt["answer"] if receipt is not None else None

    def execute_plan(self,plan):
        for step in plan.steps: step.status='done'; step.result='locally acknowledged'
        plan.status='completed'; self.events.emit('plan_completed',{'goal':plan.goal,'steps':len(plan.steps)})

    def handle(self,text):
        canonical = getattr(self, "_canonical_system", None)
        if canonical is None:
            raise RuntimeError("Orchestrator.handle is a compatibility adapter; bind CognitiveSystem first")
        return canonical.dispatch(text)


    def _user_model_context(self, text):
        model = getattr(self, '_user_model', None) or getattr(getattr(self, 'agent', None), '_user_model', None)
        if model is None:
            return []
        try:
            return [('user_model', f"{f['predicate']}={f['object']} confidence={float(f['confidence']):.2f} source={f['source']}")
                    for f in model.facts(limit=12)]
        except Exception:
            return []

    def explain_decision(self,text):
        c=self.cognition.analyze(text); d=self.intelligence.decide(text)
        return {'intent':c.intent,'confidence':c.confidence,'needs_model':c.needs_model,
                'goals':c.goals,'actions':d.actions,'reasons':c.reasons,
                'user_model':self._user_model_context(text)}

    def run_smart(self,goal):
        canonical = getattr(self, "_canonical_system", None)
        if canonical is None:
            raise RuntimeError("Orchestrator.run_smart is a compatibility adapter; bind CognitiveSystem first")
        return canonical.dispatch(str(goal))
