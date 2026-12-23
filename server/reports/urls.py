from django.urls import path

from .views import (
    ComplianceDashboardView,
    ComplianceReportView,
    export_compliance_dashboard,
    export_compliance_employee,
    export_documents_report,
    export_incident_statistics,
    export_overdue_medical_checks,
    export_overdue_trainings,
    export_risks_report,
    export_sout_report,
    export_training_plan_excel,
    incident_statistics_report,
    overdue_medical_checks_report,
    overdue_trainings_report,
    reports_index,
    risks_report,
    sout_report,
    documents_report,
    training_plan_report,
)

app_name = 'reports'

urlpatterns = [
    path('', reports_index, name='reports_index'),
    path('overdue-trainings/', overdue_trainings_report, name='overdue_trainings_report'),
    path('overdue-trainings/export/<str:format>/', export_overdue_trainings, name='overdue_trainings_export'),
    path('overdue-medical-checks/', overdue_medical_checks_report, name='overdue_medical_checks_report'),
    path('overdue-medical-checks/export/<str:format>/', export_overdue_medical_checks, name='overdue_medical_checks_export'),
    path('incident-statistics/', incident_statistics_report, name='incident_statistics_report'),
    path('incident-statistics/export/<str:format>/', export_incident_statistics, name='incident_statistics_export'),
    path('training-plan/', training_plan_report, name='training_plan_report'),
    path('training-plan/export/', export_training_plan_excel, name='training_plan_export'),
    path('sout/', sout_report, name='sout_report'),
    path('sout/export/<str:format>/', export_sout_report, name='sout_export'),
    path('documents/', documents_report, name='documents_report'),
    path('documents/export/<str:format>/', export_documents_report, name='documents_export'),
    path('risks/', risks_report, name='risks_report'),
    path('risks/export/<str:format>/', export_risks_report, name='risks_export'),
    path('compliance/', ComplianceDashboardView.as_view(), name='compliance_dashboard'),
    path('compliance/export/<str:format>/', export_compliance_dashboard, name='compliance_export'),
    path('compliance/employee/<int:employee_pk>/', ComplianceReportView.as_view(), name='compliance_report'),
    path('compliance/employee/<int:employee_pk>/export/<str:format>/', export_compliance_employee, name='compliance_employee_export'),
]
