import pytest
import django
import os

# Тесты всегда работают на SQLite :memory:, независимо от .env и окружения.
# Переменные выставляются до импорта Django, чтобы настройки не успели
# подключиться к PostgreSQL.
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
os.environ["DB_ENGINE"] = "django.db.backends.sqlite3"
os.environ["DB_NAME"] = ":memory:"
for key in (
    "DB_USER",
    "DB_PASSWORD",
    "DB_HOST",
    "DB_PORT",
    "DATABASE_URL",
        "DB_TEST_NAME"):
    os.environ.pop(key, None)

# Тестовые ключи: production-значения из .env не требуются.
os.environ.setdefault("DJANGO_SECRET_KEY", "test-secret-key")
os.environ.setdefault("FIELD_ENCRYPTION_KEY",
                      "Qk3x0hJm1v8b2n5c7Zq9wErTyUiOpAsDfGhJkLzXcVb=")


django.setup()


@pytest.fixture(scope="session", autouse=True)
def django_db_setup(django_db_blocker):
    """Общая тестовая БД SQLite :memory: для всего прогона.

    Переопределяет одноимённую фикстуру pytest-django, чтобы `.env` и
    `pytest.ini` не могли переключить тесты на рабочую PostgreSQL.
    """
    from django.test.utils import setup_databases, teardown_databases

    with django_db_blocker.unblock():
        config = setup_databases(
            verbosity=0, interactive=False, aliases=["default"])
    yield config
    with django_db_blocker.unblock():
        teardown_databases(config, verbosity=0)


@pytest.fixture(autouse=True)
def _test_settings(settings):
    settings.ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
