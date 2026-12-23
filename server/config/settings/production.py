"""
Production settings
"""
import logging
from pathlib import Path

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import env_bool, env_list

# Отладка в production всегда выключена, независимо от DEBUG и DEBUG_LOGIN.
DEBUG = False

# HTTPS_READY включается только после настройки TLS перед приложением.
_https_ready = env_bool('HTTPS_READY', False)

# Gunicorn слушает только localhost; nginx перезаписывает этот заголовок.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

CSRF_COOKIE_SECURE = _https_ready
SESSION_COOKIE_SECURE = _https_ready
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'

if not _https_ready:
    SECURE_SSL_REDIRECT = False
    SECURE_HSTS_SECONDS = 0
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False
else:
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False


def validate_production_settings():
    """Проверить обязательные параметры, не раскрывая секреты в ошибках."""
    secret_key = SECRET_KEY or ''
    if len(secret_key) < 50 or 'change_me' in secret_key:
        raise ImproperlyConfigured(
            'DJANGO_SECRET_KEY должен быть случайной строкой длиной не менее 50 символов.'
        )

    encryption_key = FIELD_ENCRYPTION_KEY or ''  # noqa: F405
    try:
        Fernet(encryption_key.encode('ascii'))
    except (AttributeError, TypeError, ValueError):
        raise ImproperlyConfigured(
            'FIELD_ENCRYPTION_KEY должен быть допустимым ключом Fernet.'
        ) from None

    required_db = {
        'DB_NAME': os.getenv('DB_NAME'),  # noqa: F405
        'DB_USER': os.getenv('DB_USER'),  # noqa: F405
        'DB_PASSWORD': os.getenv('DB_PASSWORD'),  # noqa: F405
        'DB_HOST': os.getenv('DB_HOST'),  # noqa: F405
        'DB_PORT': os.getenv('DB_PORT'),  # noqa: F405
    }
    missing_db = sorted(
        name for name, value in required_db.items() if not value)
    if (missing_db
            or os.getenv('DB_ENGINE') != 'django.db.backends.postgresql'):  # noqa: F405
        raise ImproperlyConfigured(
            'Для production нужны PostgreSQL и параметры DB_ENGINE, DB_NAME, '
            'DB_USER, DB_PASSWORD, DB_HOST, DB_PORT.'
        )

    hosts = env_list('ALLOWED_HOSTS')
    if not hosts or '*' in hosts:
        raise ImproperlyConfigured(
            'ALLOWED_HOSTS должен явно перечислять домены и адреса без «*».'
        )
    origins = env_list('CSRF_TRUSTED_ORIGINS')
    if not origins:
        raise ImproperlyConfigured(
            'CSRF_TRUSTED_ORIGINS должен содержать доверенные Origin вида https://хост.'
        )
    for origin in origins:
        if (not origin.startswith(('http://', 'https://'))
                or origin.endswith('/')):
            raise ImproperlyConfigured(
                'CSRF_TRUSTED_ORIGINS содержит значение без схемы или с лишним «/».'
            )
        if _https_ready and not origin.startswith('https://'):
            raise ImproperlyConfigured(
                'При HTTPS_READY=true все CSRF_TRUSTED_ORIGINS должны использовать https.'
            )

    for name, path in (
        ('WSC_MEDIA_ROOT', MEDIA_ROOT),  # noqa: F405
        ('WSC_STATIC_ROOT', STATIC_ROOT),  # noqa: F405
        ('WSC_KEYS_DIR', KEYS_DIR),  # noqa: F405
        ('WSC_LOG_DIR', LOG_DIR),  # noqa: F405
    ):
        resolved = Path(path).expanduser().resolve()
        if not Path(path).is_absolute() or resolved == BASE_DIR or BASE_DIR in resolved.parents:  # noqa: F405
            raise ImproperlyConfigured(
                f'{name} должен быть абсолютным каталогом вне исходного кода.'
            )


validate_production_settings()

# Файловые журналы создаются деплоем; без каталога пишем в journald,
# чтобы приложение оставалось наблюдаемым и не падало при импорте настроек.
if LOG_DIR.is_dir():
    _file_handler = {
        'class': 'logging.FileHandler',
        'filename': str(LOG_DIR / 'django_errors.log'),
        'level': 'ERROR',
    }
    _login_handler = {
        'class': 'logging.FileHandler',
        'filename': str(LOG_DIR / 'deploy_login.log'),
        'level': 'INFO',
    }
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
        # Аудит входа без пароля, токена и содержимого файла-ключа.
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
