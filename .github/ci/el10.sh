#!/bin/bash
# EL10 CI for the Tlania component repositories (the same file in every repository).
#
# En un contenedor AlmaLinux 10: arma el RPM del .spec del repo igual que el
# laboratorio AlmaLinux 10 (Source0 = <nombre>-<versión>.tar.gz del árbol) y
# después corre las pruebas del repo como usuario sin privilegios:
#   *_test.php  *_test.sh  check-*.sh  check_*.sh  test_*.py  *_test.lua
# Archivos opcionales por repo:
#   .github/ci/deps   paquetes extra que necesitan las pruebas, uno por línea
#   .github/ci/skip   pruebas que no corren aquí: "<ruta o dir/>  # motivo" (necesitan
#                     una PBX en vivo, la VM del laboratorio o acceso a la red)
#   .github/ci/asroot pruebas que corren como root ("<ruta>  # motivo"): revisan
#                     comportamiento solo de root (el runner no deja usar
#                     unshare -r a un usuario común)
# Entorno: PHP_STREAM  appstream-8.4 (por defecto: paquetes php8.4-* de AppStream, los de la ISO),
#                      remi-8.5 (sistemas actualizados), remi-8.4 o appstream (php 8.3 de AlmaLinux,
#                      el más viejo que soporta el código)
# Salida: ci-out/ (RPM, log de compilación y salida de las pruebas que fallan).
set -uo pipefail
PHP_STREAM=${PHP_STREAM:-appstream-8.4}
php=php
top=$(pwd)
out=$top/ci-out
mkdir -p "$out"
spec=$(ls ./*.spec | head -1)
group() { echo "::group::$*"; }
endgroup() { echo "::endgroup::"; }
die() { echo "::error::$*"; exit 1; }
nocomment() { [ -f "$1" ] && sed -e 's/#.*//' -e 's/[[:space:]]*$//' "$1" | grep -v '^[[:space:]]*$' || true; }

group "Repositories and packages (PHP $PHP_STREAM)"
dnf -y -q install epel-release dnf-plugins-core || die "epel-release"
dnf config-manager --set-enabled crb || die "crb"
# Remi siempre está presente (de ahí salen GeoIP y otros paquetes que AlmaLinux 10
# no trae); solo su flujo de módulo PHP es opcional
dnf -y -q install https://rpms.remirepo.net/enterprise/remi-release-10.rpm || die "remi-release"
case $PHP_STREAM in
    appstream) ;;
    appstream-8.4) php=php8.4 ;;  # AlmaLinux 10.3+: php8.4-* provide php-*
    remi-*) dnf -y -q module enable "php:$PHP_STREAM" || die "remi $PHP_STREAM" ;;
    *) die "unknown PHP_STREAM $PHP_STREAM" ;;
esac
dnf -y -q install rpm-build rpmdevtools tar gzip findutils which diffutils file sudo \
    $php-cli $php-common $php-xml $php-mbstring $php-pdo $php-process $php-intl $php-gd $php-mysqlnd \
    $php-sodium $php-soap sqlite python3 perl-interpreter util-linux || die "base packages"
deps=$(nocomment .github/ci/deps | xargs)
[ -z "$deps" ] || dnf -y -q install $deps || die "deps: $deps"
dnf -y -q builddep "$spec" || die "builddep $spec"
php -v | head -1
endgroup

group "Build $spec"
nv=$(rpmspec -q --srpm --qf '%{name}-%{version}' "$spec") || die "rpmspec"
mkdir -p ~/rpmbuild/SOURCES
tar -C .. --exclude=.git --exclude=ci-out --transform "s,^$(basename "$top"),$nv," \
    -czf ~/rpmbuild/SOURCES/"$nv".tar.gz "$(basename "$top")"
if ! rpmbuild -bb "$spec" > "$out/build.log" 2>&1; then
    tail -40 "$out/build.log"; endgroup; die "rpmbuild failed (ci-out/build.log)"
fi
find ~/rpmbuild/RPMS -name '*.rpm' -exec cp {} "$out/" \;
ls -1 "$out"/*.rpm
endgroup

# las pruebas corren como usuario común, como en una máquina de desarrollo
useradd -m ci 2>/dev/null || true
# el espacio de trabajo: este repo y los forks vecinos bajados al lado
chown -R ci: "$(dirname "$top")"
skip=$(nocomment .github/ci/skip | awk '{print $1}')
asroot=$(nocomment .github/ci/asroot | awk '{print $1}' | xargs)
skipped() { local s; for s in $skip; do case "$1" in "./${s%/}"|"./${s%/}/"*) return 0;; esac; done; return 1; }
tests=$(find . -path ./.git -prune -o -path ./ci-out -prune -o -type f \
    \( -name '*_test.php' -o -name '*_test.sh' -o -name 'check-*.sh' -o -name 'check_*.sh' \
       -o -name 'test_*.py' -o -name '*_test.lua' \) -print | sort)
pass=0; fail=0; nskip=0; failed=""
for t in $tests; do
    if skipped "$t"; then nskip=$((nskip+1)); echo "SKIP $t"; continue; fi
    case $t in
        *.php) cmd="php -d error_reporting=-1 $t" ;;
        *.sh)  cmd="bash $t" ;;
        *.py)  cmd="python3 $t" ;;
        *.lua) cmd="lua $t" ;;
    esac
    log="$out/test-$(echo "${t#./}" | tr '/' '_').log"
    runas="sudo -u ci -H env HOME=/home/ci"
    case " $asroot " in *" ${t#./} "*) runas="" ;; esac
    if $runas timeout 600 $cmd > "$log" 2>&1; then
        pass=$((pass+1)); echo "PASS $t"; rm -f "$log"
    else
        fail=$((fail+1)); failed="$failed $t"; echo "FAIL $t"
        group "output of $t"; tail -40 "$log"; endgroup
    fi
done
echo "tests: pass=$pass fail=$fail skip=$nskip (PHP $PHP_STREAM)"
[ "$fail" = 0 ] || die "failing tests:$failed"
