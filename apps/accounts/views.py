from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db.utils import OperationalError, ProgrammingError
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse_lazy
from types import SimpleNamespace

from apps.dashboard.models import GymEquipment, GymGalleryPhoto, GymProfile, GymTrainer, GymTrainingVideo
from .forms import ProfileForm, StaffCreateForm, StyledLoginForm
from .models import User
from .permissions import admin_required


class CustomLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = StyledLoginForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(_login_showcase_context())
        return context


DEFAULT_EQUIPMENT_SHOWCASE = [
    "Treadmill", "Cross Trainer", "Upright Bike", "Recumbent Bike", "Rowing Ergometer",
    "Stair Climber", "Ski Erg", "Air Bike", "Power Rack", "Smith Machine",
    "Cable Crossover", "Lat Pulldown", "Seated Row", "Chest Press", "Incline Press",
    "Pec Deck", "Leg Press", "Hack Squat", "Leg Extension", "Leg Curl",
    "Hip Thrust", "Calf Raise", "Preacher Curl", "Triceps Pushdown", "Dumbbell Rack",
    "Olympic Barbell", "Adjustable Bench", "Flat Bench", "Kettlebell Set", "Battle Ropes",
    "Medicine Balls", "Functional Trainer",
]


def _login_showcase_context():
    context = {
        "website_profile": None,
        "gallery_photos": [],
        "trainers": [],
        "training_videos": [],
        "equipment_items": [],
    }
    try:
        context["website_profile"] = GymProfile.get_solo()
        context["gallery_photos"] = list(GymGalleryPhoto.objects.filter(is_active=True)[:12])
        context["trainers"] = list(GymTrainer.objects.filter(is_active=True)[:12])
        context["training_videos"] = list(GymTrainingVideo.objects.filter(is_active=True)[:8])
        equipment = list(GymEquipment.objects.filter(is_active=True)[:80])
    except (OperationalError, ProgrammingError):
        equipment = []

    seen_names = {item.name.strip().casefold() for item in equipment}
    for name in DEFAULT_EQUIPMENT_SHOWCASE:
        if len(equipment) >= 32:
            break
        if name.casefold() in seen_names:
            continue
        equipment.append(
            SimpleNamespace(
                name=name,
                category="Training station",
                description="",
                display_image_url=static("images/media-placeholder.svg"),
                is_sample=True,
            )
        )
        seen_names.add(name.casefold())
    context["equipment_items"] = equipment
    return context


class CustomLogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("accounts:login")


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        backend = settings.EMAIL_BACKEND
        is_console_backend = backend == "django.core.mail.backends.console.EmailBackend"
        context["password_reset_console_backend"] = (
            is_console_backend and settings.DEBUG
        )
        context["password_reset_delivery_disabled"] = (
            backend == "django.core.mail.backends.dummy.EmailBackend" or (is_console_backend and not settings.DEBUG)
        )
        return context


@login_required
def profile_view(request):
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("accounts:profile")
    else:
        form = ProfileForm(instance=request.user)
    return render(request, "accounts/profile.html", {"form": form})


@admin_required
def staff_list_view(request):
    staff_users = User.objects.filter(role__in=[User.Role.ADMIN, User.Role.STAFF]).order_by("-role", "username")
    if request.method == "POST":
        form = StaffCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, f"Created account '{user.username}' as {user.get_role_display()}.")
            return redirect("accounts:staff_list")
    else:
        form = StaffCreateForm()
    return render(request, "accounts/staff_list.html", {"staff_users": staff_users, "form": form})


@admin_required
def toggle_staff_active_view(request, user_id):
    if request.method == "POST":
        target = get_object_or_404(User, pk=user_id)
        if target == request.user:
            messages.error(request, "You cannot deactivate your own account.")
        else:
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            state = "activated" if target.is_active else "deactivated"
            messages.success(request, f"Account '{target.username}' {state}.")
    return redirect("accounts:staff_list")
