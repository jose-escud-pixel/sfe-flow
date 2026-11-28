#!/usr/bin/env bash
# SFe-Flow PostgreSQL platform v1
# Preparación del servidor; no publica ni emite documentos electrónicos.
set -Eeuo pipefail
umask 027
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
ACTION=${1:-menu}
BASE=/opt/sfe-flow
STATE=/var/lib/sfe-flow-platform
LOGDIR=/var/log/sfe-flow-platform
SELF=$(readlink -f -- "${BASH_SOURCE[0]}")
fail() { echo "ERROR: $*" >&2; exit 1; }
help_text() {
    echo 'Uso: sudo bash preparar-sfe-flow.sh [instalar|estado|informe|backup|menu]'
    echo 'Prepara PostgreSQL para SFe-Flow. No instala Arandu ni cambia el kernel.'
}
if [[ "$ACTION" == --help || "$ACTION" == ayuda ]]; then help_text; exit 0; fi
[[ $# -le 1 && $EUID -eq 0 ]] || fail 'Ejecutá con sudo y una sola acción.'
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 && $(dpkg --print-architecture) == amd64 ]] || fail 'Se requiere Ubuntu 24.04 amd64.'
install -d -m 750 "$STATE" "$LOGDIR"
# Comparte la exclusión con el instalador anterior para no ejecutar APT en paralelo.
exec 9>/run/lock/arandu-platform.lock
flock -n 9 || fail 'Cerrá el otro instalador o menú antes de continuar.'
LOG="$LOGDIR/$(date +%Y%m%d-%H%M%S)-$$.log"
exec > >(tee -a "$LOG") 2>&1
trap 'rc=$?; echo "Se detuvo en línea $LINENO (código $rc). Log: $LOG. No se borraron datos."; exit "$rc"' ERR
sql_admin() { runuser -u postgres -- psql -X -p 5432 -v ON_ERROR_STOP=1 "$@"; }
status() {
    echo '=== SFe-Flow: plataforma PostgreSQL ==='
    printf 'Kernel: '; uname -r
    for service in apache2 postgresql@18-main mongod; do
        systemctl show "$service" --property=LoadState,ActiveState,SubState,UnitFileState
    done
    if command -v pg_lsclusters >/dev/null; then pg_lsclusters; fi
    if command -v apache2ctl >/dev/null; then apache2ctl -v; apache2ctl -t; fi
    if [[ -x "$BASE/platform-venv/bin/python" ]]; then
        runuser -u sfeflow -- "$BASE/platform-venv/bin/python" -c 'import fastapi, sqlalchemy, psycopg; print("FastAPI",fastapi.__version__); print("SQLAlchemy",sqlalchemy.__version__); print("Psycopg",psycopg.__version__)'
    fi
    if command -v pg_isready >/dev/null; then
        pg_isready -h /var/run/postgresql -p 5432 || true
    fi
    echo 'Solo infraestructura: la aplicación SFe-Flow aún requiere adaptación y despliegue.'
}
report() {
    local dest
    dest=$(mktemp "${PWD}/resultado-sfe-postgresql-$(date +%Y%m%d-%H%M%S)-XXXXXX.txt")
    {
        date -u
        status
        echo '=== Versiones ==='
        dpkg-query -W '-f=${binary:Package}\t${Version}\n' postgresql-18 postgresql-client-18 apache2 python3 2>/dev/null || true
        if [[ -f "$STATE/python-requirements.txt" ]]; then cat "$STATE/python-requirements.txt"; fi
        echo '=== Prueba de conexión como usuario de la aplicación ==='
        if [[ -f "$STATE/installed-v1" ]]; then
            runuser -u sfeflow -- psql -X -h /var/run/postgresql -p 5432 -d sfeflow -v ON_ERROR_STOP=1 -c 'SELECT current_database(), current_user, version();'
        fi
        echo '=== Puertos ==='
        ss -lnt
    } > "$dest" 2>&1
    chmod 600 "$dest"
    if [[ -n ${SUDO_UID:-} && -n ${SUDO_GID:-} ]]; then chown "$SUDO_UID:$SUDO_GID" "$dest"; fi
    echo "Informe para compartir: $dest"
}
backup() {
    [[ -f "$STATE/installed-v1" ]] || fail 'Primero completá la instalación.'
    install -d -m 700 /var/backups/sfe-flow
    local dest tmp
    dest="/var/backups/sfe-flow/sfeflow-$(date +%Y%m%d-%H%M%S)-$$.dump"
    tmp=$(mktemp /var/backups/sfe-flow/.dump-XXXXXX)
    if runuser -u sfeflow -- /usr/lib/postgresql/18/bin/pg_dump -h /var/run/postgresql -p 5432 -d sfeflow -Fc > "$tmp"; then
        /usr/lib/postgresql/18/bin/pg_restore --list "$tmp" >/dev/null
        mv "$tmp" "$dest"
        echo "Respaldo creado: $dest"
    else
        rm -f "$tmp"
        fail 'No se pudo completar el respaldo.'
    fi
}
install_base() {
    ip -4 addr show | grep -q 'inet 192\.100\.101\.24/' || fail 'No es la IP del servidor nuevo del diagnóstico.'
    if [[ ! -f "$STATE/managed-v1" ]]; then
        [[ ! -e "$BASE" && ! -L "$BASE" && ! -e /etc/sfe-flow ]] || fail 'Ya existen rutas SFe-Flow; revisar antes de continuar.'
        if getent passwd sfeflow >/dev/null || getent group sfeflow >/dev/null; then fail 'Ya existe sfeflow sin identificar.'; fi
        if command -v pg_lsclusters >/dev/null && [[ -n $(pg_lsclusters -h) ]]; then fail 'Ya existe un clúster PostgreSQL; no se modificará automáticamente.'; fi
        [[ -z $(ss -H -lnt 'sport = :5432') ]] || fail 'Puerto PostgreSQL 5432 ocupado.'
        touch "$STATE/managed-v1"
    fi
    apt-get update
    apt-get install -y ca-certificates curl python3-venv python3-dev build-essential libpq-dev apache2
    install -d -m 755 /usr/share/postgresql-common/pgdg
    key=$(mktemp "$STATE/pgdg-key-XXXXXX")
    curl --fail --silent --show-error --location --retry 3 --connect-timeout 15 --max-time 90 \
        https://www.postgresql.org/media/keys/ACCC4CF8.asc -o "$key"
    install -m 644 "$key" /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
    cat > /etc/apt/sources.list.d/sfe-flow-pgdg.sources <<'PGDG'
Types: deb
URIs: https://apt.postgresql.org/pub/repos/apt
Suites: noble-pgdg
Architectures: amd64
Components: main
Signed-By: /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
PGDG
    chmod 644 /etc/apt/sources.list.d/sfe-flow-pgdg.sources
    apt-get update
    # Rama estable explícita; no instalar versiones RC ni saltar de major automáticamente.
    apt-get install -y postgresql-18 postgresql-client-18
    if ! pg_lsclusters -h | awk '$1==18 && $2=="main" {found=1} END {exit !found}'; then
        pg_createcluster 18 main --start
    fi
    [[ $(pg_lsclusters -h | awk '$1==18 && $2=="main" {print $3}') == 5432 ]] || fail 'El clúster no usa 5432; revisar sin sobrescribir configuración.'
    systemctl enable --now postgresql postgresql@18-main
    pg_isready -h /var/run/postgresql -p 5432
    listen=$(sql_admin -Atc 'SHOW listen_addresses')
    [[ "$listen" == localhost || "$listen" == 127.0.0.1 ]] || fail 'PostgreSQL está configurado para escuchar fuera de loopback; revisar.'
    if ! getent passwd sfeflow >/dev/null; then
        useradd --system --user-group --home-dir /var/lib/sfe-flow --shell /usr/sbin/nologin sfeflow
    fi
    install -d -m 750 -o sfeflow -g sfeflow /var/lib/sfe-flow
    install -d -m 755 "$BASE"
    install -d -m 750 -o root -g sfeflow /etc/sfe-flow
    # Autenticación peer local: el proceso Linux sfeflow accede como rol sfeflow,
    # sin contraseñas en argumentos, red ni archivos compartidos.
    sql_admin <<'SQL'
SELECT 'CREATE ROLE sfeflow LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='sfeflow')\gexec
SELECT 'CREATE DATABASE sfeflow OWNER sfeflow'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='sfeflow')\gexec
SQL
    [[ $(sql_admin -Atc "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname='sfeflow'") == sfeflow ]] || fail 'La base pertenece a otro rol; no se cambia.'
    [[ $(sql_admin -Atc "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication FROM pg_roles WHERE rolname='sfeflow'") == f ]] || fail 'El rol sfeflow tiene privilegios elevados; revisar.'
    sql_admin -d sfeflow -c 'REVOKE CREATE ON SCHEMA public FROM PUBLIC;'
    python3 -m venv "$BASE/platform-venv"
    "$BASE/platform-venv/bin/python" -m pip install --upgrade pip
    "$BASE/platform-venv/bin/python" -m pip install --upgrade fastapi 'uvicorn[standard]' 'psycopg[binary]' sqlalchemy alembic jinja2 python-multipart cryptography 'pwdlib[argon2]' PyJWT httpx
    "$BASE/platform-venv/bin/python" -m pip check
    chmod -R a+rX "$BASE/platform-venv"
    runuser -u sfeflow -- "$BASE/platform-venv/bin/python" - <<'PY'
import psycopg
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,text
url='postgresql+psycopg://sfeflow@/sfeflow?host=/var/run/postgresql&port=5432'
engine=create_engine(url)
with engine.connect() as connection:
    assert connection.execute(text('SELECT current_database()')).scalar_one()=='sfeflow'
with psycopg.connect('dbname=sfeflow user=sfeflow host=/var/run/postgresql port=5432') as conn:
    conn.execute('CREATE TEMP TABLE sfe_connection_test (id integer PRIMARY KEY, payload jsonb NOT NULL)')
    conn.execute('INSERT INTO sfe_connection_test VALUES (1, %s)', ('{"status":"ok"}',))
    assert conn.execute('SELECT payload FROM sfe_connection_test WHERE id=1').fetchone()[0]['status']=='ok'
    conn.rollback()
app=FastAPI()
@app.get('/healthz')
def health(): return {'status':'ok'}
with TestClient(app) as client:
    assert client.get('/healthz').json()=={'status':'ok'}
print('OK: PostgreSQL real, rol local, escritura/lectura temporal, SQLAlchemy y FastAPI.')
PY
    "$BASE/platform-venv/bin/python" -m pip freeze > "$STATE/python-requirements.txt"
    if [[ ! -e /etc/sfe-flow/database.env ]]; then
        printf '%s\n' 'DATABASE_URL="postgresql+psycopg://sfeflow@/sfeflow?host=/var/run/postgresql&port=5432"' > /etc/sfe-flow/database.env
        chown root:sfeflow /etc/sfe-flow/database.env
        chmod 640 /etc/sfe-flow/database.env
    fi
    a2enmod proxy proxy_http headers rewrite
    apache2ctl -t
    systemctl enable --now apache2
    systemctl reload apache2
    # Se reemplaza el motor para este servidor; no se purgan paquetes ni archivos MongoDB.
    if [[ -f /var/lib/arandu-platform/managed-v1 ]] && systemctl cat mongod >/dev/null 2>&1; then
        systemctl disable --now mongod
    fi
    if [[ "$SELF" != /usr/local/sbin/sfe-flow-manager.sh ]]; then
        if [[ -e /usr/local/sbin/sfe-flow-manager.sh ]]; then
            grep -q '^# SFe-Flow PostgreSQL platform v1' /usr/local/sbin/sfe-flow-manager.sh || fail 'Ya existe un administrador ajeno con ese nombre.'
        fi
        install -m 755 "$SELF" /usr/local/sbin/sfe-flow-manager.sh
    fi
    touch "$STATE/installed-v1"
    echo 'Base PostgreSQL preparada. No se desplegó todavía la aplicación SFe-Flow.'
    echo 'Menú: sudo sfe-flow-manager.sh'
    report
}
case "$ACTION" in
    instalar) install_base ;;
    estado) status ;;
    informe) report ;;
    backup) backup ;;
    menu)
        while true; do
            printf '\nSFe-Flow · PostgreSQL\n1) Preparar / completar plataforma\n2) Ver estado\n3) Guardar informe\n4) Respaldar base PostgreSQL\n0) Salir\n'
            IFS= read -r -p 'Opción: ' choice || break
            case "$choice" in
                1) install_base ;;
                2) status ;;
                3) report ;;
                4) backup ;;
                0) break ;;
                *) echo 'Opción inválida.' ;;
            esac
        done ;;
    *) help_text; exit 1 ;;
esac
