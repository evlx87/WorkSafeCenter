# План развития WorkSafeCenter

Статус проекта: основная модель данных и CRUD работают; тестовый пакет переведён на SQLite `:memory:` и проходит полностью (99 passed). Ниже — упорядоченный по порядку выполнения вектор развития: сначала закрываем хвосты уже начатых этапов, затем видимое пользователю (пагинация), затем дешёвое невидимое (N+1, даты), затем чистка тестов, затем продуктовые функции по росту риска, и только в самом конце инфраструктура (Redis/Celery), которую не на чем проверить до деплоя. Каждая тема — отдельная ветка `dev/<тема>` и pull request в `main`; коммиты по шагам вида `Область: что сделано`. Перед push: `pytest -q` зелёный, `compileall -q` по затронутым приложениям, `manage.py check`, `makemigrations --check` чист.

## Порядок выполнения (вектор развития)

1. **Права на `media/` и `static/` для production-пользователя** — закрыто (шаг 1). Локальная проверка ACL выполнена (`SYSTEM`/`Administrators`/`EVLX-PC\evlx` — полные права, посторонних нет; `media/` в репозитории отсутствует, создаётся Django при загрузке). Результат зафиксирован в `SECURITY.md`. Пункт раздела 2 — `[x]`.
2. **Миграция для индексов фильтрации отчётов** — закрыто (шаг 2). `Meta.indexes` объявлены в 4 моделях (СОУТ/риски, медосмотры, документы, инциденты); локальные файлы миграций сгенерированы (`assessments 0001`, `documents 0003`, `incidents 0002`, `medical_checks 0002`, `notifications 0002`, `organization 0002` — включая накопившиеся alter-поля), `makemigrations --check` чист, `migrate` на чистой `:memory:` — OK. `migrations/` исключены из git (`.gitignore: migrations/`) — генерируются при деплое. Пункт раздела 3 «индексы» — `[x]`.
3. **Пагинация всех списков** — закрыто (шаг 3). `paginate_by = 20` в `EmployeeListView`, `IncidentListView`, `DocumentListView`; функциональный `training_program_list` переведён на `Paginator` с `page_obj`. Общий шаблон `templates/includes/pagination.html` (Назад/Вперёд, окно номеров, «…», сохранение querystring через `request.GET.urlencode`), подключён в 4 шаблонах (сотрудники, инциденты, документы, программы обучения). Учебные центры и стажировки уже имели `paginate_by = 20`. 99 тестов зелёные, `manage.py check` чист.
4. **Аудит N+1 в `reports` и `trainings`** — закрыто (шаг 4). `select_related('employee', 'employee__position', 'employee__department', …)` в `get_overdue_trainings`/`get_overdue_medical_checks`/`get_compliance_dashboard`/`get_compliance_employee`; `TrainingProgram.objects.select_related('category').prefetch_related('target_positions')` и `Training.objects.select_related('program')` в `check_employee_compliance`/`_get_required_programs`. Поведение не менялось, `assertNumQueries`-пороги в тестах — защита.
5. **Нормализация хранения дат** — закрыто (шаг 5). `Document.is_overdue`/`days_to_expire` и `MedicalCheck.is_overdue`/`days_to_expire` нормализуют строковую дату через `date.fromisoformat` (защита от импорта из Excel); `_check_instructions` нормализует `employee.hire_date`. `Training.save` оставлен с `isinstance(training_date, str)` — осознанный защитный приём модели (покрыт тестами граничных дат шага 1). `reports/exports.py` и `import_employee_data.py` не трогал — там строки являются входным контрактом (GET/Excel), удаление сломало бы импорт. `makemigrations --check` чист.
6. **Убрать жёсткие уникальные имена в тестах** — закрыто (шаг 6). `import uuid` + `f"… {uuid.uuid4()}"` в `trainings`, `documents`, `incidents`, `employees`, `medical_checks`, `organization`, `notifications`, `assessments` (в `reports/tests.py` уже было через `_unique()`). Исправлены 4 теста со сравнением против **нового** `uuid.uuid4()` вместо сохранённого значения. 99 passed, `makemigrations --check` чист.
7. **Продуктовые функции, по росту риска** — закрыто (шаги 7.1–7.3):
   1. **Валидация файлов для всех моделей** — единый валидатор PDF/JPG/PNG до 10 МБ: `validate_file_size(max_bytes=10 МБ)` добавлен в `documents/models.py` и подключён вместе с `validate_pdf_or_image` + `validate_file_extension` ко всем `FileField` (`Document.file`, `Internship.document_scan`, `ElectricalSafetyGroup.document_scan`, `Training.document_scan`, `SOUTAssessment.file`). Миграции `documents 0003`, `assessments 0002`, `trainings 0001` (сгенерированы, `makemigrations --check` чист).
   2. **Дашборд аналитики (Chart.js)** — данные графиков в `get_reports_overview` (обучение/инструктажи/медосмотры по 12 месяцам одним `values().annotate(count=Count)` на каждый, уровни рисков, статусы СОУТ «не проводилась»/«оценка есть» — без N+1, шаг 4 закрыт раньше). Отрисовка в `reports_index.html`: 3 `<canvas>` (по месяцам — линия, риски — столбцы, СОУТ — круг) + `{% static 'js/chart.min.js' %}` в `extra_js` с защитой `if (!canvas || !window.Chart) return;`. **Файл бандла `static/js/chart.min.js` в репозитории отсутствует** (сеть изолирована, CDN запрещён) — как получить, см. раздел «Где взять Chart.js» ниже. Без бандла страница рендерится без графиков (тест `test_reports_index` зелёный).
   3. **Ролевая модель** — `accounts/models.py`: константы `ROLE_SPECIALIST/ROLE_ENGINEER/ROLE_OBSERVER/ROLE_ADMIN` + `ROLE_CHOICES`, поле `UserProfile.role` (default `ROLE_OBSERVER`, существующие поля public_key/токены не тронуты), хелперы `get_role_groups()` (идемпотентно создаёт 4 группы Django) и `assign_role(user, role)` (переключает группы и роль профиля). Миграция `accounts/migrations/0001_initial.py` (LoginAudit + UserProfile с role). `accounts/access.py`: `_role_from_user` (профиль → группы, неавторизованному None), декоратор `role_required(*allowed_roles, login_url='/accounts/login/')` (аноним → `?next=`, суперпользователь — всегда, чужая роль → `PermissionDenied` 403), `role_in(*allowed_roles)` для шаблонов/меню. Тесты `accounts/tests_access.py` (15). Применение декоратора к конкретным URL **не сделано** (меняет доступ к существующим страницам — по вектору последним; добавится точечно по выбору страниц).
   Календарь событий, массовые операции и генерация документов — после ролей (опираются на права и пагинацию), вне этого цикла.
8. **Масштабирование (строго последним)** — кэш главной страницы и отчётов (Redis) → фоновые задачи (Celery: генерация уведомлений, проверка СОУТ). Только когда пагинация (шаг 3) и N+1 (шаг 4) закрыты и есть реальный деплой с Redis/Celery. За флагами `CACHES`/`CELERY` в настройках, чтобы тесты остались `:memory:`. На текущем окружении (офлайн, без Redis) не проверяется — на шаге 8 понадобится ручная проверка на staging.

## Где взять Chart.js (локальный бандл без CDN)

Сеть изолирована (без CDN/внешних ресурсов), поэтому `static/js/chart.min.js` нельзя подтянуть при деплое — файл должен лежать в репозитории. Варианты, в порядке предпочтения:

1. **Из официального релиза Chart.js (GitHub/cdnjs, если есть доступ к сети на машине сборки)** — скачайте `dist/chart.min.js` (или `dist/chart.umd.js`) из тега `v5.x` репозитория `chartjs/Chart.js` (https://github.com/chartjs/Chart.js/releases — файл `chart.min.js` в архиве релиза, или из `dist/` ветки `main`). Сохраните как `static/js/chart.min.js` (имя ровно такое — на него ссылается `{% static 'js/chart.min.js' %}`). Версия 5.x работает без бандлера, UMD, подключается одним тегом `<script>` — ничего в `package.json` не тянет.
2. **Из npm/lockfile, если `node_modules` уже есть в окружении** — `node_modules/chart.js/dist/chart.min.js` → скопировать в `static/js/chart.min.js`. Проверить наличие: `Get-ChildItem node_modules\chart.js\dist\chart.min.js` (в этом окружении файла нет — `node_modules` отсутствует).
3. **С уже собранного проекта/бэкапа** — любой ранее скачанный `chart.min.js` (v3–v5 подходит; v2 имеет другой API `new Chart(ctx, {type, data, options})` — наш шаблон написан под v3+ `new Chart(canvas, {type, data, options})`). Положить в `static/js/chart.min.js`.
4. **Крайний случай (полный офлайн)** — временно оставить `<canvas>` без скрипта: страница работает, графики не рисуются (защита `!window.Chart`). При появлении сети выполнить пункт 1 и добавить тест на наличие файла (`test_static_chart_min_js_exists` в `reports/tests.py` или проверка в `manage.py collectstatic`).

После получения файла: `git add static/js/chart.min.js`, коммит «Аналитика: локальный бандл Chart.js (без CDN)», push, слияние в `main`. Проверка: `manage.py collectstatic --noinput` не должен падать, и в ответе `/reports/` появляется `<canvas id="chart-monthly">` (тест на 200 уже есть).

## 1. Стабильность и тесты (выполнено)

- [x] Довести покрытие до всех приложений: добавить тесты для `reports`, `notifications`, `documents`, `incidents`, `organization`.
- [x] Вынести фикстуры пользователей в общий `conftest.py`, убрать дублирование `setUp` по приложениям.
- [x] Закрепить правило: тесты всегда работают на SQLite, production — только PostgreSQL; убрать любые Postgres-импорты из тестового пути.
- [x] Добавить тест `LoginRequiredMiddleware`: белый список префиксов, редирект на `/accounts/login/?next=...`, доступ авторизованного пользователя.
- [x] Добавить тесты граничных дат: строка/дата в `Training.save`, `MedicalCheck.is_overdue`, `Document.is_overdue`.
- [x] Проверить миграции после изменения `OrganizationSafetyInfo.inn`/`ogrn` на `null=True`.
- [x] Расширить `reports/tests.py`: все 10 HTML-страниц отчётов (200, без внешних ресурсов/эмодзи/`href="#"`), фильтры плана, 9 экспортов XLSX/PDF (content-type, `attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, 400 для невалидного формата, 404 для несуществующего сотрудника), структура XLSX (шапка, сводка, даты, автофильтр, freeze), PDF (`%PDF`, размер), сервисы с фиксированным `today` (границы приоритетов, просрочки инструктажей/медосмотров, инциденты, СОУТ, документы, риски, overview, план, compliance), `organization_subtitle()` не создаёт запись.

## 2. Безопасность (выполнено)

- [x] Включить `SECURE_SSL_REDIRECT`, `CSRF_COOKIE_SECURE`, `SESSION_COOKIE_SECURE` в production-настройках и проверить под HTTPS.
- [x] Ограничить `LoginRequiredMiddleware`: белый список теперь покрывает все app-префиксы из `config/urls.py` (`/accounts/`, `/employees/`, `/trainings/`, `/organization/`, `/documents/`, `/medical-checks/`, `/incidents/`, `/notifications/`, `/reports/`, `/assessments/`); добавлен явный редирект для остальных `/accounts/`-маршрутов на логин.
- [x] Добавить проверку срока действия файла-ключа 2FA и ротацию ключа (`accounts/backends.py`, `accounts/management/commands/generate_keys.py`, `accounts/models.py`).
- [x] Запретить загрузку исполняемых расширений во всех `FileField`: добавлен общий `validate_file_extension` для `.exe/.bat/.cmd/.ps1/.sh/.js/.vbs/.scr/.com/.pif` и подключён к `Document.file` вместе с существующим `validate_pdf_or_image`.
- [x] Проверить права на `media/` и `static/` для production-пользователя (шаг 1 вектора — локально проверено, результат зафиксирован в `SECURITY.md`).

## 3. Данные и целостность (в работе — по вектору)

- [x] Добавить индексы на поля фильтрации отчётов (`next_training_date`, `assessment_date`, `check_date`, `end_date`, `incident_date`, `last_update`) — объявлены в `Meta.indexes`, миграция сгенерирована (шаг 2 вектора), `makemigrations --check` чист.
- [x] Убрать жёсткие уникальные имена в тестах: фабрики/суффиксы вместо фиксированных «Инженер», «Оператор» (шаг 6 вектора).
- [ ] Добавить `unique_together` там, где бизнес-правило требует пару полей, а не одно имя.
- [x] Нормализовать хранение дат: строковые литералы в сервисах приведены к `date`/`DateField` (шаг 5 вектора); точки приёма внешних строк (Excel/GET) оставлены как контракт.
- [ ] Вынести генерацию уведомлений из синхронного вызова в management-команду с идемпотентным повторным запуском (шаг 8 вектора, вместе с Celery).

## 4. Продуктовые функции (в разработке — по вектору)

- [x] Экспорт всех отчётов в Excel с единым стилем и шапкой; добавлен экспорт в PDF (reportlab Platypus, Liberation Sans/Arial с кириллицей, футер «Страница X из Y»).
- [x] Валидация файлов для всех моделей (включая `Document`), единый валидатор PDF/JPG/PNG до 10 МБ (шаг 7.1 вектора).
- [x] Дашборд аналитики: графики по обучению, медосмотрам, СОУТ (Chart.js, локальный бандл без CDN) — данные + отрисовка готовы; файл `static/js/chart.min.js` — см. раздел «Где взять Chart.js» (шаг 7.2 вектора, после N+1).
- [x] Ролевая модель: группы «Специалист ОТ»/«Инженер»/«Наблюдатель»/«Администратор», `UserProfile.role`, `get_role_groups`/`assign_role`, `role_required`/`role_in` + 15 тестов (шаг 7.3 вектора, последняя из продуктовых). Применение `role_required` к URL — отдельным точечным коммитом по выбору страниц.
- [ ] Календарь событий: визуальный план сроков инструктажей и медосмотров (после ролей).
- [ ] Массовые операции: проведение инструктажа для группы сотрудников (после ролей).
- [ ] Генерация документов: приказы и распоряжения из шаблонов (после ролей).

## 5. Шаблоны отчётов и экспорт PDF/Excel (выполнено отдельной веткой)

- [x] Сервисный слой `reports/services.py`: overview, просрочки инструктажей/медосмотров, инциденты, СОУТ, документы, риски, compliance-дашборд и отчёт по сотруднику, план-график с фильтрами и приоритетами.
- [x] `reports/exports.py`: `ReportDocument`, `render_xlsx` (шапка, сводка, автофильтр, freeze, даты/числа, ландшафт) и `render_pdf` (A4, кириллица, футер), `build_response` с 400 для невалидного формата.
- [x] `reports/documents.py`: билдеры всех 9 отчётов в `ReportDocument` (включая `organization_subtitle()` без создания записи).
- [x] `reports/views.py` + `reports/urls.py`: тонкие представления и 9 экспортных эндпоинтов `<str:format>` (xlsx/pdf), `training_plan_export` с `?format=pdf`.
- [x] Локальные шрифты `static/fonts/LiberationSans-*.ttf` вместо Google Fonts; `static/css/reports.css` без CDN; `base.css` без `'Inter'`.
- [x] 10 шаблонов `reports/templates/reports/*` без эмодзи и внешних ресурсов: индекс (7 карточек, карточка-заглушка «Сводный реестр сотрудников» удалена), план-график, просрочки инструктажей/медосмотров, инциденты, СОУТ, документы, риски, compliance-дашборд и отчёт по сотруднику. Индекс дополнен 3 `<canvas>` для Chart.js (отрисовка — шаг 7.2).

## 6. Производительность (по вектору: пагинация → N+1 → кэш → Celery)

- [x] Пагинация всех списков: сотрудники, инциденты, документы, программы обучения (шаг 3 вектора).
- [x] Аудит N+1 в представлениях `reports` и `trainings` (select_related/prefetch_related) (шаг 4 вектора).
- [ ] Кэширование главной страницы и отчётов (Redis) (шаг 8 вектора, после пагинации и N+1).
- [ ] Фоновые задачи: генерация уведомлений и проверка СОУТ через Celery (шаг 8 вектора, последним).

## Критерии готовности этапа 1

1. `pytest -q` — 0 failed во всех приложениях, включая `reports` и `notifications` (фактически 99 passed).
2. Ни один тест не создаёт Postgres-БД и не зависит от внешних переменных окружения.
3. Миграции применяются без ручных правок на чистой базе (`makemigrations --check` чист — после шага 2 и 7.1).
4. `LoginRequiredMiddleware` покрыт тестами на каждый префикс из белого списка.

## Процесс разработки

- Каждая тема — отдельная ветка `dev/<тема>` и pull request в `main`.
- Коммиты по шагам с русскими сообщениями вида `Область: что сделано`.
- Перед push: `pytest -q` зелёный, `compileall -q` по затронутым приложениям, `manage.py check`, `makemigrations --check` чист.