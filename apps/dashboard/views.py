import csv
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.permissions import admin_required
from apps.attendance.models import Attendance
from apps.billing.models import Payment
from apps.members.models import Member
from apps.store.models import Order, Product, ProductVariant

from .forms import GymSettingsForm
from .models import GymSettings


def _automation_authorized(request) -> bool:
    if request.user.is_authenticated and request.user.is_admin_role:
        return True
    expected = getattr(settings, "AUTOMATION_API_KEY", "")
    if not expected:
        return False
    provided = request.headers.get("X-API-Key") or request.GET.get("api_key", "")
    return provided == expected


def _compute_kpis():
    today = timezone.localdate()
    month_start = today.replace(day=1)
    soon_cutoff = today + timedelta(days=getattr(settings, "EXPIRING_SOON_DAYS", 7))

    active_members = Member.objects.active(today=today).count()
    expiring_soon_count = Member.objects.filter(
        is_suspended=False, expiry_date__gte=today, expiry_date__lte=soon_cutoff
    ).count()
    expired_count = Member.objects.expired(today=today).count()
    month_membership_rev = (
        Payment.objects.filter(status=Payment.Status.APPROVED, paid_at__date__gte=month_start).aggregate(
            total=Sum("amount")
        )["total"]
        or 0
    )
    month_store_rev = (
        Order.objects.exclude(status=Order.Status.CANCELLED)
        .filter(created_at__date__gte=month_start)
        .aggregate(total=Sum("total_amount"))["total"]
        or 0
    )
    pending_qr_approvals = Payment.objects.filter(status=Payment.Status.PENDING).count()
    pending_orders = Order.objects.filter(status=Order.Status.PENDING).count()

    low_simple = Product.objects.filter(
        is_active=True, variants__isnull=True, stock_quantity__lte=F("low_stock_threshold")
    ).count()
    low_variant_products = (
        ProductVariant.objects.filter(
            is_active=True, product__is_active=True, stock_quantity__lte=F("low_stock_threshold")
        )
        .values("product_id")
        .distinct()
        .count()
    )
    today_checkins = Attendance.objects.filter(check_in_at__date=today).count()

    return {
        "active_members": active_members,
        "expiring_soon": expiring_soon_count,
        "expired_members": expired_count,
        "monthly_revenue": month_membership_rev + month_store_rev,
        "monthly_membership_revenue": month_membership_rev,
        "monthly_store_revenue": month_store_rev,
        "pending_qr_approvals": pending_qr_approvals,
        "pending_orders": pending_orders,
        "low_stock_items": low_simple + low_variant_products,
        "today_checkins": today_checkins,
    }


@login_required
def home_view(request):
    today = timezone.localdate()
    if not request.user.is_staff_role:
        member = getattr(request.user, "member_profile", None)
        recent_attendance = Attendance.objects.filter(member=member)[:8] if member else []
        recent_payments = Payment.objects.filter(member=member).select_related("plan", "verified_by")[:5] if member else []
        pending_payment = (
            Payment.objects.filter(member=member, status=Payment.Status.PENDING)
            .select_related("plan")
            .order_by("-created_at")
            .first()
            if member
            else None
        )
        recent_orders = Order.objects.filter(user=request.user).prefetch_related("items")[:5]
        return render(
            request,
            "dashboard/member_home.html",
            {
                "member": member,
                "recent_attendance": recent_attendance,
                "recent_payments": recent_payments,
                "pending_payment": pending_payment,
                "recent_orders": recent_orders,
            },
        )

    kpis = _compute_kpis()
    expiring_members = (
        Member.objects.expiring_soon(today=today)
        .select_related("plan")
        .with_status(today=today)
        .order_by("expiry_date")[:8]
    )
    pending_payments = (
        Payment.objects.filter(status=Payment.Status.PENDING)
        .select_related("member", "plan")
        .order_by("created_at")[:6]
    )
    low_stock_products = [
        p
        for p in Product.objects.filter(is_active=True).select_related("category").prefetch_related("variants")
        if p.is_low_stock
    ][:6]
    recent_checkins = Attendance.objects.select_related("member", "member__plan")[:8]

    return render(
        request,
        "dashboard/home.html",
        {
            "kpis": kpis,
            "expiring_members": expiring_members,
            "pending_payments": pending_payments,
            "low_stock_products": low_stock_products,
            "recent_checkins": recent_checkins,
        },
    )


def api_daily_summary_view(request):
    """Optional JSON webhook/automation endpoint (e.g. for n8n daily summary pulls)."""
    if not _automation_authorized(request):
        return JsonResponse({"error": "Unauthorized"}, status=401)
    kpis = _compute_kpis()
    today = timezone.localdate()
    return JsonResponse(
        {
            "date": today.isoformat(),
            "gym_name": settings.GYM_NAME,
            "active_members": kpis["active_members"],
            "expiring_soon": kpis["expiring_soon"],
            "expired_members": kpis["expired_members"],
            "monthly_revenue": str(kpis["monthly_revenue"]),
            "monthly_membership_revenue": str(kpis["monthly_membership_revenue"]),
            "monthly_store_revenue": str(kpis["monthly_store_revenue"]),
            "pending_qr_approvals": kpis["pending_qr_approvals"],
            "pending_orders": kpis["pending_orders"],
            "low_stock_items": kpis["low_stock_items"],
            "today_checkins": kpis["today_checkins"],
        }
    )


def api_expiring_members_view(request):
    """Optional JSON endpoint listing members expiring within N days."""
    if not _automation_authorized(request):
        return JsonResponse({"error": "Unauthorized"}, status=401)
    try:
        days = max(1, min(60, int(request.GET.get("days", settings.EXPIRING_SOON_DAYS))))
    except ValueError:
        days = settings.EXPIRING_SOON_DAYS
    today = timezone.localdate()
    members = Member.objects.expiring_soon(today=today, days=days).select_related("plan")
    data = [
        {
            "member_id": m.member_id,
            "full_name": m.full_name,
            "phone": m.phone,
            "email": m.email,
            "plan": m.plan.name if m.plan else None,
            "expiry_date": m.expiry_date.isoformat() if m.expiry_date else None,
            "days_remaining": m.days_remaining,
        }
        for m in members
    ]
    return JsonResponse({"date": today.isoformat(), "days": days, "count": len(data), "members": data})


@admin_required
def export_daily_report_csv_view(request):
    today = timezone.localdate()
    kpis = _compute_kpis()
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="daily_summary_{today:%Y%m%d}.csv"'
    writer = csv.writer(response)
    writer.writerow(["Metric", "Value", "Date"])
    for key, val in kpis.items():
        writer.writerow([key.replace("_", " ").title(), val, today.isoformat()])
    return response


@admin_required
def gym_settings_view(request):
    cfg = GymSettings.get_solo()
    if request.method == "POST":
        form = GymSettingsForm(request.POST, request.FILES, instance=cfg)
        if form.is_valid():
            form.save()
            messages.success(request, "Gym branding, UPI QR, and fee settings saved.")
            return redirect("dashboard:settings")
    else:
        form = GymSettingsForm(instance=cfg)
    return render(request, "dashboard/settings.html", {"form": form, "cfg": cfg})
