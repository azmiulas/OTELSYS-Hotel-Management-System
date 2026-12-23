from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password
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
    ("housekeeping_manager", "Housekeeping Müdürü"),
    ("technical", "Teknik"),
    ("service", "Servis"),
    ("bellboy", "Bellboy"),
)
ROLE_LABELS = dict(ROLE_CHOICES)
HOTEL_MANAGER_CREATABLE_ROLES = (
    ("receptionist", "Resepsiyonist"),
    ("cashier", "Kasa Personeli"),
    ("housekeeping", "Housekeeping"),
    ("housekeeping_manager", "Housekeeping Müdürü"),
    ("technical", "Teknik"),
    ("service", "Servis"),
    ("bellboy", "Bellboy"),
)


def _hotel_choices():
    aliases = set(getattr(settings, "TENANT_DATABASE_ALIASES", {"default"}))
    labels = getattr(settings, "TENANT_DATABASE_LABELS", {})
    return [{"alias": alias, "label": labels.get(alias, {"default": "Cheya Hotel", "aston": "Aston Hotel"}.get(alias, alias))}
            for alias in ("default", "aston") if alias in aliases and alias in settings.DATABASES]


def _role_group(user, alias):
    groups = list(user.groups.using(alias).values_list("name", flat=True))
    return next((name for name in groups if name in ROLE_LABELS), "")


def _is_hotel_manager(user, alias):
    return user.groups.using(alias).filter(name="hotel_manager").exists()


@login_required
@require_http_methods(["GET", "POST"])
def user_management(request):
    tenant_alias = getattr(request, "tenant_database", "default")
    central_admin = request.user.is_superuser
    hotel_manager = _is_hotel_manager(request.user, tenant_alias)
    if not (central_admin or hotel_manager):
        return HttpResponseForbidden("Kullanıcı yönetimi için otel yetkilisi olmanız gerekir.")

    hotels = _hotel_choices() if central_admin else [
        next((hotel for hotel in _hotel_choices() if hotel["alias"] == tenant_alias),
             {"alias": tenant_alias, "label": getattr(settings, "TENANT_DATABASE_LABELS", {}).get(tenant_alias, tenant_alias)})
    ]
    allowed_aliases = {hotel["alias"] for hotel in hotels}
    if central_admin:
        requested_alias = request.POST.get("hotel") if request.method == "POST" else request.GET.get("hotel")
        alias = (requested_alias or tenant_alias).strip().lower()
        if alias not in allowed_aliases:
            alias = tenant_alias if tenant_alias in allowed_aliases else hotels[0]["alias"]
    else:
        alias = tenant_alias

    role_choices = ROLE_CHOICES if central_admin else HOTEL_MANAGER_CREATABLE_ROLES
    allowed_roles = {value for value, _ in role_choices}
    User = get_user_model()
    if request.method == "POST":
        action = request.POST.get("action", "create")
        if action == "toggle":
            try:
                target = User.objects.using(alias).get(pk=int(request.POST.get("user_id", "")))
            except (User.DoesNotExist, TypeError, ValueError):
                messages.error(request, "Kullanıcı bulunamadı.")
            else:
                protected = target.is_superuser or _role_group(target, alias) == "hotel_manager" or target.pk == request.user.pk
                if protected:
                    messages.error(request, "Merkez ve otel yetkilisi hesapları bu ekrandan devre dışı bırakılamaz.")
                else:
                    target.is_active = not target.is_active
                    target.save(using=alias, update_fields=["is_active"])
                    messages.success(request, f"{target.username} hesabı {'etkinleştirildi' if target.is_active else 'pasife alındı'}.")
            return redirect(f"{request.path}?hotel={alias}") if central_admin else redirect(request.path)

        if action == "edit":
            try:
                target = User.objects.using(alias).get(pk=int(request.POST.get("user_id", "")))
            except (User.DoesNotExist, TypeError, ValueError):
                messages.error(request, "Düzenlenecek kullanıcı bulunamadı.")
            else:
                current_role = _role_group(target, alias)
                protected = target.is_superuser or current_role == "hotel_manager" or target.pk == request.user.pk
                new_role = request.POST.get("role", "").strip()
                if protected:
                    messages.error(request, "Merkez, otel yöneticisi ve kendi hesabınızı bu ekrandan değiştiremezsiniz.")
                elif new_role not in allowed_roles:
                    messages.error(request, "Bu kullanıcı rolünü atama yetkiniz bulunmuyor.")
                else:
                    first_name = request.POST.get("first_name", "").strip()
                    last_name = request.POST.get("last_name", "").strip()
                    email = request.POST.get("email", "").strip()
                    with transaction.atomic(using=alias):
                        target.first_name = first_name
                        target.last_name = last_name
                        target.email = email
                        target.save(using=alias, update_fields=["first_name", "last_name", "email"])
                        for group_name in ROLE_LABELS:
                            if group_name != new_role:
                                target.groups.using(alias).filter(name=group_name).delete()
                        group, _ = Group.objects.using(alias).get_or_create(name=new_role)
                        target.groups.through.objects.using(alias).get_or_create(user_id=target.pk, group_id=group.pk)
                    messages.success(request, f"{target.username} hesabı güncellendi. Yeni rol: {ROLE_LABELS[new_role]}.")
            return redirect(f"{request.path}?hotel={alias}") if central_admin else redirect(request.path)

        username = request.POST.get("username", "").strip()
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")
        role = request.POST.get("role", "")
        errors = []
        if not username:
            errors.append("Kullanıcı adı zorunludur.")
        if role not in allowed_roles:
            errors.append("Bu kullanıcı rolünü atama yetkiniz bulunmuyor.")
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
            with transaction.atomic(using=alias):
                user = User.objects.db_manager(alias).create_user(
                    username=username, password=password, first_name=first_name,
                    last_name=last_name, email=email, is_active=True,
                    is_staff=False, is_superuser=False,
                )
                group, _ = Group.objects.using(alias).get_or_create(name=role)
                user.groups.through.objects.using(alias).get_or_create(user_id=user.pk, group_id=group.pk)
            messages.success(request, f"{username} hesabı {dict(ROLE_CHOICES)[role]} rolüyle oluşturuldu.")
            return redirect(f"{request.path}?hotel={alias}") if central_admin else redirect(request.path)

    users = list(User.objects.using(alias).order_by("username"))
    user_rows = []
    for user in users:
        role = _role_group(user, alias)
        user_rows.append({"user": user, "role": role, "role_label": ROLE_LABELS.get(role, "Rol atanmamış"),
                          "protected": user.is_superuser or role == "hotel_manager" or user.pk == request.user.pk})
    return render(request, "hotel/user_management.html", {
        "hotels": hotels, "selected_hotel": alias, "user_rows": user_rows,
        "role_choices": role_choices, "is_central_user_manager": central_admin,
        "tenant_database": alias,
    })
