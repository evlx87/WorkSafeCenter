"""Экспорт отчётов WorkSafeCenter в Excel и PDF.

Модуль не зависит от конкретных отчётов: представления и сервисы формируют
:class:`ReportDocument`, а здесь он превращается в XLSX или PDF. Все ресурсы
(включая шрифты с кириллицей) берутся из репозитория или локальной системы,
поэтому сеть для формирования документов не требуется.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any, Sequence
from xml.sax.saxutils import escape

from django.conf import settings
from django.http import HttpResponse, HttpResponseBadRequest
from django.utils import timezone
from django.utils.http import content_disposition_header
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape as landscape_page, portrait as portrait_page
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

logger = logging.getLogger(__name__)

XLSX_CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
PDF_CONTENT_TYPE = 'application/pdf'
SUPPORTED_FORMATS = ('xlsx', 'pdf')

# Кириллица, знаки препинания и символы, которые встречаются в отчётах.
_REQUIRED_GLYPHS = 'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя№—–«»…€'
_CYRILLIC_RE = re.compile('[А-Яа-яЁё]')
_DATE_FORMAT = '%d.%m.%Y'


class UnsupportedFormat(ValueError):
    """Запрошенный формат экспорта не поддерживается."""


@dataclass
class ReportDocument:
    """Формат-независимое описание отчёта для экспорта.

    ``rows`` содержат «сырые» значения (строки, числа, даты) — каждый
    экспортёр сам отвечает за их корректное представление.
    """

    title: str
    columns: list[str]
    rows: list[list[Any]] = field(default_factory=list)
    subtitle: str = ''
    summary: list[tuple[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    #: ``None`` — ориентация подбирается автоматически по числу колонок.
    landscape: bool | None = None
    filename_stem: str = 'report'
    generated_at: date | None = None

    def file_name(self, fmt: str) -> str:
        day = (self.generated_at or timezone.localdate()).strftime('%Y-%m-%d')
        return f'{self.filename_stem}-{day}.{fmt}'


def normalize_format(fmt: str | None, default: str = 'xlsx') -> str:
    """Приводит формат к нижнему регистру и проверяет его поддержку."""
    value = (fmt or default).strip().lower()
    if value not in SUPPORTED_FORMATS:
        raise UnsupportedFormat(value)
    return value


def format_date(value: Any) -> str:
    """Единое текстовое представление дат для HTML/PDF-выводов."""
    if value is None:
        return ''
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            return timezone.localtime(value).strftime(_DATE_FORMAT)
        return value.strftime(_DATE_FORMAT)
    if isinstance(value, date):
        return value.strftime(_DATE_FORMAT)
    return str(value)


def _clean_text(value: Any) -> str:
    """Строковое представление значения для ячеек PDF/Excel."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'Да' if value else 'Нет'
    if isinstance(value, (date, datetime)):
        return format_date(value)
    return str(value)


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

_THIN = Side(style='thin', color='A6A6A6')
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_HEADER_FILL = PatternFill('solid', fgColor='D3D3D3')
_TITLE_FONT = Font(name='Calibri', size=14, bold=True, color='1F3A5F')
_SUBTITLE_FONT = Font(name='Calibri', size=10, color='404040')
_META_FONT = Font(name='Calibri', size=9, color='595959')
_HEADER_FONT = Font(name='Calibri', size=10, bold=True, color='1A1A1A')
_BODY_FONT = Font(name='Calibri', size=10, color='1A1A1A')
_LABEL_FONT = Font(name='Calibri', size=10, bold=True)


def _sheet_title(title: str) -> str:
    """Заголовок листа Excel: без запрещённых символов, не длиннее 31 знака."""
    cleaned = ''.join(
        ch for ch in title if ch not in '[]:*?/\\').strip() or 'Отчёт'
    return cleaned[:31]


def _excel_value(value: Any) -> Any:
    """Значение для ячейки Excel: даты — как даты, числа — как числа."""
    if value is None or value == '':
        return None
    if isinstance(value, bool):
        return 'Да' if value else 'Нет'
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime, int, float, str)):
        return value
    return str(value)


def _column_widths(rows: Sequence[Sequence[Any]],
                   columns: Sequence[str]) -> list[int]:
    """Оценка ширины колонок по содержимому (от 10 до 50 знаков)."""
    widths = []
    for index, header in enumerate(columns):
        longest = len(str(header))
        for row in rows:
            if index < len(row):
                for line in _clean_text(row[index]).splitlines() or ['']:
                    longest = max(longest, len(line))
        widths.append(max(10, min(50, longest + 2)))
    return widths


def _estimate_row_height(
        values: Sequence[Any],
        widths: Sequence[int]) -> float:
    """Высота строки при переносе текста (Excel не пересчитывает её сам)."""
    lines = 1
    for value, width in zip(values, widths):
        text = _clean_text(value)
        if not text:
            continue
        chars_per_line = max(8, width - 2)
        count = sum(max(1, -(-len(line) // chars_per_line))
                    for line in text.splitlines() or [''])
        lines = max(lines, count)
    return min(120.0, max(16.0, 15.0 * min(lines, 7)))


def render_xlsx(report: ReportDocument) -> bytes:
    """Формирует книгу Excel: шапка, сводка, таблица с границами и фильтром."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = _sheet_title(report.title)
    last_col = max(1, len(report.columns))
    last_letter = get_column_letter(last_col)

    def merged_row(row_number: int, value: str, font: Font) -> None:
        cell = sheet.cell(row=row_number, column=1, value=value)
        cell.font = font
        cell.alignment = Alignment(horizontal='left', vertical='center')
        if last_col > 1:
            sheet.merge_cells(f'A{row_number}:{last_letter}{row_number}')

    row_number = 1
    merged_row(row_number, report.title, _TITLE_FONT)
    sheet.row_dimensions[row_number].height = 24
    row_number += 1

    if report.subtitle:
        merged_row(row_number, report.subtitle, _SUBTITLE_FONT)
        sheet.row_dimensions[row_number].height = 18
        row_number += 1

    generated = report.generated_at or timezone.localdate()
    merged_row(
        row_number, f'Дата формирования: {format_date(generated)}', _META_FONT)
    row_number += 2  # одна пустая строка после шапки

    # Сводка: «Показатель | Значение».
    if report.summary:
        for label, value in report.summary:
            label_cell = sheet.cell(row=row_number, column=1, value=label)
            label_cell.font = _LABEL_FONT
            label_cell.alignment = Alignment(vertical='center')
            value_cell = sheet.cell(
                row=row_number, column=2, value=_clean_text(value))
            value_cell.font = _BODY_FONT
            value_cell.alignment = Alignment(
                horizontal='left', vertical='center')
            row_number += 1
        row_number += 1

    header_row = row_number
    for index, header in enumerate(report.columns, start=1):
        cell = sheet.cell(row=header_row, column=index, value=str(header))
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.border = _BORDER
        cell.alignment = Alignment(
            horizontal='left', vertical='center', wrap_text=True)
    longest_header = max((len(str(header))
                         for header in report.columns), default=10)
    sheet.row_dimensions[header_row].height = 30 if longest_header <= 30 else 44

    widths = _column_widths(report.rows, report.columns)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    data_row = header_row
    for row in report.rows:
        data_row += 1
        values = list(row)[:last_col] + [None] * max(0, last_col - len(row))
        for index, raw in enumerate(values, start=1):
            value = _excel_value(raw)
            cell = sheet.cell(row=data_row, column=index, value=value)
            cell.border = _BORDER
            cell.font = _BODY_FONT
            if isinstance(value, (date, datetime)):
                cell.number_format = 'DD.MM.YYYY'
                cell.alignment = Alignment(horizontal='left', vertical='top')
            elif isinstance(value, (int, float)):
                cell.number_format = '#,##0' if isinstance(
                    value, int) else '#,##0.00'
                cell.alignment = Alignment(horizontal='right', vertical='top')
            else:
                cell.alignment = Alignment(
                    horizontal='left', vertical='top', wrap_text=True)
        sheet.row_dimensions[data_row].height = _estimate_row_height(
            values, widths)

    # Автофильтр и закрепление шапки — только когда есть строка заголовков.
    sheet.auto_filter.ref = f'A{header_row}:{last_letter}{
        max(
            header_row,
            data_row)}'
    sheet.freeze_panes = f'A{header_row + 1}'

    # Печать: ориентация по ширине таблицы, вписывание по ширине страницы.
    sheet.page_setup.orientation = 'landscape' if _is_landscape(
        report) else 'portrait'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = f'{header_row}:{header_row}'
    sheet.page_margins.left = sheet.page_margins.right = 0.4
    sheet.page_margins.top = sheet.page_margins.bottom = 0.5

    workbook.properties.title = report.title
    workbook.properties.creator = 'WorkSafeCenter'
    workbook.properties.subject = report.subtitle or report.title

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

_FONT_CACHE: dict[str, 'FontSet'] = {}


@dataclass(frozen=True)
class FontSet:
    """Зарегистрированные в reportlab шрифты для PDF."""

    regular: str
    bold: str
    supports_cyrillic: bool
    source: str


def _bundled_font_dir() -> Path:
    return Path(settings.BASE_DIR) / 'static' / 'fonts'


def _font_candidates(
        font_dir: str | None) -> list[tuple[str, Path, Path | None]]:
    """Пары «обычный/жирный» шрифты в порядке приоритета.

    Сначала идёт комплект из репозитория (Liberation Sans, OFL), затем
    системные шрифты с кириллицей. Встроенные в reportlab шрифты проверяются
    отдельно в :func:`register_pdf_fonts`.
    """
    directory = Path(font_dir) if font_dir else _bundled_font_dir()
    candidates: list[tuple[str, Path, Path | None]] = [
        (
            'ReportSans',
            directory / 'LiberationSans-Regular.ttf',
            directory / 'LiberationSans-Bold.ttf',
        ),
        (
            'ReportSans',
            Path('C:/Windows/Fonts/arial.ttf'),
            Path('C:/Windows/Fonts/arialbd.ttf'),
        ),
    ]
    for base in (
        Path('/usr/share/fonts/truetype/dejavu'),
        Path('/usr/share/fonts/dejavu'),
        Path('/usr/share/fonts/TTF'),
    ):
        candidates.append(
            (('ReportSans'),
             base / 'DejaVuSans.ttf',
             base / 'DejaVuSans-Bold.ttf'))
    for base in (
        Path('/usr/share/fonts/truetype/liberation'),
        Path('/usr/share/fonts/truetype/liberation2'),
        Path('/usr/share/fonts/liberation'),
    ):
        candidates.append(
            ('ReportSans',
             base / 'LiberationSans-Regular.ttf',
             base / 'LiberationSans-Bold.ttf'))
    return candidates


def _supports_required_glyphs(font: TTFont) -> bool:
    cmap = getattr(getattr(font, 'face', None), 'charToGlyph', None) or {}
    return all(ord(char) in cmap for char in _REQUIRED_GLYPHS)


def register_pdf_fonts(font_dir: str | None = None) -> FontSet:
    """Регистрирует шрифт с кириллицей и возвращает имена для reportlab.

    Порядок: Liberation Sans из репозитория → Arial (Windows) → DejaVu или
    Liberation (Linux) → Vera из reportlab → Helvetica. Для последних двух
    ``supports_cyrillic`` будет ``False`` — тогда в PDF добавляется
    предупреждение на английском, чтобы не получить нечитаемый текст.
    """
    cache_key = str(font_dir) if font_dir else ''
    if cache_key in _FONT_CACHE:
        return _FONT_CACHE[cache_key]

    for name, regular_path, bold_path in _font_candidates(font_dir):
        try:
            if not regular_path.is_file():
                continue
            regular = TTFont(f'{name}-Regular', str(regular_path))
            if not _supports_required_glyphs(regular):
                continue
            bold = regular
            if bold_path is not None and bold_path.is_file():
                bold_candidate = TTFont(f'{name}-Bold', str(bold_path))
                if _supports_required_glyphs(bold_candidate):
                    bold = bold_candidate
            pdfmetrics.registerFont(regular)
            pdfmetrics.registerFont(bold)
            pdfmetrics.registerFontFamily(
                name,
                normal=regular.fontName,
                bold=bold.fontName,
                italic=regular.fontName,
                boldItalic=bold.fontName,
            )
            font_set = FontSet(
                regular=regular.fontName,
                bold=bold.fontName,
                supports_cyrillic=True,
                source=str(regular_path))
            _FONT_CACHE[cache_key] = font_set
            return font_set
        except Exception:  # noqa: BLE001 — битый/нечитаемый шрифт не должен ломать экспорт
            logger.warning(
                'Не удалось зарегистрировать шрифт %s, пробуем следующий',
                regular_path,
                exc_info=True)
            continue

    font_set = FontSet(regular='Helvetica', bold='Helvetica-Bold',
                       supports_cyrillic=False, source='Helvetica')
    try:
        vera_path = Path(__import__('reportlab').__file__).resolve(
        ).parent / 'fonts' / 'Vera.ttf'
        if vera_path.is_file():
            vera = TTFont('Vera', str(vera_path))
            pdfmetrics.registerFont(vera)
            pdfmetrics.registerFontFamily(
                'Vera',
                normal='Vera',
                bold='Vera',
                italic='Vera',
                boldItalic='Vera')
            font_set = FontSet(regular='Vera', bold='Vera',
                               supports_cyrillic=False, source='Vera.ttf')
    except Exception:  # noqa: BLE001
        logger.warning(
            'Не удалось зарегистрировать Vera, используем Helvetica',
            exc_info=True)

    logger.warning(
        'В PDF будет использован шрифт без кириллицы (%s). Скопируйте LiberationSans-*.ttf в static/fonts.',
        font_set.source,
    )
    _FONT_CACHE[cache_key] = font_set
    return font_set


def _is_landscape(report: ReportDocument) -> bool:
    if report.landscape is not None:
        return report.landscape
    return len(report.columns) > 6


def _pdf_markup(value: Any) -> str:
    return escape(_clean_text(value)).replace('\n', '<br/>')


class _NumberedCanvas(canvas.Canvas):
    """Canvas, который печатает «Страница X из Y» после подсчёта всех страниц."""

    def __init__(
            self,
            *args: Any,
            footer_left: str = 'WorkSafeCenter',
            footer_font: str = 'Helvetica',
            **kwargs: Any) -> None:
        self._footer_left = footer_left
        self._footer_font = footer_font
        self._saved_page_states: list[dict[str, Any]] = []
        super().__init__(*args, **kwargs)

    def showPage(self) -> None:  # noqa: N802 — имя из API reportlab
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int) -> None:
        self.saveState()
        self.setFont(self._footer_font, 7.5)
        self.setFillColor(colors.HexColor('#5f6b7a'))
        width, _height = self._pagesize
        y = 9 * mm
        left = right = 14 * mm
        self.setStrokeColor(colors.HexColor('#c9d1da'))
        self.setLineWidth(0.4)
        self.line(left, y + 4 * mm, width - right, y + 4 * mm)
        self.drawString(left, y, _footer_text(self._footer_left))
        self.drawRightString(
            width - right, y, f'Страница {self._pageNumber} из {total_pages}')
        self.restoreState()


def _footer_text(text: str) -> str:
    """Обрезает подпись футера, чтобы она не заходила на номер страницы."""
    return text if len(text) <= 100 else text[:99] + '…'


def _pdf_column_widths(
        report: ReportDocument,
        available_width: float) -> list[float]:
    """Пропорциональные ширины колонок с учётом длины содержимого."""
    weights: list[float] = []
    for index, header in enumerate(report.columns):
        lengths = [len(str(header))] + [len(_clean_text(row[index]))
                                        for row in report.rows if index < len(row)]
        longest = max(lengths) if lengths else 10
        average = sum(lengths) / len(lengths) if lengths else 10
        weights.append(max(4.0, min(46.0, 0.55 * longest + 0.45 * average)))
    total = sum(weights) or 1.0
    return [available_width * weight / total for weight in weights]


def _pdf_row_backgrounds(data_rows: int) -> list[tuple]:
    """Чередование светлого фона строк начиная с первой строки данных."""
    commands = []
    for index in range(data_rows):
        if index % 2 == 1:
            commands.append(('BACKGROUND', (0, index + 1),
                            (-1, index + 1), colors.HexColor('#f3f6f9')))
    return commands


def render_pdf(
        report: ReportDocument,
        *,
        font_dir: str | None = None) -> bytes:
    """Формирует PDF (A4) средствами reportlab Platypus."""
    fonts = register_pdf_fonts(font_dir)
    is_landscape = _is_landscape(report)
    pagesize = landscape_page(A4) if is_landscape else portrait_page(A4)
    page_width = pagesize[0]
    margin_x = 14 * mm if is_landscape else 18 * mm
    margin_top = 16 * mm
    margin_bottom = 18 * mm
    available_width = page_width - 2 * margin_x

    regular, bold = fonts.regular, fonts.bold
    title_style = ParagraphStyle(
        'ReportTitle',
        fontName=bold,
        fontSize=15 if is_landscape else 17,
        leading=20,
        textColor=colors.HexColor('#16324f'),
        spaceAfter=2 * mm,
        alignment=TA_LEFT,
        wordWrap='CJK',
    )
    subtitle_style = ParagraphStyle(
        'ReportSubtitle',
        fontName=regular,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#405266'),
        spaceAfter=1 * mm,
    )
    meta_style = ParagraphStyle(
        'ReportMeta',
        fontName=regular,
        fontSize=8,
        leading=10.5,
        textColor=colors.HexColor('#6b7785'),
    )
    section_style = ParagraphStyle(
        'ReportSection',
        fontName=bold,
        fontSize=10.5,
        leading=13,
        textColor=colors.HexColor('#16324f'),
        spaceBefore=3 * mm,
        spaceAfter=1.5 * mm,
    )
    warning_style = ParagraphStyle(
        'ReportWarning',
        fontName=bold,
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor('#8a1c1c'),
        backColor=colors.HexColor('#fdecea'),
        borderColor=colors.HexColor('#d9534f'),
        borderWidth=0.5,
        borderPadding=4,
        spaceBefore=2 * mm,
        spaceAfter=1 * mm,
    )
    summary_style = ParagraphStyle(
        'Summary', fontName=regular, fontSize=9, leading=12, wordWrap='CJK')
    summary_label_style = ParagraphStyle(
        'SummaryLabel', parent=summary_style, fontName=bold)
    note_style = ParagraphStyle(
        'ReportNote',
        fontName=regular,
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor('#5f6b7a'),
        spaceBefore=2 * mm,
    )
    empty_style = ParagraphStyle(
        'ReportEmpty',
        fontName=regular,
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor('#5f6b7a'),
        spaceBefore=2 * mm,
    )
    header_cell_style = ParagraphStyle(
        'ReportHeaderCell',
        fontName=bold,
        fontSize=7.6,
        leading=9.4,
        textColor=colors.white,
        wordWrap='CJK',
    )
    body_cell_style = ParagraphStyle(
        'ReportCell',
        fontName=regular,
        fontSize=7.6,
        leading=9.4,
        textColor=colors.HexColor('#1c2733'),
        wordWrap='CJK',
    )

    story: list[Any] = [Paragraph(_pdf_markup(report.title), title_style)]
    if report.subtitle:
        story.append(Paragraph(_pdf_markup(report.subtitle), subtitle_style))
    generated = report.generated_at or timezone.localdate()
    story.append(
        Paragraph(
            f'Дата формирования: {
                escape(
                    format_date(generated))}',
            meta_style))

    full_text = ' '.join(
        [report.title, report.subtitle, *report.columns,
         *(_clean_text(cell) for row in report.rows for cell in row),
         *(label for label, _ in report.summary)]
    )
    if not fonts.supports_cyrillic and _CYRILLIC_RE.search(full_text):
        story.append(
            Paragraph(
                'Warning: the PDF font does not support Cyrillic characters. '
                'Place LiberationSans-Regular.ttf and LiberationSans-Bold.ttf into static/fonts '
                'to render Russian text correctly.', warning_style, ))

    if report.summary:
        story.append(Paragraph('Сводка', section_style))
        label_width = min(72 * mm, available_width * 0.42)
        summary_data = [
            [Paragraph(_pdf_markup(label), summary_label_style),
             Paragraph(_pdf_markup(value), summary_style)]
            for label, value in report.summary
        ]
        summary_table = Table(
            summary_data,
            colWidths=[
                label_width,
                available_width -
                label_width],
            hAlign='LEFT')
        summary_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#eef2f6')),
            ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.HexColor('#d5dde5')),
            ('BOX', (0, 0), (-1, -1), 0.4, colors.HexColor('#c3ced9')),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING', (0, 0), (-1, -1), 2.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ]))
        story.append(summary_table)

    if report.columns:
        story.append(Paragraph('Данные отчёта', section_style))
        if report.rows:
            header_row = [Paragraph(_pdf_markup(column), header_cell_style)
                          for column in report.columns]
            column_count = len(report.columns)
            body_rows = []
            for row in report.rows:
                cells = list(row)[:column_count] + [None] * \
                    max(0, column_count - len(row))
                body_rows.append([
                    Paragraph(_pdf_markup(cell) if _clean_text(
                        cell) else '—', body_cell_style)
                    for cell in cells
                ])
            widths = _pdf_column_widths(report, available_width)
            table = Table([header_row, *body_rows],
                          colWidths=widths, repeatRows=1, hAlign='LEFT')
            style_commands: list[tuple] = [
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1f3a5f')),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#aeb9c5')),
                ('LEFTPADDING', (0, 0), (-1, -1), 3.2),
                ('RIGHTPADDING', (0, 0), (-1, -1), 3.2),
                ('TOPPADDING', (0, 0), (-1, -1), 3),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 3.2),
                *_pdf_row_backgrounds(len(body_rows)),
            ]
            table.setStyle(TableStyle(style_commands))
            story.append(table)
        else:
            story.append(Paragraph('Данных для отображения нет.', empty_style))

    for note in report.notes:
        story.append(Paragraph(_pdf_markup(note), note_style))

    def make_canvas(*args: Any, **kwargs: Any) -> _NumberedCanvas:
        return _NumberedCanvas(
            *args,
            footer_left=f'{
                report.title} | WorkSafeCenter',
            footer_font=fonts.regular,
            **kwargs)

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=margin_top,
        bottomMargin=margin_bottom,
        title=report.title,
        author='WorkSafeCenter',
        subject=report.subtitle or 'Отчёт WorkSafeCenter',
        creator='WorkSafeCenter',
    )
    document.build(story, canvasmaker=make_canvas)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Публичный API
# ---------------------------------------------------------------------------


def render_report(report: ReportDocument, fmt: str) -> tuple[bytes, str, str]:
    """Возвращает ``(содержимое, content_type, имя_файла)`` для формата."""
    normalized = normalize_format(fmt)
    if normalized == 'xlsx':
        return render_xlsx(report), XLSX_CONTENT_TYPE, report.file_name('xlsx')
    return render_pdf(report), PDF_CONTENT_TYPE, report.file_name('pdf')


def build_response(report: ReportDocument, fmt: str |
                   None = 'xlsx') -> HttpResponse:
    """Формирует HTTP-ответ со скачиванием отчёта в формате XLSX/PDF.

    Неизвестный формат — 400 с понятным текстом (без утечки деталей).
    """
    try:
        normalized = normalize_format(fmt)
    except UnsupportedFormat:
        return HttpResponseBadRequest(
            'Неподдерживаемый формат экспорта. Доступны: xlsx (Excel), pdf (PDF).',
            content_type='text/plain; charset=utf-8',
        )
    content, content_type, filename = render_report(report, normalized)
    response = HttpResponse(content, content_type=content_type)
    response['Content-Disposition'] = content_disposition_header(
        True, filename)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'no-store'
    return response
