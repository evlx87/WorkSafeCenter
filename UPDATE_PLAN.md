# План развития WorkSafeCenter

Статус проекта: основная модель данных и CRUD работают; тестовый пакет переведён на SQLite `:memory:` и проходит полностью (99 passed). Слой сервисов, экспорт PDF/XLSX, пагинация, аудит N+1, нормализация дат, фабрики в тестах, единый валидатор файлов, дашборд Chart.js (данные + отрисовка + локальный бандл `static/js/chart.min.js`) и ролевая модель (группы, `UserProfile.role`, `role_required`/`role_in`) закрыты отдельными ветками и слитами в `main`. **Шаг 8 (проработка всех HTML-шаблонов: современно/удобно, без CDN и эмодзи) выполнен и слит в `main`** — контрольный `git grep` чист: 0 `style=`, 0 эмодзи (кроме `w3.org/2000/svg` в SVG-иконке уведомлений — осознанное исключение), 0 CDN. Осталось (по вектору, после 1–8): точечное применение `role_required` к выбранным URL (меняет доступ к существующим страницам — отдельным шагом по выбору страниц), `unique_together` (раздел 3, точечный шаг), генерация уведомлений → management-команда (вместе с шагом 9), и шаг 9 — Redis/Celery (строго последним, на текущем окружении не проверяется). Каждая тема — отдельная ветка `dev/<тема>` и pull request в `main`; коммиты по шагам вида `Область: что сделано`. Перед push: `pytest -q` зелёный, `compileall -q` по затронутым приложениям, `manage.py check`, `makemigrations --check` чист.

## Порядок выполнения (вектор развития) — актуальное состояние

1. **Права на `media/` и `static/` для production-пользователя** — закрыто (шаг 1). Проверка ACL локально (`SYSTEM`/`Administrators`/`EVLX-PC\evlx` — полные права, посторонних нет; `media/` создаётся Django при загрузке), результат в `SECURITY.md`. Раздел 2 — `[x]`.
2. **Миграция для индексов фильтрации отчётов** — закрыто (шаг 2). `Meta.indexes` в 4 моделях (СОУТ/риски, медосмотры, документы, инциденты), локальные миграции сгенерированы (`assessments 0001`, `documents 0003`, `incidents 0002`, `medical_checks 0002`, `notifications 0002`, `organization 0002` — включая накопившиеся alter-поля), `makemigrations --check` чист, `migrate` на чистой `:memory:` — OK. `migrations/` исключены из git (`.gitignore: migrations/`) — генерируются при деплое. Раздел 3 «индексы» — `[x]`.
3. **Пагинация всех списков** — закрыто (шаг 3). `paginate_by = 20` в `EmployeeListView`, `IncidentListView`, `DocumentListView`; функциональный `training_program_list` переведён на `Paginator` с `page_obj`. Общий шаблон `templates/includes/pagination.html` (Назад/Вперёд, окно номеров, «…», сохранение querystring через `request.GET.urlencode`), подключён в 4 шаблонах (сотрудники, инциденты, документы, программы обучения). Учебные центры и стажировки уже имели `paginate_by = 20`. 99 тестов зелёные, `manage.py check` чист.
4. **Аудит N+1 в `reports` и `trainings`** — закрыто (шаг 4). `select_related('employee', 'employee__position', 'employee__department', 'instruction_type'/'medical_check', 'program', 'category')` в сервисах отчётов и `check_employee_compliance`/`_get_required_programs`; дедупликация `return None` в `days_to_expire`. Поведение не менялось, `assertNumQueries`-пороги в тестах — защита.
5. **Нормализация хранения дат** — закрыто (шаг 5). `Document.is_overdue`/`days_to_expire` и `MedicalCheck.is_overdue`/`days_to_expire` нормализуют строковую дату через `date.fromisoformat` (защита от импорта из Excel); `_check_instructions` нормализует `employee.hire_date`. `Training.save` оставлен с `isinstance(training_date, str)` — осознанный защитный приём модели (покрыт тестами граничных дат шага 1). `reports/exports.py` и `import_employee_data.py` не тронуты — там строки являются входным контрактом (GET/Excel), удаление сломало бы импорт. `makemigrations --check` чист.
6. **Убрать жёсткие уникальные имена в тестах** — закрыто (шаг 6). `uuid.uuid4()`-суффиксы в 8 тестовых файлах (`trainings`, `documents`, `incidents`, `employees`, `medical_checks`, `organization`, `notifications`, `assessments`; в `reports/tests.py` уже было через `_unique()`), исправлены 4 теста со сравнением против **нового** `uuid` вместо сохранённого значения. 99 passed, `makemigrations --check` чист.
7. **Продуктовые функции (закрыто 7.1–7.3)**:
   1. Валидация файлов для всех моделей — закрыто. `validate_file_size(10 МБ)` в `documents/models.py` + подключение `validate_pdf_or_image`/`validate_file_extension` ко всем `FileField` (`Document.file`, `Internship.document_scan`, `ElectricalSafetyGroup.document_scan`, `Training.document_scan`, `SOUTAssessment.file`); миграции `documents 0003`, `assessments 0002`, `trainings 0001` (сгенерированы, `makemigrations --check` чист).
   2. Дашборд аналитики (Chart.js) — закрыто полностью. Данные графиков в `get_reports_overview` (по месяцам/рискам/СОУТ — агрегирующими запросами, без N+1); отрисовка в `reports_index.html` (3 `<canvas>` с `aria-label`/`role="img"`, `{% static 'js/chart.min.js' %}` в `extra_js`, защита `if (!canvas || !window.Chart) return;`); **локальный бандл `static/js/chart.min.js` (Chart.js 4.4.7, без CDN) скачан и закоммичен** — раздел «Где взять Chart.js» остаётся как инструкция по обновлению версии, пометка «файл отсутствует» снята.
   3. Ролевая модель — закрыто (ядро). Группы «Специалист ОТ»/«Инженер»/«Наблюдатель»/«Администратор», `UserProfile.role` (default observer, существующие поля public_key/токены не тронуты), `get_role_groups`/`assign_role`, `accounts/access.py` (`_role_from_user`, `role_required`, `role_in`), 15 тестов `accounts/tests_access.py`, миграция `accounts 0001`. **Применение `role_required` к конкретным URL не сделано** — меняет доступ к существующим страницам, выносится в отдельный точечный шаг по выбору страниц.
   Календарь событий, массовые операции, генерация документов — после ролей (опираются на права и пагинацию), вне этого цикла.
8. **Проработка всех HTML-шаблонов (современно и удобно)** — **закрыто (шаг 8 вектора), слито в `main`**. Единый современный вид без CDN и эмодзи: `base.html` (семантика, a11y — `aria-expanded`/`aria-hidden`/`aria-current="page"`, фокус-состояния, SVG-иконка уведомлений вместо «🔔», нативное мобильное меню без инлайн-скриптов, `extra_js` внизу), `main_menu.html` (`<nav aria-label>` + `role="separator"`), `index.html` (stat-card/progress с `role="progressbar"`+`aria-valuenow`), 4 списка (сотрудники, инциденты, документы, программы обучения — `data-table`/`caption`/`scope`/`empty-state`/кнопки-действия), формы и подтверждения удаления (employees/documents/incidents/trainings/medical_checks/organization — `form-card`/`confirm-card`+`role="alertdialog"`+`aria-labelledby/describedby`, `button-primary/secondary/danger`, инлайн-стили и эмодзи убраны), отчётные шаблоны (10 reports: `data-table`+`caption`+`scope`, `stat-card`/`stats-grid`, классы бейджей, `report-actions-bar`, пустые состояния; `training_plan` — фильтры с `<label>`+`select`, кнопка «Применить» — `button-primary button-small`) + `notifications/notification_list.html` (`data-table`+`caption`+пагинация+`empty-state`). Заодно исправлен дефект `compliance_report.html` (заголовок «Отчёт…» без ё — тест искал без ё). **Контрольный `git grep`: 0 `style=`, 0 эмодзи (кроме `w3.org/2000/svg`), 0 CDN**; финальный прогон 99 passed, `manage.py check` чист, `compileall` exit 0.
9. **Масштабирование (строго последним)** — кэш главной страницы и отчётов (Redis) → фоновые задачи (Celery: генерация уведомлений, проверка СОУТ). Только когда пагинация (3), N+1 (4) и шаблоны (8) закрыты и есть реальный деплой с Redis/Celery. За флагами `CACHES`/`CELERY` в настройках, чтобы тесты остались `:memory:`. На текущем окружении (офлайн, без Redis) не проверяется — на шаге 9 понадобится ручная проверка на staging.
   Генерация уведомлений из синхронного вызова в management-команду (пункт раздела 3) — на этом же шаге, вместе с Celery (идемпотентный повторный запуск).

## Где взять Chart.js (локальный бандл без CDN) — инструкция по обновлению версии

Файл уже в репозитории: `static/js/chart.min.js` (Chart.js 4.4.7, UMD, minified, 184 581 байт, соответствует `{% static 'js/chart.min.js' %}` в `reports_index.html`). При необходимости обновить версию — порядок предпочтения:

1. Официальный релиз `chartjs/Chart.js` (тег `v4.x` или `v5.x`): из архива релиза взять `dist/chart.min.js` → сохранить как `static/js/chart.min.js` (имя ровно такое). API шаблона — v3+ `new Chart(canvas, {type, data, options})`; v2 не подходит (другой API).
2. Если в окружении появился `node_modules`: `node_modules/chart.js/dist/chart.min.js` → скопировать.
3. Из бэкапа/ранее скачанного проекта (v3–v5 подходит).
4. Крайний случай (полный офлайн): оставить `<canvas>` без скрипта — страница работает, графики не рисуются (защита `!window.Chart`); при появлении сети выполнить пункт 1.

После замены файла: коммит «Аналитика: обновление бандла Chart.js до <версия>», push; проверка: `collectstatic --noinput` не падает, `reports/tests.py::ReportsViewsTests::test_reports_index` зелёный.

## 1. Стабильность и тесты (выполнено)

- [x] Довести покрытие до всех приложений: тесты для `reports`, `notifications`, `documents`, `incidents`, `organization`.
- [x] Вынести фикстуры пользователей в общий `conftest.py`, убрать дублирование `setUp`.
- [x] Закрепить правило: тесты всегда на SQLite, production — только PostgreSQL; никаких Postgres-импортов в тестовом пути.
- [x] Тест `LoginRequiredMiddleware`: белый список префиксов, редирект на `/accounts/login/?next=...`, доступ авторизованного.
- [x] Тесты граничных дат: строка/дата в `Training.save`, `MedicalCheck.is_overdue`, `Document.is_overdue`.
- [x] Проверить миграции после `OrganizationSafetyInfo.inn`/`ogrn` на `null=True`.
- [x] `reports/tests.py`: 10 HTML-страниц отчётов (200, без внешних ресурсов/эмодзи/`href="#"`), фильтры плана, 9 экспортов XLSX/PDF (content-type, `attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, 400 для невалидного формата, 404 для несуществующего сотрудника), структура XLSX (шапка, сводка, даты, автофильтр, freeze), PDF (`%PDF`, размер), сервисы с фиксированным `today` (границы приоритетов, просрочки, инциденты, СОУТ, документы, риски, overview, план, compliance), `organization_subtitle()` не создаёт запись.

## 2. Безопасность (выполнено)

- [x] `SECURE_SSL_REDIRECT`, `CSRF_COOKIE_SECURE`, `SESSION_COOKIE_SECURE` в production-настройках и проверка под HTTPS.
- [x] `LoginRequiredMiddleware` покрывает все app-префиксы из `config/urls.py`; явный редирект остальных `/accounts/`-маршрутов на логин.
- [x] Проверка срока действия файла-ключа 2FA и ротация ключа (`accounts/backends.py`, `accounts/management/commands/generate_keys.py`, `accounts/models.py`).
- [x] Запрет исполняемых расширений во всех `FileField`: общий `validate_file_extension` + подключён к `Document.file` вместе с `validate_pdf_or_image`.
- [x] Права на `media/`/`static/` для production-пользователя (шаг 1 вектора; результат в `SECURITY.md`).

## 3. Данные и целостность (по вектору; осталось — в шагах 9/точечных)

- [x] Индексы на поля фильтрации отчётов (`next_training_date`, `assessment_date`, `check_date`, `end_date`, `incident_date`, `last_update`) — `Meta.indexes`, миграция сгенерирована (шаг 2), `makemigrations --check` чист.
- [x] Убрать жёсткие уникальные имена в тестах (шаг 6 вектора).
- [ ] Добавить `unique_together` там, где бизнес-правило требует пару полей, а не одно имя (точечный шаг; не блокирует шаблоны и шаг 9).
- [x] Нормализация хранения дат (шаг 5 вектора); точки приёма внешних строк оставлены как контракт.
- [ ] Вынести генерацию уведомлений из синхронного вызова в management-команду с идемпотентным повторным запуском (шаг 9 вектора, вместе с Celery).

## 4. Продуктовые функции (по вектору; 7.1–7.3 закрыты, шаблоны — 8)

- [x] Экспорт всех отчётов в Excel с единым стилем и шапкой; экспорт в PDF (reportlab Platypus, Liberation Sans/Arial с кириллицей, футер «Страница X из Y»).
- [x] Валидация файлов для всех моделей (включая `Document`), единый валидатор PDF/JPG/PNG до 10 МБ (шаг 7.1).
- [x] Дашборд аналитики: графики по обучению, медосмотрам, СОУТ (Chart.js, локальный бандл без CDN) — данные + отрисовка + файл бандла (шаг 7.2).
- [x] Ролевая модель: группы, `UserProfile.role`, `get_role_groups`/`assign_role`, `role_required`/`role_in` + 15 тестов (шаг 7.3). Применение к URL — отдельным точечным шагом по выбору страниц.
- [x] **Проработка всех HTML-шаблонов (шаг 8 вектора):** единый `base.html`/`main_menu.html`/`index.html` (a11y, нативное меню, прогресс-бары с aria); списки — `data-table`+`caption`+`scope`+`empty-state`+кнопки-действия (сотрудники, инциденты, документы, программы обучения, учебные центры/стажировки, уведомления, медосмотры, СОУТ/риски/рабочие места, реестры организации); формы и подтверждения удаления — `form-card`/`confirm-card`+`role="alertdialog"`+`aria-labelledby/describedby`+классы кнопок (employees/documents/incidents/trainings/medical_checks/organization/accounts login+admin change_form); отчётные (10 reports: таблицы/карточки/бейджи/пустые состояния, фильтры плана с `<label>`+`select`, экспорты кнопками). Контрольный grep: 0 `style=`, 0 эмодзи (кроме `w3.org/2000/svg`), 0 CDN; 99 passed.
- [ ] Календарь событий (после ролей, вне цикла — после шага 9).
- [ ] Массовые операции: проведение инструктажа для группы сотрудников (после ролей).
- [ ] Генерация документов: приказы и распоряжения из шаблонов (после ролей).

## 5. Шаблоны отчётов и экспорт PDF/Excel (выполнено отдельной веткой)

- [x] Сервисный слой `reports/services.py` (overview, просрочки, инциденты, СОУТ, документы, риски, compliance-дашборд и отчёт по сотруднику, план-график с фильтрами и приоритетами).
- [x] `reports/exports.py` (`ReportDocument`, `render_xlsx`, `render_pdf`, `build_response` с 400).
- [x] `reports/documents.py` (билдеры всех 9 отчётов, включая `organization_subtitle()` без создания записи).
- [x] `reports/views.py` + `reports/urls.py` (9 экспортных эндпоинтов `<str:format>`, `training_plan_export` с `?format=pdf`).
- [x] Локальные шрифты `static/fonts/LiberationSans-*.ttf` вместо Google Fonts; `static/css/reports.css` без CDN; `base.css` без `'Inter'`.
- [x] 10 шаблонов `reports/templates/reports/*` без эмодзи и внешних ресурсов; индекс дополнен 3 `<canvas>` для Chart.js (шаг 7.2) и приведён к дизайн-системе (шаг 8).

## 6. Производительность (по вектору: пагинация → N+1 → шаблоны → кэш → Celery)

- [x] Пагинация всех списков (шаг 3 вектора).
- [x] Аудит N+1 в `reports` и `trainings` (шаг 4 вектора).
- [x] Проработка всех HTML-шаблонов (шаг 8 вектора; закрыт в `main`).
- [ ] Кэширование главной страницы и отчётов (Redis) (шаг 9 вектора, после шаблонов и N+1).
- [ ] Фоновые задачи: генерация уведомлений и проверка СОУТ через Celery (шаг 9 вектора, последним).

## 7. Критерии готовности этапа 1

1. `pytest -q` — 0 failed во всех приложениях (фактически 99 passed).
2. Ни один тест не создаёт Postgres-БД и не зависит от внешних переменных окружения.
3. Миграции применяются без ручных правок на чистой базе (`makemigrations --check` чист — после шагов 2, 7.1, 7.3).
4. `LoginRequiredMiddleware` покрыт тестами на каждый префикс из белого списка.

## Процесс разработки

- Каждая тема — отдельная ветка `dev/<тема>` и pull request в `main`.
- Коммиты по шагам с русскими сообщениями вида `Область: что сделано`.
- Перед push: `pytest -q` зелёный, `compileall -q` по затронутым приложениям, `manage.py check`, `makemigrations --check` чист; контрольный `git grep` (эмодзи/`style=`/CDN) пуст после шаблонов.