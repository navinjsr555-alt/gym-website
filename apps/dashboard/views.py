import csv
import hmac
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Sum
from django.db import transaction
from django.db.utils import OperationalError, ProgrammingError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import admin_required
from apps.attendance.models import Attendance
from apps.billing.models import Payment
from apps.members.models import Member
from apps.store.models import Order, Product, ProductVariant

from .forms import (
    GymEquipmentForm,
    GymGalleryPhotoForm,
    GymProfileForm,
    GymSettingsForm,
    GymTrainerForm,
    GymTrainingVideoForm,
)
from .models import GymEquipment, GymGalleryPhoto, GymProfile, GymSettings, GymTrainer, GymTrainingVideo

WEBSITE_CONTENT_TYPES = {
    "gallery": (GymGalleryPhoto, GymGalleryPhotoForm),
    "equipment": (GymEquipment, GymEquipmentForm),
    "trainer": (GymTrainer, GymTrainerForm),
    "video": (GymTrainingVideo, GymTrainingVideoForm),
}
logger = logging.getLogger(__name__)


def _uploaded_files(instance):
    files = []
    for field in instance._meta.get_fields():
        if getattr(field, "upload_to", None) is None:
            continue
        file_field = getattr(instance, field.name, None)
        if file_field and getattr(file_field, "name", ""):
            files.append((field.name, file_field.storage, file_field.name))
    return files


def _cleanup_replaced_files(old_files, instance):
    new_names = {
        field.name: getattr(instance, field.name).name
        for field in instance._meta.get_fields()
        if getattr(field, "upload_to", None) is not None
    }
    for field_name, storage, old_name in old_files:
        if old_name and new_names.get(field_name) != old_name:
            transaction.on_commit(lambda storage=storage, old_name=old_name: _delete_uploaded_file(storage, old_name))


def _delete_uploaded_file(storage, name):
    try:
        storage.delete(name)
    except OSError:
        logger.warning("Could not delete replaced website media object from storage.")


def _automation_authorized(request) -> bool:
    if request.user.is_authenticated and request.user.is_admin_role:
        return True
    expected = getattr(settings, "AUTOMATION_API_KEY", "")
    if not expected:
        return False
    provided = request.headers.get("X-API-Key", "")
    return bool(provided) and hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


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
    try:
        cfg = GymSettings.get_solo()
    except (OperationalError, ProgrammingError):
        logger.exception("Gym settings are unavailable; verify dashboard migrations were applied.")
        return HttpResponse(
            "Gym & QR settings are temporarily unavailable. Please verify database migrations.",
            status=503,
        )
    if request.method == "POST":
        form = GymSettingsForm(request.POST, request.FILES, instance=cfg)
        if form.is_valid():
            form.save()
            messages.success(request, "Gym branding, UPI QR, and fee settings saved.")
            return redirect("dashboard:settings")
    else:
        form = GymSettingsForm(instance=cfg)
    return render(request, "dashboard/settings.html", {"form": form, "cfg": cfg})


@admin_required
def website_content_view(request):
    profile = GymProfile.get_solo()
    profile_form = GymProfileForm(instance=profile)
    collection_forms = {
        "gallery": GymGalleryPhotoForm(),
        "equipment": GymEquipmentForm(),
        "trainer": GymTrainerForm(),
        "video": GymTrainingVideoForm(),
    }

    if request.method == "POST":
        content_type = request.POST.get("content_type", "")
        if content_type == "profile":
            form = GymProfileForm(request.POST, request.FILES, instance=profile)
            if form.is_valid():
                old_files = _uploaded_files(profile)
                profile = form.save()
                _cleanup_replaced_files(old_files, profile)
                messages.success(request, "Website profile saved.")
                return redirect("dashboard:website_content")
            profile_form = form
        elif content_type in WEBSITE_CONTENT_TYPES:
            model, form_class = WEBSITE_CONTENT_TYPES[content_type]
            form = form_class(request.POST, request.FILES)
            if form.is_valid():
                form.save()
                messages.success(request, f"{model._meta.verbose_name.title()} added.")
                return redirect("dashboard:website_content")
            collection_forms[content_type] = form

    return render(
        request,
        "dashboard/website_content.html",
        {
            "profile": profile,
            "profile_form": profile_form,
            "gallery_form": collection_forms["gallery"],
            "equipment_form": collection_forms["equipment"],
            "trainer_form": collection_forms["trainer"],
            "video_form": collection_forms["video"],
            "gallery_photos": GymGalleryPhoto.objects.all(),
            "equipment_items": GymEquipment.objects.all(),
            "trainers": GymTrainer.objects.all(),
            "training_videos": GymTrainingVideo.objects.all(),
        },
    )


@admin_required
def website_content_edit_view(request, content_type, pk):
    if content_type not in WEBSITE_CONTENT_TYPES:
        return redirect("dashboard:website_content")
    model, form_class = WEBSITE_CONTENT_TYPES[content_type]
    item = get_object_or_404(model, pk=pk)
    form = form_class(request.POST or None, request.FILES or None, instance=item)
    if request.method == "POST" and form.is_valid():
        old_files = _uploaded_files(item)
        item = form.save()
        _cleanup_replaced_files(old_files, item)
        messages.success(request, f"{model._meta.verbose_name.title()} updated.")
        return redirect("dashboard:website_content")
    return render(
        request,
        "dashboard/website_content_edit.html",
        {"content_type": content_type, "item": item, "form": form},
    )


@admin_required
@require_POST
def website_content_delete_view(request, content_type, pk):
    if content_type not in WEBSITE_CONTENT_TYPES:
        return redirect("dashboard:website_content")
    model, _ = WEBSITE_CONTENT_TYPES[content_type]
    item = get_object_or_404(model, pk=pk)
    old_files = _uploaded_files(item)
    item.delete()
    for _, storage, old_name in old_files:
        transaction.on_commit(lambda storage=storage, old_name=old_name: _delete_uploaded_file(storage, old_name))
    messages.success(request, f"{model._meta.verbose_name.title()} deleted.")
    return redirect("dashboard:website_content")


@admin_required
@require_POST
def website_content_reorder_view(request, content_type, pk):
    if content_type not in WEBSITE_CONTENT_TYPES:
        return redirect("dashboard:website_content")
    model, _ = WEBSITE_CONTENT_TYPES[content_type]
    items = list(model.objects.order_by("sort_order", "pk"))
    current_index = next((index for index, item in enumerate(items) if item.pk == pk), None)
    direction = request.POST.get("direction")
    if current_index is None or direction not in {"up", "down"}:
        return redirect("dashboard:website_content")
    target_index = current_index - 1 if direction == "up" else current_index + 1
    if not 0 <= target_index < len(items):
        return redirect("dashboard:website_content")

    items[current_index], items[target_index] = items[target_index], items[current_index]
    with transaction.atomic():
        for order, item in enumerate(items, start=1):
            model.objects.filter(pk=item.pk).update(sort_order=order * 10)
    return redirect("dashboard:website_content")
