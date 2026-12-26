from django.urls import path

from . import views

app_name = "members"

urlpatterns = [
    path("", views.member_list_view, name="list"),
    path("new/", views.member_create_view, name="create"),
    path("plans/", views.plan_list_view, name="plans"),
    path("export/csv/", views.member_export_csv_view, name="export_csv"),
    path("export/xlsx/", views.member_export_xlsx_view, name="export_xlsx"),
    path("<int:pk>/", views.member_detail_view, name="detail"),
    path("<int:pk>/edit/", views.member_edit_view, name="edit"),
    path("<int:pk>/toggle-suspend/", views.member_toggle_suspend_view, name="toggle_suspend"),
]
