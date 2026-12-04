from calendar import monthrange
from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from django.db.models import Q
from django.contrib.postgres.search import SearchQuery
from . import services as s
from .models import (CalendarDay, ConfigTag, DayType, Employee, OrderItem,
                     Product, WorkDay, WorkStatus)

MONTHS_RU = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
             "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]


def _month_ctx(y, m):
    prev = date(y, m, 1) - timedelta(days=1)
    nxt = date(y, m, monthrange(y, m)[1]) + timedelta(days=1)
    return {"year": y, "month": m, "month_label": f"{MONTHS_RU[m-1]} {y}",
            "prev": {"y": prev.year, "m": prev.month},
            "next": {"y": nxt.year, "m": nxt.month},
            "month_start": date(y, m, 1), "month_end": date(y, m, monthrange(y, m)[1])}


def _get_month(request):
    today = date.today()
    return int(request.GET.get("year", today.year)), int(request.GET.get("month", today.month))


def _panel_ctx(emp, dt):
    wd = WorkDay.objects.filter(employee=emp, date=dt).prefetch_related("order_items").first()
    if wd:
        items = [it for it in wd.order_items.all() if not it.is_deleted]
        orders_list = sorted({it.order_number for it in items if it.order_number})
        misc_count = sum(1 for it in items if not it.order_number)
    else:
        orders_list = []
        misc_count = 0
    return {
        "date": dt, "wd": wd, "orders_list": orders_list, "misc_count": misc_count,
        "overtime": s.day_overtime(wd), "time_in": wd.time_in if wd else None,
        "time_out": wd.time_out if wd else None, "status": wd.status if wd else None,
    }


def _refresh_ctx(emp, d, toast=None, undo_item=None):
    return {"employee": emp, "sel": _panel_ctx(emp, d), "day": s.day_dict(emp, d),
            "statuses": WorkStatus.choices, "selected": d,
            "toast": toast, "undo_item": undo_item}


def _info_ctx(emp, wd, order_number):
    return {"employee": emp, "d": wd.date, "order_number": order_number,
            "items": OrderItem.objects.filter(
                work_day=wd, order_number=order_number, is_deleted=False,
            ).select_related("product").prefetch_related("tags")}


def dashboard(request):
    y, m = _get_month(request)
    cards = [{"emp": e, "sum": s.month_summary(e, y, m)}
             for e in Employee.objects.filter(is_active=True).select_related("department")]
    return render(request, "core/dashboard.html", {**_month_ctx(y, m), "cards": cards})


def employee_month(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    y, m = _get_month(request)
    grid = s.month_grid(emp, y, m)
    raw = request.GET.get("date")
    if raw:
        sel_date = date.fromisoformat(raw)
    else:
        today = date.today()
        sel_date = today if (today.year, today.month) == (y, m) else grid[0]["date"]
    return render(request, "core/employee_month.html",
                  {**_month_ctx(y, m), "employee": emp, "grid": grid,
                   "blanks": [None] * date(y, m, 1).weekday(),
                   "sel": _panel_ctx(emp, sel_date), "selected": sel_date,
                   "statuses": WorkStatus.choices,
                   "money": s.month_money(emp, y, m)})


def day_panel(request, pk, day):
    emp = get_object_or_404(Employee, pk=pk)
    d = date.fromisoformat(day)
    return render(request, "core/_panel.html",
                  {"employee": emp, "sel": _panel_ctx(emp, d), "statuses": WorkStatus.choices})


def save_day(request, pk, day):
    emp = get_object_or_404(Employee, pk=pk)
    d = date.fromisoformat(day)
    wd, _ = WorkDay.objects.get_or_create(employee=emp, date=d)
    wd.status = request.POST.get("status") or WorkStatus.WORKED
    tin = request.POST.get("time_in")
    tout = request.POST.get("time_out")
    wd.time_in = time.fromisoformat(tin) if tin else None
    wd.time_out = time.fromisoformat(tout) if tout else None
    if wd.status == WorkStatus.TRIP and wd.trip_rate_applied is None:
        wd.trip_rate_applied = emp.avg_trip_hourly_rate
    wd.save()
    return render(request, "core/_save_response.html",
                  {"employee": emp, "sel": _panel_ctx(emp, d), "day": s.day_dict(emp, d),
                   "statuses": WorkStatus.choices, "selected": d})


def bulk_fill(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    y = int(request.POST["year"])
    m = int(request.POST["month"])
    start = date.fromisoformat(request.POST["start"])
    end = date.fromisoformat(request.POST["end"])
    created = 0
    d = start
    while d <= end:
        cal = CalendarDay.objects.filter(date=d).first()
        if cal and cal.norm_hours > 0 and cal.day_type in (DayType.WORK, DayType.SHORTENED):
            _, was_new = WorkDay.objects.get_or_create(
                employee=emp, date=d,
                defaults={"time_in": s.DEFAULT_IN, "time_out": s.DEFAULT_OUT,
                          "status": WorkStatus.WORKED})
            created += was_new
        d += timedelta(days=1)
    messages.success(request, f"Заполнено дней: {created} (выходные и праздники пропущены)")
    return redirect(f"{reverse('core:employee_month', args=[pk])}?year={y}&month={m}")


def bulk_price_fix(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    y = int(request.POST["year"])
    m = int(request.POST["month"])
    pid = request.POST.get("product_id")
    qs = OrderItem.objects.filter(work_day__employee=emp, work_day__date__year=y,
                                  work_day__date__month=m, is_deleted=False)
    if pid:
        qs = qs.filter(product_id=pid)
    n = 0
    for it in qs.select_related("product"):
        it.fixed_price = it.product.price_per_unit
        it.save()
        n += 1
    messages.success(request, f"Пересчитано цен: {n}")
    return redirect(f"{reverse('core:employee_month', args=[pk])}?year={y}&month={m}")


def day_redirect(request, pk, day):
    return redirect(f"{reverse('core:employee_month', args=[pk])}?date={day}")


def toggle_no_production(request, pk, day):
    emp = get_object_or_404(Employee, pk=pk)
    d = date.fromisoformat(day)
    wd, _ = WorkDay.objects.get_or_create(employee=emp, date=d)
    wd.no_production = not wd.no_production
    wd.save()
    return redirect(f"{reverse('core:employee_month', args=[pk])}?date={day}")


def order_modal(request, pk, day):
    emp = get_object_or_404(Employee, pk=pk)
    d = date.fromisoformat(day)
    edit = None
    is_misc = request.GET.get("misc") == "1"
    if request.GET.get("item"):
        edit = OrderItem.objects.filter(
            pk=request.GET["item"], work_day__employee=emp, work_day__date=d).first()
        if edit and not edit.order_number:
            is_misc = True
    return render(request, "core/_order_modal.html", {
        "employee": emp, "d": d, "edit": edit, "is_misc": is_misc,
        "products": Product.objects.filter(is_deleted=False),
        "config_product": edit.product if edit else None,
        "config_tags": ConfigTag.objects.filter(is_active=True, product=edit.product) if edit else [],
    })


def order_info_modal(request, pk, day, order_number):
    emp = get_object_or_404(Employee, pk=pk)
    d = date.fromisoformat(day)
    items = OrderItem.objects.filter(
        work_day__employee=emp, work_day__date=d,
        order_number=order_number, is_deleted=False,
    ).select_related("product").prefetch_related("tags")
    return render(request, "core/_order_info_modal.html",
                  {"employee": emp, "d": d, "order_number": order_number, "items": items})


def save_order(request, pk, day):
    emp = get_object_or_404(Employee, pk=pk)
    d = date.fromisoformat(day)
    wd, _ = WorkDay.objects.get_or_create(employee=emp, date=d)
    product = get_object_or_404(Product, pk=request.POST["product_id"])
    item = None
    if request.POST.get("item_id"):
        item = get_object_or_404(OrderItem, pk=request.POST["item_id"], work_day=wd)
    if item is None:
        item = OrderItem(work_day=wd, product=product)
    item.product = product
    item.order_number = "" if request.POST.get("is_misc") else request.POST.get("order_number", "")
    item.quantity = int(request.POST.get("quantity") or 1)
    price = request.POST.get("fixed_price", "").strip().replace(",", ".")
    if price:
        try:
            item.fixed_price = Decimal(price)
        except Exception:
            item.fixed_price = product.price_per_unit
    elif item.pk is None:
        item.fixed_price = product.price_per_unit
    item.variant = request.POST.get("variant", "")
    tags_ids = request.POST.getlist("tags")
    no_extra = bool(request.POST.get("no_extra"))
    item.config_confirmed = no_extra or bool(tags_ids) or bool(item.variant)
    item.notes = request.POST.get("notes", "")
    item.save()
    item.tags.set(tags_ids)
    return render(request, "core/_oob_refresh.html",
                  _refresh_ctx(emp, d, toast="Позиция сохранена"))


def delete_order(request, item_id):
    item = get_object_or_404(OrderItem, pk=item_id)
    wd = item.work_day
    emp = wd.employee
    
    if request.method == "GET":
        # Показать модалку подтверждения
        return render(request, "core/_delete_confirm_modal.html",
                      {"item": item, "employee": emp})
    
    # POST — выполнить удаление
    item.is_deleted = True
    item.save()
    info = render(request, "core/_order_info_modal.html", _info_ctx(emp, wd, item.order_number))
    oob = render(request, "core/_oob_refresh.html",
             _refresh_ctx(emp, wd.date, toast="Позиция удалена"))
    return HttpResponse(info.content + oob.content)


def restore_order(request, item_id):
    item = get_object_or_404(OrderItem, pk=item_id)
    item.is_deleted = False
    item.save()
    wd = item.work_day
    emp = wd.employee
    oob = render(request, "core/_oob_refresh.html",
                 _refresh_ctx(emp, wd.date, toast="Позиция восстановлена"))
    modal = render(request, "core/_modal_root_oob.html", _info_ctx(emp, wd, item.order_number))
    return HttpResponse(oob.content + modal.content)


def config_fragment(request):
    product = Product.objects.filter(pk=request.GET.get("product_id")).first()
    tags = ConfigTag.objects.filter(is_active=True, product=product) if product else []
    price = product.price_per_unit if product else ""
    return render(request, "core/_config_area.html",
                  {"config_product": product, "config_tags": tags,
                   "edit": None, "price": price})


def add_tag(request):
    product = Product.objects.filter(pk=request.POST.get("product_id")).first()
    name = request.POST.get("name", "").strip()
    if name and product:
        ConfigTag.objects.get_or_create(name=name, product=product)
    tags = ConfigTag.objects.filter(is_active=True, product=product) if product else []
    return render(request, "core/_config_block.html",
                  {"config_product": product, "config_tags": tags, "edit": None})

def search(request):
    q = request.GET.get("q", "").strip()
    period = request.GET.get("period", "all")
    
    # Фильтр по дате
    date_filter = {}
    if period != "all":
        from datetime import timedelta
        today = date.today()
        if period == "month":
            start = date(today.year, today.month, 1)
            date_filter = {"work_day__date__gte": start}
        elif period == "quarter":
            start = today - timedelta(days=90)
            date_filter = {"work_day__date__gte": start}
        elif period == "year":
            start = date(today.year, 1, 1)
            date_filter = {"work_day__date__gte": start}
    
    orders = []
    products = []
    notes = []
    orders_more = False
    products_more = False
    notes_more = False

    tags_qs = OrderItem.objects.filter(
    tags__name__icontains=q,
    is_deleted=False,
    **date_filter
    ).select_related("work_day__employee__department", "product").distinct()

    tags_count = tags_qs.count()
    tags = list(tags_qs[:10])
    tags_more = tags_count > 10
    
    if q:
        # Поиск по номеру заказа
        order_qs = OrderItem.objects.filter(
        Q(order_number__icontains=q) | 
        Q(product__name__icontains=q) | 
        Q(product__code__icontains=q),
        is_deleted=False,
        **date_filter
        ).select_related("work_day__employee__department", "product").distinct()
        
        orders_count = order_qs.count()
        orders = list(order_qs[:10])
        orders_more = orders_count > 10
        
        # Поиск по изделию
        product_qs = Product.objects.filter(
            Q(name__icontains=q) | Q(code__icontains=q),
            is_deleted=False
        )
        products_count = product_qs.count()
        products = list(product_qs[:10])
        products_more = products_count > 10
        
        # Поиск по заметкам (FTS)
        notes_qs = OrderItem.objects.filter(
            notes_fts=SearchQuery(q, config='russian'),
            is_deleted=False,
            **date_filter
        ).select_related("work_day__employee__department", "product").distinct()
        
        notes_count = notes_qs.count()
        notes = list(notes_qs[:10])
        notes_more = notes_count > 10
    
    return render(request, "core/search.html", {
        "q": q, "period": period,
        "orders": orders, "orders_more": orders_more,
        "products": products, "products_more": products_more,
        "notes": notes, "notes_more": notes_more,
        "tags": tags, "tags_more": tags_more,
    })

def misc_modal(request, pk, day):
    emp = get_object_or_404(Employee, pk=pk)
    d = date.fromisoformat(day)
    wd = WorkDay.objects.filter(employee=emp, date=d).prefetch_related("order_items__product", "order_items__tags").first()
    items = [it for it in wd.order_items.all() if not it.is_deleted and not it.order_number] if wd else []
    return render(request, "core/_misc_modal.html", {
        "employee": emp, "d": d, "items": items,
    })