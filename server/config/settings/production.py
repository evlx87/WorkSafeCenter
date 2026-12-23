"""
Production settings
"""
import os

from .base import *

DEBUG = False
# DEBUG-вход для диагностики входа (в т.ч. CSRF 403). НЕ включать на публичном сервере:
# при DEBUG=True Django отдаёт 403-страницу с техническим текстом и не отключает другие проверки.
# Переключатель — env DEBUG_LOGIN (по умолчанию выключен): отдельно от DEBUG, чтобы не раскрывать
# отладочные страницы наружу, но получить детали CSRF-отказа в [login_audit] и в 403-теле.
# Запуск на пилоте (VMnet8, IP известен только сети) — допустим: DEBUG_LOGIN=true в .env + restart.
DEBUG_LOGIN = os.getenv('DEBUG_LOGIN', 'False').lower() in ('true', '1', 't')
if DEBUG_LOGIN and not DEBUG:
    # CSRF-токен в 403-ответе виден только при DEBUG=True — нам нужен текст «Origin checking
    # failed … is not in CSRF_TRUSTED_ORIGINS» / «CSRF token missing» на странице при повторном
    # POST из браузера (то, чего не хватает между 403 и [login_audit]: audit пишет что пришло,
    # DEBUG-тело — что именно не прошло). Включаем DEBUG целиком ровно на время пилота:
    DEBUG = True
    os.environ['DEBUG'] = 'True'
# Настройка для корректной работы HTTPS за reverse proxy
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# Для Nginx добавьте в location блок:
# proxy_set_header X-Forwarded-Proto $scheme;
# proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;

# Переключатель «реальный HTTPS есть» (после DNS+certbot). До него nginx на 80 отдаёт scheme=http,
# и cookie-флаги Secure (CSRF_COOKIE_SECURE/SESSION_COOKIE_SECURE) + SECURE_SSL_REDIRECT/HSTS
# убивают вход: браузер НЕ сохраняет Secure-cookie с http → csrftoken не приходит в POST логина →
# 403 «Ошибка проверки CSRF» (было у клиента после смены пароля). Поэтому все https-флаги — за
# HTTPS_READY: по умолчанию выключены до certbot (вход по http://IP работает), включаются одной
# строкой HTTPS_READY=true в .env после DNS+certbot. CSRF-токен в форме остаётся всегда.
_https_ready = os.getenv('HTTPS_READY', 'False').lower() in ('true', '1', 't')

# Безопасность: cookie-флаги Secure за флагом (до HTTPS — False, иначе 403 CSRF на логине по http).
CSRF_COOKIE_SECURE = _https_ready
SESSION_COOKIE_SECURE = _https_ready
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

# HTTPS-редирект и HSTS — за тем же флагом (браузер не должен «запоминать» https до certbot;
# до флага 301 на https:// без слушателя 443 = страница не открывается).
if not _https_ready:
    SECURE_SSL_REDIRECT = False
    SECURE_HSTS_SECONDS = 0
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False
# Для HTTPS за reverse proxy (nginx после certbot) требуется:
# proxy_set_header X-Forwarded-Proto $scheme;  (в nginx server block уже есть)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Кэширование (опционально)
# CACHES = {
#     'default': {
#         'BACKEND': 'django.core.cache.backends.redis.RedisCache',
#         'LOCATION': os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0'),
#     }
# }

# --- Логирование: django_errors.log + аудит входа deploy_login.log ----------------------
# Каталог logs/ создаётся деплоем (deploy_worksafe.sh шаг 2: mkdir -p logs). Если его нет
# (ручной запуск без деплоя) — оба handler'а уходят в StreamHandler (systemd), не падают.
# Канал accounts.login пишет структурированные [login_audit]-строки на КАЖДУЮ попытку входа
# (GET формы + POST: csrf_cookie/csrf_field/origin/referer/form_valid/auth_result) — без
# пароля и токена, только диагностика CSRF/формы/2FA. Нужен на проде, чтобы отличить причины
# 403 «Ошибка проверки CSRF»: cookie не сохранился (Secure-флаг/сеть) vs Origin не в
# CSRF_TRUSTED_ORIGINS vs Referer не совпал vs пустой токен формы — по HTTP-ответу неразличимо.
# level INFO всегда (не DEBUG), файл — в BASE_DIR/logs.
import logging  # noqa: F401  (импорт явно для читаемости; используется в dictConfig ниже)

_logs_dir = BASE_DIR / 'logs'
if os.path.isdir(str(_logs_dir)):
    _file_handler = {'class': 'logging.FileHandler', 'filename': _logs_dir / 'django_errors.log', 'level': 'ERROR'}
    _login_handler = {'class': 'logging.FileHandler', 'filename': _logs_dir / 'deploy_login.log', 'level': 'INFO'}
else:
    _file_handler = {'class': 'logging.StreamHandler', 'level': 'ERROR'}
    _login_handler = {'class': 'logging.StreamHandler', 'level': 'INFO'}

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'file': _file_handler,
        'login_file': _login_handler,
    },
    'loggers': {
        'django': {
            'handlers': ['file'],
            'level': 'ERROR',
            'propagate': True,
        },
        # Структурированный аудит входа (accounts/views.py: _login_audit). INFO всегда.
        'accounts.login': {
            'handlers': ['login_file'],
            'level': 'INFO',
            'propagate': False,
        },
        # django.security.csrf пишет 403-ответы CSRF без деталей проверки — дублируем структурной
        # записью [login_audit] в views (там виден Origin/cookie/token), а сам канал глушим на
        # WARNING+, чтобы не заливал deploy_login.log дублями:
        'django.security.csrf': {
            'handlers': ['file'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}
