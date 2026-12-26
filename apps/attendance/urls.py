from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("", views.checkin_desk_view, name="desk"),
    path("checkout/<int:pk>/", views.checkout_view, name="checkout"),
    path("qr/<str:member_id>.png", views.member_qr_image_view, name="member_qr"),
]
