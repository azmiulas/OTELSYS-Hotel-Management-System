from django.urls import path

from . import views

urlpatterns = [
    path("", views.hotel_selector, name="hotel_selector"),
    path("activate/<slug:slug>/", views.activate_hotel, name="activate_hotel"),
    path("membership/", views.membership_dashboard, name="membership_dashboard"),
    path("membership/payments/submit/", views.submit_payment, name="submit_payment"),
    path("membership/payments/<int:payment_id>/review/", views.review_payment, name="review_payment"),
]
