#!/usr/bin/env bash
# Deploy SFe-Flow v3 into the prepared Ubuntu PostgreSQL server.
set -Eeuo pipefail
umask 027
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
BASE=/opt/sfe-flow
CONFIG=/etc/sfe-flow
fail(){ echo "ERROR: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fail 'Ejecutá con sudo.'
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 ]] || fail 'Se requiere Ubuntu 24.04 preparado.'
[[ -f /var/lib/sfe-flow-platform/installed-v1 ]] || fail 'Primero completar preparar-sfe-flow.sh.'
[[ "$SOURCE" != *$'\n'* ]] || fail 'Ruta de origen inválida.'
exec 9>/run/lock/sfe-flow-application.lock
flock -n 9 || fail 'Cerrá el administrador SFe-Flow.'
exec 8>/run/lock/arandu-platform.lock
flock -n 8 || fail 'Hay un instalador de plataforma en ejecución.'
[[ -r "$CONFIG/database.env" ]] || fail 'Falta configuración de PostgreSQL.'
[[ ! -f "$CONFIG/application-installed-v3" ]] || fail 'La aplicación ya está instalada. Usá sudo sfe-flow-manager.sh actualizar.'
getent passwd sfeflow >/dev/null
systemctl is-active --quiet postgresql@18-main || fail 'PostgreSQL no está activo.'
apache2ctl -t
if [[ ! -f "$CONFIG/application-managed-v3" ]]; then
    [[ ! -e /etc/apache2/sites-available/sfe-flow.conf && ! -e /etc/systemd/system/sfe-flow.service && ! -e "$BASE/current" ]] || fail 'Hay archivos de otra instalación; revisar.'
    [[ -z $(ss -H -lnt 'sport = :8092') ]] || fail 'Puerto interno 8092 ocupado.'
    for site in /etc/apache2/sites-enabled/*.conf; do
        [[ -e "$site" ]] || continue
        [[ $(basename "$site") == 000-default.conf ]] || fail "Hay otro sitio activo: $site. No se modificará automáticamente."
    done
    if [[ -e /usr/local/sbin/sfe-flow-manager.sh ]]; then
        grep -q '^# SFe-Flow PostgreSQL platform v1' /usr/local/sbin/sfe-flow-manager.sh || fail 'El administrador existente no es el de esta plataforma.'
    fi
    install -d -m 700 /var/backups/sfe-flow
    tar -czf "/var/backups/sfe-flow/apache-antes-aplicacion-$(date +%Y%m%d-%H%M%S).tar.gz" -C /etc apache2
    [[ ! -e /usr/local/sbin/sfe-flow-manager.sh ]] || cp -p /usr/local/sbin/sfe-flow-manager.sh "$CONFIG/platform-manager.sh"
    touch "$CONFIG/application-managed-v3"
fi
install -d -m 755 "$BASE/releases"
release=$(mktemp -d "$BASE/releases/$(date +%Y%m%d-%H%M%S)-XXXXXX")
chmod 755 "$release"
cp -R "$SOURCE/sfe" "$SOURCE/static" "$SOURCE/templates" "$SOURCE/migrations" "$SOURCE/tests" "$SOURCE/scripts" "$release/"
cp "$SOURCE/requirements.txt" "$SOURCE/alembic.ini" "$SOURCE/SCHEMA_VERSION" "$release/"
python3 -m venv "$release/.venv"
"$release/.venv/bin/python" -m pip install -r "$release/requirements.txt"
"$release/.venv/bin/python" -m pip check
chmod -R a+rX "$release"
if [[ ! -f "$CONFIG/app.env" ]]; then
    "$release/.venv/bin/python" - "$CONFIG/app.env" <<'PY'
from cryptography.fernet import Fernet
from pathlib import Path
import sys
Path(sys.argv[1]).write_text('SFE_ENCRYPTION_KEY='+Fernet.generate_key().decode()+'\nSFE_PUBLIC_URL=http://192.100.101.24\n')
PY
    chown root:sfeflow "$CONFIG/app.env"
    chmod 640 "$CONFIG/app.env"
fi
set -a
. "$CONFIG/database.env"
. "$CONFIG/app.env"
set +a
(cd "$release" && runuser -u sfeflow --preserve-environment -- "$release/.venv/bin/python" scripts/comprobar.py --postgres)
# Backup previo a migraciones. Las credenciales cifradas requieren también app.env.
backupdir=$(mktemp -d /var/backups/sfe-flow/pre-migracion-XXXXXX)
chmod 700 "$backupdir"
runuser -u sfeflow -- /usr/lib/postgresql/18/bin/pg_dump -h /var/run/postgresql -p 5432 -d sfeflow -Fc > "$backupdir/database.dump"
cp -p "$CONFIG/database.env" "$CONFIG/app.env" "$backupdir/"
(cd "$release" && runuser -u sfeflow --preserve-environment -- "$release/.venv/bin/python" -m alembic upgrade head)
(cd "$release" && runuser -u sfeflow --preserve-environment -- "$release/.venv/bin/python" -c 'from sfe.app import app; print("Aplicación importada correctamente")')
ln -s "$release" "$BASE/.current-$$"
mv -Tf "$BASE/.current-$$" "$BASE/current"
install -m 644 "$SOURCE/deploy/sfe-flow.service" /etc/systemd/system/sfe-flow.service
install -m 644 "$SOURCE/deploy/sfe-flow.conf" /etc/apache2/sites-available/sfe-flow.conf
systemctl daemon-reload
systemctl enable sfe-flow
systemctl restart sfe-flow
ready=0
for i in {1..15}; do
    if curl --noproxy '*' -fsS --max-time 3 http://127.0.0.1:8092/healthz | python3 -c 'import json,sys; assert json.load(sys.stdin)["status"]=="ok"' >/dev/null 2>&1; then ready=1; break; fi
    sleep 1
done
[[ $ready == 1 ]] || { journalctl -u sfe-flow -n 60 --no-pager; fail 'La aplicación no arrancó. Apache todavía no se modificó.'; }
a2enmod proxy proxy_http headers rewrite
old_default=0
[[ ! -L /etc/apache2/sites-enabled/000-default.conf ]] || old_default=1
a2ensite sfe-flow.conf
a2dissite 000-default.conf
if ! apache2ctl -t || ! systemctl reload apache2; then
    a2dissite sfe-flow.conf
    [[ $old_default != 1 ]] || a2ensite 000-default.conf
    apache2ctl -t && systemctl reload apache2 || true
    fail 'Se recuperó el sitio Apache anterior. Revisá el error.'
fi
if ! curl --noproxy '*' -fsS --max-time 10 http://192.100.101.24/healthz | python3 -c 'import json,sys; assert json.load(sys.stdin)["status"]=="ok"'; then
    a2dissite sfe-flow.conf
    [[ $old_default != 1 ]] || a2ensite 000-default.conf
    apache2ctl -t && systemctl reload apache2 || true
    fail 'La comprobación por Apache falló; se restauró el sitio anterior.'
fi
printf '%s\n' "$SOURCE" > "$CONFIG/source.path"
chmod 640 "$CONFIG/source.path"
install -m 755 "$SOURCE/scripts/sfe-flow-manager.sh" /usr/local/sbin/sfe-flow-manager.sh
touch "$CONFIG/application-installed-v3"
echo 'Aplicación instalada: http://192.100.101.24'
echo 'Creá tu cuenta: sudo sfe-flow-manager.sh admin'
echo 'Menú: sudo sfe-flow-manager.sh'
echo 'Recepción local habilitada; emisión DNIT no habilitada.'
