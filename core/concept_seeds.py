"""Small versioned educational fact base, reviewed against named sources.

These are individual typed facts, not canned question/answer pairs. The
runtime uses its existing KnowledgeGraph seed installation/retrieval.
No network access at runtime, no XP, no user-learned fact promotion.
"""
from dataclasses import dataclass

SOURCES={
    "python_faq":"https://docs.python.org/3/faq/general.html",
    "django_intro":"https://www.djangoproject.com/",
    "flask_intro":"https://flask.palletsprojects.com/en/stable/",
    "flask_install":"https://flask.palletsprojects.com/en/stable/installation/",
    "phase_transitions":"https://openstax.org/books/chemistry-2e/pages/10-3-phase-transitions",
    "evaporation_boiling":"https://openstax.org/books/college-physics-2e/pages/13-6-humidity-evaporation-and-boiling",
}

# Aliases are explicit, exact concept names, not substring or fuzzy matching.
ALIASES={
    "پایتون":("پایتون","python"),
    "Django":("django","جنگو"),
    "Flask":("flask","فلسک","فلاسک"),
    "تبخیر":("تبخیر","تبخیر آب","آب تبخیر می شود","مایع تبخیر می شود"),
    "جوشیدن":("جوشیدن","جوشش","جوشیدن آب","آب می جوشد"),
    "میعان":("میعان","چگالش","میعان بخار آب","بخار آب مایع می شود"),
}

@dataclass(frozen=True)
class Seed:
    subject:str
    dimension:str
    value:str
    authority:str

    @property
    def predicate(self):return "concept:"+self.dimension
    @property
    def source(self):return "curated_concept_seed:"+self.authority


SEEDS=(
    Seed("پایتون","نوع","زبان برنامه‌نویسی سطح‌بالا","python_faq"),
    Seed("پایتون","کاربرد","نوشتن برنامه‌های چندمنظوره","python_faq"),
    Seed("Django","نوع","چارچوب وب","django_intro"),
    Seed("Django","کاربرد","توسعهٔ برنامه‌های وب","django_intro"),
    Seed("Django","زبان پایه","پایتون","django_intro"),
    Seed("Flask","نوع","چارچوب وب","flask_intro"),
    Seed("Flask","کاربرد","توسعهٔ برنامه‌های وب","flask_intro"),
    Seed("Flask","زبان پایه","پایتون","flask_install"),
    Seed("Flask","ویژگی","چارچوب سبک مبتنی بر WSGI","flask_intro"),
    Seed("تبخیر","نوع","تغییر حالت فیزیکی","phase_transitions"),
    Seed("تبخیر","جهت تغییر","مایع به گاز","phase_transitions"),
    Seed("تبخیر","محل تغییر","سطح مایع","phase_transitions"),
    Seed("تبخیر","شرط وقوع","در دماهای کمتر از نقطه جوش نیز رخ می‌دهد","evaporation_boiling"),
    Seed("تبخیر","سازوکار ۱","مولکول‌های مایع انرژی جنبشی متفاوتی دارند","phase_transitions"),
    Seed("تبخیر","سازوکار ۲","بخشی از مولکول‌های سطح با انرژی کافی بر جاذبهٔ بین مولکولی غلبه می‌کنند","phase_transitions"),
    Seed("تبخیر","سازوکار ۳","این مولکول‌ها از مایع خارج می‌شوند و به فاز گاز می‌روند","phase_transitions"),
    Seed("تبخیر","عامل موثر","در شرایط قابل مقایسه، افزایش دما تعداد مولکول‌های دارای انرژی کافی برای گریز را بیشتر می‌کند","phase_transitions"),
    Seed("جوشیدن","نوع","تغییر حالت فیزیکی","phase_transitions"),
    Seed("جوشیدن","جهت تغییر","مایع به گاز","phase_transitions"),
    Seed("جوشیدن","محل تغییر","درون مایع و سطح آن","evaporation_boiling"),
    Seed("جوشیدن","شرط وقوع","فشار بخار تعادلی مایع با فشار محیط برابر می‌شود","phase_transitions"),
    Seed("جوشیدن","سازوکار ۱","با افزایش دما، فشار بخار مایع بالا می‌رود","phase_transitions"),
    Seed("جوشیدن","سازوکار ۲","در نقطهٔ جوش، فشار بخار با فشار محیط برابر می‌شود و تبدیل مایع به بخار در حجم مایع ممکن است","phase_transitions"),
    Seed("میعان","نوع","تغییر حالت فیزیکی","phase_transitions"),
    Seed("میعان","جهت تغییر","گاز به مایع","phase_transitions"),
    Seed("میعان","محل تغییر","برای نمونه در تماس بخار با فاز مایع","phase_transitions"),
    Seed("میعان","سازوکار ۱","مولکول‌های بخار با سطح مایع برخورد می‌کنند","phase_transitions"),
    Seed("میعان","سازوکار ۲","بخشی از آن‌ها دوباره وارد فاز مایع می‌شوند","phase_transitions"),
)


def seed_reference(fact):
    """Only exact installed allowlist tuples carry a curated citation."""
    for row in SEEDS:
        if all(fact.get(k)==v for k,v in (("subject",row.subject),("predicate",row.predicate),
                                         ("object",row.value),("source",row.source))):
            return SOURCES[row.authority]
    return None
