"""Сервисный слой отчётов WorkSafeCenter.

Каждая функция собирает данные отчёта и не зависит от HTTP-запроса.
Параметр ``today`` позволяет получить детерминированный результат
(по умолчанию — локальная дата сервера).

Правила классификации сроков:

* просрочено — дата следующего события строго раньше ``today``;
* истекает — дата следующего события в пределах 30 дней (90 дней для СОУТ);
* наступивший сегодня срок ещё не считается просроченным.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from dateutil.relativedelta import relativedelta
from django.db.models import Count
from django.http import Http404
from django.utils import timezone

from assessments.models import RiskAssessment, SOUTAssessment, Workplace
from documents.models import Document
from employees.models import Employee
from incidents.models import Incident
from medical_checks.models import MedicalCheck
from trainings.models import Instruction, Training, TrainingCategory, TrainingProgram
from trainings.requirements import is_program_required_for_employee
from trainings.services import check_employee_compliance

PLANNING_HORIZON_CHOICES = (3, 6, 12)
DEFAULT_PLANNING_HORIZON = 6
EXPIRY_WARNING_DAYS = 30
SOUT_WARNING_DAYS = 90

SOUT_STATUS_LABELS = {
    'not_conducted': 'Не проводилась',
    'expired': 'Просрочена',
    'warning': 'Истекает',
    'valid': 'Актуальна',
}

DOCUMENT_STATUS_LABELS = {
    'expired': 'Просрочен',
    'expiring': 'Истекает',
    'valid': 'Действует',
    'indefinite': 'Бессрочный',
}

PRIORITY_LABELS = {
    1: 'Критический',
    2: 'Высокий',
    3: 'Средний',
    4: 'Низкий',
    5: 'Плановый',
}


def _resolve_today(today: date | None) -> date:
    return today or timezone.localdate()


def employee_full_name(employee: Employee) -> str:
    """ФИО одной строкой без лишних пробелов."""
    parts = [employee.last_name, employee.first_name, employee.middle_name]
    return ' '.join(part for part in parts if part)


# ---------------------------------------------------------------------------
# Главная страница отчётов
# ---------------------------------------------------------------------------


def get_reports_overview(today: date | None = None) -> dict[str, Any]:
    """Сводные показатели для страницы «Центр отчётов».

    ``overdue_count`` — количество просроченных записей обучения,
    инструктажей и медосмотров у активных сотрудников.
    """
    today = _resolve_today(today)
    active_employees = Employee.objects.filter(
        is_active=True, termination_date__isnull=True)
    overdue_count = (
        Training.objects.filter(
            employee__in=active_employees,
            next_training_date__lt=today).count() +
        Instruction.objects.filter(
            employee__in=active_employees,
            next_training_date__lt=today).count() +
        MedicalCheck.objects.filter(
                employee__in=active_employees,
            next_check_date__lt=today).count())
    # Данные для графиков дашборда: месяцы (обучение/инструктажи/медосмотры по году),
    # распределение уровней рисков и статусов СОУТ — отдельными запросами, без
    # N+1.
    months = list(range(1, 13))
    trainings_by_month = dict(
        Training.objects.filter(
            training_date__year=today.year).values('training_date__month').annotate(
            count=Count('id')).values_list(
                'training_date__month', 'count'))
    instructions_by_month = dict(
        Instruction.objects.filter(
            training_date__year=today.year).values('training_date__month').annotate(
            count=Count('id')).values_list(
                'training_date__month', 'count'))
    medical_by_month = dict(
        MedicalCheck.objects.filter(
            check_date__year=today.year).values('check_date__month').annotate(
            count=Count('id')).values_list(
                'check_date__month',
            'count'))
    risk_levels = dict(
        RiskAssessment.objects.values('risk_level').annotate(
            count=Count('id')).values_list('risk_level', 'count')
    )
    sout_statuses = dict(
        SOUTAssessment.objects.values('status').annotate(
            count=Count('id')).values_list('status', 'count') if False else {}
    )
    # Распределение статусов СОУТ: у рабочего места без оценки — not_conducted,
    # у оценки — вычисляемый sout_status(next_assessment_date, today) в шаблоне;
    # в сервисе отдаём только счётчики по признаку «оценка есть/нет».
    sout_conducted = Workplace.objects.filter(sout__isnull=False).count()
    sout_statuses = {
        'not_conducted': Workplace.objects.filter(sout__isnull=True).count(),
        'conducted': sout_conducted,
    }
    return {
        'total_employees_count': active_employees.count(),
        'total_programs_count': TrainingProgram.objects.count(),
        'overdue_count': overdue_count,
        'incidents_this_year': Incident.objects.filter(
            incident_date__year=today.year).count(),
        'chart_months': months,
        'trainings_by_month': [
            trainings_by_month.get(
                m,
                0) for m in months],
        'instructions_by_month': [
            instructions_by_month.get(
                m,
                0) for m in months],
        'medical_by_month': [
            medical_by_month.get(
                m,
                0) for m in months],
        'risk_levels': risk_levels,
        'sout_statuses': sout_statuses,
        'today': today,
    }


# ---------------------------------------------------------------------------
# Просроченные инструктажи и медосмотры
# ---------------------------------------------------------------------------


@dataclass
class OverdueTrainingItem:
    employee: Employee
    instruction_type: Any
    training_date: date
    next_training_date: date
    days_left: int
    status: str  # 'overdue' | 'expiring'

    @property
    def is_overdue(self) -> bool:
        return self.status == 'overdue'

    @property
    def days_overdue(self) -> int:
        return max(0, -self.days_left)

    @property
    def status_label(self) -> str:
        return 'Просрочен' if self.is_overdue else 'Истекает'


def get_overdue_trainings(today: date | None = None) -> dict[str, Any]:
    """Инструктажи с истёкшим сроком и сроки, истекающие в ближайшие 30 дней."""
    today = _resolve_today(today)
    limit = today + timedelta(days=EXPIRY_WARNING_DAYS)
    instructions = (
        Instruction.objects.filter(
            employee__is_active=True,
            employee__termination_date__isnull=True,
            next_training_date__isnull=False,
            next_training_date__lte=limit,
        ) .select_related(
            'employee',
            'employee__position',
            'employee__department',
            'instruction_type') .order_by(
                'next_training_date',
                'employee__last_name',
                'employee__first_name',
            'pk'))
    items = []
    for instruction in instructions:
        days_left = (instruction.next_training_date - today).days
        items.append(
            OverdueTrainingItem(
                employee=instruction.employee,
                instruction_type=instruction.instruction_type,
                training_date=instruction.training_date,
                next_training_date=instruction.next_training_date,
                days_left=days_left,
                status='overdue' if days_left < 0 else 'expiring',
            )
        )
    expired_count = sum(1 for item in items if item.status == 'overdue')
    return {
        'items': items,
        'stats': {
            'total': len(items),
            'expired_count': expired_count,
            'expiring_count': len(items) - expired_count,
        },
        'today': today,
    }


@dataclass
class OverdueMedicalItem:
    employee: Employee
    medical_check: MedicalCheck
    check_date: date
    next_check_date: date
    days_left: int
    status: str  # 'overdue' | 'expiring'

    @property
    def is_overdue(self) -> bool:
        return self.status == 'overdue'

    @property
    def days_overdue(self) -> int:
        return max(0, -self.days_left)

    @property
    def status_label(self) -> str:
        return 'Просрочен' if self.is_overdue else 'Истекает'


def get_overdue_medical_checks(today: date | None = None) -> dict[str, Any]:
    """Медосмотры с истёкшим сроком и сроки, истекающие в ближайшие 30 дней."""
    today = _resolve_today(today)
    limit = today + timedelta(days=EXPIRY_WARNING_DAYS)
    checks = (
        MedicalCheck.objects.filter(
            employee__is_active=True,
            employee__termination_date__isnull=True,
            next_check_date__isnull=False,
            next_check_date__lte=limit,
        ) .select_related(
            'employee',
            'employee__position',
            'employee__department') .order_by(
                'next_check_date',
                'employee__last_name',
                'employee__first_name',
            'pk'))
    items = []
    for check in checks:
        days_left = (check.next_check_date - today).days
        items.append(
            OverdueMedicalItem(
                employee=check.employee,
                medical_check=check,
                check_date=check.check_date,
                next_check_date=check.next_check_date,
                days_left=days_left,
                status='overdue' if days_left < 0 else 'expiring',
            )
        )
    expired_count = sum(1 for item in items if item.status == 'overdue')
    return {
        'items': items,
        'stats': {
            'total': len(items),
            'expired_count': expired_count,
            'expiring_count': len(items) - expired_count,
        },
        'today': today,
    }


# ---------------------------------------------------------------------------
# Инциденты
# ---------------------------------------------------------------------------


@dataclass
class IncidentStat:
    incident_type: str
    type_name: str
    count: int
    share: float


def get_incident_statistics(today: date | None = None) -> dict[str, Any]:
    """Количество зарегистрированных инцидентов по типам и их доля в %."""
    today = _resolve_today(today)
    rows = (
        Incident.objects.values('incident_type')
        .annotate(count=Count('id'))
        .order_by('incident_type')
    )
    type_names = dict(Incident.INCIDENT_TYPES)
    raw = [(row['incident_type'], row['count']) for row in rows]
    total = sum(count for _, count in raw)
    items = [
        IncidentStat(
            incident_type=code,
            type_name=type_names.get(code, code),
            count=count,
            share=round(count / total * 100, 1) if total else 0,
        )
        for code, count in raw
    ]
    return {
        'items': items,
        'total': total,
        'stats': {'total': total, 'types_count': len(items)},
        'today': today,
    }


# ---------------------------------------------------------------------------
# СОУТ
# ---------------------------------------------------------------------------


@dataclass
class SoutItem:
    workplace: Workplace
    number: str
    position: str
    site: str
    assessment_date: date | None
    next_assessment_date: date | None
    class_conditions: str
    report_number: str
    status: str
    status_label: str


def _sout_status(next_assessment_date: date | None, today: date) -> str:
    if next_assessment_date is None:
        return 'not_conducted'
    if next_assessment_date <= today:
        return 'expired'
    if next_assessment_date <= today + timedelta(days=SOUT_WARNING_DAYS):
        return 'warning'
    return 'valid'


def get_sout_report(today: date | None = None) -> dict[str, Any]:
    """Статус специальной оценки условий труда по рабочим местам."""
    today = _resolve_today(today)
    workplaces = Workplace.objects.select_related(
        'sout', 'position', 'site').order_by(
        'position__name', 'number', 'pk')
    items = []
    stats = {'total': 0, 'not_conducted': 0,
             'expired': 0, 'warning': 0, 'valid': 0}
    for workplace in workplaces:
        sout = getattr(workplace, 'sout', None)
        if sout is None:
            next_date = None
            status = 'not_conducted'
            assessment_date = None
            class_conditions = ''
            report_number = ''
        else:
            next_date = sout.next_assessment_date
            status = _sout_status(next_date, today)
            assessment_date = sout.assessment_date
            class_conditions = sout.get_class_conditions_display()
            report_number = sout.report_number
        stats['total'] += 1
        stats[status] += 1
        items.append(
            SoutItem(
                workplace=workplace,
                number=workplace.number,
                position=workplace.position.name if workplace.position else '',
                site=workplace.site.name if workplace.site else '',
                assessment_date=assessment_date,
                next_assessment_date=next_date,
                class_conditions=class_conditions,
                report_number=report_number,
                status=status,
                status_label=SOUT_STATUS_LABELS[status],
            )
        )
    return {'items': items, 'stats': stats, 'today': today}


# ---------------------------------------------------------------------------
# Документы
# ---------------------------------------------------------------------------


@dataclass
class DocumentItem:
    document: Document
    title: str
    document_type: str
    category: str
    end_date: date | None
    upload_date: date | None
    employee: str
    status: str
    status_label: str


def _document_status(end_date: date | None, today: date) -> str:
    if end_date is None:
        return 'indefinite'
    if end_date < today:
        return 'expired'
    if end_date <= today + timedelta(days=EXPIRY_WARNING_DAYS):
        return 'expiring'
    return 'valid'


def get_documents_report(today: date | None = None) -> dict[str, Any]:
    """Реестр нормативных документов со статусами по сроку действия."""
    today = _resolve_today(today)
    documents = Document.objects.select_related(
        'category', 'employee').order_by(
        'title', 'pk')
    items = []
    stats = {'total': 0, 'expired': 0,
             'expiring': 0, 'valid': 0, 'indefinite': 0}
    for document in documents:
        status = _document_status(document.end_date, today)
        stats['total'] += 1
        stats[status] += 1
        items.append(
            DocumentItem(
                document=document,
                title=document.title,
                document_type=document.get_document_type_display(),
                category=document.category.get_name_display() if document.category else '',
                end_date=document.end_date,
                upload_date=document.upload_date,
                employee=employee_full_name(
                    document.employee) if document.employee else '',
                status=status,
                status_label=DOCUMENT_STATUS_LABELS[status],
            ))
    return {'items': items, 'stats': stats, 'today': today}


# ---------------------------------------------------------------------------
# Профессиональные риски
# ---------------------------------------------------------------------------


@dataclass
class RiskItem:
    risk: RiskAssessment
    number: str
    position: str
    site: str
    hazard_source: str
    event_description: str
    risk_level: str
    risk_level_label: str
    control_measures: str
    last_update: date | None


def get_risks_report(today: date | None = None) -> dict[str, Any]:
    """Оценки профессиональных рисков по рабочим местам."""
    today = _resolve_today(today)
    risks = RiskAssessment.objects.select_related(
        'workplace', 'workplace__position', 'workplace__site'
    ).order_by('workplace__position__name', 'workplace__number', 'pk')
    items = []
    stats = {'total': 0, 'low': 0, 'medium': 0, 'high': 0, 'critical': 0}
    workplace_ids = set()
    for risk in risks:
        workplace = risk.workplace
        stats['total'] += 1
        if risk.risk_level in stats:
            stats[risk.risk_level] += 1
        workplace_ids.add(workplace.pk)
        items.append(
            RiskItem(
                risk=risk,
                number=workplace.number,
                position=workplace.position.name if workplace.position else '',
                site=workplace.site.name if workplace.site else '',
                hazard_source=risk.hazard_source,
                event_description=risk.event_description,
                risk_level=risk.risk_level,
                risk_level_label=risk.get_risk_level_display(),
                control_measures=risk.control_measures,
                last_update=risk.last_update,
            )
        )
    stats['workplaces'] = len(workplace_ids)
    return {'items': items, 'stats': stats, 'today': today}


# ---------------------------------------------------------------------------
# Соответствие требованиям
# ---------------------------------------------------------------------------


@dataclass
class ComplianceEmployeeIssue:
    """Сотрудник, требующий внимания, с количеством проблем по разделам."""

    id: int
    last_name: str
    first_name: str
    middle_name: str
    position: str
    department: str
    expired_programs: int
    missing_programs: int
    expired_instructions: int
    missing_instructions: int
    status: str  # 'violation' | 'warning'

    @property
    def full_name(self) -> str:
        parts = [self.last_name, self.first_name, self.middle_name]
        return ' '.join(part for part in parts if part)

    @property
    def status_label(self) -> str:
        return 'Нарушение' if self.status == 'violation' else 'Предупреждение'


def _classify_compliance(compliance: dict[str, list]) -> tuple[str, int]:
    """Возвращает (статус, число проблем).

    * ``violation`` — есть просроченные программы/инструктажи или отсутствует
      обязательная программа обучения;
    * ``warning`` — нарушений нет, но не проведены обязательные инструктажи;
    * ``ok`` — замечаний нет.
    """
    counts = (
        len(compliance['expired_programs'])
        + len(compliance['missing_programs'])
        + len(compliance['expired_instructions'])
        + len(compliance['missing_instructions'])
    )
    if compliance['expired_programs'] or compliance['missing_programs'] or compliance['expired_instructions']:
        return 'violation', counts
    if compliance['missing_instructions']:
        return 'warning', counts
    return 'ok', 0


def get_compliance_dashboard(today: date | None = None) -> dict[str, Any]:
    """Сводная панель соответствия активных сотрудников требованиям.

    Каждый активный сотрудник попадает ровно в одну категорию:
    ``compliant_count + violations_count + warnings_count == total_employees``.
    """
    today = _resolve_today(today)
    employees = (
        Employee.objects.filter(is_active=True, termination_date__isnull=True)
        .select_related('position', 'department')
        .order_by('last_name', 'first_name', 'middle_name', 'pk')
    )
    total = 0
    compliant_count = 0
    violations_count = 0
    warnings_count = 0
    issues: list[ComplianceEmployeeIssue] = []
    for employee in employees:
        total += 1
        compliance = check_employee_compliance(employee, today=today)
        status, _count = _classify_compliance(compliance)
        if status == 'ok':
            compliant_count += 1
            continue
        if status == 'violation':
            violations_count += 1
        else:
            warnings_count += 1
        issues.append(
            ComplianceEmployeeIssue(
                id=employee.pk,
                last_name=employee.last_name,
                first_name=employee.first_name,
                middle_name=employee.middle_name,
                position=employee.position.name if employee.position else '',
                department=employee.department.name if employee.department else '',
                expired_programs=len(
                    compliance['expired_programs']),
                missing_programs=len(
                    compliance['missing_programs']),
                expired_instructions=len(
                    compliance['expired_instructions']),
                missing_instructions=len(
                    compliance['missing_instructions']),
                status=status,
            ))
    return {
        'total_employees': total,
        'compliant_count': compliant_count,
        'violations_count': violations_count,
        'warnings_count': warnings_count,
        'compliance_rate': round(
            compliant_count / total * 100,
            1) if total else 0,
        'employees_with_issues': issues,
        'today': today,
    }


def get_compliance_employee(
        employee_pk: Any, today: date | None = None) -> dict[str, Any] | None:
    """Детальная проверка одного сотрудника. ``None`` — сотрудник не найден."""
    today = _resolve_today(today)
    employee = (
        Employee.objects.select_related(
            'position', 'department').filter(pk=employee_pk).first()
    )
    if employee is None:
        return None
    compliance = check_employee_compliance(employee, today=today)
    issues_total = sum(len(compliance[key]) for key in (
        'expired_programs', 'missing_programs', 'expired_instructions', 'missing_instructions'))
    return {
        'employee': employee,
        'compliance': compliance,
        'issues_total': issues_total,
        'today': today,
    }


# ---------------------------------------------------------------------------
# План-график обучения
# ---------------------------------------------------------------------------


def _calculate_priority(employee, program, expiry_date, today):
    """Приоритет обучения: 1 — критический, 5 — плановый.

    Без даты окончания (обучение ещё не пройдено) — высокий приоритет (2).
    """
    if not expiry_date:
        return 2

    days_until_expiry = (expiry_date - today).days

    if days_until_expiry < 0:
        return 1
    if days_until_expiry <= 30:
        return 2
    if days_until_expiry <= 60:
        return 3
    if days_until_expiry <= 90:
        return 4
    return 5


def _parse_horizon(raw: Any) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_PLANNING_HORIZON
    if value not in PLANNING_HORIZON_CHOICES:
        return DEFAULT_PLANNING_HORIZON
    return value


def get_training_plan(params: Any = None, today: date |
                      None = None) -> dict[str, Any]:
    """План-график обучения с фильтрами по программе, категории и горизонту.

    ``params`` — QueryDict или обычный словарь с ключами ``program``,
    ``category`` и ``horizon`` (3/6/12 месяцев). Неизвестная программа — 404,
    некорректный горизонт — значение по умолчанию (6 месяцев).
    """
    today = _resolve_today(today)
    params = params or {}
    planning_horizon_months = _parse_horizon(params.get('horizon'))
    selected_category = str(params.get('category') or '').strip()
    raw_program = str(params.get('program') or '').strip()

    categories = list(TrainingCategory.objects.filter(is_active=True))
    programs_qs = TrainingProgram.objects.select_related(
        'category').prefetch_related('target_positions')
    selected_program = None
    if raw_program:
        try:
            selected_program = programs_qs.get(pk=int(raw_program))
        except (TypeError, ValueError, TrainingProgram.DoesNotExist):
            raise Http404('Программа обучения не найдена')
        programs_qs = programs_qs.filter(pk=selected_program.pk)
    elif selected_category:
        programs_qs = programs_qs.filter(category__code=selected_category)
    programs = list(programs_qs)

    employees = list(
        Employee.objects.filter(is_active=True, termination_date__isnull=True)
        .select_related('position', 'department')
        .order_by('last_name', 'first_name', 'middle_name', 'pk')
    )

    # Последнее обучение по каждой паре «сотрудник — программа»: один запрос.
    latest_trainings: dict[tuple[int, int], Training] = {}
    if employees and programs:
        trainings = (
            Training.objects.filter(
                employee_id__in=[
                    employee.pk for employee in employees],
                program_id__in=[
                    program.pk for program in programs],
            ) .only(
                'id',
                'employee_id',
                'program_id',
                'training_date',
                'next_training_date') .order_by(
                'employee_id',
                'program_id',
                '-training_date',
                '-pk'))
        for training in trainings:
            latest_trainings.setdefault(
                (training.employee_id, training.program_id), training)

    horizon_date = today + relativedelta(months=planning_horizon_months)
    items: list[dict[str, Any]] = []
    for employee in employees:
        for program in programs:
            if not is_program_required_for_employee(employee, program):
                continue
            last_training = latest_trainings.get((employee.pk, program.pk))
            if last_training is None:
                items.append({'employee': employee,
                              'program': program,
                              'reason': 'Первичное обучение (не пройдено)',
                              'expiry_date': None,
                              'last_training_date': None,
                              'priority': _calculate_priority(employee,
                                                              program,
                                                              None,
                                                              today),
                              })
                continue
            expiry_date = last_training.next_training_date
            # Периодичность не требуется либо срок ещё за пределами горизонта.
            if expiry_date is None or expiry_date > horizon_date:
                continue
            if expiry_date < today:
                reason = f"Просрочено (истекло {
                    expiry_date.strftime('%d.%m.%Y')})"
            else:
                reason = f"Истекает {expiry_date.strftime('%d.%m.%Y')}"
            items.append({'employee': employee,
                          'program': program,
                          'reason': reason,
                          'expiry_date': expiry_date,
                          'last_training_date': last_training.training_date,
                          'priority': _calculate_priority(employee,
                                                          program,
                                                          expiry_date,
                                                          today),
                          })

    items.sort(
        key=lambda item: (
            item['priority'],
            item['expiry_date'] or today,
            item['employee'].last_name,
            item['employee'].first_name,
            item['program'].name,
        )
    )

    month_ahead = today + timedelta(days=30)
    overdue_count = sum(
        1 for item in items if item['expiry_date'] is not None and item['expiry_date'] < today)
    expiring_soon_count = sum(
        1
        for item in items
        if item['expiry_date'] is not None and today <= item['expiry_date'] <= month_ahead
    )

    return {
        'items': items,
        'programs': programs,
        'categories': categories,
        'selected_program': selected_program,
        'selected_category': selected_category,
        'planning_horizon_months': planning_horizon_months,
        'overdue_count': overdue_count,
        'expiring_soon_count': expiring_soon_count,
        'total': len(items),
        'today': today,
    }
