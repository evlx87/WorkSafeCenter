"""HTTP-представления отчётов WorkSafeCenter.

Представления тонкие: получают данные из :mod:`reports.services`, для
экспорта строят :class:`reports.exports.ReportDocument` в
:mod:`reports.documents` и возвращают ответ через ``build_response``.
"""

from django.shortcuts import get_object_or_404, render
from django.views import View

from accounts.access import role_required
from accounts.models import ROLE_ADMIN, ROLE_ENGINEER, ROLE_SPECIALIST

from employees.models import Employee

from .documents import (
    build_compliance_dashboard_document,
    build_compliance_employee_document,
    build_documents_document,
    build_incident_statistics_document,
    build_overdue_medical_checks_document,
    build_overdue_trainings_document,
    build_risks_document,
    build_sout_document,
    build_training_plan_document,
)
from .exports import build_response
from .services import (
    _calculate_priority,  # noqa: F401 — реэкспорт для обратной совместимости
    get_compliance_dashboard,
    get_compliance_employee,
    get_documents_report,
    get_incident_statistics,
    get_overdue_medical_checks,
    get_overdue_trainings,
    get_reports_overview,
    get_risks_report,
    get_sout_report,
    get_training_plan,
)

REPORT_ROLES = (ROLE_SPECIALIST, ROLE_ENGINEER, ROLE_ADMIN)
report_access = role_required(*REPORT_ROLES)

__all__ = [
    'reports_index',
    'overdue_trainings_report',
    'export_overdue_trainings',
    'overdue_medical_checks_report',
    'export_overdue_medical_checks',
    'incident_statistics_report',
    'export_incident_statistics',
    'training_plan_report',
    'export_training_plan_excel',
    'sout_report',
    'export_sout_report',
    'documents_report',
    'export_documents_report',
    'risks_report',
    'export_risks_report',
    'ComplianceDashboardView',
    'export_compliance_dashboard',
    'ComplianceReportView',
    'export_compliance_employee',
    '_calculate_priority',
]


@report_access
def reports_index(request):
    """Главная страница центра отчётов со сводными показателями."""
    return render(
        request,
        'reports/reports_index.html',
        get_reports_overview())


@report_access
def overdue_trainings_report(request):
    return render(
        request,
        'reports/overdue_trainings.html',
        get_overdue_trainings())


@report_access
def export_overdue_trainings(request, format=None):
    return build_response(
        build_overdue_trainings_document(
            get_overdue_trainings()), format)


@report_access
def overdue_medical_checks_report(request):
    return render(
        request,
        'reports/overdue_medical_checks.html',
        get_overdue_medical_checks())


@report_access
def export_overdue_medical_checks(request, format=None):
    return build_response(
        build_overdue_medical_checks_document(
            get_overdue_medical_checks()), format
    )


@report_access
def incident_statistics_report(request):
    return render(
        request,
        'reports/incident_statistics.html',
        get_incident_statistics())


@report_access
def export_incident_statistics(request, format=None):
    return build_response(
        build_incident_statistics_document(
            get_incident_statistics()), format)


@report_access
def training_plan_report(request):
    """План-график обучения с фильтрами по программе, категории и горизонту."""
    return render(
        request,
        'reports/training_plan.html',
        get_training_plan(
            request.GET))


@report_access
def export_training_plan_excel(request):
    """Экспорт плана обучения (по умолчанию XLSX; ``?format=pdf`` — PDF)."""
    plan = get_training_plan(request.GET)
    return build_response(
        build_training_plan_document(plan),
        request.GET.get('format'))


@report_access
def sout_report(request):
    return render(request, 'reports/sout_report.html', get_sout_report())


@report_access
def export_sout_report(request, format=None):
    return build_response(build_sout_document(get_sout_report()), format)


@report_access
def documents_report(request):
    return render(
        request,
        'reports/documents_report.html',
        get_documents_report())


@report_access
def export_documents_report(request, format=None):
    return build_response(
        build_documents_document(
            get_documents_report()), format)


@report_access
def risks_report(request):
    return render(request, 'reports/risks_report.html', get_risks_report())


@report_access
def export_risks_report(request, format=None):
    return build_response(build_risks_document(get_risks_report()), format)


@report_access
class ComplianceDashboardView(View):
    """Сводная панель соответствия сотрудников требованиям."""

    template_name = 'reports/compliance_dashboard.html'

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name, get_compliance_dashboard())


@report_access
def export_compliance_dashboard(request, format=None):
    return build_response(
        build_compliance_dashboard_document(
            get_compliance_dashboard()), format)


@report_access
class ComplianceReportView(View):
    """Отчёт по соответствию конкретного сотрудника."""

    template_name = 'reports/compliance_report.html'

    def get(self, request, *args, **kwargs):
        report = get_compliance_employee(kwargs['employee_pk'])
        if report is None:
            get_object_or_404(Employee, pk=kwargs['employee_pk'])
        return render(request, self.template_name, report)


@report_access
def export_compliance_employee(request, employee_pk, format=None):
    report = get_compliance_employee(employee_pk)
    if report is None:
        get_object_or_404(Employee, pk=employee_pk)
    return build_response(build_compliance_employee_document(report), format)
