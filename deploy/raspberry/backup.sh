#!/bin/bash
# Copia de seguridad diaria de Miolo: comprime la carpeta data/ (usuarios, sesiones,
# carpetas, ficheros subidos, registro de uso), la guarda en local y la sube con rclone.
# Avisa por Telegram del resultado si están configurados los ficheros de Telegram.
#
# Uso (cron):  30 1 * * *  /ruta/a/backup.sh >> ~/llm/backups/backup.log 2>&1
# Variables opcionales (con sus valores por defecto):
#   MIOLO_DATA=/var/www/llm/data        carpeta a copiar
#   BACKUP_DIR=~/llm/backups            copias locales
#   RETENTION_DAYS=15                   días que se conservan (en local y en el remoto)
#   RCLONE_DEST=GoogleDrive:Raspberry/Miolo   destino de rclone (vacío = no subir)
#   TELEGRAM_TOKEN_FILE=~/.config/llm-web/telegram.token
#   TELEGRAM_CHAT_FILE=~/.config/llm-web/telegram_chat.json   ({"chat_id": ...})
# Las claves de los proveedores (~/.config/llm-web/*.key) NO se copian.
set -uo pipefail

MIOLO_DATA="${MIOLO_DATA:-/var/www/llm/data}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/llm/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-15}"
RCLONE_DEST="${RCLONE_DEST-GoogleDrive:Raspberry/Miolo}"
TELEGRAM_TOKEN_FILE="${TELEGRAM_TOKEN_FILE:-$HOME/.config/llm-web/telegram.token}"
TELEGRAM_CHAT_FILE="${TELEGRAM_CHAT_FILE:-$HOME/.config/llm-web/telegram_chat.json}"

notify() {
    [ -r "$TELEGRAM_TOKEN_FILE" ] && [ -r "$TELEGRAM_CHAT_FILE" ] || return 0
    local token chat
    token=$(tr -d '[:space:]' < "$TELEGRAM_TOKEN_FILE")
    chat=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["chat_id"])' "$TELEGRAM_CHAT_FILE" 2>/dev/null) || return 0
    # la URL (con el token) va por la entrada estándar para que no aparezca en la lista de procesos
    printf 'url = "https://api.telegram.org/bot%s/sendMessage"\n' "$token" |
        curl -s -m 20 -K - --data-urlencode "chat_id=$chat" --data-urlencode "text=$1" >/dev/null 2>&1 || true
}

fail() {
    echo "$(date '+%F %T') ERROR: $1"
    notify "Miolo: ❌ la copia de seguridad ha fallado — $1"
    exit 1
}

TS=$(date +%Y%m%d_%H%M%S)
FILE="$BACKUP_DIR/miolo_data_$TS.tar.gz"
umask 077  # contiene contraseñas cifradas y conversaciones: sólo legible por el dueño
mkdir -p "$BACKUP_DIR" || fail "no se puede crear $BACKUP_DIR"
[ -d "$MIOLO_DATA" ] || fail "no existe $MIOLO_DATA"

tar -czf "$FILE" -C "$(dirname "$MIOLO_DATA")" "$(basename "$MIOLO_DATA")" 2>/dev/null \
    || { rm -f "$FILE"; fail "no se pudo comprimir $MIOLO_DATA"; }
gzip -t "$FILE" || { rm -f "$FILE"; fail "el fichero comprimido está dañado"; }
SIZE=$(du -h "$FILE" | cut -f1)

find "$BACKUP_DIR" -maxdepth 1 -type f -name 'miolo_data_*.tar.gz' -mtime +"$RETENTION_DAYS" -delete

if [ -n "$RCLONE_DEST" ]; then
    rclone copy "$FILE" "$RCLONE_DEST" --retries 3 || fail "no se pudo subir a $RCLONE_DEST (la copia local sí está: $FILE)"
    # comprobar que ha llegado entera
    rclone check "$BACKUP_DIR" "$RCLONE_DEST" --one-way --include "$(basename "$FILE")" -q \
        || fail "la copia subida a $RCLONE_DEST no coincide con la local"
    rclone delete "$RCLONE_DEST" --min-age "${RETENTION_DAYS}d" --include 'miolo_data_*.tar.gz' -q || true
    WHERE="en local y en $RCLONE_DEST"
else
    WHERE="en local"
fi

echo "$(date '+%F %T') OK: $FILE ($SIZE) $WHERE"
notify "Miolo: ✅ copia de seguridad hecha ($SIZE, $WHERE). Se guardan los últimos $RETENTION_DAYS días."
