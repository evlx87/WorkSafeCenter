import os

os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
for key in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT", "DATABASE_URL"):
    os.environ.pop(key, None)


def _force_sqlite(settings):
    settings.DATABASES.clear()
    settings.DATABASES["default"] = {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
        "ATOMIC_REQUESTS": False,
        "AUTOCOMMIT": True,
        "CONN_MAX_AGE": 0,
        "CONN_HEALTH_CHECKS": False,
        "OPTIONS": {},
        "TIME_ZONE": None,
        "TEST": {"NAME": ":memory:"},
    }
    settings.DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
    settings.ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
    from django.db import connections

    for alias in list(connections):
        try:
            connections[alias].close()
        except Exception:
            pass


def _patch_postgres_name():
    import django.db.backends.postgresql.creation as pgc

    def _pg_memory_name(self):
        self.connection.settings_dict["TEST"]["NAME"] = ":memory:"
        self.connection.settings_dict["NAME"] = ":memory:"
        return ":memory:"

    pgc.DatabaseCreation._get_test_db_name = _pg_memory_name


_patch_postgres_name()


def pytest_load_initial_conftests(early_config, parser, args):
    import django
    from django.conf import settings

    for key in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT", "DATABASE_URL"):
        os.environ.pop(key, None)
    if not settings.configured:
        settings.configure(
            DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:", "TEST": {"NAME": ":memory:"}}},
            DEFAULT_AUTO_FIELD="django.db.models.BigAutoField",
            ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
            SECRET_KEY="test-secret",
            INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth", "accounts", "employees", "organization", "trainings", "assessments", "documents", "incidents", "medical_checks", "notifications", "reports"],
        )
    if not django.apps.apps.ready:
        django.setup()
    _force_sqlite(settings)
    _patch_postgres_name()


def pytest_configure(config):
    import django
    from django.conf import settings

    for key in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT", "DATABASE_URL"):
        os.environ.pop(key, None)
    if not settings.configured:
        settings.configure(
            DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:", "TEST": {"NAME": ":memory:"}}},
            DEFAULT_AUTO_FIELD="django.db.models.BigAutoField",
            ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
            SECRET_KEY="test-secret",
            INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth", "accounts", "employees", "organization", "trainings", "assessments", "documents", "incidents", "medical_checks", "notifications", "reports"],
        )
    if not django.apps.apps.ready:
        django.setup()
    _force_sqlite(settings)
    _patch_postgres_name()


import pytest


@pytest.fixture(scope="session", autouse=True)
def django_db_setup(django_db_blocker):
    from django.db import connections

    for alias in list(connections):
        try:
            connections[alias].close()
        except Exception:
            pass
    import django
    from django.conf import settings

    _force_sqlite(settings)
    _patch_postgres_name()
    from django.test.utils import setup_databases

    with django_db_blocker.unblock():
        setup_databases(verbosity=0, interactive=False, aliases=["default"])
    yield


@pytest.fixture(autouse=True)
def _force_sqlite_test(db, django_db_blocker):
    from django.db import connections

    for alias in list(connections):
        try:
            connections[alias].close()
        except Exception:
            pass
    import django
    from django.conf import settings

    _force_sqlite(settings)
    _patch_postgres_name()
    django_db_blocker.unblock()
