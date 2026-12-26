import csv
from datetime import timedelta
from io import BytesIO

import openpyxl
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.permissions import admin_required, staff_required
from apps.attendance.models import Attendance
from apps.billing.models import Payment

from .forms import MemberForm, MembershipPlanForm
from .models import Member, MembershipPlan


def _filtered_members_queryset(request):
    today = timezone.localdate()
    qs = Member.objects.select_related("plan", "user").with_status(today=today)

    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(member_id__icontains=q)
            | Q(full_name__icontains=q)
            | Q(phone__icontains=q)
            | Q(email__icontains=q)
        )

    status_filter = request.GET.get("status", "").strip()
    if status_filter in {c for c, _ in Member.Status.choices}:
        qs = qs.filter(computed_status=status_filter)

    plan_filter = request.GET.get("plan", "").strip()
    if plan_filter.isdigit():
        qs = qs.filter(plan_id=int(plan_filter))

    return qs, q, status_filter, plan_filter


@staff_required
def member_list_view(request):
    qs, q, status_filter, plan_filter = _filtered_members_queryset(request)
    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    counts = {
        "total": Member.objects.count(),
        "active": Member.objects.active().count(),
        "expiring_soon": Member.objects.expiring_soon().count(),
        "expired": Member.objects.expired().count(),
        "suspended": Member.objects.filter(is_suspended=True).count(),
    }

    return render(
        request,
        "members/member_list.html",
        {
            "page_obj": page_obj,
            "members": page_obj.object_list,
            "plans": MembershipPlan.objects.filter(is_active=True),
            "q": q,
            "status_filter": status_filter,
            "plan_filter": plan_filter,
            "counts": counts,
        },
    )


@staff_required
def member_create_view(request):
    if request.method == "POST":
        form = MemberForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                member = form.save(commit=False)
                if member.plan and member.start_date and not member.expiry_date:
                    member.expiry_date = member.start_date + timedelta(days=member.plan.duration_days)
                member.save()

                if form.cleaned_data.get("create_portal_login"):
                    username = member.member_id.lower().replace("-", "")
                    raw_pw = form.cleaned_data.get("portal_password") or member.phone.replace(" ", "")
                    user = User.objects.create_user(
                        username=username,
                        email=member.email or "",
                        password=raw_pw,
                        first_name=member.full_name.split()[0][:150],
                        last_name=" ".join(member.full_name.split()[1:])[:150],
                        phone=member.phone,
                        role=User.Role.MEMBER,
                    )
                    member.user = user
                    member.save(update_fields=["user"])
                    messages.info(request, f"Portal login created: username '{username}'.")

            messages.success(request, f"Member {member.member_id} ({member.full_name}) added successfully.")
            return redirect("members:detail", pk=member.pk)
    else:
        form = MemberForm()
    return render(request, "members/member_form.html", {"form": form, "title": "Add New Member"})


@staff_required
def member_detail_view(request, pk):
    member = get_object_or_404(Member.objects.select_related("plan", "user").with_status(), pk=pk)
    recent_payments = Payment.objects.filter(member=member).select_related("plan", "verified_by")[:12]
    recent_attendance = Attendance.objects.filter(member=member).select_related("recorded_by")[:15]
    plans = MembershipPlan.objects.filter(is_active=True)
    return render(
        request,
        "members/member_detail.html",
        {
            "member": member,
            "recent_payments": recent_payments,
            "recent_attendance": recent_attendance,
            "plans": plans,
        },
    )


@staff_required
def member_edit_view(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if request.method == "POST":
        form = MemberForm(request.POST, instance=member)
        if form.is_valid():
            member = form.save()
            messages.success(request, f"Updated member {member.member_id}.")
            return redirect("members:detail", pk=member.pk)
    else:
        form = MemberForm(instance=member)
    return render(
        request,
        "members/member_form.html",
        {"form": form, "member": member, "title": f"Edit Member {member.member_id}"},
    )


@staff_required
def member_toggle_suspend_view(request, pk):
    if request.method == "POST":
        member = get_object_or_404(Member, pk=pk)
        member.is_suspended = not member.is_suspended
        member.save(update_fields=["is_suspended", "updated_at"])
        label = "suspended" if member.is_suspended else "reactivated"
        messages.success(request, f"Member {member.member_id} has been {label}.")
    return redirect("members:detail", pk=pk)


@staff_required
def member_export_csv_view(request):
    qs, _, _, _ = _filtered_members_queryset(request)
    response = HttpResponse(content_type="text/csv")
    today = timezone.localdate()
    response["Content-Disposition"] = f'attachment; filename="members_{today:%Y%m%d}.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "Member ID",
            "Full Name",
            "Phone",
            "Email",
            "Plan",
            "Join Date",
            "Start Date",
            "Expiry Date",
            "Status",
            "Emergency Contact",
            "Emergency Phone",
        ]
    )
    for m in qs.iterator(chunk_size=200):
        writer.writerow(
            [
                m.member_id,
                m.full_name,
                m.phone,
                m.email,
                m.plan.name if m.plan else "",
                m.join_date.isoformat() if m.join_date else "",
                m.start_date.isoformat() if m.start_date else "",
                m.expiry_date.isoformat() if m.expiry_date else "",
                m.computed_status,
                m.emergency_contact_name,
                m.emergency_contact_phone,
            ]
        )
    return response


@staff_required
def member_export_xlsx_view(request):
    qs, _, _, _ = _filtered_members_queryset(request)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Members"
    headers = [
        "Member ID",
        "Full Name",
        "Phone",
        "Email",
        "Plan",
        "Join Date",
        "Start Date",
        "Expiry Date",
        "Status",
        "Emergency Contact",
        "Emergency Phone",
    ]
    ws.append(headers)
    for m in qs.iterator(chunk_size=200):
        ws.append(
            [
                m.member_id,
                m.full_name,
                m.phone,
                m.email,
                m.plan.name if m.plan else "",
                m.join_date.isoformat() if m.join_date else "",
                m.start_date.isoformat() if m.start_date else "",
                m.expiry_date.isoformat() if m.expiry_date else "",
                m.computed_status,
                m.emergency_contact_name,
                m.emergency_contact_phone,
            ]
        )
    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 3, 35)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    today = timezone.localdate()
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="members_{today:%Y%m%d}.xlsx"'
    return response


@admin_required
def plan_list_view(request):
    plans = MembershipPlan.objects.all()
    if request.method == "POST":
        form = MembershipPlanForm(request.POST)
        if form.is_valid():
            plan = form.save()
            messages.success(request, f"Plan '{plan.name}' saved.")
            return redirect("members:plans")
    else:
        form = MembershipPlanForm()
    return render(request, "members/plan_list.html", {"plans": plans, "form": form})
