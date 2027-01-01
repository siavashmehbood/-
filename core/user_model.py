import json
import re
from datetime import datetime


class UserModel:
    """Persistent explicit user facts. Facts are separated from assumptions."""

    def __init__(self, memory, knowledge_graph, project_name="IRAN", gate=None):
        self.memory = memory
        self.gate = gate
        self.knowledge = knowledge_graph
        self.project_name = project_name

    def _clean(self, text):
        return re.sub(
            r"\s+", " ",
            str(text).strip().replace("ي", "ی").replace("ك", "ک")
        )

    def _fact(self, predicate, obj, confidence):
        return {
            "subject":"user",
            "predicate":predicate,
            "object":str(obj).strip(),
            "confidence":confidence,
            "source":"explicit_user_statement",
            "type":"FACT",
        }

    @staticmethod
    def _canonical_object(predicate, value):
        obj=str(value or "").replace("\u200c"," ")
        obj=re.sub(r"\s+"," ",obj).strip(" ،,")
        if predicate in ("likes","dislikes"):
            obj=re.sub(r"\s+را$","",obj).strip()
        return obj

    @staticmethod
    def _owned_entity_key(entity):
        value=re.sub(
            r"\s+"," ",
            str(entity or "").replace("\u200c"," ")
        ).strip(" ،,:؛")
        value=re.sub(r"(?:\s+من)$","",value).strip()
        return value

    @staticmethod
    def _strip_persian_copula(value):
        value=str(value or "").strip(" ،,:؛")
        value=re.sub(r"\s+(?:است|هست|بود)$","",value).strip()
        # Persian contracts vowel-final words: دانا + است -> داناست.
        if len(value)>3 and value.endswith("ست") and value[-3] in "اوی":
            value=value[:-2].strip()
        return value

    def extract_explicit_facts(self, text):
        """Extract and canonicalize explicit user facts in one class-owned path."""
        raw=self._clean(text)
        from core.question_form import recognize_question
        if recognize_question(raw).kind=="question":
            # Preserve genuinely separate declarations in a mixed message,
            # but do not store the interrogative slot as the user's answer.
            from core.compound_turn import _top_parts
            parts=_top_parts(raw,hard_only=True)
            if len(parts)<2:return []
            facts=[]
            for clause in parts:
                if recognize_question(clause).kind!="question":
                    facts.extend(self.extract_explicit_facts(clause))
            return facts
        # Memory directives are not part of the fact value.
        declarative=re.sub(
            r"(?:[،,]\s*)?(?:یادت\s+(?:بماند|بمونه)|یادت\s+باشه|به\s+خاطر\s+بسپار)\.?$",
            "",
            raw,
            flags=re.I,
        ).strip()

        t=declarative.rstrip(".!?؟")
        # A leading Persian/ASCII "no" commonly marks a correction.
        t=re.sub(r"^نه(?:[،,]\s*|\s+)","",t,flags=re.I)
        facts=[]

        # A user may introduce themselves inside a longer conversational turn
        # (e.g. «آره من سیاوشم. امروز ...»). Extract that explicit clause as
        # structured evidence instead of requiring the whole message to be an
        # identity-only sentence.
        embedded_name = re.search(r"من\s+(\S+?)(?=[،,؛.!?؟]|$)", t, re.I)
        if embedded_name:
            token = embedded_name.group(1).strip(" ،,؛.!?؟")
            non_name_predicates = {
                "هستم", "خوبم", "آماده‌ام", "آمادهام", "خسته‌ام", "خستهام",
                "ناراحتم", "خوشحالم", "گرسنه‌ام", "گرسنهام", "عصبانی‌ام",
                "عصبانیام", "مریضم", "بیمارم", "نگرانم", "تنهایم", "تنهایَم",
            }
            # At sentence end, first-person verbs can look like names when
            # their final «م» is mistaken for the informal name copula:
            # «من دارم.» would otherwise persist «دار».
            first_person_verb = bool(re.fullmatch(
                r"(?:نیستم|نبودم|نباشم|ندارم|نخواهم|نتوانم|"
                r"ن?(?:می[‌]?)?(?:دارم|خواهم|خوام|توانم|تونم|کنم|روم|رم|گویم|گم|دانم|"
                r"بینم|خوانم|خونم|نویسم|خورم|آیم|ام|شوم|شم|مانم|مونم|گیرم)|"
                r"ن?(?:رفتم|کردم|دیدم|گفتم|گرفتم|دادم|خوردم|ماندم|بردم|ساختم|"
                r"نوشتم|خواندم|آمدم|اومدم|شدم|بودم|داشتم|رسیدم|فهمیدم|خواستم|"
                r"توانستم|دانستم))",
                token,
            ))
            if (
                len(token) >= 3
                and token.endswith("م")
                and token not in non_name_predicates
                and not first_person_verb
            ):
                candidate = token[:-1]
                if candidate and candidate not in {"هست", "خوب", "آماده"} and not self._self_description(candidate):
                    facts.append(self._fact("name", candidate, .98))

        man="من"
        end=r"(?:هستم|ام)"
        creator=r"(?:سازنده|خالق|توسعه[-\s]?دهنده|برنامه[-\s]?نویس|مالک)"
        role_words=r"(?:دانشجو|وکیل|برنامه[-\s]?نویس|توسعه[-\s]?دهنده)"

        m_name=re.match(
            r"^من\s+(.+?)\s*(?:،|,|[-–—])\s*(.+?)\s+(?:هستم|ام)$",
            t,re.I
        )
        if m_name:
            name=m_name.group(1).strip(" ،,.-–—")
            role_text=m_name.group(2).strip(" ،,.-–—")
            if name and not self._self_description(name) and not re.fullmatch(creator+r"(?:\s+.+)?",name,re.I):
                facts.append(self._fact("name",name,.98))
            if re.search(
                r"(?:سازنده|خالق|توسعه[-\s]?دهنده|برنامه[-\s]?نویس|مالک)",
                role_text,re.I
            ):
                facts.append(self._fact("role","creator",.97))
        else:
            m_name=re.match(r"^من\s+(.+?)\s+(?:هستم|ام)$",t,re.I)
            if m_name:
                value=m_name.group(1).strip(" ،,")
                creator_match=re.fullmatch(creator+r"(?:\s+.+)?",value,re.I)
                if value and not self._self_description(value) and not creator_match and not re.fullmatch(role_words,value,re.I):
                    facts.append(self._fact("name",value,.98))

        if (
            re.match(
                r"^"+man+r"\s+"+creator+r"(?:\s+.+?)?\s+"+end+r"$",
                t,re.I
            )
            or re.search(r"(?:^|\s)سازنده(?:\s|،|,)",t)
        ):
            facts.append(self._fact("role","creator",.97))

        m=re.match(r"^"+man+r"\s+("+role_words+r")\s+"+end+r"$",t,re.I)
        if m:
            facts.append(self._fact("role",m.group(1),.95))

        m=re.match(r"^اسم\s+من\s+(.+?)\s+(?:است|هست)$",t,re.I)
        if m:
            facts.append(self._fact("name",m.group(1).strip(" ،,"),.98))

        likes=r"(?:دوست\s+دارم)"
        dislikes=r"(?:دوست\s+ندارم)"
        m=re.match(r"^"+man+r"\s+(.+?)\s+("+likes+r"|"+dislikes+r")$",t,re.I)
        if m:
            pred="likes" if re.fullmatch(likes,m.group(2),re.I) else "dislikes"
            value=re.sub(r"\s+را$","",m.group(1).strip()).strip(" ،,")
            if value and value not in {
                "چی","چه","کدام","کدوم","چه چیزی","چه‌چیزی"
            }:
                facts.append(self._fact(pred,value,.93))

        want=r"(?:می[‌\s]?خواهم|می[‌\s]?خواهم)"
        m=re.match(r"^"+man+r"\s+"+want+r"\s+(.+)$",t,re.I)
        if m:
            facts.append(self._fact("goal",m.group(1),.92))

        m=re.match(r"^هدفم\s+(.+?)(?:\s+(?:است|هست))?$",t,re.I)
        if m:
            facts.append(self._fact("goal",m.group(1),.92))

        m=re.match(r"^من\s+(?:روی|در)\s+(.+?)\s+کار\s+می[‌\s]?کنم$",t,re.I)
        if m:
            facts.append(self._fact("work_on",m.group(1).strip(" ،,"),.94))

        m=re.match(r"^(?:نه[،,]?\s*)?منظورم\s+(.+?)\s+(?:بود|است)$",t,re.I)
        if m:
            facts.append(self._fact("work_on",m.group(1).strip(" ،,"),.97))

        # Canonicalize and deduplicate base facts before adding owned names.
        out=[]; seen=set()
        for fact in facts:
            item=dict(fact)
            obj=self._canonical_object(item.get("predicate"),item.get("object"))
            item["object"]=obj
            key=(item.get("predicate"),obj)
            if item.get("predicate") == "name" and not self.valid_name(obj):
                continue
            if obj and key not in seen:
                seen.add(key)
                out.append(item)
        facts=out

        # Generic relation: "اسم <owned entity> من X است" / "اسم <entity>‌ام X است".
        pattern=re.compile(
            r"(?:اسم|نام)\s+"
            r"(?P<entity>[\wآ-ی‌-]+?)"
            r"(?:\s+من|‌?ام|م)\s+"
            r"(?P<value>.+?)"
            r"(?=[،,.!?؟]|(?:\s+حالا\b)|$)",
            re.I,
        )
        for match in pattern.finditer(declarative):
            entity=self._owned_entity_key(match.group("entity"))
            value=self._strip_persian_copula(match.group("value"))
            low_value=value.lower()
            if (
                not entity
                or not value
                or entity in {"من","خودم"}
                or re.match(
                    r"^(?:چی|چیه|چیست|چه|کدام|کدوم|چی\s+بود)",
                    low_value
                )
            ):
                continue
            fact=self._fact(f"owned_name:{entity}",value,.99)
            key=(fact["predicate"],fact["object"])
            if not any(
                (x.get("predicate"),x.get("object"))==key for x in facts
            ):
                facts.append(fact)
        return facts

    # Structured personal attributes use the same durable UserModel store as
    # owned names; no raw-history candidate is authoritative for these slots.
    OWNED_PROPERTIES = {
        "رنگ": "رنگ", "مدل": "مدل", "جنس": "جنس", "وزن": "وزن",
        "اندازه": "اندازه", "ظرفیت": "ظرفیت", "محل": "محل",
        "مکان": "محل", "شهر": "شهر", "سن": "سن", "قیمت": "قیمت",
    }
    PROPERTY_RETRACTED = "نامشخص (پس گرفته شده)"
    # Unseparated م/ام is morphologically ambiguous (e.g. بادام، گندم).
    # Recognize common possession nouns or an exact durable previously
    # explicit entity. Unknown entities need «من» or a separated suffix.
    ATTACHED_POSSESSIVE_NOUNS = {
        "ماشین", "خودرو", "دوچرخه", "موتور", "گوشی", "تبلت", "تاپ",
        "رایانه", "سیستم", "کامپیوتر", "کیف", "لباس", "کفش", "توپ",
        "گلدان", "گربه", "سگ", "خانه", "اتاق", "میز", "صندلی", "کتاب",
        "ساز", "پروژه", "کمد", "ساعت", "عینک", "یخچال", "تلویزیون",
        "همکار", "دوست", "دختر", "پسر",
    }

    def _has_explicit_owned_entity(self, entity):
        """Exact durable known noun, not a guessed stem or memory overlap."""
        if not entity:
            return False
        keys=[self.owned_property_key(attr,entity) for attr in set(self.OWNED_PROPERTIES.values())]
        keys.append("owned_name:"+entity)
        placeholders=",".join("?" for _ in keys)
        return self.memory.conn.execute(
            "SELECT 1 FROM semantic_facts WHERE subject='user' AND "
            "source IN ('explicit_user_statement','explicit_user_correction') AND "
            f"predicate IN ({placeholders}) LIMIT 1",keys).fetchone() is not None

    @classmethod
    def owned_reference_candidates(cls, scope):
        """The existing scope is either one exact entity or unresolved alternatives."""
        if isinstance(scope,str):
            return [scope] if scope else []
        if not isinstance(scope,(list,tuple)):
            return []
        return list(dict.fromkeys(x for x in scope[:6] if isinstance(x,str) and x))

    @classmethod
    def is_scoped_reference_correction(cls,text):
        """Conversational personal/reference repair is not reusable world learning."""
        from core.persian_text import normalize_prose
        raw=normalize_prose(text,joiners="space")
        raw=re.sub(r"^نه(?:[،,] *| +)","",raw)
        attrs="|".join(cls.OWNED_PROPERTIES)
        return bool(re.match(rf"^(?:(?:{attrs})(?:ش| +ش| +)|منظورم(?: +|$))",raw))

    def parse_owned_property(self, text, active_entity=""):
        cls=type(self)
        raw = str(text or "").replace("ي", "ی").replace("ى", "ی").replace("ك", "ک")
        raw = re.sub(r"[\u064b-\u065f\u0670]", "", raw).replace("\u200c", " ")
        raw = re.sub(r"\s+", " ", raw).strip()
        from core.question_form import recognize_question
        form=recognize_question(raw)
        question_mark = form.kind=="question"
        raw = re.sub(r"^آیا +","",raw)
        if form.marker=="confirmation_tag":
            raw=re.sub(r"(?:[،,] *| +)(?:درسته|درست است|صحیحه|صحیح است|مگه نه|درست می گم|درست میگم)[؟?!.]*$","",raw)
        correction = bool(re.match(r"^نه(?:[،,]\s*|\s+)", raw))
        raw = re.sub(r"^نه(?:[،,]\s*|\s+)", "", raw).rstrip(".!?؟").strip()
        attrs = "|".join(cls.OWNED_PROPERTIES)
        candidates = cls.owned_reference_candidates(active_entity)
        # A referent repair changes conversational focus, not a stored
        # property or a project name. Require an actual active owned scope
        # and an independently established exact owned entity.
        selection = re.fullmatch(r"منظورم (.+?) (?:بود|است|هست)",raw)
        if candidates and selection and not question_mark:
            target=cls._owned_entity_key(selection[1])
            if self._has_explicit_owned_entity(target):
                return {"mode":"select","attribute":"","entity":target}
            return {"mode":"ambiguous","attribute":"","entity":""}
        # Distal alternatives do not identify an object even if there happen
        # to be just two old possessions. Ask for the name, not a guess.
        other = re.fullmatch(rf"(?P<attribute>{attrs}) (?:اون یکی|آن یکی|اون یکی رو|آن یکی را|یکی دیگه|دیگری) .+",raw)
        if other:
            return {"mode":"ambiguous","attribute":cls.OWNED_PROPERTIES[other["attribute"]],"entity":""}
        term = r"[^\W\d_][\w-]{0,35}"
        # One to three entity words; ownership markers must be explicit.
        entity = rf"{term}(?:\s+{term}){{0,2}}"
        direct = re.fullmatch(
            rf"(?P<attribute>{attrs})\s+(?P<entity>{entity}?)"
            r"(?:\s+من|\s+(?:ام|م)|(?P<attached>ام|م))\s+(?P<tail>.+)", raw)
        pronoun = re.fullmatch(rf"(?P<attribute>{attrs})\s*ش\s+(?P<tail>.+)", raw)
        if not direct and not pronoun:
            return None
        match = direct or pronoun
        attribute = cls.OWNED_PROPERTIES[match.group("attribute")]
        target = cls._owned_entity_key(direct.group("entity")) if direct else candidates[0] if len(candidates)==1 else ""
        tail = match.group("tail").strip()
        if direct and direct.group("attached") and target:
            literal=target+direct.group("attached")
            candidates=[]
            # The written form may admit both م and ام. Resolve only by a
            # common possession noun or an exact previously established
            # entity; if two candidates or a literal entity exist, ask.
            for suffix in ("ام","م"):
                if not literal.endswith(suffix):
                    continue
                base=literal[:-len(suffix)]
                if not base or (suffix=="ام" and base[-1] not in "اهوی"):
                    continue
                if base in cls.ATTACHED_POSSESSIVE_NOUNS or self._has_explicit_owned_entity(base):
                    candidates.append(base)
            candidates=list(dict.fromkeys(candidates))
            if not candidates:
                return None
            if len(candidates)!=1 or self._has_explicit_owned_entity(literal):
                return {"mode":"ambiguous","attribute":attribute,"entity":""}
            target=candidates[0]
        if not target:
            parsed={"mode":"ambiguous","attribute":attribute,"entity":""}
            if pronoun and len(candidates)>1:
                parsed["candidates"]=tuple(candidates)
            return parsed
        amount = r"(?:چند(?:ه| تا| کیلو(?:گرم)?| گرم| لیتر| میلی لیتر| متر| سانتی متر| سال| تومان| ریال| درصد| گیگ(?:ابایت)?)?|چقدر(?:ه)?|چه قدر|چه مقدار)"
        slot = r"(?:چی|چیه|چیست|چه|کدام|کدوم|چه رنگی|چه مدلی|چه جنسی|کدام رنگ|کدام مدل)"
        if re.fullmatch(rf"(?:{slot}|{amount})(?:\s+(?:بود|است|هست|بوده))?", tail):
            return {"mode": "query", "attribute": attribute, "entity": target}
        value_match = re.fullmatch(r"(?P<value>.+?)\s+(?P<copula>است|هست|بود|نیست|نبود)", tail)
        if not value_match:
            # A few common colloquial forms: آبیه/قرمزه/سبزه. Do not guess
            # unmarked values, conditional claims, or partial questions.
            color_forms = {"آبی", "قرمز", "سبز", "زرد", "سفید", "سیاه", "مشکی", "بنفش",
                           "نارنجی", "صورتی", "طوسی", "خاکستری", "قهوه ای", "نقره ای"}
            if attribute == "رنگ" and tail.endswith("ه") and tail[:-1] in color_forms:
                value = tail[:-1]
                copula = "است"
            else:
                return None
        else:
            value, copula = value_match.group("value"), value_match.group("copula")
        value = value.strip(" «»")
        if (not value or len(value) > 100 or len(value.split()) > 8
                or re.search(r"(?:^|\s)(?:شاید|اگر|احتمالا|احتمالاً|فکر|نمی|چی|چه|کدام|است|هست|بود|نیست)(?:\s|$)|[؟?؛،,.;:]", value)):
            return {"mode": "uncertain", "attribute": attribute, "entity": target}
        if copula == "بود" and not correction and not question_mark:
            return {"mode": "uncertain", "attribute": attribute, "entity": target}
        return {"mode": "check" if question_mark else "retract" if copula in {"نیست", "نبود"} else "store",
                "attribute": attribute, "entity": target, "value": value,
                "correction": correction, "negative": copula in {"نیست", "نبود"}}

    @staticmethod
    def owned_property_key(attribute, entity):
        return f"owned_property:{attribute}:{entity}"

    def owned_property(self, attribute, entity):
        # Query exactly one scoped key; a missing property may not retrieve
        # another object's value or a raw similar sentence.
        rows = self.facts(predicate=self.owned_property_key(attribute, entity), limit=1000)
        rows = [row for row in rows if row.get("source") in
                {"explicit_user_statement", "explicit_user_correction"}]
        if not rows or rows[0].get("object") == self.PROPERTY_RETRACTED:
            return None
        return rows[0]

    def apply_owned_property(self, parsed):
        attribute, entity, mode = parsed["attribute"], parsed["entity"], parsed["mode"]
        label = f"{attribute} {entity} شما"
        if mode == "select":
            return f"متوجه شدم؛ منظورت «{entity}» بود. از اینجا ویژگی‌های همین مورد را بررسی می‌کنم.", [], "META"
        if mode == "ambiguous":
            alternatives=parsed.get("candidates",())
            suffix=" بین " + "، ".join(f"«{x}»" for x in alternatives) + " نام مورد را مشخص کن." if alternatives else ""
            return "منظورت کدام وسیله یا مورد است؟"+suffix, [], "CLARIFY"
        if mode == "uncertain":
            return "مقدار قطعی را مشخص کن تا اشتباه در حافظه ثبت نکنم.", [], "CLARIFY"
        current = self.owned_property(attribute, entity)
        if mode in {"query", "check"}:
            if not current:
                return f"UNKNOWN: {label} را هنوز نمی‌دانم.", [], "UNKNOWN"
            answer = f"{label} «{current['object']}» است."
            if mode == "check":
                # A distinct string may describe a composite attribute, so
                # only affirm/refute an exact match and otherwise quote the
                # current explicit value instead of inventing a negation.
                if current["object"] == parsed["value"]:
                    answer = ("نه، " if parsed.get("negative") else "بله، ") + "طبق گفتهٔ قبلی تو " + answer
                else:
                    answer = "طبق گفتهٔ قبلی تو " + answer
            return answer, [{**current, "resolved": True}], "MEMORY_RECALL"
        if mode == "retract":
            if current and current["object"] == parsed["value"]:
                fact = self._fact(self.owned_property_key(attribute, entity), self.PROPERTY_RETRACTED, .99)
                fact["source"] = "explicit_user_correction"
                self.record_from_facts([fact])
                return f"باشه؛ مقدار قبلی {label} را پس گرفتم. مقدار جدید را هنوز نمی‌دانم.", [], "META"
            return "متوجه شدم؛ بدون مقدار جدید، واقعیت تازه‌ای ثبت نکردم.", [], "META"
        fact = self._fact(self.owned_property_key(attribute, entity), parsed["value"], .99)
        if parsed.get("correction"):
            fact["source"] = "explicit_user_correction"
        self.record_from_facts([fact])
        return f"باشه، {label} «{parsed['value']}» است.", [{**fact, "resolved": True}], "MEMORY_RECALL"

    # A rename changes the display name, not the identity of the project.
    # The original project name remains the canonical goal/history key.
    PROJECT_RENAME_SOURCE = "explicit_user_project_rename"
    PROJECT_RENAME_PREFIX = "project_rename:"

    def project_rename_rows(self):
        rows = self.memory.conn.execute(
            "SELECT subject,predicate,value,confidence,source,updated_at "
            "FROM semantic_facts WHERE subject LIKE 'project:%' "
            "AND predicate LIKE 'project_rename:%' AND source=? "
            "ORDER BY updated_at DESC,id DESC", (self.PROJECT_RENAME_SOURCE,)
        ).fetchall()
        return [{"subject":s, "predicate":p, "object":v, "confidence":c,
                 "source":src, "timestamp":t, "resolved":True}
                for s,p,v,c,src,t in rows]

    def project_identity(self, name):
        """Resolve exact former/current names to one durable original key."""
        name = self._clean(name)
        roots = {}
        for row in self.project_rename_rows():
            root = row["predicate"][len(self.PROJECT_RENAME_PREFIX):]
            roots.setdefault(root, []).append(row)
        for root, rows in roots.items():
            aliases = {root.casefold(), *(str(row["object"]).casefold() for row in rows)}
            if name.casefold() in aliases:
                return root, rows[0]["object"], [rows[0]]
        return name, name, []

    def _project_belief(self, fact):
        if fact.get("predicate") != "owned_name:پروژه":
            return fact
        root, display, evidence = self.project_identity(fact["object"])
        if not evidence:
            return fact
        return {**fact, "object":display, "original_project":root,
                "source":self.PROJECT_RENAME_SOURCE,
                "rename_evidence":evidence}

    def record_project_rename(self, root, entity_id, new_name):
        """Commit one explicit relation; no goal copying or second identity."""
        fact = {"subject":entity_id, "predicate":self.PROJECT_RENAME_PREFIX + root,
                "object":new_name, "source":self.PROJECT_RENAME_SOURCE,
                "confidence":.99}
        self.record_from_facts([fact])
        return self.project_identity(root)

    def record(self, text):
        facts=self.extract_explicit_facts(text)
        # Explicit statements from the user are authoritative conversation facts.
        stored=[]
        gate_ctx=self.gate.bypass() if self.gate is not None else None
        if gate_ctx is not None:
            gate_ctx.__enter__()
        try:
            for fact in facts:
                meta=dict(fact)
                meta["timestamp"]=datetime.now().isoformat(timespec="seconds")
                self.memory.add_semantic_fact(
                    fact["subject"],fact["predicate"],fact["object"],
                    fact["confidence"],fact["source"]
                )
                if self.knowledge is not None:
                    try:
                        self.knowledge.contradict(
                            fact["subject"],fact["predicate"],fact["object"],
                            fact["confidence"],fact["source"]
                        )
                    except Exception:
                        pass
                self.memory.add(
                    "user_fact",str(meta),importance=.92,
                    confidence=fact["confidence"],source=fact["source"]
                )
                stored.append(meta)
        finally:
            if gate_ctx is not None:
                gate_ctx.__exit__(None,None,None)
        return stored

    def record_from_facts(self, facts):
        """Persist explicit structured user facts immediately."""
        stored=[]
        gate_ctx=self.gate.bypass() if self.gate is not None else None
        if gate_ctx is not None:
            gate_ctx.__enter__()
        try:
            for fact in facts or []:
                meta=dict(fact)
                meta["timestamp"]=datetime.now().isoformat(timespec="microseconds")
                self.memory.add_semantic_fact(
                    fact["subject"],fact["predicate"],fact["object"],
                    fact["confidence"],fact["source"]
                )
                if self.knowledge is not None:
                    try:
                        self.knowledge.contradict(
                            fact["subject"],fact["predicate"],fact["object"],
                            fact["confidence"],fact["source"]
                        )
                    except Exception:
                        pass
                self.memory.add(
                    "user_fact",str(meta),importance=.92,
                    confidence=fact["confidence"],source=fact["source"]
                )
                self.memory.add(
                    "semantic_fact_record",
                    json.dumps(meta,ensure_ascii=False,sort_keys=True),
                    importance=.90,confidence=fact["confidence"],
                    source=fact["source"]
                )
                stored.append(meta)
        finally:
            if gate_ctx is not None:
                gate_ctx.__exit__(None,None,None)
        return stored

    def facts(self, predicate=None, limit=20):
        """Read canonicalized, deduplicated user facts newest-first."""
        limit=int(limit)
        if limit<=0:
            return []
        sql=(
            "SELECT subject,predicate,value,confidence,source,updated_at "
            "FROM semantic_facts WHERE subject='user'"
        )
        args=[]
        if predicate:
            sql+=" AND predicate=?"
            args.append(predicate)
        sql+=" ORDER BY updated_at DESC, id DESC LIMIT ?"
        args.append(max(limit*3,20))
        rows=self.memory.conn.execute(sql,tuple(args)).fetchall()

        out=[]; seen=set()
        for row in rows:
            item={
                "subject":row[0],
                "predicate":row[1],
                "object":row[2],
                "confidence":row[3],
                "source":row[4],
                "timestamp":row[5],
                "type":"FACT",
            }
            obj=self._canonical_object(item["predicate"],item["object"])
            item["object"]=obj
            key=(item["predicate"],obj)
            if item["predicate"] == "name" and not self.valid_name(obj):
                continue
            if obj and key not in seen:
                seen.add(key)
                out.append(item)
            if len(out)>=limit:
                break
        return out

    @staticmethod
    def is_identity_query(text):
        q = re.sub(r"\s+", " ", str(text).replace("\u200c", " ")).strip()
        return bool(re.search(
            r"(?:من\s+(?:کی|چه کسی)\s*(?:م|ام|هستم)|(?:منو|من\s+رو|مرا)\s+(?:می\s*شناسی|میشناسی|یادت\s*(?:هست|میاد))|یادت(?:ه| هست)\s+من\s+کی)",
            q))

    @staticmethod
    def valid_name(value):
        q = re.sub(r"\s+", " ", str(value).replace("\u200c", " ")).strip()
        return bool(q) and not re.search(
            r"(?:^|\s)(?:کی|چی|چه|رو|را|یادت|یادته|منو|خودم|هستم|ام|دارم|منظورم)(?:\s|$)|[؟?]", q)

    @staticmethod
    def _self_description(value):
        q = re.sub(r"\s+", " ", str(value).replace("\u200c", " ")).strip()
        # Clear states, role descriptions and locations do not establish an
        # implicit name. Explicit "اسم من ..." can still name anyone.
        if re.match(r"^(?:خیلی|کمی|یه کم|یک کم|الان|امروز|فعلا|فعلاً|در|داخل|خارج|کنار|روی|از|توی|دانشجوی|کارمند|مهندس)\s+", q):
            return True
        states = {"خسته", "خست", "خوب", "آماده", "بیمار", "مریض", "ناراحت", "خوشحال",
                  "گرسنه", "تشنه", "نگران", "عصبانی", "تنها", "مشغول", "بیدار", "خواب",
                  "شاد", "غمگین", "بی حوصله", "بیحوصله", "کنجکاو", "سرد", "گرم"}
        return q in states

    def answer_personal_slot(self, text):
        """Exact read-only personal slots; no inference from a question."""
        from core.persian_text import normalize_prose
        from core.question_form import recognize_question
        form=recognize_question(text)
        q=normalize_prose(text,joiners="space").rstrip("؟?!.").strip()
        if form.kind=="question" and form.question_type=="yes_no":
            candidate=re.sub(r"^آیا +","",q)
            if form.marker=="confirmation_tag":
                candidate=re.sub(r"(?:[،,] *| +)(?:درسته|درست است|صحیحه|صحیح است|مگه نه|درست می گم|درست میگم)$","",candidate)
            name_check=re.fullmatch(r"(?:اسم|نام) من (.+?) (?:است|هست)",candidate)
            if name_check:
                rows=self.current_belief("name",limit=1)
                return (f"طبق نامی که قبلاً گفتی، اسم شما «{rows[0]['object']}» است.",rows) if rows else ("UNKNOWN: نامت را هنوز ثبت نکرده‌ام.",[])
        end=r"(?:چی|چیه|چیست|چه|چه چیزی|کدوم|کدام)(?: (?:بود|است|هست))?"
        if re.fullmatch(rf"هدف(?:م| من) {end}",q):
            rows=self.current_belief("goal",limit=1)
            return ((f"هدف ثبت‌شدهٔ شما «{rows[0]['object']}» است.", rows) if rows
                    else ("UNKNOWN: هدف شخصی‌ات را هنوز ثبت نکرده‌ام.", []))
        m=re.fullmatch(r"من (چی|چه چیزی|چه|کدام(?: [آ-ی]+)?|کدوم(?: [آ-ی]+)?)(?: را| رو)? دوست (دارم|ندارم)",q)
        if m:
            predicate="likes" if m[2]=="دارم" else "dislikes"
            rows=self.facts(predicate=predicate,limit=10)
            requested=m[1].split(" ",1)
            if requested[0] in {"کدام","کدوم"} and len(requested)>1:
                category=requested[1]
                rows=[row for row in rows if re.search(r"(?<!\w)"+re.escape(category)+r"(?!\w)",row["object"])]
            if not rows:return "UNKNOWN: برای این ترجیح دادهٔ صریح کافی ندارم.", []
            values="، ".join("«"+row["object"]+"»" for row in rows)
            return f"طبق گفتهٔ قبلی تو {values} را {'دوست داری' if predicate=='likes' else 'دوست نداری'}.", rows
        if re.fullmatch(r"(?:من )?(?:روی|در) (?:چه|کدام|کدوم) پروژه(?: ای)? کار می کنم",q):
            rows=self.current_belief("work_on",limit=1)
            if rows:return f"طبق گفتهٔ قبلی تو روی «{rows[0]['object']}» کار می‌کنی.",rows
            names=self.current_belief("owned_name:پروژه",limit=1)
            if names:return f"نام پروژه‌ای که قبلاً گفتی «{names[0]['object']}» است؛ کار فعلی‌ات روی آن را صریحاً نگفته‌ای.",names
            return "UNKNOWN: پروژه‌ای که روی آن کار می‌کنی را ثبت نکرده‌ام.",[]
        return None

    def answer_identity(self, text):
        query=self._clean(text)
        if not self.is_identity_query(query) and not re.search(
            r"(?:اسم|نام)(?:\s+من|م)\s+(?:چیست|چیه|چی(?:\s+بود)?|چه(?:\s+بود)?)",
            query
        ):
            return None
        facts=self.current_belief("name",limit=1)
        if not facts:
            return "UNKNOWN: هنوز نامی از شما در حافظه ثبت نشده است."
        return f"اسم شما «{facts[0]['object']}» است."

    @staticmethod
    def owned_name_entity_from_query(text):
        q=re.sub(
            r"\s+"," ",
            str(text or "").replace("\u200c"," ")
        ).strip()
        patterns=[
            r"(?:اسم|نام)\s+(?P<entity>[\wآ-ی-]+?)\s+من\s+(?:چی|چیه|چیست|چه|کدام|کدوم)",
            r"(?:اسم|نام)\s+(?P<entity>[\wآ-ی-]+?)(?:\s*ام|م)\s+(?:چی|چیه|چیست|چه|کدام|کدوم)",
        ]
        for pat in patterns:
            m=re.search(pat,q,re.I)
            if m:
                return UserModel._owned_entity_key(m.group("entity"))
        if re.search(r"(?:اسمش|نامش)\s+(?:چی|چیه|چیست|چه)",q,re.I):
            m=re.search(r"(?P<entity>[\wآ-ی-]+)\s+قبلی",q,re.I)
            if m:
                return UserModel._owned_entity_key(m.group("entity"))
            return "*"
        return ""

    def answer_owned_name(self, text):
        entity=self.owned_name_entity_from_query(text)
        if not entity:
            return None
        if entity=="*":
            rows=[
                x for x in self.facts(limit=100)
                if str(x.get("predicate","")).startswith("owned_name:")
            ]
            if not rows:
                return None
            fact=rows[0]
            entity=str(fact["predicate"]).split(":",1)[1]
        else:
            rows=self.current_belief(f"owned_name:{entity}",limit=1)
            if not rows:
                return None
            fact=rows[0]
        value = self.project_identity(fact["object"])[1] if entity == "پروژه" else fact["object"]
        return f"اسم {entity} شما «{value}» است."

    def current_belief(self, predicate, limit=1):
        """Return the current belief while retaining all historical fact rows."""
        rows=self.facts(predicate=predicate,limit=1000)
        ranked=sorted(
            rows,
            key=lambda row: (
                row.get("timestamp",""),
                float(row.get("confidence",0))
            ),
            reverse=True,
        )
        if ranked:
            ranked[0] = self._project_belief(ranked[0])
        return ranked[:int(limit)]

    def contradictions(self, predicate=None):
        rows=self.facts(predicate=predicate,limit=1000)
        groups={}
        for row in rows:
            groups.setdefault(row["predicate"],set()).add(row["object"])
        return {
            key:sorted(values)
            for key,values in groups.items()
            if len(values)>1
        }

    def current_profile(self, limit=20):
        """Return one current belief per predicate without deleting historical facts."""
        rows=self.facts(limit=1000)
        latest={}
        for row in rows:
            current=latest.get(row["predicate"])
            if (
                current is None
                or (
                    row.get("timestamp",""),
                    float(row.get("confidence",0))
                ) > (
                    current.get("timestamp",""),
                    float(current.get("confidence",0))
                )
            ):
                latest[row["predicate"]]=row
        return [self._project_belief(row) for row in list(latest.values())[:int(limit)]]

    def profile(self, query="", limit=12):
        facts=self.facts(limit=limit)
        if query:
            q=str(query).lower()
            matched=[
                fact for fact in facts
                if any(
                    q in str(fact[key]).lower()
                    for key in ("predicate","object","source")
                )
            ]
            facts=matched or facts
        return {
            "facts":facts[:limit],
            "count":len(facts[:limit]),
            "fact_only":True,
        }
