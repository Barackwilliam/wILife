"""
Jedwali moja la mapato na matumizi ya mwezi (ukurasa /money/).

Mapato (Income) na matumizi (Expense) yanaunganishwa kwa UNION ndani ya database,
kisha yanapangwa na kukatwa kurasa huko huko: kila ukurasa unasoma rekodi 50 tu,
hata kama mwezi una maelfu. Jumla zinahesabiwa kwa SUM ndani ya database.
"""

from datetime import date
from decimal import Decimal

from django.db.models import CharField, F, Q, Sum, Value

from core.models import Expense, Income
from core.savings import SAVINGS_CATEGORY, SW_MONTHS, _month_start, _next_month, month_end

ZERO = Decimal("0")
PER_PAGE = 50

# ?aina=  — ni rekodi zipi zionekane
KINDS = {
    "": "Zote",
    "mapato": "Mapato",
    "matumizi": "Matumizi",
    "akiba": "Akiba / uwekezaji",
}

# ?panga=  — mpangilio (tarehe mpya kwanza ndio default)
SORTS = {
    "mpya": ("Tarehe: mpya kwanza", ("-date", "-kind", "-id")),
    "zamani": ("Tarehe: za zamani kwanza", ("date", "kind", "id")),
    "kubwa": ("Kiasi: kikubwa kwanza", ("-amount", "-date", "-id")),
    "ndogo": ("Kiasi: kidogo kwanza", ("amount", "-date", "-id")),
}

CATEGORY_LABELS = dict(Expense.CATEGORY_CHOICES)
CATEGORY_SW = {
    "food": "Chakula", "transport": "Usafiri", "entertainment": "Burudani", "bills": "Bili",
    "health": "Afya", "education": "Elimu", "business": "Biashara", "love": "Mapenzi",
    "debt": "Madeni", "beauty": "Urembo", "savings": "Akiba / uwekezaji", "other": "Mengineyo",
}


def category_label(key):
    return CATEGORY_SW.get(key) or CATEGORY_LABELS.get(key, key)


def parse_month(value, today):
    """'2026-12' -> date(2026, 12, 1). Kitu kingine chochote -> mwezi huu."""
    try:
        y, m = (int(p) for p in (value or "").split("-")[:2])
        if 2000 <= y <= today.year + 1 and 1 <= m <= 12:
            return date(y, m, 1)
    except (TypeError, ValueError):
        pass
    return _month_start(today)


def month_label(d):
    return f"{SW_MONTHS[d.month - 1]} {d.year}"


def prev_month(d):
    return date(d.year - (d.month == 1), (d.month - 2) % 12 + 1, 1)


def _filtered(user, start, end, kind="", q="", category=""):
    """(incomes, expenses) za kipindi, baada ya kuchuja aina, kundi na neno la kutafuta."""
    incomes = Income.objects.filter(user=user, date__gte=start, date__lte=end)
    expenses = Expense.objects.filter(user=user, date__gte=start, date__lte=end)
    if kind == "mapato":
        expenses = expenses.none()
    elif kind == "matumizi":
        incomes = incomes.none()
        expenses = expenses.exclude(category=SAVINGS_CATEGORY)
    elif kind == "akiba":
        incomes = incomes.none()
        expenses = expenses.filter(category=SAVINGS_CATEGORY)
    if category:
        incomes = incomes.none()
        expenses = expenses.filter(category=category)
    q = (q or "").strip()
    if q:
        cats = [k for k in CATEGORY_LABELS if q.lower() in category_label(k).lower()
                or q.lower() in str(CATEGORY_LABELS[k]).lower()]
        incomes = incomes.filter(Q(source__icontains=q) | Q(notes__icontains=q))
        expenses = expenses.filter(Q(notes__icontains=q) | Q(category__in=cats))
    return incomes, expenses


def _rows(incomes, expenses):
    """UNION ya mapato na matumizi yenye safu zile zile (bila kusoma kitu kizito)."""
    text = CharField()
    inc = incomes.annotate(kind=Value("income", output_field=text), label=F("source")).values(
        "id", "date", "amount", "notes", "kind", "label")
    exp = expenses.annotate(kind=Value("expense", output_field=text), label=F("category")).values(
        "id", "date", "amount", "notes", "kind", "label")
    return inc.union(exp, all=True)


def _sum(qs):
    return qs.aggregate(t=Sum("amount"))["t"] or ZERO


def totals(incomes, expenses):
    income = _sum(incomes)
    spending = _sum(expenses.exclude(category=SAVINGS_CATEGORY))
    saved = _sum(expenses.filter(category=SAVINGS_CATEGORY))
    return {"income": income, "spending": spending, "saved": saved, "net": income - spending - saved,
            "spend_pct": int(round(spending / income * 100)) if income else None}


def month_ledger(user, month, kind="", q="", category="", sort="mpya"):
    """
    Kila kitu ukurasa wa /money/ unachohitaji kwa mwezi mmoja:
    rows (queryset ya UNION, bado haijasomwa), jumla za mwezi mzima na jumla za kilichochujwa.
    """
    start, end = month, month_end(month)
    kind = kind if kind in KINDS else ""
    sort = sort if sort in SORTS else "mpya"
    category = category if category in CATEGORY_LABELS else ""
    all_inc, all_exp = _filtered(user, start, end)
    inc, exp = _filtered(user, start, end, kind, q, category)
    filtering = bool(kind or (q or "").strip() or category)
    return {
        "start": start, "end": end, "kind": kind, "sort": sort, "category": category, "q": (q or "").strip(),
        "rows": _rows(inc, exp).order_by(*SORTS[sort][1]),
        "month": totals(all_inc, all_exp),
        "found": totals(inc, exp) if filtering else None,
        "filtering": filtering,
    }


def decorate(rows):
    """Ongeza maandishi ya kuonyesha kwenye kila safu ya ukurasa (rekodi 50 tu)."""
    out = []
    for r in rows:
        is_income = r["kind"] == "income"
        saving = not is_income and r["label"] == SAVINGS_CATEGORY
        out.append({**r,
                    "is_income": is_income,
                    "is_saving": saving,
                    "type": "Mapato" if is_income else ("Akiba" if saving else "Matumizi"),
                    "title": r["label"] if is_income else category_label(r["label"])})
    return out


def month_nav(month, today):
    """Mwezi uliopita / ujao (ujao hauzidi mwezi huu)."""
    nxt = _next_month(month)
    return {"prev": prev_month(month), "next": nxt if nxt <= _month_start(today) else None,
            "is_current": month == _month_start(today)}
