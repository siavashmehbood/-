# Persian price, proportion and purchase-budget reasoning

The canonical quantity solver now handles four explicit word-problem types:
percentage of a stated quantity; discount/increase relative to an explicitly
given base price; same-item unit-price proportions; and balance/shortfall
after buying a stated count at an explicit per-item price. The user specifies
all inputs—these are calculations, not prices fetched from the world or
currency conversions. Fractions preserve exact arithmetic, including
nonterminating decimal results as reduced fractions. Persian/Arabic digits,
strict cardinal words, decimal fractions, grouping commas and thousand/million
scales are supported. A preexisting hundreds-word mapping bug (یکصد alias
shifted all subsequent values and dropped نهصد) is corrected in the shared parser.

Examples:
- قیمت یک کتاب ۲۴۰ هزار تومان است، با ۱۵ درصد تخفیف چقدر می‌شود؟
- اگر تخفیف ۲۵ درصد باشد چقدر می‌شود؟ (same original price, not stacked)
- هر دفتر ۳۵۰۰۰ تومان است، ۶ دفتر چقدر می‌شود؟
- ۳ کیلو برنج ۲۷۰۰۰۰ تومان است، ۵ کیلو چقدر می‌شود؟
- ۵۰۰۰۰۰ تومان دارم، ۳ کتاب هر کدام ۱۲۰۰۰۰ تومان می‌خرم. چقدر پول می‌ماند؟
- ۲۰ درصد از ۳۵۰ چند می‌شود؟

State uses the same quantity_context and exact proof packet as other
quantity calculations, surviving restart; unrelated turns and commands
invalidate the context. Follow-ups recompute from the stated base, not the
last price. Compound decomposition preserves price premises while answering
independent questions. Mixed currency, incompatible item or unit, zero base
quantity, fractional count, or invalid percent are explicitly rejected.
No guessed tax, stacked discounts, exchange rates, conversion between
unlike units, or unsupported multi-product budgets. Purchase budgets and
price calculations are not transaction execution or financial advice.

Tests reproduce actual runtime failures and verify independent Decimal,
iterative subtraction, and equal-share oracles across 300 varied cases,
including actual public runtime, provenance, restart, compound, invalid input,
and context expiry.
