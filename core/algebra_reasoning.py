"""Exact bounded single-variable linear equations, no eval or code execution.

A typed parse tree is reduced to affine coefficients; a separate numeric
visitor independently substitutes into the original tree. Explicitly non-linear
syntax is rejected even if terms would cancel.
"""
from dataclasses import dataclass
from fractions import Fraction
import re

from core.answer_provenance import normalize
from core.persian_text import ambiguous_action_text, hidden_numeric_boundary

KEY="algebra_context"
MAX_TOKENS=100
MAX_DEPTH=16
BOUND=10**12
TOKEN=re.compile(r"[0-9]{1,7}(?:\.[0-9]{1,5})?|[x()+*/-]")
REQUEST=re.compile(r"(?:(?:لطفا|لطفاً) )?(?:جواب )?معادله ([0-9a-zA-Z_+*/().^= -]{3,160}) (?:را |رو )?(?:مرحله به مرحله )?(?:حل کن|حلش کن|چند است|چنده|چیست|چیه|چقدر است)")


@dataclass(frozen=True)
class Node:
    op:str
    value:Fraction|None=None
    left:object|None=None
    right:object|None=None


@dataclass(frozen=True)
class Affine:
    a:Fraction
    b:Fraction
    has_x:bool


@dataclass(frozen=True)
class AlgebraReply:
    answer:str
    status:str
    state:dict|None=None
    evidence:tuple=()


def fmt(x):
    x=Fraction(x)
    return str(x.numerator) if x.denominator==1 else f"{x.numerator}/{x.denominator}"


def bounded(v):
    v=Fraction(v)
    if abs(v.numerator)>BOUND or v.denominator>BOUND:
        raise ValueError("مقدار یا مخرج از محدودهٔ محاسبه خارج است.")
    return v


def _tokens(expr):
    tokens=[];i=0
    while i<len(expr):
        if expr[i]==" ":i+=1;continue
        match=TOKEN.match(expr,i)
        if not match:raise ValueError("فقط عدد، x، پرانتز و چهار عمل اصلی در معادله خطی پشتیبانی می‌شوند.")
        v=match[0];i=match.end()
        if len(tokens)>MAX_TOKENS:raise ValueError("عبارت بیش از حد طولانی است.")
        # Standard implicit product 3x or 2(x+1). An unparenthesized
        # fraction followed by implicit multiplication is ambiguous.
        if tokens and (tokens[-1]==")" or tokens[-1]=="x" or tokens[-1][0].isdigit()) and v in ("x","("):
            if len(tokens)>=2 and tokens[-2]=="/" and tokens[-1][0].isdigit():
                raise ValueError("ضرب بعد از کسر مبهم است؛ مانند (3/2)*x با پرانتز یا ضرب صریح بنویس.")
            tokens.append("*")
        tokens.append(v)
    if not tokens or len(tokens)>MAX_TOKENS:raise ValueError("عبارت کامل و محدود لازم است.")
    return tokens


class Parser:
    def __init__(self,expr):
        self.tokens=_tokens(expr);self.pos=0
    def peek(self):return self.tokens[self.pos] if self.pos<len(self.tokens) else ""
    def take(self):
        v=self.peek()
        if not v:raise ValueError("عبارت ناقص است.")
        self.pos+=1;return v
    def parse(self):
        node=self.expression(0)
        if self.peek():raise ValueError("همه عبارت باید با عملگرهای روشن جدا شود.")
        return node
    def expression(self,depth):
        node=self.product(depth)
        while self.peek() in ("+","-"):
            op=self.take();node=Node(op,left=node,right=self.product(depth))
        return node
    def product(self,depth):
        node=self.atom(depth)
        while self.peek() in ("*","/"):
            op=self.take();node=Node(op,left=node,right=self.atom(depth))
        return node
    def atom(self,depth):
        if depth>MAX_DEPTH:raise ValueError("تودرتویی عبارت بیش از حد است.")
        v=self.take()
        if v in ("+","-"):return Node("u"+v,left=self.atom(depth+1))
        if v=="(":
            node=self.expression(depth+1)
            if self.take()!=")":raise ValueError("پرانتزها متوازن نیستند.")
            return node
        if v=="x":return Node("x")
        if v[0].isdigit():
            c=Fraction(v)
            if abs(c)>1_000_000:raise ValueError("ثابت عددی از محدوده خارج است.")
            return Node("number",value=c)
        raise ValueError("عدد، x یا پرانتز لازم است.")


def affine(node):
    if node.op=="x":return Affine(Fraction(1),Fraction(0),True)
    if node.op=="number":return Affine(Fraction(0),node.value,False)
    l=affine(node.left)
    if node.op in ("u+","u-"):
        sign=1 if node.op=="u+" else -1
        return Affine(bounded(sign*l.a),bounded(sign*l.b),l.has_x)
    r=affine(node.right)
    if node.op in ("+","-"):
        sign=1 if node.op=="+" else -1
        return Affine(bounded(l.a+sign*r.a),bounded(l.b+sign*r.b),l.has_x or r.has_x)
    if node.op=="*":
        if l.has_x and r.has_x:raise ValueError("ضرب دو عبارت دارای x غیرخطی است.")
        return Affine(bounded(l.a*r.b+r.a*l.b),bounded(l.b*r.b),l.has_x or r.has_x)
    if node.op=="/":
        if r.has_x:raise ValueError("x در مخرج پشتیبانی نمی‌شود.")
        if not r.b:raise ValueError("تقسیم بر صفر مجاز نیست.")
        return Affine(bounded(l.a/r.b),bounded(l.b/r.b),l.has_x)
    raise ValueError("عملگر پشتیبانی نمی‌شود.")


def evaluate(node,x):
    """Independent numerical traversal; never uses affine coefficients."""
    if node.op=="x":return x
    if node.op=="number":return node.value
    v=evaluate(node.left,x)
    if node.op=="u+":return v
    if node.op=="u-":return -v
    w=evaluate(node.right,x)
    if node.op=="+":return v+w
    if node.op=="-":return v-w
    if node.op=="*":return v*w
    if node.op=="/":return v/w
    raise ArithmeticError("invalid numeric node")


@dataclass(frozen=True)
class Solution:
    left:Affine
    right:Affine
    coefficient:Fraction
    constant:Fraction
    status:str
    root:Fraction|None
    verified_value:Fraction|None


def solve_equation(expr):
    if not isinstance(expr,str) or not 3<=len(expr)<=160 or expr.count("=")!=1:raise ValueError("یک علامت مساوی و دو عبارت روشن لازم است.")
    left_text,right_text=expr.split("=")
    left_tree,right_tree=Parser(left_text).parse(),Parser(right_text).parse()
    l,r=affine(left_tree),affine(right_tree)
    if not (l.has_x or r.has_x):raise ValueError("معادله باید مجهول x داشته باشد.")
    # Independently check affine reductions at distinct numerical points.
    for x in map(Fraction,(0,1,-2)):
        if evaluate(left_tree,x)!=l.a*x+l.b or evaluate(right_tree,x)!=r.a*x+r.b:
            raise ArithmeticError("affine reduction mismatch")
    coef=bounded(l.a-r.a);const=bounded(r.b-l.b)
    if coef==0:
        # Under the checked affine grammar identical coefficients imply a
        # constant difference. Independent numeric checks above certify it.
        return Solution(l,r,coef,const,"IDENTITY" if const==0 else "CONTRADICTION",None,None)
    root=bounded(const/coef)
    lev=evaluate(left_tree,root);rev=evaluate(right_tree,root)
    if lev!=rev or lev!=l.a*root+l.b or rev!=r.a*root+r.b:
        raise ArithmeticError("substitution verification failed")
    return Solution(l,r,coef,const,"SOLVED",root,lev)


def affine_text(a,b):
    if not a:return fmt(b)
    x="x" if a==1 else "-x" if a==-1 else f"({fmt(a)})x" if a.denominator!=1 else f"{fmt(a)}x"
    return x+(f" + {fmt(b)}" if b>0 else f" − {fmt(-b)}" if b<0 else "")


def format_solution(expr,s):
    lines=[f"معادله: {expr}",
           f"ساده‌سازی دو طرف: {affine_text(s.left.a,s.left.b)} = {affine_text(s.right.a,s.right.b)}"]
    count=0
    if s.right.a:
        count+=1
        verb="کم" if s.right.a>0 else "اضافه"
        lines.append(f"{count}) از هر دو طرف {affine_text(abs(s.right.a),0)} {verb} می‌کنیم:" if verb=="کم"
                     else f"{count}) به هر دو طرف {affine_text(abs(s.right.a),0)} اضافه می‌کنیم:")
        lines.append(f"{affine_text(s.coefficient,s.left.b)} = {fmt(s.right.b)}")
    if s.left.b:
        count+=1
        verb="از هر دو طرف" if s.left.b>0 else "به هر دو طرف"
        op="کم" if s.left.b>0 else "اضافه"
        lines.append(f"{count}) {verb} {fmt(abs(s.left.b))} {op} می‌کنیم: {affine_text(s.coefficient,0)} = {fmt(s.constant)}")
    if s.status=="IDENTITY":
        lines.append("به 0 = 0 رسیدیم؛ برای هر مقدار حقیقی x برقرار است (بی‌نهایت جواب).")
    elif s.status=="CONTRADICTION":
        lines.append(f"به 0 = {fmt(s.constant)} رسیدیم؛ این یک تناقض است. مجموعهٔ جواب تهی است؛ هیچ جوابی ندارد.")
    else:
        if s.coefficient!=1:
            count+=1
            lines.extend([f"{count}) برای تنها شدن x، هر دو طرف را بر ضریب ناصفر {fmt(s.coefficient)} تقسیم می‌کنیم.",
                          f"x = {fmt(s.constant)} ÷ ({fmt(s.coefficient)})"])
        lines.extend([f"x = {fmt(s.root)}",
                      f"وارسی با جایگذاری در عبارت‌های اصلی: طرف چپ = {fmt(s.verified_value)}؛ طرف راست = {fmt(s.verified_value)}."])
    return "\n".join(lines)


def view(raw):
    return normalize(raw).replace("×","*").replace("÷","/").replace("−","-").replace("٫",".").lower().strip(" ؟?!.،")


def recognizes_request(raw):
    return not ambiguous_action_text(raw) and not hidden_numeric_boundary(raw) and REQUEST.fullmatch(view(raw)) is not None


def _reply(expr,s):
    value=f"x = {fmt(s.root)}" if s.status=="SOLVED" else ("بی‌نهایت جواب" if s.status=="IDENTITY" else "هیچ جوابی ندارد")
    evidence=({"subject":"معادله","predicate":"linear_equation_result","object":value,"source":"local_algebra_calculation","resolved":True},)
    return AlgebraReply(format_solution(expr,s),s.status,{"equation":expr},evidence)


def respond(text,prior=None):
    raw=str(text or "")
    if ambiguous_action_text(raw) or hidden_numeric_boundary(raw):
        if re.match(r"^(?:لطفا )?(?:جواب )?معادله ",raw.strip()):
            return AlgebraReply("UNKNOWN: معادله را بدون نشانهٔ نامرئی یا چندخطی بنویس.","CLARIFY")
        return None
    s=view(raw);m=REQUEST.fullmatch(s)
    try:
        if m:
            expr=m[1].strip()
            return _reply(expr,solve_equation(expr))
        if not isinstance(prior,dict) or set(prior)!={"equation"} or not isinstance(prior["equation"],str):return None
        if not re.fullmatch(r"(?:چرا (?:از هر دو طرف|از دو طرف) کم کردی|چرا تقسیم کردی|چرا دو طرف را تقسیم کردی|چرا دو طرف رو تقسیم کردی|چطور به جواب رسیدی|چجوری جواب در اومد|دوباره معادله رو توضیح بده)",s):return None
        expr=prior["equation"];result=solve_equation(expr)
        reply=_reply(expr,result)
        if s.startswith("چرا") and "کم کردی" in s:
            reason=(f"در معادله {expr}، کم یا اضافه کردن یک مقدار یکسان به هر دو طرف، تساوی را حفظ می‌کند. "
                    f"هدف جمع کردن جمله‌های x در یک طرف و ثابت‌ها در طرف دیگر است؛ به {affine_text(result.coefficient,0)} = {fmt(result.constant)} می‌رسیم.")
            return AlgebraReply(reason+"\n"+reply.answer,result.status,reply.state,reply.evidence)
        if s.startswith("چرا") and "تقسیم" in s:
            reason=(f"ضریب x برابر {fmt(result.coefficient)} و ناصفر است؛ تقسیم هر دو طرف بر آن، تساوی را حفظ و x را تنها می‌کند."
                    if result.coefficient not in (0,1) else "ضریب x از قبل یک است؛ بعد از ساده‌سازی، x تنها شده و تقسیم دیگری لازم ندارد." if result.coefficient==1 else "ضریب x صفر است؛ تقسیم بر صفر تعریف‌نشده است. در این حل فقط به یک تساوی یا تناقض عددی رسیدیم.")
            return AlgebraReply(reason+"\n"+reply.answer,result.status,reply.state,reply.evidence)
        return reply
    except (ValueError,ZeroDivisionError) as e:return AlgebraReply("UNKNOWN: "+str(e),"CLARIFY")
    except ArithmeticError:return AlgebraReply("UNKNOWN: جواب معادله در وارسی مستقل تأیید نشد.","UNKNOWN")
