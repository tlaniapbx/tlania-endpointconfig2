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
# shellcheck disable=SC2016,SC2034  # deb_check() evalúa el texto de su condición más tarde, con eval
# Empaquetado de tlania-endpointconfig2 para Debian 13: el .deb construido (campos de control,
# contenido, modos, conffiles, tmpfiles.d, module.conf y scripts de mantenedor, leídos con
# dpkg-deb desde el propio paquete, sin analizar el spec) más las verificaciones estáticas de las fuentes que
# distribuye (setup/, menu.xml, scripts de base de datos, clases de fabricantes).
# Paquetes: $TLANIA_DEB_DIR (exportado por .github/ci/deb13.sh). Falla, nunca omite, cuando no está definido.
# Uso: TLANIA_DEB_DIR=<dir> bash tests/packaging_test.sh
#        ENDPOINTCONFIG_REPO=<otra copia> TLANIA_DEB_DIR=<dir> bash tests/packaging_test.sh
set -u

REPO=${ENDPOINTCONFIG_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
DB=$REPO/setup/db/install/endpointconfig
# Estructura de Debian: archivo de Apache en conf-available; opciones de referencia de tftpd-hpa (iguales
# a los valores predeterminados de Debian, por lo que el paquete no lo instala); sus rutas de plataforma se
# verifican en tests/platform_files_test.sh
HTTPD=$REPO/setup/etc/apache2/conf-available/tlania-endpointconfig.conf
TFTPD=$REPO/setup/etc/default/tftpd-hpa
CLASSES=$REPO/setup/usr/share/tlania/endpoint-classes

fails=0
pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*"; fails=$((fails + 1)); }
# check "description" command...: PASS cuando el comando tiene éxito
check() { local d=$1; shift; if "$@" >/dev/null 2>&1; then pass "$d"; else fail "$d"; fi; }
# refute "description" command...: PASS cuando el comando falla (patrón ausente)
refute() { local d=$1; shift; if "$@" >/dev/null 2>&1; then fail "$d"; else pass "$d"; fi; }
# deb_check "descripción" 'texto de la condición': se evalúa más tarde (listados de dpkg-deb en $T)
deb_check() { if eval "$2" >/dev/null 2>&1; then pass "$1"; else fail "$1"; fi; }
finish() {
    if [ "$fails" -eq 0 ]; then echo "ALL PASS"; else echo "$fails FAILED"; fi; [ "$fails" -eq 0 ]; exit $?; }

# --- setup/etc ---
refute "setup: no xinetd tftp file" test -e "$REPO/setup/etc/xinetd.d/tftp"
check "setup: tftpd-hpa options file exists" test -f "$TFTPD"
refute "setup: no EL tftp.service drop-in" test -e "$REPO/setup/etc/systemd/tftp.service.d"
check "tftpd-hpa: in.tftpd runs with --secure (as -s on EL)" grep -Eq '^TFTP_OPTIONS="--secure"$' "$TFTPD"
check "httpd: phonesrv keeps the HTTPS redirect off" grep -q 'RewriteEngine Off' "$HTTPD"
check "httpd: module PHP files denied" grep -Eq 'Require all denied' "$HTTPD"
check "httpd: only phonesrv.php and contacts.php granted" grep -Fq '<FilesMatch "^(phonesrv|contacts)\.php$">' "$HTTPD"

# --- setup/db ---
refute "db: Digium DPMA data not installed" test -e "$DB/3_digium.sql"
refute "db: no Digium rows in the install data" grep -rqi 'digium' "$DB"
refute "db: no res_digium_phone config anywhere in setup" grep -rqi 'res_digium_phone' "$REPO/setup/etc" "$REPO/setup/db"
refute "db: GRANT never creates users (no IDENTIFIED BY)" grep -qi 'IDENTIFIED' "$DB/1_schema.sql"
check "db: GRANT to the existing 'asteriskuser'@'localhost'" \
    grep -Fq "GRANT SELECT, UPDATE, INSERT, DELETE ON \`endpointconfig\`.* TO 'asteriskuser'@'localhost';" "$DB/1_schema.sql"
check "db: mac_prefix table kept (system dhcpconfig reads it)" grep -q 'CREATE TABLE IF NOT EXISTS `mac_prefix`' "$DB/1_schema.sql"

# --- árboles de build, CI, menú ---
refute "build: no shebang patches" bash -c 'ls "$1"/build/*/patches/*.diff' _ "$REPO"
check "menu.xml: well-formed" php -r 'exit(simplexml_load_file($argv[1]) === false ? 1 : 0);' "$REPO/menu.xml"
check "menu.xml: declares endpoint_configurator" grep -q 'menuid="endpoint_configurator"' "$REPO/menu.xml"

# --- fuentes que instala el spec ---
refute "classes: Digium vendor no longer writes chan_sip/DPMA config" grep -Eq 'module reload|open\(|_writeContent|amipool\.get' "$CLASSES/class/tlania/vendor/Digium.py"
refute "python: no unversioned python shebangs" \
    grep -rlE '^#!(/usr/bin/python|/usr/bin/env python)[[:space:]]*$' "$REPO/setup/usr"

# Ejecución real 2026-11-16: brp-mangle-shebangs se detuvo con una plantilla Yealink 0755
if [ -d "$REPO/.git" ] || [ -f "$REPO/.git" ]; then
    execs=$(git -C "$REPO" ls-files -s | awk '$1=="100755"{print $4}' \
        | grep -vxE 'debian/rules|setup/usr/bin/tlania-endpointconfig|setup/usr/share/tlania/privileged/detect_endpoints')
    check "git: no executable data files (only debian/rules and the two scripts)" test -z "$execs"
fi
# python-daemon usa por defecto umask 0: las configuraciones generadas serían escribibles por todos
check "engine daemonizes with umask 022" grep -q 'DaemonContext(umask=0o022)' "$REPO/setup/usr/bin/tlania-endpointconfig"
check "detect_endpoints daemonizes with umask 022" \
    grep -q 'DaemonContext(umask=0o022)' "$REPO/setup/usr/share/tlania/privileged/detect_endpoints"

# GXP1610 real (2026-11-19): el escaneo descartó la MAC C0:74:AD (solo se conocía el
# prefijo antiguo 00:0B:82) y el modelo GXP1610 no existía.
UPD="$REPO/setup/db/update/endpointconfig/version_sql/11_5.0.0-7_5.0.0-8.sql"
check "db update: Grandstream prefix C0:74:AD" grep -q "'C0:74:AD', 'Grandstream'" "$UPD"
if command -v sqlite3 >/dev/null; then
    gx=$(sqlite3 :memory: "CREATE TABLE manufacturer(id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE mac_prefix(mac_prefix TEXT, description TEXT, id_manufacturer INT);
        CREATE TABLE model(id INTEGER PRIMARY KEY, id_manufacturer INT, name TEXT, description TEXT, max_accounts INT,
            static_ip_supported INT, dynamic_ip_supported INT, static_prov_supported INT);
        CREATE TABLE model_properties(id_model INT, property_key TEXT, property_value TEXT);
        INSERT INTO manufacturer(name) VALUES ('Grandstream');
        $(cat "$UPD")
        SELECT (SELECT count(*) FROM mac_prefix WHERE id_manufacturer=1)||' '||
            (SELECT group_concat(name) FROM model WHERE id_manufacturer=1)||' '||
            (SELECT count(*) FROM model_properties p JOIN model m ON m.id=p.id_model AND m.name='GXP1610');" 2>&1)
    check "db update: loads and adds prefixes, GXP16xx models and their properties ($gx)" \
        test "$gx" = "2 GXP1610,GXP1615,GXP1620,GXP1628,GXP1630 4"
fi
check "classes: GXP1610 gets the GXP16xx variables" \
    grep -q "'GXP1610', 'GXP1615', 'GXP1620', 'GXP1625'" "$CLASSES/class/tlania/vendor/Grandstream.py"

# El código agregado después de un ?> de cierre se envía como salida antes de cada respuesta JSON
# del módulo (rompía el configurador de endpoints en un servidor real)
inline=$(php -r 'foreach (array_slice($argv, 1) as $f) foreach (token_get_all(file_get_contents($f)) as $t)
    if (is_array($t) && $t[0] == T_INLINE_HTML && trim($t[1]) !== "") { echo "$f\n"; break; }' \
    $(find "$REPO/modules" -path '*/themes' -prune -o -name '*.php' -print))
check "modules: no text outside PHP tags in module code${inline:+ ($inline)}" test -z "$inline"


# --- el paquete construido -----------------------------------------------------------------
P=tlania-endpointconfig2
[ -n "${TLANIA_DEB_DIR:-}" ] || { fail "TLANIA_DEB_DIR names the directory of the built packages"; finish; }
[ -f "$REPO/debian/changelog" ] || { fail "debian/changelog exists"; finish; }
ver=$(dpkg-parsechangelog -l "$REPO/debian/changelog" -S Version 2>/dev/null)
deb=$TLANIA_DEB_DIR/${P}_${ver}_all.deb
[ -n "$ver" ] && [ -f "$deb" ] || { fail "built package ${P}_${ver}_all.deb in $TLANIA_DEB_DIR"; finish; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
dpkg-deb -c "$deb" | awk '{ print $1, $2, $6 }' | sed 's| \./| /|; s|/$||' > "$T/list"
dpkg-deb -e "$deb" "$T/ctl"
dpkg-deb -x "$deb" "$T/root"
has()   { awk '{ print $3 }' "$T/list" | grep -qx "$1"; }
mode()  { awk -v p="$1" '$3 == p { print $1 }' "$T/list"; }
field() { dpkg-deb -f "$deb" "$1"; }
inst=/usr/share/tlania/module_installer/$P
share=/usr/share/tlania-endpointconfig2

# campos de control
deb_check "version continues the RPM line (5.0.0-19 -> 5.0.0.20 or later)" 'dpkg --compare-versions "$ver" ge 5.0.0.20'
deb_check "changelog distribution trixie (lintian-clean; the suite is set by aptly)" \
    '[ "$(dpkg-parsechangelog -l "$REPO/debian/changelog" -S Distribution)" = trixie ]'
deb_check "source format 3.0 (native)" '[ "$(cat "$REPO/debian/source/format")" = "3.0 (native)" ]'
deb_check "Rules-Requires-Root: no" 'grep -qx "Rules-Requires-Root: no" "$REPO/debian/control"'
deb_check "no Build-Depends on unzip (no firmware zip since UL-058 E-4)" '! grep -Eq "^Build-Depends:.*unzip|^ +unzip" "$REPO/debian/control"'
deb_check "Architecture: all, Section: comm" '[ "$(field Architecture) $(field Section)" = "all comm" ]'
dep=$(field Depends)
# tlania-pbx: el menú padre pbxconfig de endpoint_configurator (menu.xml); sin él la
# el procesamiento de módulos falla ("Requested parent does not exist")
for p in tlania-framework tlania-agenda tlaniapbx tlania-pbx tlania-config-helpers php8.4-mysql php8.4-xml nmap tftpd-hpa \
         python3 python3-daemon python3-mysqldb python3-paramiko python3-tempita; do
    deb_check "Depends names $p" 'tr "," "\n" <<< "$dep" | grep -qE "^ *$p( |\$)"'
done
deb_check "Depends tlania-framework (>= 5.0.0.31) (corrected module trigger)" 'grep -q "tlania-framework (>= 5.0.0.31)" <<< "$dep"'
deb_check "Depends tlaniapbx (>= 2.12.0.27) and tlania-agenda (>= 5.0.0.14) (first .deb versions)" \
    'grep -q "tlaniapbx (>= 2.12.0.27)" <<< "$dep" && grep -q "tlania-agenda (>= 5.0.0.14)" <<< "$dep"'
deb_check "Recommends libphp-simplepie (php-simplepie does not exist in trixie)" 'field Recommends | grep -q libphp-simplepie'
deb_check "no EL-only relation (python-cjson, xinetd, policycoreutils, tftp-server, httpd)" \
    '! { field Depends; echo ,; field Recommends; } | tr "," "\\n" | grep -Eq "^ *(python-cjson|xinetd|policycoreutils[a-z-]*|tftp-server|httpd|php-simplepie)( |\$)"'
deb_check "R3: no Provides/Replaces/Breaks/Conflicts" '[ -z "$(for f in Provides Replaces Breaks Conflicts; do field $f; done)" ]'
deb_check "R3: no relation names issabel or elastix" '! { field Depends; field Recommends; field Suggests; } | grep -qiE "issabel|elastix"'

# contenido
deb_check "installer directory without version: menu.xml, module.conf, setup/db/db.info" \
    'has "$inst/menu.xml" && has "$inst/module.conf" && has "$inst/setup/db/db.info"'
deb_check "module.conf: menu_remove=endpoint_configurator" 'grep -qx "menu_remove=endpoint_configurator" "$T/root$inst/module.conf"'
deb_check "module.conf: menu_obsolete=endpointconfig2 (legacy id)" 'grep -qx "menu_obsolete=endpointconfig2" "$T/root$inst/module.conf"'
deb_check "module.conf: installer=none, db=setup/db" 'grep -qx "installer=none" "$T/root$inst/module.conf" && grep -qx "db=setup/db" "$T/root$inst/module.conf"'
deb_check "module.conf of the package = module.conf of the repository" 'cmp -s "$T/root$inst/module.conf" "$REPO/module.conf"'
deb_check "web module under /var/www/html/modules/endpoint_configurator" 'has /var/www/html/modules/endpoint_configurator/index.php'
deb_check "engine /usr/bin/tlania-endpointconfig 0755" '[ "$(mode /usr/bin/tlania-endpointconfig)" = -rwxr-xr-x ]'
deb_check "root helper detect_endpoints 0755" '[ "$(mode /usr/share/tlania/privileged/detect_endpoints)" = -rwxr-xr-x ]'
deb_check "vendor classes under /usr/share/tlania/endpoint-classes" 'has /usr/share/tlania/endpoint-classes/class/tlania/BaseEndpoint.py'
deb_check "no __pycache__ shipped" '! grep -q __pycache__ "$T/list"'
deb_check "only the two scripts are executable" \
    '[ "$(awk "\$1 ~ /^-..x/ {print \$3}" "$T/list" | sort | xargs)" = "/usr/bin/tlania-endpointconfig /usr/share/tlania/privileged/detect_endpoints" ]'
deb_check "site template directory /etc/tlania/endpoint-classes/tpl (moved from /usr/local)" 'has /etc/tlania/endpoint-classes/tpl'
deb_check "BaseEndpoint reads site templates from /etc/tlania/endpoint-classes" \
    'grep -qx "ENDPOINT_CUSTOM_DIR = .\/etc\/tlania\/endpoint-classes." "$T/root/usr/share/tlania/endpoint-classes/class/tlania/BaseEndpoint.py"'
deb_check "Apache drop-in in conf-available (conffile)" \
    'has /etc/apache2/conf-available/tlania-endpointconfig.conf && grep -qx /etc/apache2/conf-available/tlania-endpointconfig.conf "$T/ctl/conffiles"'
deb_check "conffiles: only the Apache drop-in" '[ "$(grep -c . "$T/ctl/conffiles")" = 1 ]'
deb_check "TFTP files shipped below $share/tftp (copied into dir.tftp_root at configure)" \
    'has "$share/tftp/XMLDefault.cnf.xml" && has "$share/tftp/DialTemplate.xml" && has "$share/tftp/dialplan.xml" && has "$share/tftp/syncinfo.xml"'
deb_check "UL-058 E-4: no vendor firmware, ring tone or background shipped" \
    '! awk "{print \$3}" "$T/list" | grep -qE "$share/tftp/(P0S|.*\.(sb2|loads|zip|pcm|bmp|jpg)\$|backgrounds|RINGLIST)"'
deb_check "tmpfiles.d: dir.tftp_root 0775 root:asterisk" \
    'grep -qx "d /srv/tftp 0775 root asterisk -" "$T/root/usr/lib/tmpfiles.d/tlania-endpointconfig2.conf"'
deb_check "R9: nothing under /usr/local, /tftpboot, /srv or /etc/init.d" '! awk "{print \$3}" "$T/list" | grep -qE "^/(usr/local|tftpboot|srv|etc/init\.d)(/|\$)"'
deb_check "no file of tftpd-hpa (/etc/default/tftpd-hpa) and no tftp unit drop-in (R6)" \
    '! awk "{print \$3}" "$T/list" | grep -qE "^/etc/default/|tftp[^/]*\.service\.d"'
deb_check "nothing under /etc/httpd or /etc/systemd" '! awk "{print \$3}" "$T/list" | grep -qE "^/etc/(httpd|systemd)"'
deb_check "every file root:root in the archive (R7)" '! awk "\$2 != \"root/root\"" "$T/list" | grep -q .'
deb_check "no world-writable file" '! awk "\$1 ~ /^-.......w/" "$T/list" | grep -q .'

# scripts de mantenedor (seguridad de root)
for s in postinst prerm postrm; do
    deb_check "$s exists" '[ -f "$T/ctl/$s" ]'
done
for s in preinst postinst prerm postrm; do
    [ -f "$T/ctl/$s" ] || continue
    deb_check "$s: POSIX sh with set -e" '[ "$(head -n1 "$T/ctl/$s")" = "#!/bin/sh" ] && grep -qx "set -e" "$T/ctl/$s"'
    deb_check "$s: shellcheck -s sh clean" 'shellcheck -s sh "$T/ctl/$s"'
    deb_check "$s: never runs the menu/DB tools (R5)" '! grep -qE "tlania-(menumerge|menuremove|dbprocess)|installer\.php" "$T/ctl/$s"'
    deb_check "$s: no hand-written systemctl (R8)" '! grep -Eq "(^|[[:space:]])systemctl[[:space:]]" "$T/ctl/$s"'
    deb_check "$s: no SELinux tools" '! grep -Eq "semanage|restorecon|selinux" "$T/ctl/$s"'
    deb_check "$s: no sed (R6)" '! grep -Eq "(^|[[:space:]])sed[[:space:]]" "$T/ctl/$s"'
    deb_check "$s: rejects an unknown argument" 'grep -q "called with unknown argument" "$T/ctl/$s"'
done
deb_check "postinst: enables the Apache drop-in through apache2_invoke" 'grep -q "apache2_invoke enconf tlania-endpointconfig" "$T/ctl/postinst"'
deb_check "prerm remove: disables the Apache drop-in" 'grep -q "apache2_invoke disconf tlania-endpointconfig" "$T/ctl/prerm"'
deb_check "postinst: TFTP root and web user from the platform layer" \
    'grep -q "platform_get dir.tftp_root" "$T/ctl/postinst" && grep -q "platform_get user.php" "$T/ctl/postinst"'
deb_check "postinst: TFTP files copied as asterisk, never overwriting (root-safety rule 1)" \
    'grep -q "runuser -u \"\$ast_user\" -- cp -R --update=none" "$T/ctl/postinst"'
deb_check "postinst: pjsip_notify.conf created as asterisk with noclobber (root-safety rule 1)" \
    'grep -q "pjsip_notify.conf" "$T/ctl/postinst" && grep -q "set -C" "$T/ctl/postinst"'
deb_check "postinst: res_pjsip_notify loaded as asterisk when Asterisk runs" 'grep -q "module load res_pjsip_notify.so" "$T/ctl/postinst"'
deb_check "postrm purge: files the purge request and activates the module trigger" \
    'grep -q "$P.purge" "$T/ctl/postrm" && grep -q "dpkg-trigger --no-await /usr/share/tlania/module_installer" "$T/ctl/postrm"'
deb_check "postrm: no platform layer (it may be gone at purge, R4)" '! grep -q "platform.sh" "$T/ctl/postrm"'
finish
