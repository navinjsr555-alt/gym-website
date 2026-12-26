from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("settings/", views.gym_settings_view, name="settings"),
    path("reports/daily.csv", views.export_daily_report_csv_view, name="export_daily_csv"),
    path("api/summary/", views.api_daily_summary_view, name="api_summary"),
    path("api/expiring/", views.api_expiring_members_view, name="api_expiring"),
]
