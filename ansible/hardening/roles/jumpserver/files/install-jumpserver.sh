#!/usr/bin/env bash
# La salida del instalador puede contener secretos: conservarla sólo en el host.
set -euo pipefail
umask 077
installer_dir=$1
log_dir=$2
max_seconds=$3
cd "$installer_dir"
exec 9>"$log_dir/install.lock"
if ! flock -n 9; then
    echo 'Ya hay una instalación en curso; esperar a que finalice antes de reintentar.' >&2
    exit 75
fi
log_file="$log_dir/install.log"
# Sobrescribir sólo después de adquirir el bloqueo de instalación.
printf 'Inicio: %s\n' "$(date -Is)" > "$log_file"
chmod 600 "$log_file"
set +e
# stdin desde /dev/null: el instalador usa "docker exec -i" y, con el stdin
# heredado de Ansible (que nunca se cierra), el cliente docker queda colgado
# aunque el comando dentro del contenedor ya haya terminado.
# 9>&-: el instalador no hereda el lock; si quedara algún hijo huérfano, no
# bloquearía las ejecuciones siguientes.
AUTO_INSTALL=1 timeout --signal=TERM --kill-after=30s "$max_seconds" ./jmsctl.sh install < /dev/null 9>&- >> "$log_file" 2>&1
install_rc=$?
set -e
printf '\nFin: %s; código: %s\n' "$(date -Is)" "$install_rc" >> "$log_file"
if [ "$install_rc" -ne 0 ]; then
    printf 'Instalación fallida (rc=%s). Revisar como root: %s. La salida puede contener secretos.\n' "$install_rc" "$log_file" >&2
    exit "$install_rc"
fi
printf 'Instalación finalizada. Registro protegido: %s\n' "$log_file"
