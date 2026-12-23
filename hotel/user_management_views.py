from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods


ROLE_CHOICES = (
    ("hotel_manager", "Otel Müdürü"),
    ("front_office_manager", "Front Office Manager"),
    ("night_manager", "Night Manager"),
    ("receptionist", "Resepsiyonist"),
    ("cashier", "Kasa Personeli"),
    ("housekeeping", "Housekeeping"),
)
ROLE_LABELS = dict(ROLE_CHOICES)


def _hotel_choices():
    aliases = set(getattr(settings, "TENANT_DATABASE_ALIASES", {"default"}))
    labels = getattr(settings, "TENANT_DATABASE_LABELS", {})
    return [
        {"alias": alias, "label": labels.get(alias, {"default": "Cheya Hotel", "aston": "Aston Hotel"}.get(alias, alias))}
        for alias in ("default", "aston")
        if alias in aliases and alias in settings.DATABASES
    ]


def _role_group(user, alias):
    groups = list(user.groups.using(alias).values_list("name", flat=True))
    return next((name for name in groups if name in ROLE_LABELS), "")


@login_required
@require_http_methods(["GET", "POST"])
def user_management(request):
    """Central-superuser-only management of staff accounts in isolated hotel DBs."""
    if not request.user.is_superuser:
        return HttpResponseForbidden("Kullanıcı yönetimi yalnızca merkez yöneticisine açıktır.")

    hotels = _hotel_choices()
    if not hotels:
        return HttpResponseForbidden("Yönetilebilir otel veritabanı bulunamadı.")

    allowed_aliases = {hotel["alias"] for hotel in hotels}
    alias = request.POST.get("hotel") if request.method == "POST" else request.GET.get("hotel")
    alias = (alias or getattr(request, "tenant_database", "default")).strip().lower()
    if alias not in allowed_aliases:
        alias = "default" if "default" in allowed_aliases else hotels[0]["alias"]

    User = get_user_model()
    if request.method == "POST":
        action = request.POST.get("action", "create")
        if action == "toggle":
            try:
                target = User.objects.using(alias).get(pk=int(request.POST.get("user_id", "")))
            except (User.DoesNotExist, TypeError, ValueError):
                messages.error(request, "Kullanıcı bulunamadı.")
            else:
                if target.is_superuser or target.pk == request.user.pk and alias == getattr(request, "tenant_database", "default"):
                    messages.error(request, "Merkez yönetici hesabı bu ekrandan devre dışı bırakılamaz.")
                else:
                    target.is_active = not target.is_active
                    target.save(using=alias, update_fields=["is_active"])
                    messages.success(request, f"{target.username} hesabı {'etkinleştirildi' if target.is_active else 'pasife alındı'}.")
            return redirect(f"{request.path}?hotel={alias}")

        username = request.POST.get("username", "").strip()
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")
        role = request.POST.get("role", "")
        errors = []
        if not username:
            errors.append("Kullanıcı adı zorunludur.")
        if role not in ROLE_LABELS:
            errors.append("Geçerli bir görev seçin.")
        if User.objects.using(alias).filter(username__iexact=username).exists():
            errors.append("Bu otelde bu kullanıcı adı zaten kullanılıyor.")
        candidate = User(username=username, first_name=first_name, last_name=last_name, email=email)
        try:
            validate_password(password, user=candidate)
        except ValidationError as error:
            errors.extend(error.messages)
        if errors:
            for error in errors:
                messages.error(request, error)
        else:
            try:
                with transaction.atomic(using=alias):
                    user = User.objects.db_manager(alias).create_user(
                        username=username,
                        password=password,
                        first_name=first_name,
                        last_name=last_name,
                        email=email,
                        is_active=True,
                        is_staff=False,
                        is_superuser=False,
                    )
                    group, _ = Group.objects.using(alias).get_or_create(name=role)
                    membership = user.groups.through
                    membership.objects.using(alias).get_or_create(
                        user_id=user.pk,
                        group_id=group.pk,
                    )
            except Exception:
                messages.error(request, "Kullanıcı oluşturulamadı. Otel veritabanı ve rol tablolarını kontrol edin.")
                raise
            messages.success(request, f"{username} hesabı {dict(ROLE_CHOICES)[role]} rolüyle oluşturuldu.")
            return redirect(f"{request.path}?hotel={alias}")

    users = list(User.objects.using(alias).order_by("username"))
    user_rows = [
        {
            "user": user,
            "role": _role_group(user, alias),
            "role_label": ROLE_LABELS.get(_role_group(user, alias), "Rol atanmamış"),
        }
        for user in users
    ]
    return render(request, "hotel/user_management.html", {
        "hotels": hotels,
        "selected_hotel": alias,
        "user_rows": user_rows,
        "role_choices": ROLE_CHOICES,
        "tenant_database": alias,
    })
