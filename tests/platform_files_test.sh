#!/bin/sh
# Tlania PBX
# Open Source IP Telephony and Unified Communications
# https://github.com/tlaniapbx
# Based on Issabel 5
#
# Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
# SPDX-License-Identifier: GPL-2.0-or-later
# shellcheck disable=SC2015  # pass/fail never fail
# Archivos de tlania-endpointconfig2 que se ubican donde indica la capa de plataforma.
# - TFTP: los teléfonos los sirve tftpd-hpa, configurado por file.tftp_defaults
#   (/etc/default/tftpd-hpa); el archivo de referencia sirve dir.tftp_root con --secure (el -s del
#   complemento (drop-in) tftp.service de EL, que ya no existe); es igual a los valores predeterminados que escribe el postinst de
#   tftpd-hpa, por lo que el paquete no lo instala;
# - el archivo de Apache reside en dir.apache_conf (conf-available, habilitado con a2enconf por el
#   empaquetado) y no queda nada bajo /etc/httpd; sus reglas no cambian: archivos PHP del módulo
#   denegados, solo se conceden phonesrv.php y contacts.php, sin redirección HTTPS para phonesrv;
# - cuando apache2 está instalado, el archivo de Apache se analiza por sí solo, con y sin mod_rewrite.
# Los datos de plataforma provienen del clon hermano ../tlania-config_helpers (obligatorio).
# Usage: sh tests/platform_files_test.sh
top=$(cd "$(dirname "$0")/.." && pwd)
layer=$(dirname "$top")/tlania-config_helpers/platform
fails=0
pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1${2:+ ($2)}"; fails=$((fails + 1)); }
finish() {
    echo
    [ $fails -eq 0 ] && echo "all checks passed" || { echo "$fails check(s) failed"; exit 1; }
    exit 0
}

if [ ! -f "$layer/platform.sh" ] || [ ! -f "$layer/platform.d/debian13.conf" ]; then
    fail "platform layer found in the sibling checkout ../tlania-config_helpers" \
        "missing $layer: clone tlania-config_helpers next to tlania-endpointconfig2 (branch debian13)"
    finish
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# una copia propiedad de quien ejecuta la prueba: como root la capa rechaza un archivo que root no posee
cp "$layer/platform.d/debian13.conf" "$tmp/debian13.conf"
chmod 644 "$tmp/debian13.conf"
TLANIA_PLATFORM_FILE=$tmp/debian13.conf
export TLANIA_PLATFORM_FILE
# shellcheck source=/dev/null
. "$layer/platform.sh"
get() { platform_get "$1" || { fail "platform key $1"; echo "__missing_$1__"; }; }

# --- TFTP: tftpd-hpa options file ---
TFTP=$top/setup$(get file.tftp_defaults)
root=$(get dir.tftp_root)
[ -f "$TFTP" ] && pass "tftpd-hpa options at file.tftp_defaults (${TFTP#"$top"/})" \
    || fail "tftpd-hpa options at file.tftp_defaults" "${TFTP#"$top"/} missing"
[ ! -e "$top/setup/etc/systemd/tftp.service.d" ] && pass "EL tftp.service drop-in removed" \
    || fail "EL tftp.service drop-in removed"
if [ -f "$TFTP" ]; then
    grep -qx "TFTP_DIRECTORY=\"$root\"" "$TFTP" && pass "tftpd-hpa: TFTP_DIRECTORY is dir.tftp_root ($root)" \
        || fail "tftpd-hpa: TFTP_DIRECTORY is dir.tftp_root ($root)"
    grep -qx 'TFTP_OPTIONS="--secure"' "$TFTP" && pass "tftpd-hpa: --secure (chroot to the directory, as -s on EL)" \
        || fail "tftpd-hpa: --secure (chroot to the directory, as -s on EL)"
    grep -qx 'TFTP_ADDRESS=":69"' "$TFTP" && pass "tftpd-hpa: listens on :69" || fail "tftpd-hpa: listens on :69"
    grep -qx 'TFTP_USERNAME="tftp"' "$TFTP" && pass "tftpd-hpa: runs as tftp" || fail "tftpd-hpa: runs as tftp"
    n=$(grep -Evc '^[[:space:]]*(#|$)' "$TFTP")
    [ "$n" = 4 ] && pass "tftpd-hpa: only the four variables of the Debian file" \
        || fail "tftpd-hpa: only the four variables of the Debian file" "$n active lines"
    # el script de inicio incluye el archivo con source: solo líneas VAR="valor", sin expansión
    grep -Ev '^[[:space:]]*(#|$)' "$TFTP" | grep -Evq '^TFTP_[A-Z]+="[^"$`\\]*"$' \
        && fail "tftpd-hpa: plain VAR=\"value\" lines only" || pass "tftpd-hpa: plain VAR=\"value\" lines only"
    grep -q '/tftpboot' "$TFTP" && fail "tftpd-hpa: no EL path /tftpboot" || pass "tftpd-hpa: no EL path /tftpboot"
fi

# --- archivo de Apache en dir.apache_conf ---
AP=$top/setup$(get dir.apache_conf)/tlania-endpointconfig.conf
[ -f "$AP" ] && pass "tlania-endpointconfig.conf in dir.apache_conf (${AP#"$top"/})" \
    || fail "tlania-endpointconfig.conf in dir.apache_conf" "${AP#"$top"/} missing"
[ ! -e "$top/setup/etc/httpd" ] && pass "no file left under setup/etc/httpd" \
    || fail "no file left under setup/etc/httpd"
if [ -f "$AP" ]; then
    grep -Fqx '<Directory "/var/www/html/modules/endpoint_configurator">' "$AP" \
        && grep -q 'Require all denied' "$AP" && pass "apache: module PHP files denied" \
        || fail "apache: module PHP files denied"
    grep -Fq '<FilesMatch "^(phonesrv|contacts)\.php$">' "$AP" && grep -q 'Require all granted' "$AP" \
        && pass "apache: only phonesrv.php and contacts.php granted" \
        || fail "apache: only phonesrv.php and contacts.php granted"
    grep -q '^[[:space:]]*RewriteEngine Off$' "$AP" && pass "apache: phonesrv keeps the HTTPS redirect off" \
        || fail "apache: phonesrv keeps the HTTPS redirect off"
    grep -Eq '^[[:space:]]*(User|Group)[[:space:]]' "$AP" && fail "apache: no User/Group directive" \
        || pass "apache: no User/Group directive"
fi

# --- análisis de Apache de forma aislada (solo donde apache2 está instalado, p. ej. tlania/base:deb13) ---
APACHE2=/usr/sbin/apache2
MODS=/usr/lib/apache2/modules
if [ -x "$APACHE2" ] && [ -d "$MODS" ] && [ -f "$AP" ]; then
    parse() { # $1: extra LoadModule lines
        cat >"$tmp/httpd.conf" <<EOF
ServerName localhost
PidFile $tmp/apache.pid
ErrorLog $tmp/error.log
Mutex file:$tmp default
LoadModule mpm_event_module $MODS/mod_mpm_event.so
LoadModule authz_core_module $MODS/mod_authz_core.so
$1
Include $AP
EOF
        "$APACHE2" -t -f "$tmp/httpd.conf" >"$tmp/out" 2>&1
    }
    if parse "LoadModule rewrite_module $MODS/mod_rewrite.so"; then
        pass "apache2 -t: tlania-endpointconfig.conf with mod_rewrite"
    else
        fail "apache2 -t: tlania-endpointconfig.conf with mod_rewrite" "$(cat "$tmp/out")"
    fi
    if parse ""; then
        pass "apache2 -t: tlania-endpointconfig.conf without mod_rewrite"
    else
        fail "apache2 -t: tlania-endpointconfig.conf without mod_rewrite" "$(cat "$tmp/out")"
    fi
else
    echo "SKIP: apache2 -t (no $APACHE2 here; runs in tlania/base:deb13)"
fi

finish
