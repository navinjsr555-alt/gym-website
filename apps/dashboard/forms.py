from django import forms

from .models import GymSettings

INPUT_CLS = "block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
FILE_CLS = "block w-full text-sm text-slate-700 file:mr-3 file:rounded-lg file:border-0 file:bg-indigo-50 file:px-3 file:py-2 file:text-xs file:font-semibold file:text-indigo-700 hover:file:bg-indigo-100"


class GymSettingsForm(forms.ModelForm):
    class Meta:
        model = GymSettings
        fields = [
            "gym_name",
            "tagline",
            "phone",
            "email",
            "address",
            "upi_id",
            "upi_name",
            "upi_qr_image",
            "admission_fee",
        ]
        widgets = {
            "gym_name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "tagline": forms.TextInput(attrs={"class": INPUT_CLS}),
            "phone": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Gym contact number"}),
            "email": forms.EmailInput(attrs={"class": INPUT_CLS, "placeholder": "Contact email"}),
            "address": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 2, "placeholder": "Gym address"}),
            "upi_id": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "e.g. yourname@okicici"}),
            "upi_name": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Account / payee name"}),
            "upi_qr_image": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "admission_fee": forms.NumberInput(attrs={"class": INPUT_CLS, "step": "0.01", "min": "0"}),
        }
