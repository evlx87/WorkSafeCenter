"""Описания отчётов WorkSafeCenter для экспорта в XLSX/PDF.

Модуль превращает результат функций :mod:`reports.services` в
:class:`reports.exports.ReportDocument`. Никаких сетевых запросов и
обращений к внешним ресурсам здесь нет.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from organization.models import OrganizationSafetyInfo

from .exports import ReportDocument
from .services import PRIORITY_LABELS, employee_full_name


def organization_subtitle() -> str:
    """Реквизиты организации одной строкой; пустая строка, если данных нет."""
    info = OrganizationSafetyInfo.objects.filter(pk=1).first()
    if info is None or not info.name_full:
        return ''
    parts = [info.name_full]
    for label, value in (
            ('ИНН', info.inn), ('КПП', info.kpp), ('ОГРН', info.ogrn)):
        if value:
            parts.append(f'{label} {value}')
    return ' · '.join(parts)


def _document(
    *,
    title: str,
    columns: list[str],
    rows: list[list[Any]],
    summary: list[tuple[str, Any]],
    filename_stem: str,
    today: date,
    notes: list[str] | None = None,
    subtitle: str | None = None,
) -> ReportDocument:
    return ReportDocument(
        title=title,
        subtitle=organization_subtitle() if subtitle is None else subtitle,
        columns=columns,
        rows=rows,
        summary=[(label, str(value)) for label, value in summary],
        notes=list(notes or []),
        filename_stem=filename_stem,
        generated_at=today,
    )


def _employee_columns() -> list[str]:
    return ['ФИО', 'Должность', 'Отдел']


def _employee_row(employee) -> list[Any]:
    return [
        employee_full_name(employee),
        employee.position.name if employee.position else '',
        employee.department.name if employee.department else '',
    ]


# ---------------------------------------------------------------------------
# План-график обучения
# ---------------------------------------------------------------------------


def build_training_plan_document(plan: dict[str, Any]) -> ReportDocument:
    rows = []
    for item in plan['items']:
        employee = item['employee']
        program = item['program']
        rows.append([
            PRIORITY_LABELS.get(
                item['priority'], f"Приоритет {item['priority']}"),
            *_employee_row(employee),
            program.name,
            program.category.name if program.category else '',
            item['last_training_date'] or 'Не пройдено',
            item['expiry_date'] or '',
            item['reason'],
        ])
    notes = []
    if plan.get('selected_program'):
        notes.append(f"Программа: {plan['selected_program'].name}.")
    elif plan.get('selected_category'):
        notes.append(f"Категория обучения: {plan['selected_category']}.")
    notes.append(
        f"Горизонт планирования: {plan['planning_horizon_months']} мес.")
    return _document(
        title='План-график обучения',
        columns=[
            'Приоритет', 'ФИО', 'Должность', 'Отдел', 'Программа обучения',
            'Категория', 'Последнее обучение', 'Срок действия', 'Причина',
        ],
        rows=rows,
        summary=[
            ('Просрочено', plan['overdue_count']),
            ('Истекает в ближайшие 30 дней', plan['expiring_soon_count']),
            ('Всего в плане', plan['total']),
        ],
        notes=notes,
        filename_stem='training-plan',
        today=plan['today'],
    )


# ---------------------------------------------------------------------------
# Просроченные инструктажи и медосмотры
# ---------------------------------------------------------------------------


def build_overdue_trainings_document(report: dict[str, Any]) -> ReportDocument:
    rows = []
    for item in report['items']:
        rows.append([
            *_employee_row(item.employee),
            item.instruction_type.name,
            item.training_date,
            item.next_training_date,
            item.days_overdue if item.is_overdue else -item.days_left,
            item.status_label,
        ])
    stats = report['stats']
    return _document(
        title='Просроченные инструктажи',
        columns=[
            'ФИО', 'Должность', 'Отдел', 'Инструктаж', 'Дата проведения',
            'Следующий срок', 'Просрочка (дней)', 'Статус',
        ],
        rows=rows,
        summary=[
            ('Просрочено', stats['expired_count']),
            ('Истекает в ближайшие 30 дней', stats['expiring_count']),
            ('Всего записей', stats['total']),
        ],
        notes=[
            'В колонке «Просрочка (дней)» отрицательное значение — дней до истечения срока.'],
        filename_stem='overdue-trainings',
        today=report['today'],
    )


def build_overdue_medical_checks_document(
        report: dict[str, Any]) -> ReportDocument:
    rows = []
    for item in report['items']:
        rows.append([
            *_employee_row(item.employee),
            item.check_date,
            item.next_check_date,
            item.days_overdue if item.is_overdue else -item.days_left,
            item.status_label,
        ])
    stats = report['stats']
    return _document(
        title='Медицинские осмотры',
        columns=[
            'ФИО', 'Должность', 'Отдел', 'Дата осмотра', 'Следующий осмотр',
            'Просрочка (дней)', 'Статус',
        ],
        rows=rows,
        summary=[
            ('Просрочено', stats['expired_count']),
            ('Истекает в ближайшие 30 дней', stats['expiring_count']),
            ('Всего записей', stats['total']),
        ],
        notes=[
            'В колонке «Просрочка (дней)» отрицательное значение — дней до истечения срока.'],
        filename_stem='overdue-medical-checks',
        today=report['today'],
    )


# ---------------------------------------------------------------------------
# Инциденты
# ---------------------------------------------------------------------------


def build_incident_statistics_document(
        report: dict[str, Any]) -> ReportDocument:
    rows = [
        [item.type_name, item.count, item.share]
        for item in report['items']
    ]
    return _document(
        title='Статистика по инцидентам',
        columns=['Тип инцидента', 'Количество', 'Доля, %'],
        rows=rows,
        summary=[
            ('Всего инцидентов', report['total']),
            ('Видов инцидентов', report['stats']['types_count']),
        ],
        notes=['Доля рассчитана от общего числа зарегистрированных инцидентов.'],
        filename_stem='incident-statistics',
        today=report['today'],
    )


# ---------------------------------------------------------------------------
# СОУТ
# ---------------------------------------------------------------------------


def build_sout_document(report: dict[str, Any]) -> ReportDocument:
    rows = []
    for item in report['items']:
        rows.append([
            item.number,
            item.position,
            item.site,
            item.assessment_date or '',
            item.next_assessment_date or '',
            item.class_conditions,
            item.report_number,
            item.status_label,
        ])
    stats = report['stats']
    return _document(
        title='Специальная оценка условий труда',
        columns=[
            '№ рабочего места', 'Должность', 'Площадка', 'Дата СОУТ',
            'Следующая оценка', 'Класс условий труда', 'Номер отчёта', 'Статус',
        ],
        rows=rows,
        summary=[
            ('Всего рабочих мест', stats['total']),
            ('Не проводилась', stats['not_conducted']),
            ('Просрочена', stats['expired']),
            ('Истекает в ближайшие 90 дней', stats['warning']),
            ('Актуальна', stats['valid']),
        ],
        notes=[
            'Срок действия результатов СОУТ — 5 лет; за 90 дней до истечения статус «Истекает».'],
        filename_stem='sout-report',
        today=report['today'],
    )


# ---------------------------------------------------------------------------
# Документы
# ---------------------------------------------------------------------------


def build_documents_document(report: dict[str, Any]) -> ReportDocument:
    rows = []
    for item in report['items']:
        rows.append([
            item.title,
            item.document_type,
            item.category,
            item.end_date or '',
            item.upload_date or '',
            item.employee,
            item.status_label,
        ])
    stats = report['stats']
    return _document(
        title='Реестр нормативных документов',
        columns=[
            'Название', 'Тип документа', 'Категория', 'Срок действия до',
            'Дата загрузки', 'Работник', 'Статус',
        ],
        rows=rows,
        summary=[
            ('Всего документов', stats['total']),
            ('Просрочено', stats['expired']),
            ('Истекает в ближайшие 30 дней', stats['expiring']),
            ('Действует', stats['valid']),
            ('Бессрочные', stats['indefinite']),
        ],
        filename_stem='documents-report',
        today=report['today'],
    )


# ---------------------------------------------------------------------------
# Риски
# ---------------------------------------------------------------------------


def build_risks_document(report: dict[str, Any]) -> ReportDocument:
    rows = []
    for item in report['items']:
        rows.append([
            item.number,
            item.position,
            item.site,
            item.hazard_source,
            item.event_description,
            item.risk_level_label,
            item.control_measures,
            item.last_update or '',
        ])
    stats = report['stats']
    return _document(
        title='Профессиональные риски',
        columns=[
            '№ рабочего места', 'Должность', 'Площадка', 'Источник опасности',
            'Опасное событие', 'Уровень риска', 'Меры управления', 'Дата оценки',
        ],
        rows=rows,
        summary=[
            ('Всего оценок рисков', stats['total']),
            ('Рабочих мест с оценками', stats['workplaces']),
            ('Низкий уровень', stats['low']),
            ('Средний уровень', stats['medium']),
            ('Высокий уровень', stats['high']),
            ('Критический уровень', stats['critical']),
        ],
        filename_stem='risks-report',
        today=report['today'],
    )


# ---------------------------------------------------------------------------
# Соответствие требованиям
# ---------------------------------------------------------------------------


def build_compliance_dashboard_document(
        report: dict[str, Any]) -> ReportDocument:
    rows = []
    for item in report['employees_with_issues']:
        rows.append([
            item.full_name,
            item.position,
            item.department,
            item.expired_programs,
            item.missing_programs,
            item.expired_instructions,
            item.missing_instructions,
            item.status_label,
        ])
    return _document(
        title='Панель соответствия требованиям',
        columns=[
            'ФИО', 'Должность', 'Отдел', 'Просрочено программ', 'Отсутствует программ',
            'Просрочено инструктажей', 'Отсутствует инструктажей', 'Статус',
        ],
        rows=rows,
        summary=[
            ('Всего сотрудников', report['total_employees']),
            ('Соответствуют требованиям', report['compliant_count']),
            ('Нарушения', report['violations_count']),
            ('Предупреждения', report['warnings_count']),
            ('Уровень соответствия, %', report['compliance_rate']),
        ],
        notes=[
            'Нарушение — просроченные программы или инструктажи либо отсутствие обязательной программы обучения.',
            'Предупреждение — отсутствуют обязательные инструктажи при отсутствии других замечаний.',
        ],
        filename_stem='compliance-dashboard',
        today=report['today'],
    )


def build_compliance_employee_document(
        report: dict[str, Any]) -> ReportDocument:
    employee = report['employee']
    compliance = report['compliance']
    rows: list[list[Any]] = []
    for item in compliance['expired_programs']:
        rows.append([
            'Программа обучения', item['program'].name, 'Просрочено',
            item.get('expired_date') or '', item['reason'],
        ])
    for item in compliance['missing_programs']:
        rows.append([
            'Программа обучения', item['program'].name, 'Отсутствует',
            item.get('deadline') or '', item['reason'],
        ])
    for item in compliance['expired_instructions']:
        rows.append([
            'Инструктаж', item['type'].name, 'Просрочено',
            item.get('expired_date') or '', item['reason'],
        ])
    for item in compliance['missing_instructions']:
        rows.append([
            'Инструктаж', item['type'].name, 'Отсутствует',
            item.get('deadline') or '', item['reason'],
        ])
    return _document(
        title='Отчёт по соответствию требованиям',
        subtitle=f'{employee_full_name(employee)} · {organization_subtitle()}' if organization_subtitle(
        ) else employee_full_name(employee),
        columns=['Вид требования', 'Объект', 'Состояние', 'Срок', 'Причина'],
        rows=rows,
        summary=[
            ('Сотрудник', employee_full_name(employee)),
            ('Должность', employee.position.name if employee.position else ''),
            ('Отдел', employee.department.name if employee.department else ''),
            ('Просрочено программ', len(compliance['expired_programs'])),
            ('Отсутствует программ', len(compliance['missing_programs'])),
            ('Просрочено инструктажей', len(
                compliance['expired_instructions'])),
            ('Отсутствует инструктажей', len(
                compliance['missing_instructions'])),
            ('Всего проблем', report['issues_total']),
        ],
        notes=['Сотрудник соответствует требованиям.' if report['issues_total']
               == 0 else 'Требуются действия по устранению замечаний.'],
        filename_stem=f'compliance-report-{employee.pk}',
        today=report['today'],
    )
