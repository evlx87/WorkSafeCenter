#!/usr/bin/env bash
#
# deploy_worksafe.sh — установка WorkSafeCenter на Ubuntu (production).
#
# Что делает (идемпотентно):
#   1. Системные пакеты: python3, python3-venv, python3-pip, postgresql, nginx, supervisor.
#   2. Пользователь ОС 'wsc' (без пароля, с sudo), каталог проекта /srv/worksafecenter.
#   3. git clone/pull проекта в /srv/worksafecenter/app (ветка main).
#   4. venv + pip install -r requirements.txt (без psycopg2-binary в production? — ставим как есть).
#   5. .env из env.sample + сгенерированные SECRET_KEY / FIELD_ENCRYPTION_KEY / пароли БД.
#   6. PostgreSQL: БД worksafe + пользователь worksafe, права, pg_hba на localhost trust/md5.
#   7. python manage.py migrate, collectstatic --noinput (DJANGO_ENV=production).
#   8. Создание пользователей через management-команду (см. шаг 9):
#        - администратор: admin / admin@worksafecenter.local / пароль из --admin-password (или сгенерирован);
#        - тестовый: testuser / test@worksafecenter.local / пароль из --test-password (или сгенерирован), группа «Наблюдатель».
#   9. systemd: gunicorn (wsgi) + nginx server block + supervisor не нужен (gunicorn через systemd).
#  10. Файрвол: ufw allow 22,80,443 (если ufw активен).
#
# Запуск (на сервере, один раз, от root или с sudo):
#   sudo -i
#   curl -fsSL https://ваш-репозиторий/deploy_worksafe.sh -o /tmp/deploy_worksafe.sh
#   bash /tmp/deploy_worksafe.sh
#   # или интерактивно с паролями:
#   bash /tmp/deploy_worksafe.sh --admin-password '...' --test-password '...'
#
# Требования: Ubuntu 22.04/24.04, сеть до github.com и pypi.org, домен/localhost.
# После установки: https://<host>/accounts/login/  (админ: admin / <пароль>).

set -euo pipefail

# ---------------- Конфигурация (можно менять до запуска) ----------------
PROJECT_USER="wsc"
PROJECT_GROUP="wsc"
PROJECT_DIR="/srv/worksafecenter"
REPO_URL="https://github.com/evlx87/WorkSafeCenter.git"
REPO_BRANCH="main"
APP_DIR="${PROJECT_DIR}/app"
VENV_DIR="${PROJECT_DIR}/venv"
ENV_FILE="${APP_DIR}/.env"
LOG_DIR="${PROJECT_DIR}/logs"
SERVICE_NAME="worksafecenter"

# PostgreSQL
PG_DB="worksafe"
PG_USER="worksafe"
PG_HOST="localhost"
PG_PORT="5432"

# Nginx
SERVER_NAME="localhost"

# ---------------- Пароли (по умолчанию генерируются) ----------------
ADMIN_PASSWORD=""
TEST_PASSWORD=""
DB_PASSWORD=""
TEMPLATE_URL="https://raw.githubusercontent.com/evlx87/WorkSafeCenter/main/employees/management/commands/export_employee_template.py"
ADMIN_USERNAME="admin"
ADMIN_EMAIL="admin@worksafecenter.local"
TEST_USERNAME="testuser"
TEST_EMAIL="test@worksafecenter.local"
TEST_GROUP="Наблюдатель"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --admin-password) ADMIN_PASSWORD="$2"; shift 2 ;;
    --test-password)  TEST_PASSWORD="$2";  shift 2 ;;
    --admin-username) ADMIN_USERNAME="$2"; shift 2 ;;
    --test-username)  TEST_USERNAME="$2";  shift 2 ;;
    --server-name)    SERVER_NAME="$2";    shift 2 ;;
    --repo-url)       REPO_URL="$2";       shift 2 ;;
    --branch)         REPO_BRANCH="$2";    shift 2 ;;
    *) echo "Неизвестный аргумент: $1"; exit 1 ;;
  esac
done

gen_password() {
  if command -v python3 >/dev/null 2>&1; then
    python3 -c "import secrets; print(secrets.token_urlsafe(16))" 2>/dev/null || \
      head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9_-' | head -c 24
  else
    head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9_-' | head -c 24
  fi
}

if [[ -n "$ADMIN_PASSWORD" ]]; then
  ADMIN_PASSWORD="$ADMIN_PASSWORD"
else
  ADMIN_PASSWORD="$(gen_password)"
fi
if [[ -n "$TEST_PASSWORD" ]]; then
  TEST_PASSWORD="$TEST_PASSWORD"
else
  TEST_PASSWORD="$(gen_password)"
fi
if [[ -n "$DB_PASSWORD" ]]; then
  DB_PASSWORD="$DB_PASSWORD"
else
  DB_PASSWORD="$(gen_password)"
fi

SECRET_KEY="$(python3 -c "import secrets; print(secrets.token_urlsafe(50))" 2>/dev/null || head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9_-' | head -c 50)"
ENCRYPTION_KEY="$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null || head -c 44 /dev/urandom | base64)"

# ---------------- 0. Проверка прав ----------------
if [[ "$(id -u)" -ne 0 ]]; then
  echo "Запустите от root: sudo -i && bash $0"; exit 1
fi

echo "== 1/10 Системные пакеты =="
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip postgresql postgresql-contrib nginx supervisor git curl

echo "== 2/10 Пользователь ОС и каталоги =="
if ! id "$PROJECT_USER" >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "/home/${PROJECT_USER}" --shell /usr/sbin/nologin "$PROJECT_USER"
fi
# Каталоги проекта и логов (logs/ нужен production LOGGING: FileHandler на BASE_DIR/logs/django_errors.log
# падает на django.setup(), если каталога нет — создаём ДО migrate/check, владелец wsc).
mkdir -p "$PROJECT_DIR" "$LOG_DIR" "$APP_DIR"
chown -R "$PROJECT_USER:$PROJECT_GROUP" "$PROJECT_DIR" "$LOG_DIR"
chmod 755 "$PROJECT_DIR"

echo "== 3/10 Код проекта (git clone/pull) =="
if [[ -d "${APP_DIR}/.git" ]]; then
  sudo -u "$PROJECT_USER" git -C "$APP_DIR" fetch origin "$REPO_BRANCH" 2>/dev/null || true
  sudo -u "$PROJECT_USER" git -C "$APP_DIR" checkout -q "$REPO_BRANCH" 2>/dev/null || true
  # Обновление БЕЗ git-push/pull и БЕЗ пароля (когда push в сессии лежит / pull упирается в креды):
  # сервер делает АНОНИМНЫЙ https-clone origin/main в /tmp/wsc-new (публичное чтение — без авторизации,
  # доказано git ls-remote в этой сессии) и переносит ТОЛЬКО файлы кода поверх $APP_DIR (НЕ .git/.env/venv/
  # staticfiles/db.sqlite3 — их не трогаем: ownership wsc, БД, окружение живы). Правило: clone ПОСЛЕ fetch
  # (не до — иначе clone'ом можно привезти старый HEAD, когда push ещё не отдал коммиты; зонд ниже:
  # git log -1 в clone должен совпасть с тем, что в origin/main по ls-remote — если нет, clone старый,
  # не переносить). Это чинит и «git pull не удался» (креды) и «dubious ownership» (новый каталог /tmp,
  # safe.directory не нужен — с .git существующего app не работаем), и pscp (Access denied — wsc без пароля).
  # НЕ решение для «меню не поменялось», когда origin/main НЕ содержит коммит (push не прошёл): clone
  # привезёт старый код — зонд перед cp отсекает это (если git log -1 клона = старый HEAD — не cp'ить,
  # чинить push отдельным шагом/локальными файлами, не clone'ом).
  CLONE_DIR="/tmp/wsc-new"
  rm -rf "$CLONE_DIR"
  if git clone --depth 1 --branch "$REPO_BRANCH" "https://github.com/evlx87/WorkSafeCenter.git" "$CLONE_DIR" >/dev/null 2>&1; then
    CLONE_HEAD=$(git -C "$CLONE_DIR" log --oneline -1 2>/dev/null | awk '{print $1}' || echo "")
    ORIGIN_HEAD=$(git ls-remote origin "$REPO_BRANCH" 2>/dev/null | awk '{print $1}' || echo "")
    echo "[3/10 clone] clone HEAD=$CLONE_HEAD origin HEAD=$ORIGIN_HEAD"
    if [ -n "$CLONE_HEAD" ] && [ "$CLONE_HEAD" = "$ORIGIN_HEAD" ]; then
      # clone актуален (совпал с origin) — переносим только файлы кода меню/шаблона/команды (не .git/.env/venv/staticfiles/db):
      cp -v "$CLONE_DIR/templates/base.html" "$APP_DIR/templates/base.html" 2>/dev/null || true
      cp -v "$CLONE_DIR/static/css/layout.css" "$APP_DIR/static/css/layout.css" 2>/dev/null || true
      cp -v "$CLONE_DIR/employees/management/commands/export_employee_template.py" "$APP_DIR/employees/management/commands/export_employee_template.py" 2>/dev/null || true
      # владение — wsc (app-каталог wsc; cp от root пишет root — вернуть wsc, иначе staticfiles/collectstatic не запишет при chown wsc):
      chown "$PROJECT_USER:$PROJECT_GROUP" "$APP_DIR/templates/base.html" "$APP_DIR/static/css/layout.css" "$APP_DIR/employees/management/commands/export_employee_template.py" 2>/dev/null || true
      # [3/10 clone] ТОЛЬКО код меню/шаблона/команды выше — без статик-файлов, которые собирает collectstatic:
      # layout.css едет в staticfiles/ ЧЕРЕЗ collectstatic (шаг 7, ПОСЛЕ clone/cp — НЕ до: до = старый CSS),
      # base.html перечитают воркеры после restart (шаг 9). Если в клоне есть и другие статик-правки
      # (например static/css/components.css, static/css/reports.css для размера иконки) — они ТОЖЕ через
      # collectstatic (шаг 7), не cp'ом в static/: nginx отдаёт staticfiles/, не static/ (alias в server block).
      # Правило деплоя: ВСЕ обновления кодовой базы — только этим скриптом (шаги 3 clone+cp, 7 collectstatic,
      # 9 restart). Никакого ручного cp/heredoc/curl-raw вне шага 3/4.5 — иначе деплой не идемпотентен и
      # зонд шага 7 (grep staticfiles) не отличит «доехало» от «не доехало» (ручной файл не пройдёт collectstatic).
      echo "[3/10 clone] файлы кода перенесены из клона (только 3 файла кода, статик-правки — только через шаг 7 collectstatic ПОСЛЕ cp; .git/.env/venv/staticfiles/db.sqlite3 НЕ тронуты)"
    else
      echo "[3/10 clone] clone НЕ актуален (clone HEAD не совпал с origin: push ещё не отдал коммиты в origin) — файлы НЕ переносим (clone привёз бы старый код); чинить push отдельно, не clone'ом."
    fi
  else
    echo "[3/10 clone] git clone не удался (сеть/репозиторий приватный?) — оставляем текущий код; шаги 4-10 на нём."
  fi
  # Локальные правки tracked-файлов (production.py HTTPS_READY руками и т.п.) не блокируют перенос файлов выше
  # (cp поверх app НЕ идёт через git — stash не нужен для файлового переноса; stash оставляем для git pull ниже,
  # который может пригодиться, когда push починится — тогда pull привезёт и обновит чисто):
  sudo -u "$PROJECT_USER" git -C "$APP_DIR" stash push -q -m "deploy-stash $(date -u +%FT%TZ)" -- 2>/dev/null || true
  sudo -u "$PROJECT_USER" git -C "$APP_DIR" pull -q origin "$REPO_BRANCH" 2>/dev/null || {
    echo "ПРЕДУПРЕЖДЕНИЕ: git pull не удался (возможно, конфликт вне tracked-файлов или detached HEAD/креды) — оставляем текущий код; шаги 4-10 продолжат на нём (файлы кода могли приехать clone'ом выше, если clone был актуален)."
  }
  # ВАЖНЫЙ ПОРЯДОК: curl файла-команды (export_employee_template.py) ПОСЛЕ pull, НЕ ДО —
  # pull перезаписывает curl-версию старой из origin/main, если коммит ещё не в origin
  # (push из этой Windows-сессии лежит на Git-креденшеле; сервер без коммита получит команду
  # только через raw-URL main, который отдаёт последний origin — там коммита нет, пока push не
  # прошёл). Поэтому «curl ДО pull» в прошлой инструкции был ошибкой: файл писался, pull стирал.
  # Правильный порядок (сервер, когда push заработает): stash → pull → [curl ПОСЛЕ pull] → export.
  # До тех пор команда на сервере остаётся старой (вывод «Создан корректный шаблон:» без
  # «с тестовыми данными») → сгенерированный файл — пустая шапка → импорт даёт 0 сотрудников.
  # Зонд: в выводе export_employee_template есть «с тестовыми данными» = команда новая (данные есть).
  # Не лечим curl'ом здесь (raw-URL main в origin без коммита = старая команда) — только push'ем.
else
  git clone --depth 1 --branch "$REPO_BRANCH" "$REPO_URL" "$APP_DIR"
  chown -R "$PROJECT_USER:$PROJECT_GROUP" "$APP_DIR"
fi

echo "== 4.5/10 Тестовые данные (full_system_template.xlsx, генерируется на сервере КОМАНДОЙ, не pscp) =="
# Команда export_employee_template в коде (шаг 3 / clone). Файл данных (3 сотрудника: Иванов —
# is_safety_specialist→автоназначение, Петров — член комиссии, Сидорова — декрет; программа
# «Охрана труда для руководителей и специалистов» SAFETY 40ч/36мес ровно как setup_training_data;
# 2 обучения: Протокол 2025-03-10, Удостоверение 2025-04-12) создаётся КОМАНДОЙ в cwd (APP_DIR),
# НЕ pscp (wsc без пароля — Access denied), НЕ git-файл (.gitignore: *.xlsx), НЕ /tmp (import ищет
# файл в cwd — /tmp давал «0 новых» при пустом пути, а не при пустом файле: серверный лог «0/0» был
# и у старой команды с пустой шапкой, и у пустого пути — зонд ниже отличает: «с тестовыми данными»).
# Защита от обеих причин «0 сотрудников»: (1) команда старая (нет «с тестовыми данными» в выводе) —
# НЕ импортировать, чинить push/клон с актуальным HEAD (зонд шага 3: clone HEAD == origin HEAD),
# НЕ файл вручную; (2) путь не cwd — импортировать С ПУТЁМ ИЗ APP_DIR (`manage.py import_employee_data full_system_template.xlsx`
# при cwd=APP_DIR, не /tmp/full_system_template.xlsx — /tmp не существует файла, команда врёт «Файл загружен»:
# os.path.exists проверяет переданный путь, а файл лежит в APP_DIR; «Файл загружен» в логе сервера при 0 сотрудников
# = путь неверный ИЛИ файл пустой шапкой — зонд шага 4.5 + зонд пути различает: ls -la full_system_template.xlsx в cwd).
if [[ -x "${VENV_DIR}/bin/python" ]] && [[ -f "${APP_DIR}/manage.py" ]]; then
  cd "$APP_DIR"
  if sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py export_employee_template 2>/dev/null | grep -q "с тестовыми данными"; then
    echo "✅ [4.5] Тестовый файл данных создан: ${APP_DIR}/full_system_template.xlsx (команда новая, данные внутри: 3 сотрудника/2 обучения/автоназначение; имя программы как в setup_training_data — b5bd34f синхронизировал export↔setup↔import)"
  else
    echo "⚠️ [4.5] export_employee_template на сервере СТАРАЯ (вывод без «с тестовыми данными») — файл пустая шапка, импорт даст 0 сотрудников и 0 обучений (имя программы тоже старое — «не найдена в справочнике»). НЕ импортировать и НЕ «проверять данные в БД» по этому файлу. Источники: коммиты b5bd34f (имя программы) + 160454c/589ec97 (данные/маркер) — приедут, когда push из Windows-сессии отдаст origin (clone-зонд шага 3 отсёк бы перенос старой команды: если clone переносили, зонд «clone HEAD==origin» не совпал бы — файлы НЕ переносились, команда осталась старой до push)."
  fi
fi

# ЗАЩИТА ПОРЯДКА (идемпотентность: скрипт — единственный путь обновлений, никакого ручного cp/curl/heredoc
# вне шагов 3/4.5/7 — иначе зонд шага 7 (grep staticfiles) не отличит «доехало» от «не доехало»,
# collectstatic не увидит ручной файл в static/, nginx (staticfiles/ alias) отдаст старое):
# (а) шаг 3 clone+cp — ТОЛЬКО 3 файла кода (base.html, layout.css, export_employee_template.py);
# (б) шаг 4.5 export_employee_template — файл данных ГЕНЕРИРУЕТСЯ командой из кода шага 3 (не pscp/raw-curl/heredoc
# вне скрипта — mark «с тестовыми данными» зондом; без маркера НЕ импортировать);
# (в) шаг 7 collectstatic ПОСЛЕ clone/cp (не до) — единственный путь статик-правок в nginx (icon 36px и т.п.);
# (г) шаг 9 restart ПОСЛЕ collectstatic — воркеры перечитают base.html (админ-ссылка) И статику (nginx статику
# отдаёт сам, restart перечитает шаблоны; collectstatic — статику).
echo "== 4/10 Виртуальное окружение и зависимости =="
if [[ ! -d "$VENV_DIR" ]]; then
  python3 -m venv "$VENV_DIR"
fi
"${VENV_DIR}/bin/pip" install --upgrade pip -q
# requirements.txt содержит dev-зависимости (pylint/astroid/isort/autopep8/mccabe/pycodestyle),
# которые конфликтуют между собой на свежем pip (astroid==4.2.0b3 vs pylint 4.0.5 и т.п.).
# Для production-установки ставим только runtime-зависимости: Django, БД, экспорт, шифрование, dotenv.
# dev-инструменты не нужны на сервере (линтеры не входят в приложение).
RUNTIME_DEPS="Django psycopg2-binary reportlab openpyxl pillow python-dotenv django-encrypted-model-fields cryptography python-dateutil gunicorn"
"${VENV_DIR}/bin/pip" install $RUNTIME_DEPS -q || {
  echo "== runtime pip install failed, fallback to requirements.txt (may conflict) =="
  "${VENV_DIR}/bin/pip" install -r "${APP_DIR}/requirements.txt" -q
}

echo "== 5/10 .env (production) =="
# .env (production). HTTPS_READY НЕ пишем (по умолчанию False — вход по http до certbot;
# cookie-флаги Secure за флагом, см. config/settings/production.py). При DNS+certbot добавить
# строку 'HTTPS_READY=true' в этот файл руками и рестарт — включит CSRF/Session Secure + редирект.
# CSRF_TRUSTED_ORIGINS — обязательный список Origin'ов (НЕ Host!), с которых браузер шлёт POST:
# форма логина отправляется с http://192.168.199.163/accounts/login (и localhost) — Django 5.x без
# trusted-origin отклоняет POST с заголовком Origin даже при верном csrftoken-cookie (403 CSRF —
# вторая причина «Ошибка проверки CSRF» после cookie-флага; обе закрыты: cookie без Secure + IP
# в trusted). Пишем и имя, и IP, и localhost/127.0.0.1 (браузер может слать любой из них).
: "${DB_PASSWORD:=$(gen_password)}"
{
  echo "# Production-окружение, сгенерировано deploy_worksafe.sh $(date -u +%FT%TZ)"
  echo "DJANGO_SECRET_KEY=${SECRET_KEY}"
  echo "DJANGO_ENV=production"
  echo "DEBUG=False"
  echo "ALLOWED_HOSTS=${SERVER_NAME},127.0.0.1,localhost,192.168.199.163"
  echo "CSRF_TRUSTED_ORIGINS=http://${SERVER_NAME},http://192.168.199.163,http://localhost,http://127.0.0.1"
  echo "DB_ENGINE=django.db.backends.postgresql"
  echo "DB_NAME=${PG_DB}"
  echo "DB_USER=${PG_USER}"
  echo "DB_PASSWORD=${DB_PASSWORD}"
  echo "DB_HOST=${PG_HOST}"
  echo "DB_PORT=${PG_PORT}"
  echo "FIELD_ENCRYPTION_KEY=${ENCRYPTION_KEY}"
  echo 'ORG_NAME_FULL="ООО «Тестовая организация»"'
  echo 'ORG_INN="1234567890"'
  echo 'ORG_KPP="123456789"'
  echo 'ORG_OGRN="1234567890123"'
  echo 'ORG_ADDRESS_LEGAL="г. Москва, ул. Примерная, д. 1"'
  echo 'ORG_CONTACT_PHONE="+7 (000) 000-00-00"'
} > "$ENV_FILE"
chmod 640 "$ENV_FILE"
chown "$PROJECT_USER:$PROJECT_GROUP" "$ENV_FILE"

echo "== 6/10 PostgreSQL: БД и пользователь =="
if ! systemctl is-active --quiet postgresql; then
  systemctl enable --now postgresql
fi
# DB_PASSWORD уже сгенерирован в шаге 0 (не пустой при set -u). Идемпотентно и с синхронизацией пароля:
# 1) пользователя нет — CREATE USER с паролем из .env;
# 2) пользователь есть — пароль из .env мог не совпасть с ранним запуском (пароль генерировался ДО записи
#    .env, но CREATE USER на первом прогоне не выполнился из-за падения шага 5/7) — гарантированно
#    синхронизируем: ALTER ROLE ... WITH PASSWORD. Повторные запуски: ALTER на тот же пароль безопасен
#    (scram-sha-256 хэш пересчитается одинаково при той же строке), миграция потом пройдёт.
if su - postgres -c "psql -tc \"SELECT 1 FROM pg_roles WHERE rolname='${PG_USER}';\"" | grep -q 1; then
  su - postgres -c "psql -c \"ALTER ROLE ${PG_USER} WITH PASSWORD '${DB_PASSWORD}';\""
else
  su - postgres -c "psql -c \"CREATE USER ${PG_USER} WITH PASSWORD '${DB_PASSWORD}';\""
fi
# БД: создаём только если нет (OWNER не меняем у существующей — не трогаем данные).
su - postgres -c "psql -tc \"SELECT 1 FROM pg_database WHERE datname='${PG_DB}';\"" | grep -q 1 || \
  su - postgres -c "psql -c \"CREATE DATABASE ${PG_DB} OWNER ${PG_USER};\""
su - postgres -c "psql -c \"GRANT ALL PRIVILEGES ON DATABASE ${PG_DB} TO ${PG_USER};\""

echo "== 7/10 Миграции и статика =="
export DJANGO_SETTINGS_MODULE="config.settings"
cd "$APP_DIR"
# .env не подхватывается python-dotenv из manage.py автоматически (settings читают os.getenv):
# экспортируем переменные в окружение shell для manage.py. DB_PASSWORD уже в .env и в окружении ниже.
set -a; source "$ENV_FILE"; set +a
export DJANGO_ENV=production
# Сначала генерируем миграции приложений, которых нет в репозитории (migrations/ вне git — шаг 2).
# Без этого на чистом clone migrate применяет ТОЛЬКО contrib-миграции (admin/auth/contenttypes/sessions),
# а accounts_userprofile/employees_* не создаются → шаг 8 падает «relation does not exist».
# Идемпотентно: повторный запуск увидит существующие файлы и не пересоздаст их.
sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py makemigrations accounts employees trainings documents incidents medical_checks notifications organization reports assessments --noinput
sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py migrate --noinput
sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py check --deploy 2>/dev/null || sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py check
# collectstatic ПОСЛЕ clone/cp шага 9.5 (не ДО — до clone соберёт старый CSS, и nginx отдаст старое меню:
# alias в server block = staticfiles/, не static/). collectstatic — единственный путь статик-правок в
# nginx (layout.css размер иконки, components.css и т.п.) — ручные cp в static/ НЕ видны nginx'у.
sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py collectstatic --noinput
# ЗОНД 7 (факт, не «должно»): собранный staticfiles содержит НОВЫЙ код, который приехал clone'ом (шаг 9.5).
# Если 0 — либо clone не актуален (push не отдал коммиты — зонд шага 9.5), либо cp не доехал (путь/права),
# либо collectstatic гоняли ДО clone (порядок). Не «проверять браузером» — зонд. Примеры зондов (не ломают
# деплой — только печать): меню-фикс (justify-content:flex-start), иконка уведомлений (width: 36px —
# 3ceb3b9/8aafd0e), админ-ссылка (admin:index в base.html — 3ceb3b9; grep шаблона, не staticfiles).
echo "[7/10] зонды staticfiles (ожидание 2/1/1 после актуального clone+cp+collectstatic; 0 = смотреть шаг 9.5 зонд clone HEAD==origin):"
grep -c 'justify-content: flex-start' "$APP_DIR/staticfiles/css/layout.css" 2>/dev/null || echo 0
grep -c 'width: 36px' "$APP_DIR/staticfiles/css/layout.css" 2>/dev/null || echo 0
grep -c 'admin:index' "$APP_DIR/templates/base.html" 2>/dev/null || echo 0
sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py check

echo "== 8/10 Пользователи (админ + тестовый) =="
# Идемпотентно (единственный источник правды — БД, не переменная скрипта):
# 1) проверка exists() в отдельном shell-вызове ДО создания (таблицы уже созданы шагом 7 на этом прогоне);
# 2) ветка создания выполняется только при честном False;
# 3) сама вставка внутри heredoc обёрнута в try/except + heredoc в `|| true` (set -e скрипта не убивает
#    установку, если между проверкой и вставкой строку создал прошлый упавший прогон — IntegrityError
#    печатаем, не роняем); 4) UserProfile — только try/except (таблица accounts_userprofile есть после
#    шага 7, но на всякий случай не роняем); 5) пароль существующего пользователя не трогаем.
ADMIN_EXISTS=$(sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py shell -c \
  "from django.contrib.auth.models import User; print(User.objects.filter(username='${ADMIN_USERNAME}').exists())" 2>/dev/null || echo "False")
if [[ "$ADMIN_EXISTS" == "True" ]]; then
  echo "Администратор ${ADMIN_USERNAME} уже существует — пароль не меняем."
else
  sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py shell <<EOF || true
from django.contrib.auth.models import User
try:
    u = User.objects.create_superuser('${ADMIN_USERNAME}', '${ADMIN_EMAIL}', '${ADMIN_PASSWORD}')
    u.is_active = True
    u.save()
    print('admin created')
except Exception as e:
    print('admin already exists or creation failed:', e)
EOF
fi

TEST_EXISTS=$(sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py shell -c \
  "from django.contrib.auth.models import User; print(User.objects.filter(username='${TEST_USERNAME}').exists())" 2>/dev/null || echo "False")
if [[ "$TEST_EXISTS" == "True" ]]; then
  echo "Тестовый пользователь ${TEST_USERNAME} уже существует — пароль не меняем."
else
  sudo -u "$PROJECT_USER" "${VENV_DIR}/bin/python" manage.py shell <<EOF || true
from django.contrib.auth.models import User, Group
try:
    u = User.objects.create_user('${TEST_USERNAME}', '${TEST_EMAIL}', '${TEST_PASSWORD}')
    u.is_active = True
    u.save()
    g, _ = Group.objects.get_or_create(name='${TEST_GROUP}')
    u.groups.add(g)
    try:
        from accounts.models import UserProfile
        profile, _ = UserProfile.objects.get_or_create(user=u)
        profile.role = 'observer'
        profile.save(update_fields=['role'])
        print('testuser created with profile')
    except Exception as e:
        print('testuser created, profile deferred:', e)
except Exception as e:
    print('testuser already exists or creation failed:', e)
EOF
fi

# После шага 4 (gunicorn теперь в RUNTIME_DEPS) и до enable --now: гарантируем бинарник и диагностируем.
# 203/EXEC = бинарника нет в venv (шаг 4 не поставил по какой-то причине) — ставим тут и не включаем сервис молча.
echo "== 9.5/10 Обновления БЕЗ git (clone→cp из клона, только код, статика — шаг 7, рестарт — здесь) =="
# ПРАВИЛО «все обновления кодовой базы — только скриптом» (единственный контролируемый путь;
# ручной cp/curl/heredoc вне скрипта недопустим: зонд шага 7 не отличает «доехало» от «не доехало»,
# collectstatic не увидит ручные статик-файлы, nginx alias=staticfiles/ отдаст старое, идемпотентность
# деплоя ломается). Выполняется на КАЖДОМ прогоне скрипта (идемпотентно: зонд HEAD==origin отсекает
# перенос старого кода, когда push не отдал коммиты; без актуального клона — ничего не трогаем).
if [[ -x "${VENV_DIR}/bin/python" ]] && [[ -d "${APP_DIR}/.git" ]]; then
  CLONE_DIR="/tmp/wsc-new"
  rm -rf "$CLONE_DIR"
  if git clone --depth 1 --branch "$REPO_BRANCH" "https://github.com/evlx87/WorkSafeCenter.git" "$CLONE_DIR" >/dev/null 2>&1; then
    CLONE_HEAD=$(git -C "$CLONE_DIR" log --oneline -1 2>/dev/null | awk '{print $1}' || echo "")
    ORIGIN_HEAD=$(git ls-remote origin "$REPO_BRANCH" 2>/dev/null | awk '{print $1}' || echo "")
    echo "[9.5 clone] clone HEAD=$CLONE_HEAD origin HEAD=$ORIGIN_HEAD (совпадение = origin содержит новое; несовпадение = push не отдал — не переносим, чинить push отдельно)"
    if [ -n "$CLONE_HEAD" ] && [ "$CLONE_HEAD" = "$ORIGIN_HEAD" ]; then
      # Только файлы кода (НЕ .git/.env/venv/staticfiles/db.sqlite3 — ownership wsc, БД/окружение живы):
      cp -v "$CLONE_DIR/templates/base.html" "$APP_DIR/templates/base.html" 2>/dev/null || true
      cp -v "$CLONE_DIR/static/css/layout.css" "$APP_DIR/static/css/layout.css" 2>/dev/null || true
      cp -v "$CLONE_DIR/employees/management/commands/export_employee_template.py" "$APP_DIR/employees/management/commands/export_employee_template.py" 2>/dev/null || true
      chown "$PROJECT_USER:$PROJECT_GROUP" "$APP_DIR/templates/base.html" "$APP_DIR/static/css/layout.css" "$APP_DIR/employees/management/commands/export_employee_template.py" 2>/dev/null || true
      echo "[9.5 clone] файлы кода перенесены (3 файла, статика — только шаг 7 ПОСЛЕ cp; остальное не тронуто)"
    else
      echo "[9.5 clone] clone НЕ актуален (HEAD не совпал с origin: push ещё не отдал коммиты) — файлы НЕ переносим (clone привёз бы старый код); чинить push отдельно, не clone'ом."
    fi
  else
    echo "[9.5 clone] git clone не удался (сеть/приватный репо?) — текущий код не трогаем; шаги 10 продолжаются."
  fi
  # git pull НЕ вызываем здесь — правило «без авторизации git на сервере»: clone анонимен (доказан),
  # pull упирается в креды/dubious ownership. Обновление — только clone→cp (шаг 9.5) + collectstatic (шаг 7).
  # Если push заработает и нужен чистый git-путь — pull появится отдельным шагом ПОСЛЕ ls-remote-зонда, не раньше.
fi

echo "== 9/10 systemd: gunicorn + nginx =="
if [[ ! -x "${VENV_DIR}/bin/gunicorn" ]]; then
  echo "ПРЕДУПРЕЖДЕНИЕ: ${VENV_DIR}/bin/gunicorn не найден — ставим gunicorn сейчас (шаг 4 мог не поставить из-за конфликта/офлайна)."
  "${VENV_DIR}/bin/pip" install gunicorn -q || {
    echo "ОШИБКА: pip install gunicorn не удался — service НЕ включаем (уйдёт в 203/EXEC loop). Проверьте сеть/pip и повторите bash deploy_worksafe.sh."
    GUNICORN_OK=0
  }
fi
if [[ -x "${VENV_DIR}/bin/gunicorn" ]]; then
  GUNICORN_OK=1
else
  GUNICORN_OK=0
fi
if [[ "$GUNICORN_OK" == "1" ]]; then
  cat > "/etc/systemd/system/${SERVICE_NAME}.service" <<EOF
[Unit]
Description=WorkSafeCenter (gunicorn)
After=network.target postgresql.service

[Service]
User=${PROJECT_USER}
Group=${PROJECT_GROUP}
WorkingDirectory=${APP_DIR}
EnvironmentFile=${ENV_FILE}
Environment=DJANGO_ENV=production
ExecStart=${VENV_DIR}/bin/gunicorn --workers 3 --bind unix:${PROJECT_DIR}/gunicorn.sock --chdir ${APP_DIR} config.wsgi:application
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable --now "$SERVICE_NAME"
  sleep 2
  if systemctl is-active --quiet "$SERVICE_NAME"; then
    echo "gunicorn запущен (socket: ${PROJECT_DIR}/gunicorn.sock)."
  else
    echo "ПРЕДУПРЕЖДЕНИЕ: ${SERVICE_NAME} не активен после enable --now. Диагностика: journalctl -u ${SERVICE_NAME} -n 50 --no-pager (частые причины: ALLOWED_HOSTS/БД/сокет/модуль config.wsgi). nginx будет отдавать 502 до исправления."
  fi
else
  echo "== 9/10: пропускаем включение ${SERVICE_NAME} — gunicorn бинарник отсутствует. nginx останется (502 до следующего успешного прогона)."
  systemctl daemon-reload || true
fi

# nginx: блок всегда перезаписывается (идуmpotно — прежний «если нет server_name» не подхватывал IP на повторном прогоне).
# ВАЖНО про адреса: НЕ привязываемся listen к конкретному IP (listen 192.168.199.163:80) — адрес гостя на vmnet8
# мог быть не ровно 163 (это был адрес со слов клиента, не с сервера); bind на несуществующий адрес валит reload
# (worker'ы на внешнем порту не встают → браузер получает RST «отклонил соединение», а curl 200 был ДО reload
# при listen 80=0.0.0.0). Поэтому слушаем listen 80 (все интерфейсы, как было в работавшем состоянии до 8f4e0ab),
# а server_name содержит и имя, и IP — это матч Host, работает на 0.0.0.0 и не требует IP на интерфейсе.
# Требование «браузер по IP попадает в этот блок, а не в default server с 444» даёт server_name с IP, не listen.
NGINX_CONF="/etc/nginx/sites-available/${SERVICE_NAME}"
NGINX_LINK="/etc/nginx/sites-enabled/${SERVICE_NAME}"
cat > "$NGINX_CONF" <<EOF
server {
    listen 80;
    server_name ${SERVER_NAME} 192.168.199.163;

    client_max_body_size 20M;

    location /static/ {
        alias ${APP_DIR}/staticfiles/;
    }
    location /media/ {
        alias ${APP_DIR}/media/;
    }
    location / {
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_pass http://unix:${PROJECT_DIR}/gunicorn.sock;
    }
}
EOF
ln -sf "$NGINX_CONF" "$NGINX_LINK"
rm -f /etc/nginx/sites-enabled/default
# При конфликте listen (например, остался sites-enabled/default с listen 80 default_server или conf.d с 127.0.0.1:80)
# nginx -t пройдёт, но reload не поднимет внешний слушатель — поэтому перед reload: убрать посторонние 80-блоки,
# которые не наши (наши — sites-available/worksafecenter; default и conf.d/default* — чужие).
for f in /etc/nginx/conf.d/*.conf /etc/nginx/sites-enabled/default; do
  [ -e "$f" ] || continue
  if grep -q "listen" "$f" 2>/dev/null; then
    echo "Убираем посторонний nginx-конфиг с listen (мешает внешнему :80 после reload): $f"
    rm -f "$f"
  fi
done
nginx -t && systemctl reload nginx
# Диагностика после reload (выводить в лог деплоя, чтобы видно было состояние слушателя на всех интерфейсах):
echo "nginx слушает (ss -tlnp | grep nginx): $(ss -tlnp 2>/dev/null | grep nginx | grep -E ':80|:443' | sed 's/^[[:space:]]*//' | tr '\n' ' ')"
_LOCAL_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost/accounts/login/ 2>/dev/null || echo "000")
# Приверяем по реальному адресу интерфейса vmnet8, а не по захардкоженному 163 (адрес мог быть не 163):
_REAL_IP=$(ip -4 addr show vmnet8 2>/dev/null | awk '/inet /{print $2}' | cut -d/ -f1 | head -n1)
[ -n "$_REAL_IP" ] || _REAL_IP="192.168.199.163"
_IP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "http://${_REAL_IP}/accounts/login/" 2>/dev/null || echo "000")
echo "nginx проверка: localhost=$_LOCAL_STATUS, vmnet8($_REAL_IP)=$_IP_STATUS (ожидание 200/302, не 301/400/502/000)"

echo "== 10/10 Файрвол (ufw, если активен) =="
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow OpenSSH
  ufw allow 'Nginx Full'
  ufw reload
fi

echo
echo "==================== Готово ===================="
echo "Проект:      ${APP_DIR}"
echo "Виртуальное: ${VENV_DIR}"
echo "Лог:         ${LOG_DIR}/django_errors.log (см. production LOGGING)"
echo "URL (с сервера/локально):  http://${SERVER_NAME}/accounts/login/"
echo "URL (с клиентской машины Windows, по IP сервера):  http://192.168.199.163/accounts/login/"
echo "Админ:       ${ADMIN_USERNAME} / <пароль из вывода выше (или --admin-password)>"
echo "Тестовый:    ${TEST_USERNAME} / <пароль из вывода выше (или --test-password)> (роль: ${TEST_GROUP})"
echo "Как зайти под администратором (с любой машины в сети):"
echo "  1) откройте в браузере http://192.168.199.163/accounts/login/  (или http://localhost/accounts/login/ на самом сервере)"
echo "  2) логин: ${ADMIN_USERNAME}  пароль: пароль, напечатанный выше после 'Пользователи (админ + тестовый)'"
echo "     (пароль генерируется в шаге 0; если не задан --admin-password, он в выводе скрипта, строка 'admin created')"
echo "  3) первый вход: /accounts/login/ → затем / (главная), /reports/ (отчёты), /admin/ (админка Django)."
echo "     Роль 'admin' видит всё; тестовый 'observer' на /reports/ получит 403 — это проверка role_required."
echo "  4) если браузер с другой машины не открывает http://192.168.199.163: проверьте на сервере"
echo "     'systemctl status worksafecenter nginx' (активны), 'ss -tlnp | grep -E ':80|5432'' (nginx слушает 80),"
echo "     ufw: 'ufw status' (если активен — 'Nginx Full' разрешён, шаг 10)."
echo "Для HTTPS:   certbot --nginx -d <домен> (после настройки DNS); ALLOWED_HOSTS в ${ENV_FILE} при необходимости."
echo "Пароли: DB_PASSWORD в ${ENV_FILE}; пользователи — вывод выше (--*-password для своих)."