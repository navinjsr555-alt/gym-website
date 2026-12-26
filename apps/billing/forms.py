from decimal import Decimal

from django import forms

from apps.members.models import MembershipPlan

from .models import Payment

INPUT_CLS = "block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
FILE_CLS = "block w-full text-sm text-slate-700 file:mr-3 file:rounded-lg file:border-0 file:bg-indigo-50 file:px-3 file:py-2 file:text-xs file:font-semibold file:text-indigo-700 hover:file:bg-indigo-100"


class PaymentRecordForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = [
            "member",
            "payment_type",
            "plan",
            "admission_fee",
            "amount",
            "method",
            "utr_reference",
            "screenshot",
            "requested_start_date",
            "notes",
        ]
        widgets = {
            "member": forms.Select(attrs={"class": INPUT_CLS}),
            "payment_type": forms.Select(attrs={"class": INPUT_CLS, "id": "id_payment_type"}),
            "plan": forms.Select(attrs={"class": INPUT_CLS, "id": "id_plan"}),
            "admission_fee": forms.NumberInput(attrs={"class": INPUT_CLS, "step": "0.01", "min": "0", "id": "id_admission_fee"}),
            "amount": forms.NumberInput(attrs={"class": INPUT_CLS, "step": "0.01", "min": "0.01", "id": "id_amount"}),
            "method": forms.Select(attrs={"class": INPUT_CLS}),
            "utr_reference": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "e.g. 432198765432"}),
            "screenshot": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "requested_start_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 2}),
        }
        help_texts = {
            "admission_fee": "Auto-applied for New Admissions only (₹0 for Renewals).",
            "amount": "Auto-fills Plan (+ Admission Fee for New). Editable for partial or test amounts (e.g. ₹1).",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plan"].queryset = MembershipPlan.objects.filter(is_active=True)
        self.fields["admission_fee"].required = False


class QRSubmissionForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["plan", "amount", "utr_reference", "screenshot", "notes"]
        widgets = {
            "plan": forms.Select(attrs={"class": INPUT_CLS, "id": "id_qr_plan"}),
            "amount": forms.NumberInput(attrs={"class": INPUT_CLS, "step": "0.01", "min": "0.01", "id": "id_qr_amount", "placeholder": "e.g. 1000.00"}),
            "utr_reference": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "12-digit UPI / UTR transaction reference", "required": True}),
            "screenshot": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 2, "placeholder": "Optional note for Akash Fitness reception"}),
        }
        labels = {
            "amount": "Amount Paid (₹)",
        }
        help_texts = {
            "amount": "Defaults to plan total (₹1,000 renewal / ₹2,000 new admission). Edit if submitting a partial or test amount (e.g. ₹1).",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plan"].queryset = MembershipPlan.objects.filter(is_active=True)
        self.fields["plan"].required = True
        self.fields["amount"].required = True
        self.fields["utr_reference"].required = True

    def clean_amount(self):
        val = self.cleaned_data.get("amount")
        if val is None or val <= Decimal("0"):
            raise forms.ValidationError("Please enter a valid payment amount greater than ₹0.")
        return val

    def clean_utr_reference(self):
        val = (self.cleaned_data.get("utr_reference") or "").strip().upper()
        if not val:
            raise forms.ValidationError("Please enter the UPI / UTR transaction reference.")
        if Payment.objects.filter(utr_reference=val).exclude(status=Payment.Status.REJECTED).exists():
            raise forms.ValidationError("This UTR reference has already been submitted.")
        return val
