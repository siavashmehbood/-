"""Bounded first-order affine recurrence, independent numeric verification.

Teaching uses one relation a(n)=p*a(n-1)+q. Iteration and closed form are
different calculations and must agree before a worked result is shown.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Recurrence:
    first: int
    multiplier: int
    offset: int
    target: int

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw,dict) or set(raw)!={"first","multiplier","offset","target"}:
            raise ValueError("invalid recurrence")
        if any(type(v) is not int for v in raw.values()):
            raise ValueError("integer parameters required")
        r=cls(**raw)
        if not (-100<=r.first<=100 and -10<=r.multiplier<=10 and -100<=r.offset<=100 and 2<=r.target<=12):
            raise ValueError("recurrence outside bounded domain")
        return r

    def as_dict(self):
        return dict(first=self.first,multiplier=self.multiplier,offset=self.offset,target=self.target)

    def closed(self,n):
        p,q=self.multiplier,self.offset
        if not 1<=n<=13:raise ValueError("index out of bounds")
        k=n-1
        if p==1:return self.first+k*q
        numerator=p**k-1
        quotient,remainder=divmod(numerator,p-1)
        if remainder:raise ArithmeticError("non-integral geometric sum")
        return p**k*self.first+q*quotient

    def values(self,n=None):
        n=self.target if n is None else n
        if not 1<=n<=13:raise ValueError("index out of bounds")
        rows=[self.first]
        for _ in range(1,n):rows.append(self.multiplier*rows[-1]+self.offset)
        if any(v!=self.closed(i) for i,v in enumerate(rows,1)):
            raise ArithmeticError("recurrence verification failed")
        return rows

    def relation(self):
        if self.multiplier==1:return f"aₙ = aₙ₋₁ + ({self.offset})"
        if self.offset==0:return f"aₙ = ({self.multiplier}) × aₙ₋₁"
        return f"aₙ = ({self.multiplier}) × aₙ₋₁ + ({self.offset})"

    def explicit(self):
        p,q=self.multiplier,self.offset
        if p==1:return f"aₙ = {self.first} + ({q}) × (n−1)"
        if q==0:return f"aₙ = {self.first} × ({p})^(n−1)"
        return f"aₙ = ({p})^(n−1) × ({self.first}) + ({q}) × (({p})^(n−1) − 1)/({p} − 1)"

    def operation(self):
        if self.multiplier==1:return f"{self.offset} را جمع کن"
        if self.offset==0:return f"در {self.multiplier} ضرب کن"
        return f"در {self.multiplier} ضرب کن و سپس {self.offset} را جمع کن"

    def index_explanation(self,back=1):
        n=self.target
        if back>=n:
            return f"در این مثال n={n} است؛ n−{back} شماره‌ای پیش از جمله اول می‌شود. از a₁ جلوتر به عقب نمی‌رویم."
        return (f"در مثال خودمان n={n} است. aₙ₋{back} یعنی مقدار جملهٔ شماره {n}−{back}={n-back}، نه کم کردن {back} از مقدار جمله.\n"
                +"شماره جمله: "+" → ".join(map(str,range(1,n+1)))+
                f"\nاز شماره ۱ تا {n}، دقیقاً {n-1} حرکت داریم؛ هر جایگذاری یک شماره عقب می‌رود. n−1 حرکت لازم است تا به a₁ برسیم.")

    def partial_example(self):
        # Do not expose the target value while an exercise is open.
        rows=self.values(min(3,self.target-1))
        return "شماره جمله | مقدار جمله\n"+"\n".join(f"{i} | {v}" for i,v in enumerate(rows,1))

    def derivation(self):
        n=self.target;p=self.multiplier;q=self.offset
        values=self.values()
        lines=[f"از جملهٔ {n} با جایگذاری به جملهٔ اول برمی‌گردیم:"]
        multiplier,constant=1,0
        for k in range(1,n):
            # Expansion of the original relation: coefficient and additive sum.
            constant += multiplier*q
            multiplier *= p
            if multiplier*values[n-k-1]+constant!=values[-1]:
                raise ArithmeticError("substitution verification failed")
            if k<=3 or k==n-1:
                lines.append(f"{k} جایگذاری: a({n}) = ({multiplier}) × a({n-k}) + ({constant})")
            elif k==4:lines.append("… همین جایگذاری را ادامه می‌دهیم …")
        lines.append(f"پس از {n-1} جایگذاری به a(1)={self.first} می‌رسیم.")
        if p==1:
            lines.append(f"در هر جایگذاری {q} به بخش ثابت اضافه شد؛ بعد از k جایگذاری ثابت k×({q}) است. k=n−1.")
        elif q==0:
            lines.append(f"هر جایگذاری یک ضریب {p} دیگر می‌آورد؛ بعد از k جایگذاری ضریب ({p})^k است. k=n−1.")
        else:
            lines.extend([f"بعد از k جایگذاری ضریب ({p})^k و بخش ثابت ({q})×(1+({p})+…+({p})^(k−1)) است.",
                          f"اگر S=1+({p})+…+({p})^(k−1)، از ({p})×S−S=({p})^k−1 نتیجه می‌شود S=(({p})^k−1)/({p}−1).",
                          "حالا k=n−1 را می‌گذاریم؛ این‌گونه از همان جایگذاری فرمول صریح به دست می‌آید."])
        lines.extend([f"فرمول صریح: {self.explicit()}",
                      f"برای n={n}: ({multiplier}) × ({self.first}) + ({constant}) = {values[-1]}"])
        if p==0:lines.append("در جمله اول مستقیماً a₁ را داریم؛ این فرمول برای n≥2 نوشته شده است.")
        return "\n".join(lines)
