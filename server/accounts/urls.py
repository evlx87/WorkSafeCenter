from django.contrib.auth.views import LogoutView
from django.urls import path

from accounts.api import client_mode_enabled, unread_count
from accounts.views import login_view
from .views_download import download_file

app_name = "accounts"

urlpatterns = [
    path(
        "login/",
        login_view,
        name="login"),
    path(
        "logout/",
        LogoutView.as_view(),
        name="logout"),
    path(
        "download/<str:model>/<int:pk>/",
        download_file,
        name="download_file"),
]

# B.2: JSON-эндпоинт системных уведомлений тонкого клиента. Токен агента
# (не кука, не роль; role_required его не трогает). Без DRF/куки/роли.
# Маршрут регистрируется только при CLIENT_MODE=true (1 if, без миграций);
# до подтверждения 8.0 критерия 6 флаг выключен — URL отсутствует.
if client_mode_enabled():
    urlpatterns += [
        path("api/unread/", unread_count, name="unread"),
    ]
