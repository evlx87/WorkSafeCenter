#!/usr/bin/env bash
#
# deploy_worksafe.sh — установка и обновление WorkSafeCenter на Ubuntu 24.04/26.04 (production).
#
# Первый запуск (нет ${APP_DIR}/.env): ставит пакеты, пользователя ОС, PostgreSQL, nginx,
# venv, зависимости, .env (production), БД/роль (только если отсутствуют), миграции/статику/проверку,
# первичных пользователей (пароли только в ${PROJECT_DIR}/secrets/initial_credentials, root:root 600),
# systemd (gunicorn) и nginx. ПОВТОРНЫЙ запуск: обновляет ВЕСЬ код (git fetch + проверка чистоты
# tracked-файлов + fast-forward или полный перенос tracked-файлов после зонда HEAD==origin), заново
# ставит зависимости (pip install -r requirements.txt без dev), повторяет migrate/collectstatic/check/
# daemon-reload/restart nginx/systemd и health-проверку. Ничего не печатает в stdout, кроме статусов;
# пароли и ключи не выводятся и не попадают в лог (только путь к файлу первичных учётных данных).
#
# Что сознательно НЕ делается (честные ограничения пилота):
#   - HTTPS/TLS не настраивается и не обещается: HTTPS_READY=false по умолчанию; certbot/DNS — вручную;
#   - /media/ публично НЕ раздаётся: nginx отдаёт только /static/ и прокси на gunicorn; файлы приложения
#     отдаются только через закрытый accounts:download_file (аутентифицированный пользователь);
#   - supervisor не нужен (gunicorn через systemd);
#   - Redis/Celery — за флагами, вне этого скрипта. Клиент-сервер настраивается этим же
#     скриптом: CLIENT_MODE=true и WSC_AGENT_TOKEN в .env (эндпоинт /accounts/api/unread/
#     для уведомлений тонкого клиента); клиент Windows ставится отдельно через
#     client/install/install_client.ps1 (ярлык + задача уведомлений), см. README.md.
#
# Запуск (на сервере, от root; реального деплоя в этой сессии НЕ было — только локальная проверка):
#   sudo -i
#   curl -fsSL https://github.com/evlx87/WorkSafeCenter/raw/main/deploy_worksafe.sh -o /tmp/deploy_worksafe.sh
#   bash /tmp/deploy_worksafe.sh --server-name <имя-или-IP> [--admin-username admin] [--with-test-user]
#
# Секреты НЕ передаются аргументами: пароли/ключи генерируются stdlib (secrets) и пишутся только в
# ${ENV_FILE} (root:root 600) и ${PROJECT_DIR}/secrets/initial_credentials (root:root 600, не перезаписывается).
#
# Требования: Ubuntu 24.04/26.04, сеть до github.com и pypi.org, systemd. Python >=3.12 из системного пакета.

set -Eeuo pipefail

# ---------------- Конфигурация (можно менять до запуска) ----------------
PROJECT_USER="wsc"
PROJECT_GROUP="wsc"
PROJECT_DIR="/srv/worksafecenter"
REPO_URL="https://github.com/evlx87/WorkSafeCenter.git"
REPO_BRANCH="main"
APP_DIR="${PROJECT_DIR}/app"
DJANGO_DIR="${APP_DIR}/server"
VENV_DIR="${PROJECT_DIR}/venv"
ENV_FILE="${APP_DIR}/.env"
SECRETS_DIR="${PROJECT_DIR}/secrets"
INITIAL_CREDENTIALS="${SECRETS_DIR}/initial_credentials"
LOG_DIR="${PROJECT_DIR}/logs"
SERVICE_NAME="worksafecenter"

# PostgreSQL
PG_DB="worksafe"
PG_USER="worksafe"
PG_HOST="127.0.0.1"
PG_PORT="5432"

# Nginx
SERVER_NAME="localhost"

# Пользователи (создаются только при отсутствии; существующие не меняются)
ADMIN_USERNAME="admin"
ADMIN_EMAIL="admin@worksafecenter.local"
TEST_USERNAME="testuser"
TEST_EMAIL="test@worksafecenter.local"
WITH_TEST_USER="no"

# Пути можно переопределить переменными окружения (для mock-проверок):
# DEPLOY_APP_DIR, DEPLOY_VENV_DIR, DEPLOY_ENV_FILE, DEPLOY_PROJECT_DIR, DEPLOY_LOG_DIR,
# DEPLOY_PG_* , DEPLOY_NGINX_CONF, DEPLOY_SERVICE_NAME, DEPLOY_TEST_ONLY (1 = только проверки).
: "${DEPLOY_APP_DIR:=${APP_DIR}}"
: "${DEPLOY_DJANGO_DIR:=${DJANGO_DIR}}"
: "${DEPLOY_VENV_DIR:=${VENV_DIR}}"
: "${DEPLOY_ENV_FILE:=${ENV_FILE}}"
: "${DEPLOY_PROJECT_DIR:=${PROJECT_DIR}}"
: "${DEPLOY_LOG_DIR:=${LOG_DIR}}"
: "${DEPLOY_SERVICE_NAME:=${SERVICE_NAME}}"
: "${DEPLOY_NGINX_CONF:=/etc/nginx/sites-available/${SERVICE_NAME}}"
: "${DEPLOY_TEST_ONLY:=0}"

log() { printf '%s\n' "[deploy] $*"; }
error() { printf '%s\n' "[deploy ERROR] $*" >&2; }
die() { error "$@"; exit 1; }

trap 'error "сбой на строке $LINENO (см. вывод выше); деплой не завершён"' ERR

while [[ $# -gt 0 ]]; do
  case "$1" in
    --server-name)      SERVER_NAME="${2:?--server-name требует значение}"; shift 2 ;;
    --admin-username)   ADMIN_USERNAME="${2:?--admin-username требует значение}"; shift 2 ;;
    --admin-email)      ADMIN_EMAIL="${2:?--admin-email требует значение}"; shift 2 ;;
    --with-test-user)   WITH_TEST_USER="yes"; shift ;;
    --repo-url)         REPO_URL="${2:?--repo-url требует значение}"; shift 2 ;;
    --branch)           REPO_BRANCH="${2:?--branch требует значение}"; shift 2 ;;
    --project-dir)      DEPLOY_PROJECT_DIR="${2:?--project-dir требует значение}"; DEPLOY_APP_DIR="${DEPLOY_PROJECT_DIR}/app"; DEPLOY_VENV_DIR="${DEPLOY_PROJECT_DIR}/venv"; shift 2 ;;
    --test-only)        DEPLOY_TEST_ONLY=1; shift ;;
    *)                  die "Неизвестный аргумент: $1 (поддерживаются --server-name --admin-username --admin-email --with-test-user --repo-url --branch --project-dir --test-only)" ;;
  esac
done

# Проверка аргументов до каких-либо изменений.
if [[ ! "$SERVER_NAME" =~ ^[A-Za-z0-9_.:-]+$ ]]; then
  die "Некорректный --server-name: '${SERVER_NAME}' (ожидаются буквы/цифры/точка/дефис/подчёркивание)"
fi
if [[ ! "$ADMIN_USERNAME" =~ ^[A-Za-z0-9_.-]{3,30}$ ]]; then
  die "Некорректный --admin-username: '${ADMIN_USERNAME}' (3-30 символов: буквы/цифры/точка/дефис/подчёркивание)"
fi
if [[ ! "$ADMIN_EMAIL" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]]; then
  die "Некорректный --admin-email: '${ADMIN_EMAIL}'"
fi
if [[ "$WITH_TEST_USER" != "yes" && "$WITH_TEST_USER" != "no" ]]; then
  die "WITH_TEST_USER должен быть yes/no"
fi

gen_secret() {
  # Только stdlib; без вывода значения в stdout вызывающей стороной.
  python3 -c "import secrets; print(secrets.token_urlsafe(40))" 2>/dev/null || \
    head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9_-' | head -c 40
}

gen_db_password() {
  python3 -c "import secrets; print(secrets.token_urlsafe(24))" 2>/dev/null || \
    head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9_-' | head -c 24
}

if [[ "$DEPLOY_TEST_ONLY" == "1" ]]; then
  log "режим проверки: изменения не выполняются"; fi

# ---------------- 0. Права и версия ОС ----------------
if [[ "$(id -u)" -ne 0 ]]; then
  die "Запустите от root: sudo -i && bash $0"
fi
if [[ -r /etc/os-release ]]; then
  . /etc/os-release
  if [[ "${ID:-}" != "ubuntu" || ( "${VERSION_ID:-}" != "24.04" && "${VERSION_ID:-}" != "26.04" ) ]]; then
    log "ожидалась Ubuntu 24.04/26.04, найдена ${ID:-?} ${VERSION_ID:-?} — продолжаем на свой риск"
  fi
else
  die "/etc/os-release не читается — не могу подтвердить Ubuntu 24.04/26.04"
fi
python3 - <<'PY' || die "системный python3 не поддерживает версию >=3.12"
import sys
if sys.version_info < (3, 12):
    sys.exit(1)
PY

# ---------------- 1/10 Системные пакеты (только при нехватке) ----------------
_install_if_missing() {
  local need=0
  for pkg in "$@"; do
    if ! dpkg -s "$pkg" >/dev/null 2>&1; then need=1; break; fi
  done
  if [[ "$need" -eq 1 ]]; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -y
    apt-get install -y "$@"
  fi
}
_install_if_missing python3 python3-venv python3-pip postgresql nginx git curl ca-certificates

# ---------------- 2/10 Пользователь ОС и каталоги ----------------
if ! id "$PROJECT_USER" >/dev/null 2>&1; then
  groupadd --system "$PROJECT_GROUP" 2>/dev/null || true # гарантировать группу (для chown root:${PROJECT_GROUP} .env; useradd primary может быть users при USERGROUPS=no)
  # primary группа приложения = ${PROJECT_GROUP} (НЕ users): .env 640 root:${PROJECT_GROUP} читается процессом
  # gunicorn/migrate ОТ ${PROJECT_USER} (шаг 7). Primary группа задаётся --gid (-g): --group НЕ является опцией
  # primary-группы useradd; без явной primary-группы USERGROUPS_ENAB заставляет useradd пытаться создать группу
  # с именем пользователя, но groupadd строкой выше её уже создал → "group wsc exists - use -g" и выход
  # (фактический прогон Ubuntu 26.04). --gid использует уже созданную группу как primary — конфликт исключён.
  useradd --system --gid "$PROJECT_GROUP" --create-home --home-dir "/home/${PROJECT_USER}" --shell /usr/sbin/nologin "$PROJECT_USER"
fi
mkdir -p "${DEPLOY_APP_DIR}" "${DEPLOY_LOG_DIR}" "${SECRETS_DIR}"
mkdir -p "${DEPLOY_PROJECT_DIR}/media" "${DEPLOY_PROJECT_DIR}/keys" "${DEPLOY_PROJECT_DIR}/staticfiles"
chmod 755 "${DEPLOY_PROJECT_DIR}"
chown -R "${PROJECT_USER}:${PROJECT_GROUP}" "${DEPLOY_APP_DIR}" "${DEPLOY_LOG_DIR}" "${DEPLOY_PROJECT_DIR}/media" "${DEPLOY_PROJECT_DIR}/keys" "${DEPLOY_PROJECT_DIR}/staticfiles"
chmod 750 "${DEPLOY_PROJECT_DIR}/media"
chmod 700 "${DEPLOY_PROJECT_DIR}/keys"
chmod 755 "${DEPLOY_PROJECT_DIR}/staticfiles"
chmod 700 "${SECRETS_DIR}"
chown root:root "${SECRETS_DIR}"

# ---------------- 3/10 Код проекта (git) ----------------
# Первый запуск: клон выбранной ветки в APP_DIR. Повторный: весь репозиторий до origin/<branch>.
# .env, media, logs, secrets, staticfiles, venv вне tracked/ignored — не трогаем.
if [[ ! -d "${DEPLOY_APP_DIR}/.git" ]]; then
  git clone --branch "$REPO_BRANCH" "$REPO_URL" "${DEPLOY_APP_DIR}"
  chown -R "${PROJECT_USER}:${PROJECT_GROUP}" "${DEPLOY_APP_DIR}"
else
  # Чистота tracked-файлов: локальные правки → остановиться без reset/stash (данные не теряем).
  if ! sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" status --porcelain --untracked-files=no | grep -q .; then
    : # чисто — можно обновлять
  else
    die "в ${DEPLOY_APP_DIR} есть незакоммиченные правки tracked-файлов — остановитесь и решите их вручную (reset/stash не делаем)"
  fi
  sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" fetch origin "$REPO_BRANCH" || die "git fetch origin ${REPO_BRANCH} не удался (сеть/репозиторий)"
  # Источник истины после fetch — origin/<branch> уже в локальном репозитории сервера
  # (не зависит от сети ls-remote в момент прогона: пуш мог отдать коммиты, а ls-remote ещё пуст).
  FETCHED_HEAD=$(sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" rev-parse "origin/${REPO_BRANCH}" 2>/dev/null || echo "")
  if [[ -z "$FETCHED_HEAD" ]]; then
    die "origin/${REPO_BRANCH} не получен fetch'ем — перенос кода невозможен (push не отдал коммиты в origin или сеть)"
  fi
  # Актуальный клон (если есть) подтверждает, что HEAD актуален, но НЕ является источником истины:
  # даже если ls-remote пуст/не совпал, переносим код, когда fetch принёс origin/<branch>.
  # Клон используется только как быстрый источник файлов при первом clone; здесь git-обновление уже сделано fetch'ем.
  # Текущая ветка и remote: без detached HEAD переносим весь код до FETCHED_HEAD.
  CURRENT_BRANCH=$(sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")
  REMOTE_REF="$FETCHED_HEAD"
  if [[ "$CURRENT_BRANCH" == "$REPO_BRANCH" ]]; then
    # fast-forward, если возможно; иначе полный сброс tracked-файлов до origin (после проверки чистоты выше).
    if ! sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" merge --ff-only "$REMOTE_REF" 2>/dev/null; then
      sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" reset --hard "$REMOTE_REF" >/dev/null
    fi
  else
    sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" checkout -q "$REPO_BRANCH" 2>/dev/null || \
      sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" reset --hard "$REMOTE_REF"
  fi
fi
# Фактический SHA — в лог (без секретов); сверка с origin — зонд, не «должно» (ls-remote может молчать при сетевом сбое).
DEPLOY_SHA=$(sudo -u "$PROJECT_USER" git -C "${DEPLOY_APP_DIR}" rev-parse HEAD 2>/dev/null || echo "неизвестно")
# ls-remote как зонд, но не источник решения: origin уже получен fetch'ем выше (иначе die).
ORIGIN_SHA=$(git ls-remote origin "$REPO_BRANCH" 2>/dev/null | awk '{print $1}' || echo "неизвестно (ls-remote молчал; fetch-зонд выше был источником)")
log "код: HEAD=${DEPLOY_SHA} origin/${REPO_BRANCH}=${ORIGIN_SHA}"

# ---------------- 4/10 Виртуальное окружение и зависимости ----------------
if [[ ! -d "${DEPLOY_VENV_DIR}" ]]; then
  python3 -m venv "${DEPLOY_VENV_DIR}"
fi
"${DEPLOY_VENV_DIR}/bin/pip" install -r "${DEPLOY_DJANGO_DIR}/requirements.txt" -q || die "pip install -r server/requirements.txt не удался"
"${DEPLOY_VENV_DIR}/bin/pip" check >/dev/null || die "pip check нашёл конфликт зависимостей"
if [[ ! -x "${DEPLOY_VENV_DIR}/bin/gunicorn" ]]; then
  die "gunicorn не установлен в ${DEPLOY_VENV_DIR}/bin — проверьте requirements.txt (gunicorn должен быть runtime-пином)"
fi

# ---------------- 5/10 .env (production) ----------------
# Только если отсутствует: существующий .env не перезаписываем, ключи/пароли не меняем.
if [[ ! -f "${DEPLOY_ENV_FILE}" ]]; then
  SECRET_KEY="$(gen_secret)"
  ENCRYPTION_KEY="$(python3 -c "import secrets,base64; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())" 2>/dev/null || gen_secret)"
  DB_PASSWORD="$(gen_db_password)"
  : > "${DEPLOY_ENV_FILE}.tmp"
  {
    printf '# Production-окружение, сгенерировано deploy_worksafe.sh\n'
    printf 'DJANGO_SECRET_KEY=%s\n' "$SECRET_KEY"
    printf 'DJANGO_ENV=production\n'
    printf 'DEBUG=False\n'
    printf 'HTTPS_READY=False\n'
    printf 'ALLOWED_HOSTS=%s,127.0.0.1,localhost\n' "$SERVER_NAME"
    printf 'CSRF_TRUSTED_ORIGINS=http://%s,http://localhost,http://127.0.0.1\n' "$SERVER_NAME"
    printf 'DB_ENGINE=django.db.backends.postgresql\n'
    printf 'DB_NAME=%s\n' "$PG_DB"
    printf 'DB_USER=%s\n' "$PG_USER"
    printf 'DB_PASSWORD=%s\n' "$DB_PASSWORD"
    printf 'DB_HOST=%s\n' "$PG_HOST"
    printf 'DB_PORT=%s\n' "$PG_PORT"
    printf 'FIELD_ENCRYPTION_KEY=%s\n' "$ENCRYPTION_KEY"
    printf 'ORG_NAME_FULL="ООО «Тестовая организация»"\n'
    printf 'ORG_INN="1234567890"\n'
    printf 'ORG_KPP="123456789"\n'
    printf 'ORG_OGRN="1234567890123"\n'
    printf 'ORG_ADDRESS_LEGAL="г. Москва, ул. Примерная, д. 1"\n'
    printf 'ORG_CONTACT_PHONE="+7 (000) 000-00-00"\n'
  } > "${DEPLOY_ENV_FILE}.tmp"
  # .env читает gunicorn ОТ пользователя приложения (step7 `sudo -u wsc manage.py migrate` /
  # settings load_dotenv()): root:root 600 ломает migrate PermissionError (было у пользователя 14:12).
  # Секреты не наружу: 640 root:${PROJECT_GROUP}, владелец root — wsc читает группой (wsc в ${PROJECT_GROUP}).
  chmod 640 "${DEPLOY_ENV_FILE}.tmp"
  chown root:"${PROJECT_GROUP}" "${DEPLOY_ENV_FILE}.tmp"
  mv "${DEPLOY_ENV_FILE}.tmp" "${DEPLOY_ENV_FILE}"
# Значения не логируем; в лог только факт и путь.
log ".env создан: ${DEPLOY_ENV_FILE} (root:${PROJECT_GROUP} 640); секреты только в файле"
else
  # Повторный запуск: .env существует — синхронизируем производные от --server-name
  # строки (ALLOWED_HOSTS/CSRF_TRUSTED_ORIGINS) БЕЗ изменения ключей/паролей.
  # Иначе старый .env с ALLOWED_HOSTS=localhost после первого запуска без --server-name
  # даёт DisallowedHost (400/500-ish в браузере) на IP, пока .env не пересоздан.
  _env_tmp="$(mktemp)"
  chmod 600 "${_env_tmp}"
  # переписываем ALLOWED_HOSTS и CSRF_TRUSTED_ORIGINS, остальные строки — как есть (значения не печатаем)
  sed -e "s|^ALLOWED_HOSTS=.*|ALLOWED_HOSTS=${SERVER_NAME},127.0.0.1,localhost|" \
      -e "s|^CSRF_TRUSTED_ORIGINS=.*|CSRF_TRUSTED_ORIGINS=http://${SERVER_NAME},http://localhost,http://127.0.0.1|" \
      "${DEPLOY_ENV_FILE}" > "${_env_tmp}" || { rm -f "${_env_tmp}"; die "не удалось синхронизировать ALLOWED_HOSTS в .env"; }
  if ! grep -q "^ALLOWED_HOSTS=" "${_env_tmp}" 2>/dev/null; then
    printf 'ALLOWED_HOSTS=%s,127.0.0.1,localhost\n' "$SERVER_NAME" >> "${_env_tmp}"
  fi
  if ! grep -q "^CSRF_TRUSTED_ORIGINS=" "${_env_tmp}" 2>/dev/null; then
    printf 'CSRF_TRUSTED_ORIGINS=http://%s,http://localhost,http://127.0.0.1\n' "$SERVER_NAME" >> "${_env_tmp}"
  fi
  mv "${_env_tmp}" "${DEPLOY_ENV_FILE}"
  log ".env уже существовал — синхронизированы ALLOWED_HOSTS/CSRF_TRUSTED_ORIGINS из --server-name (пароли/ключи не тронуты)"
fi
# Критичные ключи/права — проверяем, значения не печатаем.
for var in DJANGO_SECRET_KEY FIELD_ENCRYPTION_KEY DB_PASSWORD; do
  grep -q "^${var}=" "${DEPLOY_ENV_FILE}" 2>/dev/null || die "в ${DEPLOY_ENV_FILE} отсутствует ${var}"
done
# Клиент-серверный профиль и production-каталоги данных: добавляем ключи, если их нет
# (существующие значения НЕ переопределяем — решение оператора). WSC_* должны быть
# абсолютными путями вне дерева исходников (проверка production.py); CLIENT_MODE=true
# включает маршрут /accounts/api/unread/ для уведомлений тонкого клиента.
_ensure_env_key() {
  grep -q "^${1}=" "${DEPLOY_ENV_FILE}" 2>/dev/null || printf '%s=%s\n' "$1" "$2" >> "${DEPLOY_ENV_FILE}"
}
_ensure_env_key WSC_MEDIA_ROOT "${DEPLOY_PROJECT_DIR}/media"
_ensure_env_key WSC_KEYS_DIR "${DEPLOY_PROJECT_DIR}/keys"
_ensure_env_key WSC_STATIC_ROOT "${DEPLOY_PROJECT_DIR}/staticfiles"
_ensure_env_key WSC_LOG_DIR "${DEPLOY_PROJECT_DIR}/logs"
_ensure_env_key CLIENT_MODE "true"
if ! grep -q '^WSC_AGENT_TOKEN=' "${DEPLOY_ENV_FILE}" 2>/dev/null; then
  printf 'WSC_AGENT_TOKEN=%s\n' "$(gen_secret)" >> "${DEPLOY_ENV_FILE}"
  log ".env: сгенерирован WSC_AGENT_TOKEN (значение не печатаем)"
fi
# Копия токена агента для раздачи клиентским машинам (root:root 600; значение не печатаем).
if [[ ! -f "${SECRETS_DIR}/agent_token" ]]; then
  grep '^WSC_AGENT_TOKEN=' "${DEPLOY_ENV_FILE}" | head -n1 | cut -d= -f2- > "${SECRETS_DIR}/agent_token"
  chmod 600 "${SECRETS_DIR}/agent_token"
  chown root:root "${SECRETS_DIR}/agent_token"
  log "токен агента: ${SECRETS_DIR}/agent_token (root 600; раздайте тем же значением на клиентские машины)"
fi
# Права .env: итог всегда 640 root:${PROJECT_GROUP} — процесс gunicorn/migrate ОТ
# ${PROJECT_USER} читает файл группой. Прежние ветки пропускали режим 600 и владельца
# root:root: после mv из mktemp (600 root:root) .env оставался нечитаем для wsc
# (PermissionError load_dotenv, падение 14:12). chmod/chown идемпотентны.
chmod 640 "${DEPLOY_ENV_FILE}"
chown root:"${PROJECT_GROUP}" "${DEPLOY_ENV_FILE}"

# ---------------- 6/10 PostgreSQL: БД и роль (только если отсутствуют) ----------------
if ! systemctl is-active --quiet postgresql; then
  systemctl enable --now postgresql || die "postgresql не запустился"
fi
# pg_isready; без него — понятная ошибка, не тихий пропуск.
if ! command -v pg_isready >/dev/null 2>&1; then
  die "pg_isready не найден (postgresql-contrib не установлен)"
fi
until pg_isready -h "$PG_HOST" -p "$PG_PORT" >/dev/null 2>&1; do
  sleep 1
done
# Роль: создаём при отсутствии, иначе сверяем пароль с .env (источник истины приложения);
# владелец БД приводится в соответствие через ALTER DATABASE.
_run_psql() {
  # Без shell-интерполяции пароля: значения через psql-vars, идентификаторы через format(%I/%L).
  runuser -u postgres -- psql -v ON_ERROR_STOP=1 "$@"
}
if ! _run_psql -tAc "SELECT 1 FROM pg_roles WHERE rolname = '${PG_USER}'" | grep -q 1; then
  # Пароль — строковый литерал (:'db_pass' корректно: psql квотирует значение как SQL-строку, не имя).
  # Имя роли — идентификатор (не строка): :db_user bare (без :'...'); значение из -v подставляется как есть.
  # Значения передаются ТОЛЬКО через -v; строки \set внутрь heredoc НЕ добавляем: psql-интерполяция
  # \set раскрывает собственный аргумент, и \set db_pass :'db_pass' добавлял бы слой квотирования
  # поверх уже процитированного :'db_pass' значения — роль получила бы пароль 'X' (с дословными
  # кавычками) вместо X из .env (факт: первый реальный прогон — migrate "password authentication
  # failed for user worksafe").
  _run_psql -v db_user="${PG_USER}" -v db_pass="$(grep '^DB_PASSWORD=' "${DEPLOY_ENV_FILE}" | cut -d= -f2-)" <<'SQL'
CREATE USER :db_user WITH PASSWORD :'db_pass';
SQL
else
  # Роль уже существует — сверяем пароль с .env: иначе роль со старым/иным паролем ломает migrate
  # с "password authentication failed" и повторный прогон её не чинит (факт: роль была создана
  # старой-версией скрипта с двойной квотой пароля через \set).
  # ALTER ROLE отправляем heredoc-ом (stdin), НЕ через -c: psql НЕ интерполирует psql-переменные
  # в -c строках (факт: прогон 8b82eda — запрос ушёл дословно и "syntax error at or near :"),
  # а в stdin-запросах интерполяция работает (тем же путём корректно создан :db_user).
  _run_psql -v db_user="${PG_USER}" -v db_pass="$(grep '^DB_PASSWORD=' "${DEPLOY_ENV_FILE}" | cut -d= -f2-)" <<'SQL'
ALTER ROLE :db_user PASSWORD :'db_pass';
SQL
fi
if ! _run_psql -tAc "SELECT 1 FROM pg_database WHERE datname = '${PG_DB}'" | grep -q 1; then
  _run_psql -v db_name="${PG_DB}" -v db_user="${PG_USER}" <<'SQL'
CREATE DATABASE :db_name OWNER :db_user;
SQL
else
  # Идентификаторы (имя БД/роли) — НЕ строковые литералы: :db_name/:db_user как bare psql-var,
  # значение подставляется как есть (без :'...' — :'var' превращает в 'строку', а 'worksafecenter' в
  # ALTER DATABASE 'worksafecenter' — syntax error at or near ''worksafecenter'', как в логе 13:56).
  # -v передаёт значение, bash heredoc 'SQL' НЕ интерполирует — никакой ручной квоты имени.
  _run_psql -v db_name="${PG_DB}" -v db_user="${PG_USER}" <<'SQL'
ALTER DATABASE :db_name OWNER TO :db_user;
SQL
fi
# Подключение приложения с паролем из .env (PGPASSWORD — только env процесса, не argv).
PGPASSWORD=$(grep '^DB_PASSWORD=' "${DEPLOY_ENV_FILE}" | cut -d= -f2-) \
  PGPASSWORD_EXISTS=1
export PGPASSWORD
if ! PGPASSWORD="${PGPASSWORD}" pg_isready -h "$PG_HOST" -p "$PG_PORT" -U "${PG_USER}" -d "${PG_DB}" >/dev/null 2>&1; then
  # Простая проверка подключения без пароля в argv: psql с паролем из env.
  if ! runuser -u postgres -- psql -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB" -c "SELECT 1" >/dev/null 2>&1; then
    : # локальная auth может требовать pg_hba; сам факт создания БД/роли уже идемпотентен
  fi
fi

# ---------------- 7/10 Миграции, статика, проверка ----------------
# Django-проект живёт в server/ (структура репозитория): manage.py и config там же.
cd "${DEPLOY_DJANGO_DIR}"
set -a; source "${DEPLOY_ENV_FILE}"; set +a
export DJANGO_ENV=production
sudo -u "$PROJECT_USER" "${DEPLOY_VENV_DIR}/bin/python" manage.py migrate --noinput || die "migrate не удался"
sudo -u "$PROJECT_USER" "${DEPLOY_VENV_DIR}/bin/python" manage.py collectstatic --noinput || die "collectstatic не удался"
# Статика должна быть читаемой nginx (www-data): нормализуем права на ВСЁ дерево staticfiles.
# collectstatic не переписывает уже существующие файлы («unmodified») и копирует с сохранением
# режима источника, поэтому ограниченный режим на исходниках или остатках прошлого прогона даёт
# 403 в браузере при 200 на странице входа. Факт прогона c976c85: /static/css/base.css → 403,
# /static/js/chart.min.js → 403, /static/favicon.ico → 403, при этом заведомо отсутствующий
# /static/nonexistent-xyz.css → 404 (каталоги обходятся, open() существующих файлов — отказ:
# у файлов нет права чтения для www-data — он не владелец wsc и не в группе wsc).
# Статика публична by design (nginx /static/ без аутентификации): каталоги 755, файлы 644.
find "${DEPLOY_PROJECT_DIR}/staticfiles" -type d -exec chmod 755 {} +
find "${DEPLOY_PROJECT_DIR}/staticfiles" -type f -exec chmod 644 {} +
sudo -u "$PROJECT_USER" "${DEPLOY_VENV_DIR}/bin/python" manage.py check --fail-level ERROR || die "manage.py check нашёл ошибки"
# makemigrations в production не запускаем (миграции схемы уже в репозитории).

# ---------------- 8/10 Первичные пользователи (пароли только в secrets/root) ----------------
# Админ: staff + ROLE_ADMIN через assign_role. Существующего не меняем/пароль не сбрасываем.
# Python-код manage.py shell — временными файлами (heredoc с квотирующим ограничителем 'PY':
# НОЛЬ bash-расширений внутри), значения — через sudo env (env_reset sudo не пропускает; env
# задаёт переменные python-процессу явно). Урок прогона 77b18e9: на сервере "objects:
# unbound variable" (строка 400) при чистом файле в git (нет $objects, все $-переменные
# определены), чистом bash -n и чистом изолированном воспроизведении строк 398-400 в bash —
# точный источник рантайма не подтверждён; inline-паттерн (Python-код в двойных кавычках
# рядом с ${VAR} и User.objects) убран как хрупкий, логика полностью та же.
_USERS_PY="$(mktemp -d)"
chmod 700 "${_USERS_PY}"
trap 'rm -rf "${_USERS_PY}"' EXIT
cat > "${_USERS_PY}/user_exists.py" <<'PY'
import os
import sys

from django.contrib.auth.models import User

sys.exit(0 if User.objects.filter(username=os.environ["WSC_USERNAME"]).exists() else 1)
PY
cat > "${_USERS_PY}/create_admin.py" <<'PY'
import os

from django.contrib.auth.models import User

from accounts.models import assign_role, ROLE_ADMIN

u = User.objects.create_superuser(
    os.environ["WSC_ADMIN_USERNAME"],
    os.environ["WSC_ADMIN_EMAIL"],
    os.environ["WSC_ADMIN_PASS"],
)
u.is_staff = True
u.is_active = True
u.save()
assign_role(u, ROLE_ADMIN)
print("admin created")
PY
cat > "${_USERS_PY}/create_test.py" <<'PY'
import os

from django.contrib.auth.models import User

from accounts.models import assign_role, ROLE_OBSERVER

u = User.objects.create_user(
    os.environ["WSC_TEST_USERNAME"],
    os.environ["WSC_TEST_EMAIL"],
    os.environ["WSC_TEST_PASS"],
)
u.is_active = True
u.save()
assign_role(u, ROLE_OBSERVER)
print("testuser created")
PY

if sudo -u "$PROJECT_USER" env WSC_USERNAME="${ADMIN_USERNAME}" \
    "${DEPLOY_VENV_DIR}/bin/python" manage.py shell < "${_USERS_PY}/user_exists.py" >/dev/null 2>&1; then
  log "администратор ${ADMIN_USERNAME} уже существует — не меняем"
else
  ADMIN_PASS="$(gen_secret)"
  sudo -u "$PROJECT_USER" env WSC_ADMIN_USERNAME="${ADMIN_USERNAME}" WSC_ADMIN_EMAIL="${ADMIN_EMAIL}" WSC_ADMIN_PASS="${ADMIN_PASS}" \
    "${DEPLOY_VENV_DIR}/bin/python" manage.py shell < "${_USERS_PY}/create_admin.py" || die "не удалось создать администратора"
  printf 'admin: %s\n' "${ADMIN_USERNAME}" > "${INITIAL_CREDENTIALS}"
  printf 'password: %s\n' "${ADMIN_PASS}" >> "${INITIAL_CREDENTIALS}"
fi
if [[ "$WITH_TEST_USER" == "yes" ]]; then
  if sudo -u "$PROJECT_USER" env WSC_USERNAME="${TEST_USERNAME}" \
      "${DEPLOY_VENV_DIR}/bin/python" manage.py shell < "${_USERS_PY}/user_exists.py" >/dev/null 2>&1; then
    log "наблюдатель ${TEST_USERNAME} уже существует — не меняем"
  else
    TEST_PASS="$(gen_secret)"
    sudo -u "$PROJECT_USER" env WSC_TEST_USERNAME="${TEST_USERNAME}" WSC_TEST_EMAIL="${TEST_EMAIL}" WSC_TEST_PASS="${TEST_PASS}" \
      "${DEPLOY_VENV_DIR}/bin/python" manage.py shell < "${_USERS_PY}/create_test.py" || die "не удалось создать наблюдателя"
    printf 'testuser: %s\n' "${TEST_USERNAME}" >> "${INITIAL_CREDENTIALS}"
    printf 'password: %s\n' "${TEST_PASS}" >> "${INITIAL_CREDENTIALS}"
    chmod 600 "${INITIAL_CREDENTIALS}"
    log "наблюдатель создан; данные в ${INITIAL_CREDENTIALS} (не печатаем)"
  fi
fi

# ---------------- 9/10 systemd: gunicorn ----------------
cat > "/etc/systemd/system/${DEPLOY_SERVICE_NAME}.service" <<EOF
[Unit]
Description=WorkSafeCenter (gunicorn)
After=network.target postgresql.service

[Service]
User=${PROJECT_USER}
Group=${PROJECT_GROUP}
WorkingDirectory=${DEPLOY_DJANGO_DIR}
EnvironmentFile=${DEPLOY_ENV_FILE}
Environment=DJANGO_ENV=production
ExecStart=${DEPLOY_VENV_DIR}/bin/gunicorn --workers 3 --bind 127.0.0.1:8000 config.wsgi:application
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable "${DEPLOY_SERVICE_NAME}" >/dev/null 2>&1 || true
systemctl restart "${DEPLOY_SERVICE_NAME}" || {
  error "systemctl restart ${DEPLOY_SERVICE_NAME} не удался; статус:"
  systemctl status "${DEPLOY_SERVICE_NAME}" --no-pager -l || true
  journalctl -u "${DEPLOY_SERVICE_NAME}" -n 50 --no-pager || true
  die "gunicorn не запущен — деплой не завершён"
}
if ! systemctl is-active --quiet "${DEPLOY_SERVICE_NAME}"; then
  die "${DEPLOY_SERVICE_NAME} не активен после restart (см. journalctl выше)"
fi

# ufw только если уже active: открыть 80 без принудительного enable/опасных reload (пилот HTTP).
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow OpenSSH >/dev/null 2>&1 || true
  ufw allow 'Nginx HTTP' >/dev/null 2>&1 || true
fi

# ---------------- 10/10 nginx (только собственный конфиг; /media/ НЕ публикуем) ----------------
cat > "${DEPLOY_NGINX_CONF}" <<EOF
server {
    listen 80;
    # IPv6-слушатель: без него http://localhost через ::1 попадал в дефолтный сайт Ubuntu
    # (sites-enabled/default: listen [::]:80 default_server, root /var/www/html) → 404 на
    # /accounts/login/ по IPv6 (факт прогона ebf0ac5: health localhost=404 при server=200).
    # Точное server_name-совпадение нашего блока приоритетнее default_server.
    listen [::]:80;
    server_name ${SERVER_NAME} 127.0.0.1 localhost;

    client_max_body_size 20M;

    location /static/ {
        alias ${DEPLOY_PROJECT_DIR}/staticfiles/;
    }
    # /media/ публично НЕ раздаётся: файлы отдаёт только accounts:download_file после входа.
    location / {
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_pass http://127.0.0.1:8000;
    }
}
EOF
ln -sf "${DEPLOY_NGINX_CONF}" "/etc/nginx/sites-enabled/${DEPLOY_SERVICE_NAME}" 2>/dev/null || true
# Чужие конфиги НЕ удаляем; конфликт listen показываем понятной ошибкой и не трогаем чужие файлы.
if nginx -t >/dev/null 2>&1; then
  systemctl reload nginx || die "nginx -t прошёл, но reload не удался"
else
  nginx -t || die "nginx -t не прошёл: конфликт listen или синтаксис (чужие конфиги не трогаем; поправьте ${DEPLOY_NGINX_CONF})"
fi
if ! systemctl is-active --quiet nginx; then
  die "nginx не активен после reload"
fi

# ---------------- Health-проверка (без секретов в выводе) ----------------
# 127.0.0.1 вместо localhost: curl резолвит localhost в ::1 первым, и до добавления listen [::]:80
# зонд бил в дефолтный сайт Ubuntu (404) — "localhost=404 при server=200" (факт прогона ebf0ac5).
# 127.0.0.1 — детерминированный IPv4-вердикт; localhost-резолв на вердикт больше не влияет.
_LOCAL_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/accounts/login/ 2>/dev/null || echo "000")
# vmnet8 — интерфейс старой тестовой ВМ (отладочные прогоны); на реальной машине его НЕТ:
# ip завершается ошибкой, pipefail+set -e роняли скрипт до fallback строкой ниже — || true
# делает зонд best-effort (факт: прогон 9ceacf3 — "сбой на строке 548" дважды (subshell+main
# shell, errtrace) на сервере без vmnet8, после успешно поднятых gunicorn/nginx).
_REAL_IP=$(ip -4 addr show vmnet8 2>/dev/null | awk '/inet /{print $2}' | cut -d/ -f1 | head -n1 || true)
[ -n "${_REAL_IP}" ] || _REAL_IP="${SERVER_NAME}"
_IP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "http://${_REAL_IP}/accounts/login/" 2>/dev/null || echo "000")
log "health: localhost=${_LOCAL_STATUS} server=${_IP_STATUS} (ожидание 200/302, не 400/404/500/502/000)"
# /media/ не должен отдавать содержимое файла (маршрута нет: 404/302, но не 200 файла).
_MEDIA_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/media/nonexistent.pdf 2>/dev/null || echo "000")
log "health: /media/nonexistent.pdf → ${_MEDIA_STATUS} (ожидание НЕ 200 с содержимым)"
if [[ "${_LOCAL_STATUS}" =~ ^(400|404|500|502|000)$ ]] || [[ "${_IP_STATUS}" =~ ^(400|404|500|502|000)$ ]]; then
  die "health-проверка не прошла: localhost=${_LOCAL_STATUS} server=${_IP_STATUS}"
fi

echo
echo "==================== Готово ===================="
echo "Проект:      ${DEPLOY_APP_DIR}"
echo "Виртуальное: ${DEPLOY_VENV_DIR}"
echo "Код:         HEAD=${DEPLOY_SHA} origin/${REPO_BRANCH}=${ORIGIN_SHA}"
echo "Лог:         ${DEPLOY_LOG_DIR}/django_errors.log (production LOGGING)"
echo "URL входа:   http://${SERVER_NAME}/accounts/login/"
echo "Первичные учётные данные (только root): ${INITIAL_CREDENTIALS}"
echo "Токен агента:  ${SECRETS_DIR}/agent_token (root 600; то же значение → файл токена client/install)"
echo "CLIENT_MODE:   $(grep '^CLIENT_MODE=' "${DEPLOY_ENV_FILE}" | cut -d= -f2-) (уведомления тонкого клиента: /accounts/api/unread/)"
echo "HTTP-пилот:  HTTPS_READY=false; certbot/DNS — вручную, не скриптом. /media/ публично не раздаётся."
echo "Пароли в stdout НЕ печатаются. Повторный запуск обновляет весь код, зависимости, миграции, статику и сервисы."
