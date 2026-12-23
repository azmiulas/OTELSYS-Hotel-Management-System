from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Hotel, HotelPayment, HotelSubscription, HotelUserAccess, SubscriptionPlan


def _is_central(user):
    return user.is_authenticated and user.is_superuser


@login_required
def hotel_selector(request):
    if _is_central(request.user):
        hotels = Hotel.objects.using("management").filter(is_active=True)
    else:
        allowed_ids = HotelUserAccess.objects.using("management").filter(
            user_id=request.user.pk, is_active=True, hotel__is_active=True
        ).values_list("hotel_id", flat=True)
        hotels = Hotel.objects.using("management").filter(pk__in=allowed_ids)
    return render(request, "management/hotel_selector.html", {"hotels": hotels})


@login_required
@require_POST
def activate_hotel(request, slug):
    hotel = get_object_or_404(Hotel.objects.using("management"), slug=slug, is_active=True)
    if not _is_central(request.user):
        allowed = HotelUserAccess.objects.using("management").filter(
            hotel=hotel, user_id=request.user.pk, is_active=True
        ).exists()
        if not allowed:
            raise PermissionDenied("Bu otele erişim yetkiniz bulunmuyor.")
    # Resolve before storing; an invalid DB alias must never activate or fall back.
    hotel.resolve_database()
    request.session["active_hotel_slug"] = hotel.slug
    request.session.modified = True
    return redirect("rooms")


@login_required
def membership_dashboard(request):
    central = _is_central(request.user)
    if central:
        hotels = Hotel.objects.using("management").filter(is_active=True)
    else:
        allowed_ids = HotelUserAccess.objects.using("management").filter(
            user_id=request.user.pk, is_active=True, role="manager"
        ).values_list("hotel_id", flat=True)
        hotels = Hotel.objects.using("management").filter(pk__in=allowed_ids, is_active=True)
    hotel_ids = list(hotels.values_list("id", flat=True))
    subscriptions = HotelSubscription.objects.using("management").filter(
        hotel_id__in=hotel_ids
    ).select_related("hotel", "plan")
    payments = HotelPayment.objects.using("management").filter(
        hotel_id__in=hotel_ids
    ).select_related("hotel", "subscription")
    return render(request, "management/membership_dashboard.html", {
        "hotels": hotels, "subscriptions": subscriptions, "payments": payments,
        "plans": SubscriptionPlan.objects.using("management").filter(is_active=True),
        "central": central,
    })


@login_required
@require_POST
def submit_payment(request):
    hotel_id = request.POST.get("hotel_id")
    hotel = get_object_or_404(Hotel.objects.using("management"), pk=hotel_id, is_active=True)
    if not _is_central(request.user):
        if not HotelUserAccess.objects.using("management").filter(
            hotel=hotel, user_id=request.user.pk, is_active=True, role="manager"
        ).exists():
            raise PermissionDenied("Ödeme bildirimi için otel yöneticisi yetkisi gerekir.")
    try:
        amount = request.POST.get("amount", "").replace(",", ".")
        payment_date = timezone.datetime.strptime(request.POST.get("payment_date", ""), "%Y-%m-%d").date()
        from decimal import Decimal
        amount = Decimal(amount)
        if amount <= 0:
            raise ValueError
    except (ValueError, TypeError):
        messages.error(request, "Ödeme tutarı ve tarihi geçerli olmalıdır.")
        return redirect("membership_dashboard")
    subscription = HotelSubscription.objects.using("management").filter(hotel=hotel).order_by("-starts_at").first()
    if subscription is None:
        messages.error(request, "Bu otel için önce merkezi yönetimden üyelik oluşturulmalıdır.")
        return redirect("membership_dashboard")
    HotelPayment.objects.using("management").create(
        hotel=hotel, subscription=subscription, amount=amount, currency=request.POST.get("currency", "TRY"),
        payment_date=payment_date, reference=request.POST.get("reference", ""),
        status=HotelPayment.Status.PENDING,
    )
    messages.success(request, "Ödeme bildirimi merkezi yönetime gönderildi.")
    return redirect("membership_dashboard")


@login_required
@require_POST
def review_payment(request, payment_id):
    if not _is_central(request.user):
        raise PermissionDenied("Bu işlem yalnızca OTELSYS merkezi yönetimine açıktır.")
    payment = get_object_or_404(HotelPayment.objects.using("management"), pk=payment_id)
    decision = request.POST.get("decision")
    if decision not in {HotelPayment.Status.APPROVED, HotelPayment.Status.REJECTED}:
        raise PermissionDenied("Geçersiz ödeme kararı.")
    with transaction.atomic(using="management"):
        payment.status = decision
        payment.reviewed_by_user_id = request.user.pk
        payment.reviewed_at = timezone.now()
        payment.review_note = request.POST.get("review_note", "")
        payment.save(using="management", update_fields=[
            "status", "reviewed_by_user_id", "reviewed_at", "review_note"
        ])
        if decision == HotelPayment.Status.APPROVED and payment.subscription_id:
            subscription = payment.subscription
            subscription.status = HotelSubscription.Status.ACTIVE
            subscription.ends_at = max(subscription.ends_at, timezone.localdate()) + timedelta(days=365)
            subscription.save(using="management", update_fields=["status", "ends_at", "updated_at"])
    messages.success(request, "Ödeme durumu güncellendi.")
    return redirect("membership_dashboard")
