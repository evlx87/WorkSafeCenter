from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def _role_from_user(user):
    """Роль пользователя: из профиля, иначе — из группы (для совместимости)."""
    if not user.is_authenticated:
        return None
    try:
        role = user.profile.role
    except Exception:
        role = None
    if role:
        return role
    groups = set(user.groups.values_list('name', flat=True))
    for code, name in (
        ('safety_specialist', 'Специалист ОТ'),
        ('engineer', 'Инженер'),
        ('observer', 'Наблюдатель'),
        ('admin', 'Администратор'),
    ):
        if name in groups:
            return code
    return 'observer' if user.is_active else None


def role_required(*allowed_roles, login_url='/accounts/login/'):
    """Декоратор доступа: только указанные роли (или суперпользователь).

    Работает и на классах (применяется к as_view в urls или к самому классу:
    в этом случае оборачиваем dispatch). Неавторизованный — на логин с
    ``next``; авторизованный без роли — 403 ``PermissionDenied``.
    """
    def decorator(view):
        if isinstance(view, type):
            # Class-based view: оборачиваем dispatch
            orig_dispatch = view.dispatch

            def dispatched(self, request, *args, **kwargs):
                if not request.user.is_authenticated:
                    return redirect(f"{login_url}?next={request.path}")
                if request.user.is_superuser:
                    return orig_dispatch(self, request, *args, **kwargs)
                role = _role_from_user(request.user)
                if role in allowed_roles:
                    return orig_dispatch(self, request, *args, **kwargs)
                raise PermissionDenied('Недостаточно прав для этой страницы.')

            view.dispatch = dispatched
            return view

        @wraps(view)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect(f"{login_url}?next={request.path}")
            if request.user.is_superuser:
                return view(request, *args, **kwargs)
            role = _role_from_user(request.user)
            if role in allowed_roles:
                return view(request, *args, **kwargs)
            raise PermissionDenied('Недостаточно прав для этой страницы.')
        return _wrapped
    return decorator


def role_in(*allowed_roles):
    """Проверка роли без view: ``True`` если роль подходит (суперпользователь — всегда)."""
    def _check(user):
        if not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        return _role_from_user(user) in allowed_roles
    return _check