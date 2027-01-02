"""Evidence-scoped read-only answers for independent subquestions.

No nested dispatch, conversation turns, raw-history synthesis or computer
control. The canonical pipeline applies this bounded resolver to a single
compound message and commits one answer. Explicit personal declarations use
UserModel's existing authority; a compound query never approves world learning.
"""
from dataclasses import dataclass, field
import re
from core.compound_turn import norm, explicit_declaration, SLOT


@dataclass
class UnitResult:
    answer:str
    status:str='UNKNOWN'
    evidence:list=field(default_factory=list)
    source:str='unresolved'
    entity:str=''
    context:dict|None=None


def unknown(reason='برای این بخش اطلاعات قابل اتکای محلی کافی ندارم.'):
    return UnitResult(reason)


def known(answer,evidence,source,entity='',context=None):
    return UnitResult(answer,'SUPPORTED',list(evidence),source,entity,context)


def resolved(rows):
    return [{**row,'resolved':True} for row in rows]


# Anchored personal identity/slot grammar, not word-bag similarity.
QEND=r'(?:چیست|چیه|چی(?:\s+بود|\s+شد)?|چه(?:\s+بود)?|کدام|کدوم|چقدر(?:\s+است)?|چند(?:\s+است)?|کیست|کیه|کجاست|کجا(?:\s+است)?)'
PERSONAL_NAME=re.compile(rf'(?:(?:اسم|نام)(?:\s+من|م)|من\s+کی)\s*{QEND}|من\s+کی\s*(?:ام|هستم)')
GOAL_QUERY=re.compile(rf'هدف\s+پروژه(?:\s+(?P<project>[\w-]+)|(?P<attached>ام|م))\s+{QEND}')
OWNED_NAME_QUERY=re.compile(rf'(?:اسم|نام)\s+[\w-]+(?:\s+من|\s*ام|م)\s+{QEND}')
RELATION_SUFFIX=re.compile(rf'\s+{QEND}$')


class CompoundResolver:
    def __init__(self,pipeline):
        self.pipeline=pipeline
        self.runtime=pipeline.runtime
        self.model=self.runtime.user_model

    @staticmethod
    def _clean(text):
        return norm(text).rstrip('؟?!.').strip()

    def _profile(self,predicate):
        rows=self.model.current_belief(predicate,limit=1)
        return resolved(rows)

    def _owned_project(self):
        return self.pipeline._explicit_user_project_name()

    def _personal(self,text,active_entity):
        q=self._clean(text)
        personal=self.model.answer_personal_slot(text)
        if personal is not None:
            answer,rows=personal
            return known(answer,resolved(rows),"personal_slot") if rows else unknown(answer.removeprefix("UNKNOWN: "))
        if norm(text).endswith(("؟","?")) and SLOT.fullmatch(q):
            q += " چیه"; text=q+"؟"
        if PERSONAL_NAME.fullmatch(q):
            rows=self._profile('name')
            return known(f"اسم شما «{rows[0]['object']}» است.",rows,'user_identity') if rows else unknown('نام شما هنوز در حافظه ثبت نشده است.')
        if re.fullmatch(rf'هدفم\s+{QEND}',q):
            rows=self._profile('goal')
            return known(f"هدف شما «{rows[0]['object']}» است.",rows,'user_goal') if rows else unknown('هدفت را هنوز ثبت نکرده‌ام.')
        m=GOAL_QUERY.fullmatch(q)
        if m or (active_entity=='پروژه' and re.fullmatch(rf'هدفش\s+{QEND}',q)):
            project=m['project'] if m else 'من'
            if (m and m['attached']) or project in ('من','ام','م'):
                project=self._owned_project()
            if not project: return unknown('نام پروژه را دقیق مشخص کن تا هدف پروژه دیگری را نقل نکنم.')
            goal,evidence=self.pipeline._project_goal(project)
            project=self.model.project_identity(project)[1]
            return known(f'هدف پروژهٔ «{project}»: «{goal}».',evidence,'project_goal') if goal else unknown(f'هدف ثبت‌شده‌ای برای پروژهٔ «{project}» ندارم.')
        recall = re.fullmatch(r"درباره(?:ٔ| ی)?\s+(?:ی )?پروژه\s+(?P<project>[\w-]+)\s+(?:چی|چه(?: چیزی)?)\s+(?:یادت\s+هست|یادته|می\s*دونی|می\s*دانی)",q)
        if recall:
            project=recall['project']; goal,evidence=self.pipeline._project_goal(project)
            if goal: return known(f'هدف پروژهٔ «{project}»: «{goal}».',evidence,'project_goal')
            current,evidence=self.pipeline._current_user_project_name()
            if current==project and evidence:
                return known(f'طبق اطلاعات ثبت‌شده، روی پروژه {project} کار می‌کنی.',evidence,'current_project')
            return unknown(f'دربارهٔ پروژهٔ «{project}» دادهٔ ساختاریافتهٔ کافی ندارم.')
        if OWNED_NAME_QUERY.fullmatch(q) or re.fullmatch(rf'(?:اسم|نام)\s+پروژه\s+{QEND}',q):
            entity=self.model.owned_name_entity_from_query(q) or 'پروژه'
            if not entity or entity=='*': return unknown('نام کدام مورد را می‌خواهی؟')
            rows=self._profile(f'owned_name:{entity}')
            if entity=='پروژه':
                name,evidence=self.pipeline._current_user_project_name()
                if name and evidence: return known(f'اسم پروژه شما «{name}» است.',evidence,'current_project',entity)
            return known(f"اسم {entity} شما «{rows[0]['object']}» است.",rows,'owned_name',entity) if rows else unknown(f'نام {entity} شما را هنوز نمی‌دانم.')
        property_text=re.sub(r'\s+(?:چنده|چقدره|چقدر است)\s*[؟?]?$', ' چیه؟',norm(text)) if re.match(r'^(?:سن|قیمت|وزن|اندازه|ظرفیت)\s+',q) else text
        prop=self.model.parse_owned_property(property_text,active_entity)
        if prop and prop['mode'] in ('query','check','ambiguous'):
            answer,evidence,status=self.model.apply_owned_property(prop)
            if status=='MEMORY_RECALL' and evidence:
                return known(answer,evidence,'owned_property',prop['entity'])
            # Keep a named but unresolved property distinct from a supported
            # answer; the entity is a mention, not evidence for its value.
            source = ('owned_property_unresolved' if prop.get('entity') or prop.get('candidates')
                      else 'owned_property_ambiguous')
            return UnitResult(answer.removeprefix('UNKNOWN: ').strip(),source=source,entity=prop.get('entity',''))
        if prop is not None: return unknown('برای ثبت یا تغییر یک ویژگی، آن را به‌صورت گزارهٔ روشن بفرست.')
        return None

    def _knowledge(self,text):
        from core.concept_reasoning import answer_concept
        concept=answer_concept(self.runtime,text)
        if concept is not None:
            answer,evidence=concept
            return known(answer.replace("\n"," "),evidence,"concept_evidence") if evidence else unknown(answer.removeprefix("UNKNOWN: "))
        from core.verified_relations import answer_relation
        relational=answer_relation(self.runtime,text)
        if relational is not None:
            answer,evidence=relational
            return known(answer,evidence,"verified_relation") if evidence else unknown(answer.removeprefix("UNKNOWN: "))
        from core.answer_provenance import approved_topic_answer
        approved=approved_topic_answer(self.runtime,text)
        if approved is not None:
            answer,evidence=approved
            # Preserve unit markers in the caller: each approved claim is
            # attached only to its own subquestion.
            return known(answer.replace("\n"," "),evidence,"approved_topic_recall") if evidence else unknown(answer.removeprefix("UNKNOWN: "))
        q=self._clean(text)
        end=RELATION_SUFFIX.search(q)
        count=re.fullmatch(r'(?P<subject>.+?)\s+چند\s+(?P<unit>[^ ]+)\s+(?:دارد|دارند|است)',q)
        if count:
            anchor=f"تعداد {count['unit']} {count['subject']}".casefold()
        elif end:
            anchor=q[:end.start()].strip().casefold()
        elif norm(text).endswith(("؟","?")):
            anchor=q.casefold()
        else: return None
        if not anchor: return None
        matches=[]
        # Exact relation + subject is required; a word overlap in an old
        # assistant answer or an unapproved user statement is not evidence.
        def forms(row):
            subject=self._clean(row.get('subject','')).casefold(); predicate=self._clean(row.get('predicate','')).casefold()
            if not subject or not predicate or subject=='user' or subject.startswith(('node:','project:','user:')): return set()
            result={f'{predicate} {subject}',f'{subject} {predicate}'}
            if predicate=='پایتخت': result.add(f'{predicate} کشور {subject}')
            if predicate in ('تعریف','definition'):
                result.add(subject)
                if subject=='پایتون': result.add('python')
            return result
        for fact in getattr(self.runtime.knowledge,'facts',[]):
            if not isinstance(fact,dict) or fact.get('superseded') or fact.get('contradicted_by') or not fact.get('object'): continue
            if str(fact.get('source','')).startswith('explicit_user') or fact.get('predicate')=='trusted_claim' or str(fact.get('predicate','')).startswith('concept:'): continue
            if float(fact.get('confidence',0))<.72: continue
            if anchor in forms(fact): matches.append(fact)
        # Existing verified local definitions, not a new per-question answer bank.
        if not matches:
            for fact in self.pipeline.engine._knowledge(text,{}) or []:
                if fact.get('source')=='verified_local_seed' and anchor in forms(fact): matches.append(fact)
        if not matches: return None
        triples={(self._clean(f['subject']),self._clean(f['predicate']),self._clean(f['object'])) for f in matches}
        if len(triples)!=1: return unknown(f'شواهد محلی دربارهٔ «{anchor}» یکسان نیستند؛ نتیجه قطعی نمی‌دهم.')
        f=matches[0]
        return known(f"{f['predicate']} {f['subject']}: «{f['object']}».",resolved([f]),'exact_local_fact')

    def _calculate(self,text):
        from core.probability_reasoning import respond as probability_reply
        probability=probability_reply(text)
        if probability is not None:
            return known(probability.answer.replace("\n"," "),probability.evidence,"local_probability_calculation") if probability.evidence else unknown(probability.answer.removeprefix("UNKNOWN: "))
        from core.algebra_reasoning import respond as algebra_reply
        algebra=algebra_reply(text)
        if algebra is not None:
            return known(algebra.answer.replace("\n"," "),algebra.evidence,"local_algebra_calculation") if algebra.evidence else unknown(algebra.answer.removeprefix("UNKNOWN: "))
        from core.statistics_reasoning import respond as statistics_reply
        stats=statistics_reply(text)
        if stats is not None:
            return known(stats.answer.replace("\n"," "),stats.evidence,"local_statistics_calculation") if stats.status=="SOLVED" else unknown(stats.answer.removeprefix("UNKNOWN: "))
        from core.calculation_intent import classify_calculation
        if classify_calculation(text).kind != "request": return None
        q=text
        # Reuse the existing safe calculator and its receipt instead of eval
        # or dispatching a new conversational turn.
        try: receipt=self.runtime.orchestrator._auto_tool_outcome(q)
        except Exception: return unknown('ابزار محاسبه در دسترس قرار نگرفت.')
        if not receipt or receipt.get('name')!='calculate': return unknown('محاسبه قابل تأیید انجام نشد.')
        if not receipt.get('success'):
            return UnitResult(str(receipt['answer']),'ERROR',source='calculator_error')
        result=str(receipt['answer']); expr=receipt['arguments']['expression']
        evidence=[{'subject':expr,'predicate':'calculation_result','object':result,'source':'local_calculate_tool','resolved':True}]
        return known(f'{expr} = {result}',evidence,'local_calculate_tool')

    def _read(self,text):
        from core.read_intent import classify_read
        read=classify_read(text)
        if read.kind!="request":return None
        try:receipt=self.runtime.orchestrator._auto_tool_outcome(text,read_intent=read)
        except Exception:return unknown("اطلاعات محلی در دسترس قرار نگرفت.")
        if not receipt or not receipt.get("success") or receipt.get("name")!=read.tool:
            return unknown("خواندن اطلاعات محلی تأیید نشد.")
        answer=str(receipt["answer"])
        return known(answer,[{"subject":read.tool,"predicate":"observed_output","object":answer,
                             "source":"local_tool_observation","resolved":True}],"local_tool_observation")

    def _quantity(self,text,prior):
        result=self.pipeline.reasoning_planning.reason_quantities(text,prior)
        if result is None: return None
        if result.status!='SOLVED' or not result.proof:
            return unknown(result.answer.removeprefix('UNKNOWN: ').strip())
        proof=result.proof
        evidence=[{'subject':proof.get('item','زمان'),'predicate':'quantity_result',
                   'object':str(proof['result']),'source':'local_quantity_proof','resolved':True}]
        return known(result.answer,evidence,'quantity_solver',context=result.state)

    def answer_unit(self,unit,active_entity='',quantity_context=None):
        if unit.kind=='social':
            from core.compound_turn import social_acknowledgement
            return UnitResult(social_acknowledgement(unit.text),'SOCIAL',source='social_preamble')
        if unit.kind=='reported':
            return UnitResult('این بخش را نقل پرسش دیگری در نظر گرفتم، نه درخواست پاسخ از من. اگر پاسخ آن را می‌خواهی، صریح بپرس.','ACKNOWLEDGED',source='reported_question_scope')
        if unit.kind=='declined':
            return UnitResult('باشه، به این بخش پاسخ نمی‌دهم.','ACKNOWLEDGED',source='declined_question_scope')
        if unit.kind=='mention':
            return UnitResult('این بخش را درخواست صریح اجرای محاسبه یا ابزار در نظر نمی‌گیرم؛ اقدامی انجام ندادم.','DEFERRED',source='nonrequest_scope')
        if unit.kind=='action': return UnitResult('این بخش یک اقدام جداگانه است؛ آن را مستقل درخواست کن. اجرا نکردم.','DEFERRED',source='action_deferred')
        if unit.kind!='question': return unknown('منظور این بخش روشن نیست؛ آن را به صورت سؤال مشخص بنویس.')
        for getter in (lambda:self._quantity(unit.text,quantity_context),lambda:self._personal(unit.text,active_entity),lambda:self._calculate(unit.text),lambda:self._read(unit.text),lambda:self._knowledge(unit.text)):
            result=getter()
            if result is not None: return result
        return unknown()

    def prepare_facts(self,units):
        """Validate all explicit personal declarations before any durable change."""
        staged={}; per_unit={}
        for i,unit in enumerate(units):
            if unit.kind!='fact': continue
            if not explicit_declaration(unit.text): return {},'یک گزارهٔ صریح و بدون ابهام لازم است.'
            parsed=self.model.parse_owned_property(unit.text,'')
            if parsed and parsed.get('mode')=='store':
                facts=[self.model._fact(self.model.owned_property_key(parsed['attribute'],parsed['entity']),parsed['value'],.99)]
            else:
                text=re.sub(r'^نام\s+','اسم ',unit.text.strip())
                facts=[f for f in self.model.extract_explicit_facts(text) if f['predicate']=='name' or f['predicate'].startswith('owned_name:')]
            if len(facts)!=1: return {},'یکی از گزاره‌های شخصی نیاز به توضیح روشن‌تر دارد.'
            f=facts[0]; key=(f['subject'],f['predicate'])
            if f['predicate']=='name' and ' و ' in f['object']: return {},'نام شخص را بدون دو نام متعارض مشخص کن.'
            if key in staged and staged[key]['object']!=f['object']:
                return {},'در یک پیام دو مقدار متفاوت برای یک ویژگی گفتی؛ مشخص کن کدام درست است.'
            staged[key]=f;per_unit[i]=f
        if not staged: return {},''
        # UserModel owns durable record and correction semantics; only
        # explicit personal values (never arbitrary world facts) reach it.
        try: self.model.record_from_facts(list(staged.values()))
        except Exception: return {},'ثبت همهٔ گزاره‌ها تأیید نشد؛ وضعیت حافظه باید بررسی شود.'
        results={}
        for i,f in per_unit.items():
            rows=self._profile(f['predicate'])
            expected = self.model.project_identity(f['object'])[1] if f['predicate']=='owned_name:پروژه' else f['object']
            if not rows or rows[0]['object']!=expected:
                results[i]=unknown('ثبت این گزاره در حافظه تأیید نشد.');continue
            predicate=f['predicate']
            if predicate=='name': label='اسم شما'
            elif predicate.startswith('owned_name:'): label=f"اسم {predicate.split(':',1)[1]} شما"
            else:
                _,attribute,entity=predicate.split(':',2);label=f'{attribute} {entity} شما'
            results[i]=known(f"ثبت شد: {label} «{expected}».",rows,'explicit_personal_fact')
        return results,''
