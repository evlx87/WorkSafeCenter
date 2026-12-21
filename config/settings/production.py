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

# Безопасность
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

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
