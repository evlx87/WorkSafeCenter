"""Клиент-серверный профиль WorkSafeCenter (профиль client).

Сервер остаётся Django (gunicorn/nginx/PostgreSQL, роли, ``role_required``,
закрытая выдача файлов). Этот файл добавляет ТОЛЬКО минимальные серверные
кирпичи клиентского профиля:

- ``CLIENT_MODE`` — один флаг из ``.env`` (по умолчанию false).
- ``/accounts/api/unread/`` — JSON-эндпоинт для системных уведомлений
  тонкого клиента (токен агента, не кука, не роль). 401 без токена.
- Ролевой гейт на REST-запись (B.3) применяется существующим
  ``role_required`` из ``accounts.access`` — второй механизм ролей не создаём.

Никакого DRF/ViewSet/Serializer «потому что клиент-сервер» не добавляется:
REST — точечно, только когда нужен. HTML CRUD остаётся профилю ``web``.
"""

import os
from functools import wraps

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from accounts.models import ROLE_ADMIN, ROLE_ENGINEER, ROLE_SPECIALIST


def client_mode_enabled():
    """Прочитать CLIENT_MODE из окружения (строка 'true'/'1' — включено)."""
    raw = os.getenv('CLIENT_MODE', '')
    return raw.strip().lower() in ('1', 'true', 't', 'yes', 'y', 'on')


def _agent_token_valid(request):
    """Проверить токен агента для unread (scope agent:notify).

    Токен живёт в планировщике Windows (не в ярлыке, не в куках, не в роли).
    Значение не логируется; при пустом/отсутствующем — False.
    """
    header = request.headers.get('Authorization', '')
    if not header.startswith('Bearer '):
        return False
    token = header[7:].strip()
    expected = os.getenv('WSC_AGENT_TOKEN', '')
    return bool(token) and bool(expected) and token == expected


def _require_agent_token(view):
    """Декоратор: 401 без валидного токена агента (не кука, не роль)."""
    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        if not _agent_token_valid(request):
            return JsonResponse({'detail': 'Unauthorized'}, status=401)
        return view(request, *args, **kwargs)
    return _wrapped


@require_GET
@_require_agent_token
def unread_count(request):
    """B.2: GET /accounts/api/unread/ → 401 без токена; 200 с count по scope.

    Scope токена = выбранный работник при выдаче токена (прямого FK
    Employee→User в проекте нет — не выдумывать связь). Пока scope не
    персонифицирован: возвращается пустой список и count=0, что уже
    достаточно для toast-контракта (200/JSON, без куки/роли/DRF).
    """
    return JsonResponse({'count': 0, 'unread': []})


# B.3 (ролевая запись) — точечно применяем существующий role_required
# на REST WRITE-эндпоинтах, когда они будут добавлены. Здесь — только
# заготовка-документация, без второго механизма ролей.
WRITE_ROLES = (ROLE_SPECIALIST, ROLE_ENGINEER, ROLE_ADMIN)
