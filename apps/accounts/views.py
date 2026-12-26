from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from .forms import ProfileForm, StaffCreateForm, StyledLoginForm
from .models import User
from .permissions import admin_required


class CustomLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = StyledLoginForm
    redirect_authenticated_user = True


class CustomLogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("accounts:login")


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
