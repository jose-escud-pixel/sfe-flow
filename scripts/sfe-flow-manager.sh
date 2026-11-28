#!/usr/bin/env bash
# SFe-Flow application manager v3
set -Eeuo pipefail
umask 027
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
BASE=/opt/sfe-flow
CONFIG=/etc/sfe-flow
ACTION=${1:-menu}
fail(){ echo "ERROR: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fail 'Ejecutá con sudo.'
exec 9>/run/lock/sfe-flow-application.lock
flock -n 9 || fail 'Hay otra operación SFe-Flow en curso.'
[[ -r "$CONFIG/database.env" && -r "$CONFIG/app.env" ]] || fail 'Falta completar instalar-aplicacion.sh.'
set -a
. "$CONFIG/database.env"
. "$CONFIG/app.env"
set +a
run_app(){ local release=$1; shift; (cd "$release" && runuser -u sfeflow --preserve-environment -- "$release/.venv/bin/python" "$@"); }
health(){
    local url=$1
    for i in {1..15}; do
        if curl --noproxy '*' -fsS --max-time 3 "$url" | python3 -c 'import json,sys; assert json.load(sys.stdin)["status"]=="ok"' >/dev/null 2>&1; then return 0; fi
        sleep 1
    done
    return 1
}
point(){ ln -s "$1" "$BASE/.current-$$"; mv -Tf "$BASE/.current-$$" "$BASE/current"; }
backup(){
    install -d -m 700 /var/backups/sfe-flow
    local dest temp
    dest="/var/backups/sfe-flow/completo-$(date +%Y%m%d-%H%M%S)-$$.tar.gz"
    temp=$(mktemp -d /var/backups/sfe-flow/.backup-XXXXXX)
    if ! runuser -u sfeflow -- /usr/lib/postgresql/18/bin/pg_dump -h /var/run/postgresql -p 5432 -d sfeflow -Fc > "$temp/database.dump"; then
        fail "Respaldo fallido; archivos parciales en $temp. No se publica un respaldo completo."
    fi
    /usr/lib/postgresql/18/bin/pg_restore --list "$temp/database.dump" >/dev/null
    cp -p "$CONFIG/database.env" "$CONFIG/app.env" "$temp/"
    readlink -f "$BASE/current" > "$temp/release.txt"
    tar -czf "$dest" -C "$temp" database.dump database.env app.env release.txt
    chmod 600 "$dest"
    rm -rf -- "$temp"
    echo "Respaldo completo: $dest"
    echo 'Incluye la clave de cifrado: guardalo en un lugar privado, también fuera del servidor.'
}
update(){
    [[ -f "$CONFIG/source.path" ]] || fail 'Falta carpeta de origen.'
    IFS= read -r source < "$CONFIG/source.path"
    for f in sfe/app.py requirements.txt SCHEMA_VERSION alembic.ini; do [[ -f "$source/$f" ]] || fail "Falta $source/$f"; done
    old=$(readlink -f "$BASE/current")
    # No hacer cambios de esquema implícitos durante una actualización ordinaria.
    cmp -s "$old/SCHEMA_VERSION" "$source/SCHEMA_VERSION" || fail 'Cambio de esquema: requiere plan de migración y restauración; no se aplicó.'
    backup
    release=$(mktemp -d "$BASE/releases/$(date +%Y%m%d-%H%M%S)-XXXXXX")
    chmod 755 "$release"
    cp -R "$source/sfe" "$source/static" "$source/templates" "$source/migrations" "$source/tests" "$source/scripts" "$release/"
    cp "$source/requirements.txt" "$source/alembic.ini" "$source/SCHEMA_VERSION" "$release/"
    python3 -m venv "$release/.venv"
    "$release/.venv/bin/python" -m pip install -r "$release/requirements.txt"
    chmod -R a+rX "$release"
    "$release/.venv/bin/python" -m compileall -q "$release/sfe"
    run_app "$release" -c 'from sfe.app import app; from sfe.db import engine; from sqlalchemy import text; engine.connect().execute(text("SELECT 1")); print("Importación y conexión OK")'
    run_app "$release" scripts/comprobar.py --postgres
    point "$release"
    if ! systemctl restart sfe-flow || ! health http://127.0.0.1:8092/healthz; then
        point "$old"; systemctl restart sfe-flow
        fail 'La versión nueva falló; se recuperó el código anterior.'
    fi
    ln -sfn "$old" "$BASE/previous"
    echo 'Código actualizado. Configuración de Apache y datos conservados.'
}
operate(){
    case "$1" in
        estado) systemctl --no-pager --full status sfe-flow apache2 postgresql@18-main || true; curl --noproxy '*' -fsS --max-time 5 http://127.0.0.1:8092/healthz ;;
        logs) journalctl -u sfe-flow -n 100 --no-pager ;;
        iniciar) apache2ctl -t; systemctl start apache2 sfe-flow; health http://127.0.0.1:8092/healthz ;;
        reiniciar) systemctl restart sfe-flow; health http://127.0.0.1:8092/healthz ;;
        backup) backup ;;
        respaldos) ls -lht /var/backups/sfe-flow ;;
        admin) run_app "$BASE/current" -m sfe.manage admin ;;
        password) run_app "$BASE/current" -m sfe.manage reset-password ;;
        actualizar) update ;;
        volver)
            [[ -L "$BASE/previous" ]] || fail 'No hay una versión anterior.'
            old=$(readlink -f "$BASE/current"); previous=$(readlink -f "$BASE/previous")
            cmp -s "$old/SCHEMA_VERSION" "$previous/SCHEMA_VERSION" || fail 'Esquemas distintos: no se puede volver automáticamente.'
            backup; point "$previous"
            if ! systemctl restart sfe-flow || ! health http://127.0.0.1:8092/healthz; then point "$old"; systemctl restart sfe-flow; fail 'Falló la versión anterior; restaurada la versión activa.'; fi
            ln -sfn "$old" "$BASE/previous" ;;
        info)
            echo 'Acceso: http://192.100.101.24'
            echo "Código activo: $(readlink -f "$BASE/current")"
            printf 'Origen de actualizaciones: '; cat "$CONFIG/source.path"
            echo 'PostgreSQL: sfeflow, local. Emisión SIFEN deshabilitada en esta versión.' ;;
        *) fail 'Acción desconocida.' ;;
    esac
}
if [[ "$ACTION" != menu ]]; then operate "$ACTION"; exit; fi
# Cada acción se ejecuta en un proceso separado: un error no cierra el menú.
while true; do
    printf '\nSFe-Flow · Administración\n1) Estado\n2) Logs\n3) Iniciar servicios\n4) Reiniciar aplicación\n5) Actualizar frontend y backend\n6) Respaldo completo\n7) Ver respaldos\n8) Crear administrador\n9) Restablecer contraseña\n10) Volver al código anterior\n11) Información\n0) Salir\n'
    IFS= read -r -p 'Opción: ' n || break
    case "$n" in
        0) break;; 1) next=estado;; 2) next=logs;; 3) next=iniciar;; 4) next=reiniciar;;
        5) next=actualizar;; 6) next=backup;; 7) next=respaldos;; 8) next=admin;;
        9) next=password;; 10) next=volver;; 11) next=info;; *) echo 'Opción inválida'; continue;;
    esac
    flock -u 9
    if bash /usr/local/sbin/sfe-flow-manager.sh "$next"; then echo 'Operación terminada.'; else echo 'Revisá el error anterior.'; fi
    flock -n 9 || fail 'Otra operación tomó el bloqueo.'
    IFS= read -r -p 'Enter para volver al menú…' answer || break
done
