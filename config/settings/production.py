"""
Production settings
"""
import os

from .base import *

DEBUG = False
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

# Логирование ошибок (опционально). Директория logs/ создаётся при деплое
# (deploy_worksafe.sh: mkdir -p logs/), но на случай ручного запуска без неё
# файловый handler подключается только если каталог существует — иначе
# StreamHandler (консоль/systemd), чтобы не падать на django.setup() с FileNotFoundError.
import logging

_logs_dir = BASE_DIR / 'logs'
if os.path.isdir(str(_logs_dir)):
    _file_handler = {'class': 'logging.FileHandler', 'filename': _logs_dir / 'django_errors.log', 'level': 'ERROR'}
else:
    _file_handler = {'class': 'logging.StreamHandler', 'level': 'ERROR'}

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'file': _file_handler,
    },
    'loggers': {
        'django': {
            'handlers': ['file'],
            'level': 'ERROR',
            'propagate': True,
        },
    },
}
