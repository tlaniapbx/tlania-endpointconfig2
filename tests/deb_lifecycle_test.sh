#!/bin/bash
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
# shellcheck disable=SC2016  # check() evalúa el texto de su condición más tarde, con eval
# Estado instalado y ciclo de vida de dpkg del tlania-endpointconfig2 construido. Se ejecuta como root en un
# sistema donde el paquete y sus dependencias
# (tlania-framework, tlaniapbx, tlania-agenda, tlania-asterisk) están instalados y MariaDB está en ejecución
# (un contenedor systemd tlania/base:deb13-clean); deja el paquete instalado.
#   estado tras install: fila de menú, registro, base de datos endpointconfig, complemento (drop-in) de Apache habilitado, raíz
#   TFTP 0775 root:asterisk con los archivos de teléfonos, /etc/default/tftpd-hpa idéntico byte a byte,
#   pjsip_notify.conf 0640 asterisk;
#   reinstalación: un archivo de teléfono modificado se conserva, root nunca sigue los enlaces plantados por asterisk en /srv/tftp y
#   /etc/asterisk;
#   remove: el menú desaparece, la base de datos y los archivos se conservan; reinstalación: "update", nunca "install";
#   purge: la base de datos y el registro desaparecen, los archivos de teléfonos copiados desaparecen, los archivos de teléfonos generados y las
#   plantillas del sitio se conservan.
# Paquetes: $TLANIA_DEB_DIR. Listada en .github/ci/skip: el trabajo de GitHub no puede instalar las
# dependencias (tlaniapbx y tlania-agenda provienen de repositorios que el flujo de trabajo no clona).
set -u
top=$(cd "$(dirname "$0")/.." && pwd)
pass=0; fail=0
ok()  { pass=$((pass + 1)); echo "PASS: $*"; }
bad() { fail=$((fail + 1)); echo "FAIL: $*"; }
check() { if eval "$2"; then ok "$1"; else bad "$1"; return 1; fi; }
finish() { echo "tests: pass=$pass fail=$fail"; [ "$fail" -eq 0 ]; exit $?; }

P=tlania-endpointconfig2
[ "$(id -u)" = 0 ] || { bad "runs as root"; finish; }
[ -n "${TLANIA_DEB_DIR:-}" ] || { bad "TLANIA_DEB_DIR names the directory of the built packages"; finish; }
ver=$(dpkg-parsechangelog -l "$top/debian/changelog" -S Version 2>/dev/null)
deb=$TLANIA_DEB_DIR/${P}_${ver}_all.deb
[ -f "$deb" ] || { bad "built package ${P}_${ver}_all.deb in $TLANIA_DEB_DIR"; finish; }

STATE=/var/lib/tlania/modules; LOG=/var/log/tlania/module-sync.log
TFTP=/srv/tftp; NOTIFY=/etc/asterisk/pjsip_notify.conf; TPL=/etc/tlania/endpoint-classes/tpl
T=$(mktemp -d)
trap 'rm -rf "$T" /etc/w6-victim-tftp /etc/w6-victim-notify' EXIT
st()     { stat -c '%U:%G %a' "$1" 2>/dev/null; }
status() { dpkg-query -W -f='${db:Status-Status}' "$P" 2>/dev/null; }
menu()   { sqlite3 /var/www/db/menu.db "select count(*) from menu where id='$1'"; }
db_has() { [ -n "$(mariadb -N -e "SHOW DATABASES LIKE '$1'" 2>/dev/null)" ]; }
as_ast() { runuser -u asterisk -- "$@"; }
lines()  { wc -l < "$LOG"; }

# tlania-menuremove elimina de acl_user_profile, una tabla de tlania-system (defecto del
# framework): se crea como lo hace tlania-system cuando no está instalado
if [ -z "$(sqlite3 /var/www/db/acl.db "select name from sqlite_master where name='acl_user_profile'")" ]; then
    as_ast sqlite3 /var/www/db/acl.db "CREATE TABLE IF NOT EXISTS acl_profile_properties (id_profile INTEGER NOT NULL,
        property VARCHAR(32) NOT NULL, value VARCHAR(256), PRIMARY KEY (id_profile, property));
        CREATE TABLE IF NOT EXISTS acl_user_profile (id_profile INTEGER NOT NULL, id_user INTEGER NOT NULL,
        id_resource INTEGER NOT NULL, profile VARCHAR(32) NOT NULL, PRIMARY KEY (id_profile));"
fi

# --- estado instalado -----------------------------------------------------------------------
check "package installed" '[ "$(status)" = installed ]'
check "menu endpoint_configurator present" '[ "$(menu endpoint_configurator)" = 1 ]'
check "legacy menu endpointconfig2 absent" '[ "$(menu endpointconfig2)" = 0 ]'
check "record = installed version" '[ "$(cat "$STATE/$P.version" 2>/dev/null)" = "$ver" ]'
check "endpointconfig database installed" 'db_has endpointconfig'
check "tlania-module-sync --check exits 0" 'tlania-module-sync --check >/dev/null'
check "Apache drop-in enabled" '[ -L /etc/apache2/conf-enabled/tlania-endpointconfig.conf ]'
check "TFTP root 0775 root:asterisk" '[ "$(st "$TFTP")" = "root:asterisk 775" ]'
check "phone files copied into the TFTP root (asterisk, 0644)" \
    '[ "$(st "$TFTP/XMLDefault.cnf.xml")" = "asterisk:asterisk 644" ] && [ -f "$TFTP/backgrounds/grandstream/gxp21xx.jpg" ] && [ -f "$TFTP/P0S3-08-8-00.sb2" ]'
check "list of copied files kept for purge" '[ "$(grep -c . /var/lib/tlania-endpointconfig2/tftp-files)" -ge 20 ]'
check "site template directory /etc/tlania/endpoint-classes/tpl" '[ -d "$TPL" ]'
check "pjsip_notify.conf 0640 (0660 once tlaniaPBX applies g+w to /etc/asterisk) asterisk:asterisk" 'case "$(st "$NOTIFY")" in "asterisk:asterisk 640"|"asterisk:asterisk 660") true ;; *) false ;; esac'
if as_ast asterisk -rx 'core show version' >/dev/null 2>&1; then
    check "res_pjsip_notify loaded in the running Asterisk" 'as_ast asterisk -rx "module show like res_pjsip_notify" | grep -q "res_pjsip_notify.so.*Running"'
fi
check "tftpd-hpa serves dir.tftp_root with --secure (its own defaults file)" \
    'grep -qx "TFTP_DIRECTORY=\"/srv/tftp\"" /etc/default/tftpd-hpa && grep -q "\-\-secure" /etc/default/tftpd-hpa'

# --- reinstalación: se conservan los cambios del administrador, root no sigue ningún enlace --------------------------------
defaults_sum=$(md5sum < /etc/default/tftpd-hpa)
echo "local change" | as_ast tee "$TFTP/dialplan.xml" >/dev/null
as_ast rm -f "$TFTP/syncinfo.xml" "$NOTIFY"
as_ast ln -s /etc/w6-victim-tftp "$TFTP/syncinfo.xml"
as_ast ln -s /etc/w6-victim-notify "$NOTIFY"
n=$(lines)
dpkg -i "$deb" > "$T/reinstall.log" 2>&1
check "reinstall succeeds" '[ "$(status)" = installed ]'
check "reinstall of the same version runs no module tool" '! tail -n +$((n + 1)) "$LOG" | grep -q "$P"'
check "R6: /etc/default/tftpd-hpa byte-identical" '[ "$(md5sum < /etc/default/tftpd-hpa)" = "$defaults_sum" ]'
check "a changed phone file is not overwritten" '[ "$(cat "$TFTP/dialplan.xml")" = "local change" ]'
check "root-safety: link planted in /srv/tftp not followed (no /etc/w6-victim-tftp)" '[ ! -e /etc/w6-victim-tftp ]'
check "root-safety: link planted as pjsip_notify.conf not followed (no /etc/w6-victim-notify)" '[ ! -e /etc/w6-victim-notify ] && [ -L "$NOTIFY" ]'
as_ast rm -f "$TFTP/syncinfo.xml" "$NOTIFY"
dpkg -i "$deb" > "$T/repair.log" 2>&1
check "next configure restores the missing files" '[ -f "$TFTP/syncinfo.xml" ] && [ "$(st "$NOTIFY")" = "asterisk:asterisk 640" ]'

# --- remove conserva los datos; la reinstalación actualiza ---------------------------------------------------
mariadb endpointconfig -e "INSERT INTO mac_prefix (mac_prefix, description, id_manufacturer) VALUES ('W6:00:00', 'w6 seed', 1)" 2>/dev/null
echo "generated" | as_ast tee "$TFTP/SEP001122334455.cnf.xml" >/dev/null
echo "site template" > "$TPL/w6-site.tpl"
dpkg -r "$P" > "$T/remove.log" 2>&1
check "remove: menu gone" '[ "$(menu endpoint_configurator)" = 0 ]'
check "remove: record state removed" '[ -e "$STATE/$P.removed" ]'
check "remove: database and seeded row kept" '[ "$(mariadb -N endpointconfig -e "select count(*) from mac_prefix where mac_prefix='"'"'W6:00:00'"'"'" 2>/dev/null)" = 1 ]'
check "remove: phone files kept" '[ -f "$TFTP/XMLDefault.cnf.xml" ] && [ -f "$TFTP/SEP001122334455.cnf.xml" ]'
check "remove: Apache drop-in disabled" '[ ! -e /etc/apache2/conf-enabled/tlania-endpointconfig.conf ]'
n=$(lines)
dpkg -i "$deb" > "$T/again.log" 2>&1
check "reinstall after remove: update, never install" 'tail -n +$((n + 1)) "$LOG" | grep -q "$P update ok" && ! tail -n +$((n + 1)) "$LOG" | grep -q "$P install"'
check "reinstall after remove: menu back, seeded row intact" \
    '[ "$(menu endpoint_configurator)" = 1 ] && [ "$(mariadb -N endpointconfig -e "select count(*) from mac_prefix where mac_prefix='"'"'W6:00:00'"'"'" 2>/dev/null)" = 1 ]'

# --- purga ----------------------------------------------------------------------------------
dpkg --purge "$P" > "$T/purge.log" 2>&1
rc=$?
check "purge exits 0" '[ "$rc" = 0 ] && [ -z "$(status)" ]'
check "purge: database dropped" '! db_has endpointconfig'
check "purge: record and purge request gone" '[ ! -e "$STATE/$P.version" ] && [ ! -e "$STATE/$P.purge" ]'
check "purge: copied phone files gone" '[ ! -e "$TFTP/XMLDefault.cnf.xml" ] && [ ! -e "$TFTP/backgrounds" ]'
check "purge: generated phone file kept (provisioning data)" '[ -f "$TFTP/SEP001122334455.cnf.xml" ]'
check "purge: site template kept" '[ -f "$TPL/w6-site.tpl" ]'
check "purge: empty pjsip_notify.conf deleted" '[ ! -e "$NOTIFY" ]'
check "purge: state directory gone" '[ ! -e /var/lib/tlania-endpointconfig2 ]'
check "purge: Apache drop-in gone" '[ ! -e /etc/apache2/conf-available/tlania-endpointconfig.conf ]'
rm -f "$TFTP/SEP001122334455.cnf.xml" "$TPL/w6-site.tpl"

# --- instalación nueva, se deja instalado ---------------------------------------------------------
n=$(lines)
dpkg -i "$deb" > "$T/fresh.log" 2>&1
check "fresh install after purge: install ok, menu back" \
    '[ "$(status)" = installed ] && tail -n +$((n + 1)) "$LOG" | grep -q "$P install ok" && [ "$(menu endpoint_configurator)" = 1 ]'
check "tlania-module-sync --check exits 0 at the end" 'tlania-module-sync --check >/dev/null'
finish
