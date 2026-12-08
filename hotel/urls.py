from django.urls import path

from . import views


urlpatterns = [
    path("", views.rooms_dashboard, name="rooms"),
    path("help/", views.help_assistant, name="help_assistant"),
    path("housekeeping/", views.housekeeping, name="housekeeping"),
    path("housekeeping/statuses/", views.housekeeping_statuses, name="housekeeping_statuses"),
    path("rooms/<int:room_id>/housekeeping/", views.room_housekeeping_status, name="room_housekeeping_status"),
    path("cash/", views.cash_dashboard, name="cash_dashboard"),
    path("night-audit/", views.night_audit, name="night_audit"),
    path("exchange-rates/tcmb/", views.tcmb_rates, name="tcmb_rates"),
    path("reservations/", views.reservation_list, name="reservation_list"),
    path("reservations/plan/", views.reservation_plan, name="reservation_plan"),
    path("reservations/room-search/", views.reservation_room_search, name="reservation_room_search"),
    path("reservations/status-search/", views.reservation_search_popup, name="reservation_search_popup"),
    path("reservations/room-block/", views.room_block, name="room_block"),
    path("reservations/room-block/<int:pk>/selection/", views.room_block_selection, name="room_block_selection"),
    path("reservations/new/", views.reservation_create, name="reservation_create"),
    path("rooms/<int:room_id>/block-check-in/", views.room_block_quick_check_in, name="room_block_quick_check_in"),
    path("reservations/group-check-in/", views.group_check_in, name="group_check_in"),
    path("reservations/<int:pk>/payment/", views.room_payment, name="room_payment"),
    path("reservations/<int:pk>/posting/", views.room_posting, name="room_posting"),
    path("reservations/<int:pk>/", views.reservation_detail, name="reservation_detail"),
    path("reservations/<int:pk>/screen/", views.reservation_screen, name="reservation_screen"),
    path("reservations/<int:pk>/edit/", views.reservation_edit, name="reservation_edit"),
    path("reservations/<int:pk>/folio/", views.room_folio, name="room_folio"),
    path("reservations/<int:pk>/folio/extend/", views.extend_folio_stay, name="extend_folio_stay"),
    path("reservations/<int:pk>/check-in/", views.check_in, name="check_in"),
    path("reservations/<int:pk>/customer/", views.customer_entry, name="customer_entry"),
    path("reservations/<int:pk>/guests/<int:guest_pk>/", views.customer_entry, name="folio_guest"),
    path("customers/new/", views.customer_entry, name="customer_create"),
    path("customers/", views.customer_search, name="customer_search"),
    path("reservations/<int:pk>/cancel-check-in/", views.cancel_room_check_in, name="cancel_room_check_in"),
    path("reservations/<int:pk>/guests/cancel-check-in/", views.cancel_guest_check_in, name="cancel_guest_check_in"),
    path("reservations/<int:pk>/check-out/", views.check_out, name="check_out"),
]
