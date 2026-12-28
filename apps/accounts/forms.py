from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User

INPUT_CLS = "block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"


class StyledLoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Username, Email, or Member ID",
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLS,
                "placeholder": "Username, email, or GYM-2026-0001",
                "autofocus": True,
                "autocomplete": "username",
                "autocapitalize": "none",
                "spellcheck": "false",
            }
        ),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": INPUT_CLS, "placeholder": "••••••••"})
    )

    def clean_username(self):
        return self.cleaned_data["username"].strip()


class StaffCreateForm(UserCreationForm):
    role = forms.ChoiceField(
        choices=[(User.Role.STAFF, "Reception / Staff"), (User.Role.ADMIN, "Admin / Owner")],
        widget=forms.Select(attrs={"class": INPUT_CLS}),
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone", "role")
        widgets = {
            "username": forms.TextInput(attrs={"class": INPUT_CLS}),
            "first_name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "last_name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "email": forms.EmailInput(attrs={"class": INPUT_CLS}),
            "phone": forms.TextInput(attrs={"class": INPUT_CLS}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].widget.attrs.update({"class": INPUT_CLS})
        self.fields["password2"].widget.attrs.update({"class": INPUT_CLS})


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")
        widgets = {
            "first_name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "last_name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "email": forms.EmailInput(attrs={"class": INPUT_CLS}),
            "phone": forms.TextInput(attrs={"class": INPUT_CLS}),
        }
