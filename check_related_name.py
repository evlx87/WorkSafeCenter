import os

os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
for key in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT", "DATABASE_URL"):
    os.environ.pop(key, None)
os.environ["DB_ENGINE"] = "django.db.backends.sqlite3"
os.environ["DB_NAME"] = ":memory:"
os.environ["DB_TEST_NAME"] = ":memory:"

import django
from django.conf import settings

settings.configure(
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:", "TEST": {"NAME": ":memory:"}}},
    DEFAULT_AUTO_FIELD="django.db.models.BigAutoField",
    ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
    SECRET_KEY="x",
    INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth", "organization", "assessments", "employees", "accounts"],
)
django.setup()

from django.test.utils import setup_databases

setup_databases(verbosity=0, interactive=False, aliases=["default"])

import assessments.models as am
import organization.models as om

print("Workplace fields", [f.name for f in am.Workplace._meta.get_fields()])
print("SOUTAssessment fields", [f.name for f in am.SOUTAssessment._meta.get_fields()])
print("Workplace reverse names", [r.name for r in am.Workplace._meta.related_objects])
print("SOUTAssessment workplace field related_name", am.SOUTAssessment._meta.get_field("workplace").remote_field.related_name)
