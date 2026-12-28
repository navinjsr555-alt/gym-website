from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("settings/", views.gym_settings_view, name="settings"),
    path("dashboard/website-content/", views.website_content_view, name="website_content"),
    path(
        "dashboard/website-content/<str:content_type>/<int:pk>/edit/",
        views.website_content_edit_view,
        name="website_content_edit",
    ),
    path(
        "dashboard/website-content/<str:content_type>/<int:pk>/delete/",
        views.website_content_delete_view,
        name="website_content_delete",
    ),
    path(
        "dashboard/website-content/<str:content_type>/<int:pk>/reorder/",
        views.website_content_reorder_view,
        name="website_content_reorder",
    ),
    path("reports/daily.csv", views.export_daily_report_csv_view, name="export_daily_csv"),
    path("api/summary/", views.api_daily_summary_view, name="api_summary"),
    path("api/expiring/", views.api_expiring_members_view, name="api_expiring"),
]
