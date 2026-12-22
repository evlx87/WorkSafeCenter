from django import template

from accounts.access import role_in
from accounts.models import ROLE_ADMIN, ROLE_ENGINEER, ROLE_SPECIALIST

register = template.Library()


@register.filter
def can_view_reports(user):
    """Совпадает с политикой доступа reports.views.REPORT_ROLES."""
    return role_in(ROLE_SPECIALIST, ROLE_ENGINEER, ROLE_ADMIN)(user)
