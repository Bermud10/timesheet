from calendar import monthrange
from datetime import date, datetime, time
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from .models import CalendarDay, DayType, WorkDay, WorkStatus, OrderItem

DEFAULT_IN = time(8, 0)
DEFAULT_OUT = time(17, 0)

COLOR_BY_STATUS = {
    WorkStatus.WORKED: "green", WorkStatus.TRIP: "orange",
    WorkStatus.SICK: "red", WorkStatus.VACATION: "red", WorkStatus.DAY_OFF: "red",
}

def _pack(dt, cal, wd):
    nonwork = (cal and cal.norm_hours <= 0) or (cal is None and dt.weekday() >= 5)
    if wd:
        orders = len({it.order_number for it in wd.order_items.all() if not it.is_deleted})
        return {"date": dt, "color": COLOR_BY_STATUS[wd.status], "status": wd.status,
                "orders": orders, "overtime": day_overtime(wd), "hours": day_hours(wd),
                "time_in": wd.time_in, "time_out": wd.time_out}
    return {"date": dt, "color": "blue" if nonwork else "grey", "status": None,
            "orders": 0, "overtime": Decimal(0), "hours": Decimal(0),
            "time_in": None, "time_out": None}

def month_grid(emp, y, m):
    from calendar import monthrange
    cals = {c.date: c for c in CalendarDay.objects.filter(date__year=y, date__month=m)}
    wds = {w.date: w for w in WorkDay.objects.filter(employee=emp, date__year=y, date__month=m)
           .prefetch_related("order_items")}
    return [_pack(date(y, m, d), cals.get(date(y, m, d)), wds.get(date(y, m, d)))
            for d in range(1, monthrange(y, m)[1] + 1)]

def day_dict(emp, dt):
    cal = CalendarDay.objects.filter(date=dt).first()
    wd = WorkDay.objects.filter(employee=emp, date=dt).prefetch_related("order_items").first()
    return _pack(dt, cal, wd)


def day_norm(d):
    cal = CalendarDay.objects.filter(date=d).first()
    if cal:
        return cal.norm_hours
    return Decimal(8) if d.weekday() < 5 else Decimal(0)


def day_hours(wd):
    """Часы дня по статусу (наше правило get_day_hours)."""
    if wd is None:
        return Decimal(0)
    if wd.status in (WorkStatus.VACATION, WorkStatus.DAY_OFF):
        return Decimal(0)
    if wd.status == WorkStatus.SICK:
        return day_norm(wd.date)
    tin = wd.time_in or DEFAULT_IN
    tout = wd.time_out or DEFAULT_OUT
    delta = datetime.combine(wd.date, tout) - datetime.combine(wd.date, tin)
    hours = Decimal(delta.total_seconds()) / 3600 - Decimal(settings.LUNCH_MINUTES) / 60
    return max(Decimal(0), hours)

def hourly_rate(emp, y, m):
    norm = month_norm(y, m)
    return (emp.monthly_salary / norm) if norm else Decimal(0)


def month_money(emp, y, m):
    rate = hourly_rate(emp, y, m)
    ot_pay = trip_pay = piece = Decimal(0)
    wds = WorkDay.objects.filter(employee=emp, date__year=y, date__month=m).prefetch_related("order_items")
    for wd in wds:
        o = day_overtime(wd)
        if wd.status == WorkStatus.WORKED:
            ot_pay += o * rate * settings.OVERTIME_MULTIPLIER
        elif wd.status == WorkStatus.TRIP:
            tr = wd.trip_rate_applied or emp.avg_trip_hourly_rate or rate
            trip_pay += o * tr * settings.TRIP_OVERTIME_MULTIPLIER
        for it in wd.order_items.all():
            if not it.is_deleted:
                piece += it.quantity * it.fixed_price
    bonus = ot_pay + trip_pay + piece
    return {"rate": rate, "ot_pay": ot_pay, "trip_pay": trip_pay, "piecework": piece,
            "bonus": bonus, "salary": emp.monthly_salary, "total": emp.monthly_salary + bonus}


def month_coverage(emp, y, m):
    from calendar import monthrange
    cals = {c.date: c for c in CalendarDay.objects.filter(date__year=y, date__month=m)}
    wds = {w.date: w for w in WorkDay.objects.filter(employee=emp, date__year=y, date__month=m)
           .prefetch_related("order_items__product")}
    expected = documented = 0
    for d in range(1, monthrange(y, m)[1] + 1):
        dt = date(y, m, d)
        cal = cals.get(dt)
        norm = cal.norm_hours if cal else (Decimal(8) if dt.weekday() < 5 else Decimal(0))
        if norm <= 0:
            continue
        wd = wds.get(dt)
        if wd and wd.no_production:
            continue
        expected += 1
        if wd:
            for it in wd.order_items.all():
                if it.is_deleted or not it.config_confirmed:
                    continue
                if it.product.variant_options and not it.variant:
                    continue
                documented += 1
                break
    return (Decimal(documented) / Decimal(expected) * 100) if expected else Decimal(0)


def day_overtime(wd):
    if wd is None or wd.status not in (WorkStatus.WORKED, WorkStatus.TRIP):
        return Decimal(0)
    if wd.status == WorkStatus.TRIP and not settings.TRIP_OVERTIME_ENABLED:
        return Decimal(0)
    return max(Decimal(0), day_hours(wd) - day_norm(wd.date))


def month_norm(y, m):
    total = CalendarDay.objects.filter(date__year=y, date__month=m).aggregate(s=Sum("norm_hours"))["s"]
    if total is not None:
        return total
    # запасной вариант, если календарь не заполнен
    from calendar import monthrange
    days = monthrange(y, m)[1]
    return Decimal(8) * sum(1 for i in range(1, days + 1) if datetime(y, m, i).weekday() < 5)


def month_summary(employee, y, m):
    hours = ot = trip_ot = Decimal(0)
    days = 0
    for wd in WorkDay.objects.filter(employee=employee, date__year=y, date__month=m):
        h = day_hours(wd)
        o = day_overtime(wd)
        hours += h
        if wd.status == WorkStatus.WORKED:
            ot += o
            if h > 0:
                days += 1
        elif wd.status == WorkStatus.TRIP:
            trip_ot += o
    return {"hours": hours, "overtime": ot, "trip_overtime": trip_ot,
            "days": days, "norm": month_norm(y, m)}

def month_cards(emp, y, m):
    return OrderItem.objects.filter(
        work_day__employee=emp, work_day__date__year=y,
        work_day__date__month=m, is_deleted=False).count()

def month_card_quality(emp, y, m):
    items = OrderItem.objects.filter(
        work_day__employee=emp, work_day__date__year=y,
        work_day__date__month=m, is_deleted=False).select_related("product")
    total = good = 0
    for it in items:
        total += 1
        if it.config_confirmed and (not it.product.variant_options or it.variant):
            good += 1
    return (Decimal(good) / Decimal(total) * 100) if total else Decimal(0)