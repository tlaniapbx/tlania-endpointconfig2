#!/bin/bash
# Comprobaciones estáticas de empaquetado de tlania-endpointconfig2 en EL10 (AlmaLinux 10,
# EPEL 10, PHP 8.5, Asterisk 24 / PJSIP).
# Uso: bash tests/packaging_test.sh   (desde cualquier lugar; termina con 1 ante cualquier FAIL)
#        ENDPOINTCONFIG_REPO=<otra copia> bash tests/packaging_test.sh
set -u

REPO=${ENDPOINTCONFIG_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
SPEC=$REPO/tlania-endpointconfig2.spec
DB=$REPO/setup/db/install/endpointconfig
# Debian layout (Phase 14): Apache file in conf-available, tftpd-hpa options file; their
# platform paths are checked by tests/platform_files_test.sh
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

# Spec sin %changelog (el historial puede mencionar cosas eliminadas).
BODY=$(sed '/^%changelog/,$d' "$SPEC")
# Solo scriptlets (%pre, %post, %preun, %postun), hasta %files.
SCRIPTS=$(sed -n '/^%\(pre\|post\|preun\|postun\)\b/,/^%files/p' "$SPEC")
# Solo %post.
POST=$(sed -n '/^%post$/,/^%\(clean\|preun\|postun\|files\)\b/p' "$SPEC")
# Solo la sección %files.
FILES=$(sed -n '/^%files/,/^%changelog/p' "$SPEC")
REQ='^Requires(\([a-z,]+\))?:[[:space:]]*'

# --- spec: dependencias (S2) ---
for pkg in python-cjson py-Asterisk python3-eventlet python3-pyOpenSSL pyOpenSSL xinetd pyst2-Asterisk MySQL-python python-eventlet; do
    refute "spec: no Requires on $pkg (not in EL10/EPEL 10 or unused)" grep -Eq "$REQ$pkg([[:space:]]|$)" <<<"$BODY"
done
refute "spec: php-simplepie is not a hard dependency (el8 Tlania repo only)" grep -Eq "${REQ}php-simplepie" <<<"$BODY"
check "spec: php-simplepie recommended" grep -Eq '^Recommends:[[:space:]]*php-simplepie' <<<"$BODY"
check "spec: semanage recommended (policycoreutils-python-utils)" \
    grep -Eq '^Recommends:[[:space:]]*policycoreutils-python-utils' <<<"$BODY"
for pkg in nmap tftp-server python3 python3-daemon python3-mysqlclient python3-paramiko python3-tempita php-pdo php-mysqlnd; do
    check "spec: requires $pkg" grep -Eq "^Requires:[[:space:]]*$pkg([[:space:]]|$)" <<<"$BODY"
done
check "spec: requires tlania-framework >= 5.0.0-14 (paloACL::checkPassword)" \
    grep -Eq '^Requires:[[:space:]]*tlania-framework[[:space:]]*>=[[:space:]]*5\.0\.0-14' <<<"$BODY"
check "spec: %post requires tlania-framework (menumerge, dbprocess)" \
    grep -Eq '^Requires\(post\):[[:space:]]*tlania-framework' <<<"$BODY"
check "spec: %post requires systemd (systemctl)" grep -Eq '^Requires\(post\):[[:space:]]*systemd' <<<"$BODY"
check "spec: requires tlania-agenda (phonesrv uses its libs)" grep -Eq '^Requires:[[:space:]]*tlania-agenda' <<<"$BODY"
refute "spec: no unversioned python requires" grep -Eq "${REQ}python([[:space:]]|$)" <<<"$BODY"
refute "spec: no file requires on /bin or /sbin paths" grep -Eq "${REQ}/(usr/)?s?bin/" <<<"$BODY"
refute "spec: no rhel version conditionals" grep -Eq '^%if.*rhel' <<<"$BODY"
refute "spec: no Patch tags (D9: shebangs fixed in the source)" grep -Eq '^Patch[0-9]*:' <<<"$BODY"
refute "spec: no %patch" grep -Eq '^%patch' <<<"$BODY"
refute "spec: no Conflicts/Obsoletes on elastix packages" grep -Eiq '^(Conflicts|Obsoletes):.*elastix' <<<"$BODY"
refute "spec: no BuildRoot tag" grep -Eq '^BuildRoot:' <<<"$BODY"
check "spec: BuildRequires unzip (firmware zip)" grep -Eq '^BuildRequires:[[:space:]]*unzip' <<<"$BODY"
check "spec: Release 19" grep -Eq '^Release:[[:space:]]*19$' "$SPEC"
check "spec: changelog entry 5.0.0-19 (T6.11 licensing)" grep -Eq '^\* .* - 5\.0\.0-19$' "$SPEC"
check "spec: changelog entry 5.0.0-18 (rename)" grep -Eq '^\* .* - 5\.0\.0-18$' "$SPEC"
# D5: upgrade from the package before the rename
check "spec: Obsoletes: issabel-endpointconfig2 < 5.0.0-18" \
    grep -Eq '^Obsoletes:[[:space:]]*issabel-endpointconfig2[[:space:]]*<[[:space:]]*5\.0\.0-18$' <<<"$BODY"
check "spec: Provides: issabel-endpointconfig2 = %{version}-%{release}" \
    grep -Fxq 'Provides: issabel-endpointconfig2 = %{version}-%{release}' <<<"$BODY"
check "spec: changelog entry 5.0.0-6" grep -Eq '^\* .* - 5\.0\.0-6$' "$SPEC"
check "spec: changelog entry 5.0.0-4" grep -Eq '^\* .* - 5\.0\.0-4$' "$SPEC"
check "spec: requires tlaniaPBX (engine reads /etc/amportal.conf and the asterisk DB)" \
    grep -Eq '^Requires:[[:space:]]*tlaniaPBX([[:space:]]|$)' <<<"$BODY"
check "spec: release with a changelog entry" grep -Eq '^\* .* - 5\.0\.0-2$' "$SPEC"

# --- spec: scriptlets (S2, S6) ---
refute "spec: no /tmp/ paths" grep -q '/tmp/' <<<"$BODY"
refute "spec: no service command" grep -Eq '(^|[[:space:]/])service[[:space:]]+[a-z]' <<<"$SCRIPTS"
refute "spec: no chkconfig" grep -q 'chkconfig' <<<"$SCRIPTS"
refute "spec: no chmod 777 / world-writable /tftpboot" grep -Eq 'chmod[[:space:]]+(0?777|[ao]\+w)' <<<"$BODY"
refute "spec: no xinetd" grep -q 'xinetd' <<<"$BODY"
refute "spec: no backtick command substitution in scriptlets" grep -q '`' <<<"$SCRIPTS"
refute "spec: no installer.php run as root" grep -q 'installer\.php' <<<"$SCRIPTS"
refute "spec: no unescaped rpm query tags in scriptlets" grep -Eq "[^%]%\{(VERSION|RELEASE|NAME)\}" <<<"$SCRIPTS"
check "spec: escaped rpm query format" grep -Fq -e "--queryformat='%%{VERSION}-%%{RELEASE}'" <<<"$SCRIPTS"
check "spec: %post runs tlania-menumerge on menu.xml" grep -Eq 'tlania-menumerge "\$pathModule/menu.xml"' <<<"$POST"
check "spec: %post installs the database" grep -Eq 'tlania-dbprocess "install" "\$pathModule/setup/db"' <<<"$POST"
check "spec: %post updates the database" grep -Eq 'tlania-dbprocess "update" "\$pathModule/setup/db" "\$preversion"' <<<"$POST"
check "spec: %preun removes the endpoint_configurator menu" grep -Eq 'tlania-menuremove "endpoint_configurator"' <<<"$SCRIPTS"
check "spec: %post enables tftp.socket" grep -Eq 'systemctl enable --now tftp\.socket' <<<"$POST"
check "spec: systemctl --now guarded by a running systemd" grep -Fq '[ -d /run/systemd/system ]' <<<"$POST"
check "spec: SELinux fcontext tftpdir_rw_t for /tftpboot" \
    grep -Fq "semanage fcontext -a -t tftpdir_rw_t '/tftpboot(/.*)?'" <<<"$POST"
check "spec: SELinux guarded by selinuxenabled" grep -q 'selinuxenabled' <<<"$POST"
check "spec: SELinux guarded by semanage presence" grep -q 'command -v semanage' <<<"$POST"
check "spec: httpd reloaded with systemctl" grep -q 'systemctl try-reload-or-restart httpd' <<<"$POST"
check "spec: installs the tftp.service drop-in in the unit dir" \
    grep -Eq '%\{_unitdir\}/tftp\.service\.d/tlania-endpointconfig\.conf' <<<"$BODY"

# --- spec: %files (S2, S6) ---
refute "%files: does not claim /var/www/html/*" grep -Eq '^(%\{_localstatedir\}|/var)/www/html/\*' <<<"$FILES"
refute "%files: no module_installer/* glob" grep -Eq '^/usr/share/tlania/module_installer/\*' <<<"$FILES"
refute "%files: no /usr/bin/* glob" grep -Eq '^/usr/bin/\*' <<<"$FILES"
refute "%files: no privileged/* glob" grep -Eq '^/usr/share/tlania/privileged/\*' <<<"$FILES"
check "%files: owns the endpoint_configurator module" grep -Eq '^/var/www/html/modules/endpoint_configurator$' <<<"$FILES"
check "%files: owns its module_installer directory only" \
    grep -Eq '^/usr/share/tlania/module_installer/%\{name\}-%\{version\}-%\{release\}$' <<<"$FILES"
check "%files: /tftpboot 0775 root:asterisk" grep -Eq '^%dir %attr\(0775, *root, *asterisk\) /tftpboot$' <<<"$FILES"
check "%files: tlania-endpointconfig 0755" grep -Eq '^%attr\(0755, *root, *root\) /usr/bin/tlania-endpointconfig$' <<<"$FILES"
check "%files: detect_endpoints 0755" \
    grep -Eq '^%attr\(0755, *root, *root\) /usr/share/tlania/privileged/detect_endpoints$' <<<"$FILES"
check "%files: tftp drop-in" grep -Eq '%\{_unitdir\}/tftp\.service\.d/tlania-endpointconfig\.conf$' <<<"$FILES"
check "%files: httpd conf is config(noreplace)" \
    grep -Eq '^%config\(noreplace\).*/etc/httpd/conf\.d/tlania-endpointconfig\.conf$' <<<"$FILES"

# --- setup/etc (S2, S5, S6) ---
refute "setup: no xinetd tftp file" test -e "$REPO/setup/etc/xinetd.d/tftp"
check "setup: tftpd-hpa options file exists" test -f "$TFTPD"
refute "setup: no EL tftp.service drop-in" test -e "$REPO/setup/etc/systemd/tftp.service.d"
check "tftpd-hpa: in.tftpd runs with --secure (as -s on EL)" grep -Eq '^TFTP_OPTIONS="--secure"$' "$TFTPD"
check "httpd: phonesrv keeps the HTTPS redirect off" grep -q 'RewriteEngine Off' "$HTTPD"
check "httpd: module PHP files denied" grep -Eq 'Require all denied' "$HTTPD"
check "httpd: only phonesrv.php and contacts.php granted" grep -Fq '<FilesMatch "^(phonesrv|contacts)\.php$">' "$HTTPD"

# --- setup/db (S5, D4) ---
refute "db: Digium DPMA data not installed" test -e "$DB/3_digium.sql"
refute "db: no Digium rows in the install data" grep -rqi 'digium' "$DB"
refute "db: no res_digium_phone config anywhere in setup" grep -rqi 'res_digium_phone' "$REPO/setup/etc" "$REPO/setup/db"
refute "db: GRANT never creates users (no IDENTIFIED BY)" grep -qi 'IDENTIFIED' "$DB/1_schema.sql"
check "db: GRANT to the existing 'asteriskuser'@'localhost'" \
    grep -Fq "GRANT SELECT, UPDATE, INSERT, DELETE ON \`endpointconfig\`.* TO 'asteriskuser'@'localhost';" "$DB/1_schema.sql"
check "db: mac_prefix table kept (system dhcpconfig reads it)" grep -q 'CREATE TABLE IF NOT EXISTS `mac_prefix`' "$DB/1_schema.sql"

# --- árboles de build, CI, menú (S2, D9) ---
refute "build: no shebang patches" bash -c 'ls "$1"/build/*/patches/*.diff' _ "$REPO"
refute "ci: no CentOS 8 rpmbuild workflow" grep -rqs 'rpmbuild@centos8' "$REPO/.github"
check "menu.xml: well-formed" php -r 'exit(simplexml_load_file($argv[1]) === false ? 1 : 0);' "$REPO/menu.xml"
check "menu.xml: declares endpoint_configurator" grep -q 'menuid="endpoint_configurator"' "$REPO/menu.xml"

# --- fuentes que instala el spec (otras tareas; D4, D9) ---
refute "classes: Digium vendor no longer writes chan_sip/DPMA config" grep -Eq 'module reload|open\(|_writeContent|amipool\.get' "$CLASSES/class/tlania/vendor/Digium.py"
refute "python: no unversioned python shebangs" \
    grep -rlE '^#!(/usr/bin/python|/usr/bin/env python)[[:space:]]*$' "$REPO/setup/usr"

# Ejecución real 2026-11-16: brp-mangle-shebangs se detuvo con una plantilla Yealink 0755
check "spec: data files and Python modules installed 0644" \
    grep -Fq -- '-type f -exec chmod 0644 {} +' "$SPEC"
check "spec: %post creates pjsip_notify.conf for res_pjsip_notify" grep -q 'pjsip_notify.conf' "$SPEC"
if [ -d "$REPO/.git" ] || [ -f "$REPO/.git" ]; then
    execs=$(git -C "$REPO" ls-files -s | awk '$1=="100755"{print $4}' \
        | grep -vxE 'setup/usr/bin/tlania-endpointconfig|setup/usr/share/tlania/privileged/detect_endpoints')
    check "git: no executable data files (only the two scripts)" test -z "$execs"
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

# %pre guarda la versión anterior sin salto de línea (rpm --queryformat);
# "read -r preversion < file || preversion=''" la perdía y cada actualización de base de
# datos se omitía silenciosamente en las actualizaciones RPM (encontrado en un servidor real).
pv_line=$(grep -E '^[^#]*preversion=.*preversion_%\{modname\}\.info' "$SPEC" | head -1)
pv_dir=$(mktemp -d); printf '5.0.0-7' > "$pv_dir/preversion_m.info"
pv=$(pathModule="$pv_dir"; eval "${pv_line//%\{modname\}/m}" 2>/dev/null; echo "$preversion"); rm -rf "$pv_dir"
check "spec %post: reads the previous version written without newline (got '$pv')" test "$pv" = "5.0.0-7"

# El código agregado después de un ?> de cierre se envía como salida antes de cada respuesta JSON
# del módulo (rompía el configurador de endpoints en un servidor real)
inline=$(php -r 'foreach (array_slice($argv, 1) as $f) foreach (token_get_all(file_get_contents($f)) as $t)
    if (is_array($t) && $t[0] == T_INLINE_HTML && trim($t[1]) !== "") { echo "$f\n"; break; }' \
    $(find "$REPO/modules" -path '*/themes' -prune -o -name '*.php' -print))
check "modules: no text outside PHP tags in module code${inline:+ ($inline)}" test -z "$inline"

if [ "$fails" -eq 0 ]; then echo "ALL PASS"; else echo "$fails FAILED"; fi
[ "$fails" -eq 0 ]
