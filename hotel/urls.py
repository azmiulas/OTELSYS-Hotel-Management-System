from django.urls import path

from . import views


urlpatterns = [
    path("", views.rooms_dashboard, name="rooms"),
    path("help/", views.help_assistant, name="help_assistant"),
    path("housekeeping/", views.housekeeping, name="housekeeping"),
    path("housekeeping/statuses/", views.housekeeping_statuses, name="housekeeping_statuses"),
    path("rooms/<int:room_id>/housekeeping/", views.room_housekeeping_status, name="room_housekeeping_status"),
    path("rooms/reservations/<int:pk>/transfer/", views.room_transfer, name="room_transfer"),
    path("cash/", views.cash_dashboard, name="cash_dashboard"),
    path("night-audit/", views.night_audit, name="night_audit"),
    path("exchange-rates/tcmb/", views.tcmb_rates, name="tcmb_rates"),
    path("reservations/", views.reservation_list, name="reservation_list"),
    path("reservations/plan/", views.reservation_plan, name="reservation_plan"),
    path("reservations/new/", views.reservation_create, name="reservation_create"),
    path("reservations/group-check-in/", views.group_check_in, name="group_check_in"),
    path("reservations/<int:pk>/payment/", views.room_payment, name="room_payment"),
    path("reservation-room-plans/<int:room_plan_id>/payment/", views.room_payment, name="room_plan_payment"),
    path("reservation-room-plans/<int:room_plan_id>/posting-transfer/", views.transfer_folio_postings, name="transfer_folio_postings"),
    path("reservations/<int:pk>/", views.reservation_detail, name="reservation_detail"),
    path("reservations/<int:pk>/screen/", views.reservation_screen, name="reservation_screen"),
    path("reservations/<int:pk>/folio/", views.room_folio, name="room_folio"),
    path("reservation-room-plans/<int:room_plan_id>/folio/", views.room_folio, name="room_plan_folio"),
    path("reservations/<int:pk>/master-folio/", views.master_folio, name="master_folio"),
    path("reservations/<int:pk>/folio/print/", views.room_folio_print, name="room_folio_print"),
    path("reservation-room-plans/<int:room_plan_id>/folio/print/", views.room_folio_print, name="room_plan_folio_print"),
    path("reservations/<int:pk>/folio/save/", views.save_folio, name="save_folio"),
    path("reservations/<int:pk>/check-in/", views.check_in, name="check_in"),
    path("reservations/<int:pk>/cancel-check-in/", views.cancel_room_check_in, name="cancel_room_check_in"),
    path("reservations/<int:pk>/room-plans/<int:room_plan_id>/cancel-check-in/", views.cancel_room_plan_check_in, name="cancel_room_plan_check_in"),
    path("reservation-room-plans/<int:room_plan_id>/update/", views.room_plan_update, name="room_plan_update"),
    path("reservation-room-plans/<int:room_plan_id>/cancel/", views.cancel_reservation_room, name="cancel_reservation_room"),
    path("reservations/<int:pk>/guests/transfer/", views.transfer_single_guest, name="transfer_single_guest"),
    path("reservations/<int:pk>/check-out/", views.check_out, name="check_out"),
]
