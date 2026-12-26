from django import forms
from django.utils import timezone

from .models import Member, MembershipPlan

INPUT_CLS = "block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
CHECK_CLS = "h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"


class MemberForm(forms.ModelForm):
    portal_password = forms.CharField(
        required=False,
        label="Initial Portal Password (optional)",
        help_text="Leave blank to auto-generate a secure temporary password shown once after saving.",
        widget=forms.PasswordInput(
            attrs={
                "class": INPUT_CLS,
                "placeholder": "Leave blank to auto-generate secure password",
                "autocomplete": "new-password",
            }
        ),
    )

    class Meta:
        model = Member
        fields = [
            "full_name",
            "phone",
            "email",
            "date_of_birth",
            "gender",
            "address",
            "emergency_contact_name",
            "emergency_contact_phone",
            "join_date",
            "plan",
            "start_date",
            "expiry_date",
            "is_suspended",
            "notes",
        ]
        widgets = {
            "full_name": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Full Name"}),
            "phone": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "10-digit mobile number"}),
            "email": forms.EmailInput(attrs={"class": INPUT_CLS, "placeholder": "member@example.com"}),
            "date_of_birth": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "gender": forms.Select(attrs={"class": INPUT_CLS}),
            "address": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 2}),
            "emergency_contact_name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "emergency_contact_phone": forms.TextInput(attrs={"class": INPUT_CLS}),
            "join_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "plan": forms.Select(attrs={"class": INPUT_CLS}),
            "start_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "expiry_date": forms.DateInput(attrs={"class": INPUT_CLS, "type": "date"}),
            "is_suspended": forms.CheckboxInput(attrs={"class": CHECK_CLS}),
            "notes": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plan"].queryset = MembershipPlan.objects.filter(is_active=True)
        if not self.instance.pk:
            today = timezone.localdate()
            self.fields["join_date"].initial = today
            self.fields["start_date"].initial = today
        else:
            # Never overwrite an existing member's password via the profile edit form
            self.fields.pop("portal_password", None)

    def clean_portal_password(self):
        pw = (self.cleaned_data.get("portal_password") or "").strip()
        if pw and len(pw) < 8:
            raise forms.ValidationError("Initial portal password must be at least 8 characters (or leave blank to auto-generate).")
        return pw


class MembershipPlanForm(forms.ModelForm):
    class Meta:
        model = MembershipPlan
        fields = ["name", "duration_days", "price", "description", "display_order", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "e.g. Quarterly Pro"}),
            "duration_days": forms.NumberInput(attrs={"class": INPUT_CLS, "min": 1}),
            "price": forms.NumberInput(attrs={"class": INPUT_CLS, "step": "0.01", "min": 0}),
            "description": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 2}),
            "display_order": forms.NumberInput(attrs={"class": INPUT_CLS, "min": 0}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECK_CLS}),
        }
