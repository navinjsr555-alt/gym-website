from decimal import Decimal
from io import BytesIO
from urllib.parse import quote

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.permissions import admin_required, staff_required
from apps.dashboard.models import GymSettings
from apps.members.models import Member, MembershipPlan

from .forms import PaymentRecordForm, QRSubmissionForm
from .models import Payment
from .services import (
    approve_payment,
    compute_payment_amounts,
    get_default_admission_fee,
    record_verified_payment,
    reject_payment,
)


@staff_required
def payment_list_view(request):
    status_filter = request.GET.get("status", "").strip()
    method_filter = request.GET.get("method", "").strip()
    q = request.GET.get("q", "").strip()

    qs = Payment.objects.select_related("member", "plan", "verified_by")
    if status_filter in {c for c, _ in Payment.Status.choices}:
        qs = qs.filter(status=status_filter)
    if method_filter in {c for c, _ in Payment.Method.choices}:
        qs = qs.filter(method=method_filter)
    if q:
        qs = qs.filter(
            Q(receipt_number__icontains=q)
            | Q(utr_reference__icontains=q)
            | Q(member__member_id__icontains=q)
            | Q(member__full_name__icontains=q)
            | Q(member__phone__icontains=q)
        )

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    month_start = timezone.localdate().replace(day=1)
    summary = {
        "month_revenue": Payment.objects.filter(status=Payment.Status.APPROVED, paid_at__date__gte=month_start).aggregate(
            total=Sum("amount")
        )["total"]
        or 0,
        "pending_count": Payment.objects.filter(status=Payment.Status.PENDING).count(),
        "approved_count": Payment.objects.filter(status=Payment.Status.APPROVED).count(),
    }
    default_admission_fee = get_default_admission_fee()

    if request.method == "POST":
        form = PaymentRecordForm(request.POST, request.FILES)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                plan_amt, adm_fee, expected_total = compute_payment_amounts(
                    plan=cd["plan"],
                    payment_type=cd["payment_type"],
                    custom_amount=cd.get("amount"),
                    custom_admission_fee=(
                        cd.get("admission_fee")
                        if cd["payment_type"] == Payment.PaymentType.NEW
                        and cd.get("admission_fee") is not None
                        and request.user.is_admin_role
                        else None
                    ),
                )
                submitted_amount = cd.get("amount") if cd.get("amount") is not None else expected_total
                if cd["method"] == Payment.Method.UPI_QR and not request.user.is_admin_role:
                    payment = form.save(commit=False)
                    payment.plan_amount = plan_amt
                    payment.admission_fee = adm_fee
                    payment.amount = submitted_amount
                    payment.status = Payment.Status.PENDING
                    payment.save()
                    messages.success(
                        request,
                        f"UPI payment {payment.receipt_number} (₹{submitted_amount:.2f}) saved as Pending Verification. Membership is NOT auto-activated and stays unchanged until Admin approval.",
                    )
                else:
                    payment = record_verified_payment(
                        member=cd["member"],
                        plan=cd["plan"],
                        amount=submitted_amount,
                        admission_fee=adm_fee,
                        method=cd["method"],
                        payment_type=cd["payment_type"],
                        reviewer=request.user,
                        utr_reference=cd.get("utr_reference", ""),
                        notes=cd.get("notes", ""),
                        screenshot=cd.get("screenshot"),
                        requested_start_date=cd.get("requested_start_date"),
                    )
                    messages.success(
                        request,
                        f"Payment {payment.receipt_number} approved (Total: ₹{payment.amount:.2f}). Membership extended to {payment.applied_expiry_date}.",
                    )
                return redirect("billing:list")
            except (ValidationError, IntegrityError) as exc:
                messages.error(request, f"Could not save payment: {exc}")
    else:
        initial = {"payment_type": Payment.PaymentType.RENEWAL, "admission_fee": Decimal("0.00")}
        member_id = request.GET.get("member")
        req_type = request.GET.get("type", "").upper()
        if req_type in {Payment.PaymentType.NEW, Payment.PaymentType.RENEWAL}:
            initial["payment_type"] = req_type
        if member_id and member_id.isdigit():
            m = Member.objects.filter(pk=int(member_id)).first()
            if m:
                initial["member"] = m
                if m.plan:
                    initial["plan"] = m.plan
                    _, adm, total = compute_payment_amounts(
                        plan=m.plan, payment_type=initial["payment_type"]
                    )
                    initial["admission_fee"] = adm
                    initial["amount"] = total
        form = PaymentRecordForm(initial=initial)

    return render(
        request,
        "billing/payment_list.html",
        {
            "page_obj": page_obj,
            "payments": page_obj.object_list,
            "form": form,
            "summary": summary,
            "plans": MembershipPlan.objects.filter(is_active=True),
            "default_admission_fee": default_admission_fee,
            "status_filter": status_filter,
            "method_filter": method_filter,
            "q": q,
        },
    )


@admin_required
def approval_queue_view(request):
    pending = (
        Payment.objects.filter(status=Payment.Status.PENDING)
        .select_related("member", "plan")
        .order_by("created_at")
    )
    recently_reviewed = (
        Payment.objects.exclude(status=Payment.Status.PENDING)
        .select_related("member", "plan", "verified_by")
        .order_by("-verified_at")[:15]
    )
    return render(
        request,
        "billing/approval_queue.html",
        {"pending_payments": pending, "recently_reviewed": recently_reviewed},
    )


@admin_required
def approve_payment_view(request, pk):
    if request.method == "POST":
        try:
            payment = approve_payment(pk, reviewer=request.user)
            days = payment.plan.duration_days if payment.plan else 0
            expiry_msg = f" Membership active/extended (+{days} days) until {payment.applied_expiry_date}." if payment.applied_expiry_date else ""
            verified_time = timezone.localtime(payment.verified_at).strftime("%d %b %Y, %I:%M %p") if payment.verified_at else ""
            messages.success(
                request,
                f"Approved {payment.receipt_number}.{expiry_msg} Logged: verified by {request.user.username} at {verified_time}.",
            )
        except (ValidationError, Payment.DoesNotExist) as exc:
            messages.error(request, str(exc))
    return redirect("billing:approval_queue")


@admin_required
def reject_payment_view(request, pk):
    if request.method == "POST":
        reason = request.POST.get("reason", "Payment reference could not be verified")
        try:
            payment = reject_payment(pk, reviewer=request.user, reason=reason)
            messages.warning(request, f"Rejected {payment.receipt_number}.")
        except (ValidationError, Payment.DoesNotExist) as exc:
            messages.error(request, str(exc))
    return redirect("billing:approval_queue")


@login_required
def receipt_view(request, pk):
    payment = get_object_or_404(Payment.objects.select_related("member", "plan", "verified_by"), pk=pk)
    if not request.user.is_staff_role and payment.member.user_id != request.user.id:
        messages.error(request, "You do not have permission to view this receipt.")
        return redirect("dashboard:home")
    return render(request, "billing/receipt.html", {"payment": payment})


@login_required
def member_renew_view(request):
    member = getattr(request.user, "member_profile", None)
    if not member and not request.user.is_staff_role:
        messages.error(request, "No member profile is linked to your account. Contact reception.")
        return redirect("dashboard:home")
    if not member:
        return redirect("billing:list")

    plans = MembershipPlan.objects.filter(is_active=True)
    # Determine whether this is a brand-new admission or a renewal:
    # Existing members with any prior approved payment pay ONLY the plan fee.
    has_prior_paid = Payment.objects.filter(
        member=member, status=Payment.Status.APPROVED
    ).exists()
    is_new_admission = not has_prior_paid and member.expiry_date is None
    payment_type = Payment.PaymentType.NEW if is_new_admission else Payment.PaymentType.RENEWAL
    admission_fee = get_default_admission_fee() if is_new_admission else Decimal("0.00")

    if request.method == "POST":
        form = QRSubmissionForm(request.POST, request.FILES)
        if form.is_valid():
            plan = form.cleaned_data["plan"]
            plan_amt, adm_fee, expected_total = compute_payment_amounts(
                plan=plan, payment_type=payment_type
            )
            submitted_amount = form.cleaned_data["amount"]
            payment = form.save(commit=False)
            payment.member = member
            payment.method = Payment.Method.UPI_QR
            payment.payment_type = payment_type
            payment.plan_amount = plan_amt
            payment.admission_fee = adm_fee
            payment.amount = submitted_amount
            payment.status = Payment.Status.PENDING
            try:
                payment.save()
                diff_note = (
                    f" (expected ₹{expected_total:.2f})"
                    if submitted_amount != expected_total
                    else ""
                )
                messages.success(
                    request,
                    f"Request {payment.receipt_number} (₹{submitted_amount:.2f}{diff_note}) submitted — status is Pending Verification. Your membership is NOT auto-activated and will remain unchanged until an {GymSettings.get_solo().gym_name} admin approves UTR {payment.utr_reference}.",
                )
                return redirect("billing:renew")
            except IntegrityError:
                messages.error(request, "This UTR reference has already been submitted.")
    else:
        initial = {}
        if member.plan:
            initial["plan"] = member.plan
            _, _, expected_total = compute_payment_amounts(
                plan=member.plan, payment_type=payment_type
            )
            initial["amount"] = expected_total
        form = QRSubmissionForm(initial=initial)

    my_payments = Payment.objects.filter(member=member).select_related("plan", "verified_by")[:15]
    pending_payment = next((p for p in my_payments if p.status == Payment.Status.PENDING), None)
    return render(
        request,
        "billing/member_renew.html",
        {
            "member": member,
            "plans": plans,
            "form": form,
            "my_payments": my_payments,
            "pending_payment": pending_payment,
            "is_new_admission": is_new_admission,
            "admission_fee": admission_fee,
        },
    )


@login_required
def upi_qr_image_view(request):
    """Generate a dynamic UPI QR only when a real UPI ID is configured; never serve a demo QR."""
    cfg = GymSettings.get_solo()
    if not cfg.upi_id:
        return HttpResponse("UPI payment QR is not configured yet.", status=404)

    amount = request.GET.get("amount", "").strip()
    note = request.GET.get("note", f"{cfg.gym_name} Payment").strip()
    upi_uri = (
        f"upi://pay?pa={quote(cfg.upi_id)}"
        f"&pn={quote(cfg.upi_name or cfg.gym_name)}"
        f"&tn={quote(note)}&cu=INR"
    )
    if amount:
        try:
            amt_val = float(amount)
            if amt_val > 0:
                upi_uri += f"&am={amt_val:.2f}"
        except ValueError:
            pass
    img = qrcode.make(upi_uri)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return HttpResponse(buf.getvalue(), content_type="image/png")
