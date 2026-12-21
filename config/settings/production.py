"""
Production settings
"""
from .base import *

DEBUG = False
# Настройка для корректной работы HTTPS за reverse proxy
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# Для Nginx добавьте в location блок:
# proxy_set_header X-Forwarded-Proto $scheme;
# proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;

# Безопасность.
# До реального HTTPS (certbot после DNS) nginx на 80 отдаёт scheme=http. Cookie-флаги Secure
# (CSRF_COOKIE_SECURE / SESSION_COOKIE_SECURE) в таком режиме убивают вход: браузер НЕ сохраняет
# Secure-cookie с http-страницы → csrftoken не приходит в POST формы логина → 403 «Ошибка проверки
# CSRF» (именно это было у клиента после смены пароля). Поэтому флаги Secure для cookie — за
# HTTPS_READY (как SECURE_SSL_REDIRECT/HSTS): по умолчанию выключены до certbot, включаются
# одной строкой HTTPS_READY=true в .env после DNS+certbot. CSRF-токен в форме остаётся всегда.
CSRF_COOKIE_SECURE = _https_ready
SESSION_COOKIE_SECURE = _https_ready
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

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
# defaultdict-консоль, чтобы не падать на django.setup() с FileNotFoundError.
import logging
import os as _os

_logs_dir = BASE_DIR / 'logs'
if _os.path.isdir(str(_logs_dir)):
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

# HTTPS-флаги применяем только когда прокси реально отдаёт X-Forwarded-Proto: https (после certbot).
# До сертификата nginx на 80 отдаёт $scheme=http: SECURE_SSL_REDIRECT/HSTS не срабатывают,
# а не «режут» вход по http. Правило: если SERVER_NAME не является доменом с настроенным HTTPS —
# оставляем SECURE_HSTS_SECONDS=0 (выше) и не включаем редирект. Переключатель — env HTTPS_READY:
#   HTTPS_READY=true  →  SECURE_SSL_REDIRECT=True + HSTS на год (после certbot/DNS)
#   HTTPS_READY (нет/пусто/False) → редирект и HSTS выключены (пилот/локальная сеть, вход по IP).
_https_ready = os.getenv('HTTPS_READY', 'False').lower() in ('true', '1', 't')
if not _https_ready:
    SECURE_SSL_REDIRECT = False
    SECURE_HSTS_SECONDS = 0
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False
# Для HTTPS за reverse proxy (nginx после certbot) требуется:
# proxy_set_header X-Forwarded-Proto $scheme;  (в nginx server block уже есть)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
