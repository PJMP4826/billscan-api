#!/usr/bin/env bash
# Backup de Postgres a Cloudflare R2 + restauración de prueba.
#
# Uso (en el VPS, como el usuario de despliegue):
#   /opt/billscan/backup_db.sh backup
#   /opt/billscan/backup_db.sh restore <archivo.sql.gz | s3://bucket/ruta> <base_destino>
#
# Cron (crontab -e del usuario de despliegue; ver deploy/DEPLOY.md §8):
#   0 3 * * * /opt/billscan/backup_db.sh backup >> /opt/billscan/backups/backup.log 2>&1
#
# Requisitos en el VPS: docker + `docker compose`, AWS CLI v2
# (para subir a R2, endpoint S3-compatible), y /opt/billscan/.env con
# POSTGRES_USER/DB, R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY,
# R2_BACKUP_BUCKET_NAME. El backup NO incluye los archivos de R2 (tickets,
# CFDI): solo la base de datos. Los archivos viven en R2 con su propio
# versionado; si se borra el bucket de archivos, este backup no lo recupera.
#
# Retención: local BACKUP_LOCAL_RETENTION_DAYS (def. 7) con `find -delete`.
# En R2 NO se borra nada desde este script: la retención de
# BACKUP_RETENTION_DAYS (def. 30) se aplica con una regla de ciclo de vida
# en el dashboard de Cloudflare (DEPLOY.md §8). Borrar objetos desde un
# script con credenciales equivocadas es un error irreversible; por eso
# aquí no se hace.
#
# Restauración: NUNCA restaura sobre la base de producción salvo que
# exportes BACKUP_RESTORE_FORCE=1. El uso normal es restaurar en una base
# temporal (p. ej. billscan_restore_test) y comprobar el contenido.
set -euo pipefail

PATH="/usr/local/bin:/usr/bin:/bin:$PATH"
DEPLOY_DIR="${DEPLOY_DIR:-/opt/billscan}"
ENV_FILE="${ENV_FILE:-$DEPLOY_DIR/.env}"
COMPOSE_FILE="${COMPOSE_FILE:-$DEPLOY_DIR/docker-compose.yml}"
BACKUP_DIR="${BACKUP_DIR:-$DEPLOY_DIR/backups}"

log() { printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

[ -f "$ENV_FILE" ] || die "no existe $ENV_FILE (ver DEPLOY.md §3)"
# shellcheck disable=SC1090
set -a; . "$ENV_FILE"; set +a

: "${POSTGRES_USER:?POSTGRES_USER falta en .env}"
: "${POSTGRES_DB:?POSTGRES_DB falta en .env}"
: "${R2_ACCOUNT_ID:?R2_ACCOUNT_ID falta en .env}"
: "${R2_ACCESS_KEY_ID:?R2_ACCESS_KEY_ID falta en .env}"
: "${R2_SECRET_ACCESS_KEY:?R2_SECRET_ACCESS_KEY falta en .env}"
: "${R2_BACKUP_BUCKET_NAME:?R2_BACKUP_BUCKET_NAME falta en .env}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
BACKUP_LOCAL_RETENTION_DAYS="${BACKUP_LOCAL_RETENTION_DAYS:-7}"
R2_ENDPOINT="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"

command -v docker >/dev/null || die "docker no está en PATH"
command -v aws >/dev/null || die "aws CLI no está instalado (ver DEPLOY.md §1)"

export AWS_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID"
export AWS_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
export AWS_DEFAULT_REGION="auto"

do_backup() {
    mkdir -p "$BACKUP_DIR"
    local ts file
    ts="$(date -u '+%Y%m%d-%H%M%S')"
    file="$BACKUP_DIR/billscan-${ts}.sql.gz"
    log "pg_dump de $POSTGRES_DB -> $file"
    docker compose -f "$COMPOSE_FILE" exec -T postgres \
        pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-acl \
        | gzip > "$file"
    [ -s "$file" ] || die "el dump salió vacío: $file"
    gzip -t "$file" || die "el gzip está corrupto: $file"
    log "dump OK: $(du -h "$file" | cut -f1)"
    log "subiendo a R2 s3://$R2_BACKUP_BUCKET_NAME/backups/$(basename "$file")"
    aws s3 cp "$file" "s3://$R2_BACKUP_BUCKET_NAME/backups/$(basename "$file")" \
        --endpoint-url "$R2_ENDPOINT" --only-show-errors
    log "subida OK"
    log "purgando backups locales con más de $BACKUP_LOCAL_RETENTION_DAYS días"
    find "$BACKUP_DIR" -name 'billscan-*.sql.gz' -mtime +"$BACKUP_LOCAL_RETENTION_DAYS" -delete
    log "backup completado: $file (retención R2: $BACKUP_RETENTION_DAYS días por ciclo de vida)"
}

do_restore() {
    local src="${1:-}" target="${2:-}"
    [ -n "$src" ] && [ -n "$target" ] || die "uso: $0 restore <archivo.sql.gz | s3://...> <base_destino>"
    if [ "$target" = "$POSTGRES_DB" ] && [ "${BACKUP_RESTORE_FORCE:-0}" != "1" ]; then
        die "rehúso restaurar sobre la base de producción ($POSTGRES_DB). Usa una base temporal o exporta BACKUP_RESTORE_FORCE=1"
    fi
    local file="$src"
    if [[ "$src" == s3://* ]]; then
        file="$BACKUP_DIR/$(basename "$src")"
        mkdir -p "$BACKUP_DIR"
        log "descargando $src -> $file"
        aws s3 cp "$src" "$file" --endpoint-url "$R2_ENDPOINT" --only-show-errors
    fi
    [ -f "$file" ] || die "no existe el backup: $file"
    gzip -t "$file" || die "el gzip está corrupto: $file"
    log "creando base destino $target si no existe"
    docker compose -f "$COMPOSE_FILE" exec -T postgres \
        psql -U "$POSTGRES_USER" -d postgres -tc \
        "SELECT 1 FROM pg_database WHERE datname = '$target'" | grep -q 1 \
        || docker compose -f "$COMPOSE_FILE" exec -T postgres \
            psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE \"$target\""
    log "restaurando $file en $target"
    gunzip -c "$file" | docker compose -f "$COMPOSE_FILE" exec -T postgres \
        psql -U "$POSTGRES_USER" -d "$target" -q -v ON_ERROR_STOP=1
    log "restauración OK en $target. Comprueba con:"
    log "  docker compose -f $COMPOSE_FILE exec postgres psql -U $POSTGRES_USER -d $target -c '\\dt'"
}

case "${1:-backup}" in
    backup) do_backup ;;
    restore) do_restore "${2:-}" "${3:-}" ;;
    *) die "uso: $0 {backup|restore <archivo> <base_destino>}" ;;
esac
