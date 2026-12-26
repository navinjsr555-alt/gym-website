from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("", views.payment_list_view, name="list"),
    path("approvals/", views.approval_queue_view, name="approval_queue"),
    path("<int:pk>/approve/", views.approve_payment_view, name="approve"),
    path("<int:pk>/reject/", views.reject_payment_view, name="reject"),
    path("<int:pk>/receipt/", views.receipt_view, name="receipt"),
    path("renew/", views.member_renew_view, name="renew"),
    path("upi-qr.png", views.upi_qr_image_view, name="upi_qr"),
]
