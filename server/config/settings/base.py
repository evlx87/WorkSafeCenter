"""
Base settings for all environments
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env_bool(name, default=False):
    """Вернуть булево значение переменной окружения."""
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in ('1', 'true', 't', 'yes', 'y', 'on'):
        return True
    if value in ('', '0', 'false', 'f', 'no', 'n', 'off'):
        return False
    raise ImproperlyConfigured(
        f'Переменная {name} должна содержать логическое значение.'
    )


def env_list(name, default=''):
    """Разобрать список через запятую, удалив пробелы и пустые значения."""
    return [item.strip() for item in os.getenv(name, default).split(',')
            if item.strip()]


def data_path(name, default):
    """Вернуть каталог данных; относительные пути запрещены в production."""
    raw = os.getenv(name)
    path = Path(raw).expanduser() if raw else Path(default)
    return path


SECRET_KEY = os.getenv('DJANGO_SECRET_KEY')

DEBUG = env_bool('DEBUG', False)

ALLOWED_HOSTS = env_list('ALLOWED_HOSTS', '127.0.0.1,localhost')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'accounts.apps.AccountsConfig',
    'employees.apps.EmployeesConfig',
    'documents.apps.DocumentsConfig',
    'incidents.apps.IncidentsConfig',
    'medical_checks.apps.MedicalChecksConfig',
    'notifications.apps.NotificationsConfig',
    'reports.apps.ReportsConfig',
    'organization.apps.OrganizationConfig',
    'trainings.apps.TrainingsConfig',
    'assessments.apps.AssessmentsConfig',
    'encrypted_model_fields',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'accounts.middleware.LoginRequiredMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': os.getenv('DB_ENGINE', 'django.db.backends.postgresql'),
        'NAME': os.getenv('DB_NAME'),
        'USER': os.getenv('DB_USER'),
        'PASSWORD': os.getenv('DB_PASSWORD'),
        'HOST': os.getenv('DB_HOST'),
        'PORT': os.getenv('DB_PORT'),
        'ATOMIC_REQUESTS': False,
        'AUTOCOMMIT': True,
        'CONN_MAX_AGE': 0,
        'CONN_HEALTH_CHECKS': False,
        'OPTIONS': {},
        'TIME_ZONE': None,
        'TEST': {
            'NAME': os.getenv('DB_TEST_NAME', ''),
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'ru-ru'
TIME_ZONE = 'Europe/Moscow'
USE_I18N = True
USE_TZ = True

# Доверенные Origin для POST-запросов (проверяются отдельно от ALLOWED_HOSTS).
CSRF_TRUSTED_ORIGINS = env_list('CSRF_TRUSTED_ORIGINS')

STATIC_URL = 'static/'
STATIC_ROOT = data_path('WSC_STATIC_ROOT', BASE_DIR / 'staticfiles')
STATICFILES_DIRS = [BASE_DIR / 'static']

# Пользовательские загрузки хранятся вне исходников, не имеют публичного
# URL и выдаются только через accounts:download_file.
MEDIA_ROOT = data_path('WSC_MEDIA_ROOT', BASE_DIR / 'media')
MEDIA_URL = None
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND':
            'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}
FILE_UPLOAD_PERMISSIONS = 0o600
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o700
KEYS_DIR = data_path('WSC_KEYS_DIR', BASE_DIR / 'keys')
LOG_DIR = data_path('WSC_LOG_DIR', BASE_DIR / 'logs')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTHENTICATION_BACKENDS = [
    'accounts.backends.CertificateAuthBackend',
    'django.contrib.auth.backends.ModelBackend',
]

LOGIN_URL = '/accounts/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/accounts/login/'

FIELD_ENCRYPTION_KEY = os.getenv('FIELD_ENCRYPTION_KEY')
