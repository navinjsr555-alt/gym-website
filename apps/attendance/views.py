from io import BytesIO

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.permissions import staff_required
from apps.members.models import Member

from .models import Attendance


def _lookup_member(identifier: str) -> tuple[Member | None, str]:
    raw = identifier.strip()
    if not raw:
        return None, Attendance.Method.MANUAL

    # Support QR payloads like "GYMERP:GYM-2026-0001"
    method = Attendance.Method.MEMBER_ID
    if raw.upper().startswith("GYMERP:"):
        raw = raw.split(":", 1)[1].strip()
        method = Attendance.Method.QR

    member = Member.objects.select_related("plan").filter(member_id__iexact=raw).first()
    if member:
        return member, method

    # Phone lookup (normalize spaces/dashes)
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) >= 7:
        member = (
            Member.objects.select_related("plan")
            .filter(Q(phone__icontains=raw) | Q(phone__endswith=digits[-10:]))
            .first()
        )
        if member:
            return member, Attendance.Method.PHONE

    return None, method


@staff_required
def checkin_desk_view(request):
    today = timezone.localdate()
    alert = None

    if request.method == "POST":
        identifier = request.POST.get("identifier", "")
        member, method = _lookup_member(identifier)
        if not member:
            messages.error(request, f"No member found matching '{identifier}'.")
        else:
            open_record = (
                Attendance.objects.filter(member=member, check_out_at__isnull=True, check_in_at__date=today)
                .order_by("-check_in_at")
                .first()
            )
            action = request.POST.get("action", "auto")
            if open_record and action in {"auto", "checkout"}:
                open_record.check_out_at = timezone.now()
                open_record.save(update_fields=["check_out_at"])
                messages.success(request, f"Checked OUT {member.full_name} ({member.member_id}).")
                alert = {
                    "kind": "checkout",
                    "member": member,
                    "record": open_record,
                }
            else:
                was_expired = member.status in {Member.Status.EXPIRED, Member.Status.SUSPENDED}
                record = Attendance.objects.create(
                    member=member,
                    method=method,
                    was_expired=was_expired,
                    recorded_by=request.user,
                )
                alert = {
                    "kind": "expired" if was_expired else "checkin",
                    "member": member,
                    "record": record,
                }
                if was_expired:
                    messages.warning(
                        request,
                        f"ALERT: {member.full_name} ({member.member_id}) membership is {member.status_label.upper()}!",
                    )
                else:
                    messages.success(request, f"Checked IN {member.full_name} ({member.member_id}).")

    logs = (
        Attendance.objects.select_related("member", "member__plan", "recorded_by")
        .filter(check_in_at__date=today)
        .order_by("-check_in_at")
    )
    date_filter = request.GET.get("date", "").strip()
    selected_date = today
    if date_filter:
        try:
            selected_date = timezone.datetime.strptime(date_filter, "%Y-%m-%d").date()
            logs = (
                Attendance.objects.select_related("member", "member__plan", "recorded_by")
                .filter(check_in_at__date=selected_date)
                .order_by("-check_in_at")
            )
        except ValueError:
            pass

    stats = {
        "total_today": logs.count(),
        "currently_in": logs.filter(check_out_at__isnull=True).count(),
        "expired_alerts": logs.filter(was_expired=True).count(),
    }

    return render(
        request,
        "attendance/desk.html",
        {
            "logs": logs[:100],
            "alert": alert,
            "stats": stats,
            "selected_date": selected_date,
            "today": today,
        },
    )


@staff_required
def checkout_view(request, pk):
    if request.method == "POST":
        record = get_object_or_404(Attendance, pk=pk)
        if not record.check_out_at:
            record.check_out_at = timezone.now()
            record.save(update_fields=["check_out_at"])
            messages.success(request, f"Checked out {record.member.full_name}.")
    return redirect("attendance:desk")


@login_required
def member_qr_image_view(request, member_id):
    member = get_object_or_404(Member, member_id=member_id)
    if not request.user.is_staff_role and member.user_id != request.user.id:
        return HttpResponse(status=403)

    img = qrcode.make(f"GYMERP:{member.member_id}")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return HttpResponse(buf.getvalue(), content_type="image/png")
