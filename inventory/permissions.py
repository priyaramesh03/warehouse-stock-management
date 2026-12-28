from functools import wraps

from django.contrib.auth.mixins import UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse

from .models import UserRole


ROLE_PERMISSIONS = {
    UserRole.ADMIN: {
        "view_dashboard",
        "view_reports",
        "manage_users",
        "manage_roles",
        "manage_selling_entities",
        "manage_warehouses",
        "manage_system_settings",
        "manage_orders",
        "manage_dispatches",
        "manage_invoices",
        "receive_stock",
        "adjust_stock",
    },
    UserRole.MANAGER: {
        "view_dashboard",
        "view_reports",
        "manage_orders",
        "manage_dispatches",
        "manage_invoices",
    },
    UserRole.WAREHOUSE_STAFF: {
        "view_dashboard",
        "receive_stock",
        "adjust_stock",
        "record_dispatches",
    },
}


def get_user_role(user):
    if not user or not user.is_authenticated:
        return None

    if user.is_superuser:
        return UserRole.ADMIN

    profile = getattr(user, "warehouse_profile", None)
    return profile.role if profile else None


def user_has_warehouse_permission(user, permission):
    role = get_user_role(user)
    return role in ROLE_PERMISSIONS and permission in ROLE_PERMISSIONS[role]


def role_required(*allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if get_user_role(request.user) not in allowed_roles:
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator


def permission_required(permission):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not user_has_warehouse_permission(request.user, permission):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator


class RoleRequiredMixin(UserPassesTestMixin):
    allowed_roles = ()

    def test_func(self):
        return get_user_role(self.request.user) in self.allowed_roles

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={self.request.path}")
        raise PermissionDenied
