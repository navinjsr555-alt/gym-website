from django import forms

from .models import GymEquipment, GymGalleryPhoto, GymProfile, GymSettings, GymTrainer, GymTrainingVideo

INPUT_CLS = "block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
CHECK_CLS = "h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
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


class GymProfileForm(forms.ModelForm):
    class Meta:
        model = GymProfile
        fields = [
            "gym_name",
            "tagline",
            "headline",
            "intro_text",
            "hero_image",
            "owner_name",
            "owner_title",
            "owner_bio",
            "owner_photo",
            "contact_phone",
            "contact_email",
            "contact_address",
        ]
        widgets = {
            "gym_name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "tagline": forms.TextInput(attrs={"class": INPUT_CLS}),
            "headline": forms.TextInput(attrs={"class": INPUT_CLS}),
            "intro_text": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 4}),
            "hero_image": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "owner_name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "owner_title": forms.TextInput(attrs={"class": INPUT_CLS}),
            "owner_bio": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 3}),
            "owner_photo": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "contact_phone": forms.TextInput(attrs={"class": INPUT_CLS}),
            "contact_email": forms.EmailInput(attrs={"class": INPUT_CLS}),
            "contact_address": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 2}),
        }


class GymGalleryPhotoForm(forms.ModelForm):
    class Meta:
        model = GymGalleryPhoto
        fields = ["image", "image_url", "alt_text", "caption", "sort_order", "is_active"]
        widgets = {
            "image": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "image_url": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "https://… or /static/…"}),
            "alt_text": forms.TextInput(attrs={"class": INPUT_CLS}),
            "caption": forms.TextInput(attrs={"class": INPUT_CLS}),
            "sort_order": forms.NumberInput(attrs={"class": INPUT_CLS, "min": 0}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECK_CLS}),
        }


class GymEquipmentForm(forms.ModelForm):
    class Meta:
        model = GymEquipment
        fields = ["name", "category", "description", "image", "image_url", "sort_order", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "category": forms.TextInput(attrs={"class": INPUT_CLS}),
            "description": forms.TextInput(attrs={"class": INPUT_CLS}),
            "image": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "image_url": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "https://… or /static/…"}),
            "sort_order": forms.NumberInput(attrs={"class": INPUT_CLS, "min": 0}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECK_CLS}),
        }


class GymTrainerForm(forms.ModelForm):
    class Meta:
        model = GymTrainer
        fields = ["name", "title", "bio", "photo", "photo_url", "sort_order", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLS}),
            "title": forms.TextInput(attrs={"class": INPUT_CLS}),
            "bio": forms.Textarea(attrs={"class": INPUT_CLS, "rows": 3}),
            "photo": forms.ClearableFileInput(attrs={"class": FILE_CLS}),
            "photo_url": forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "https://… or /static/…"}),
            "sort_order": forms.NumberInput(attrs={"class": INPUT_CLS, "min": 0}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECK_CLS}),
        }


class GymTrainingVideoForm(forms.ModelForm):
    class Meta:
        model = GymTrainingVideo
        fields = ["title", "description", "youtube_url", "sort_order", "is_active"]
        widgets = {
            "title": forms.TextInput(attrs={"class": INPUT_CLS}),
            "description": forms.TextInput(attrs={"class": INPUT_CLS}),
            "youtube_url": forms.URLInput(attrs={"class": INPUT_CLS, "placeholder": "https://www.youtube.com/watch?v=…"}),
            "sort_order": forms.NumberInput(attrs={"class": INPUT_CLS, "min": 0}),
            "is_active": forms.CheckboxInput(attrs={"class": CHECK_CLS}),
        }
