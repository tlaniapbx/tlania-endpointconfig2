#!/bin/bash
# CI de Deb13 para los repositorios de componentes de Tlania (el mismo archivo en cada repositorio).
#
# En un contenedor debian:13: construye el paquete fuente y los paquetes binarios .deb del
# repositorio con dpkg-buildpackage (construcción completa; las dependencias de construcción se resuelven desde
# debian/control), los revisa con lintian (los errores hacen fallar, las advertencias se reportan),
# instala los paquetes construidos y después ejecuta las pruebas del repositorio como usuario sin privilegios:
#   *_test.php  *_test.sh  check-*.sh  check_*.sh  test_*.py  *_test.lua
# Archivos opcionales por repositorio:
#   .github/ci/deps   paquetes adicionales que necesitan las pruebas, uno por línea
#   .github/ci/skip   pruebas que no se ejecutan aquí: "<ruta o dir/>  # motivo" (requieren
#                     una PBX activa, la máquina virtual de laboratorio o acceso a la red)
#   .github/ci/siblings repositorios hermanos cuyos paquetes se construyen e instalan primero
#   .github/ci/prebuild ejecutable que prepara un árbol de código fuente separado (paquetes quilt)
#   .github/ci/noinstall paquetes binarios construidos y probados pero que el paso de instalación no instala
#                     (sus dependencias provienen de otros repositorios, p. ej. un metapaquete)
#   .github/ci/standins paquetes que esta CI no construye (p. ej. tlania-asterisk, una
#                     construcción de 45 minutos): "<paquete> [versión]  # motivo", uno por línea. Para cada uno se construye con dpkg-deb un
#                     .deb de sustitución vacío (Architecture: all, sin archivos, sin dependencias, Description "CI
#                     stand-in"; versión predeterminada 9999~ci) y se
#                     instala antes de construir los hermanos, de modo que las dependencias (Depends) de los hermanos
#                     y de este repositorio se resuelvan. Los paquetes de sustitución nunca se revisan con lintian, nunca se
#                     instalan fuera de este contenedor y nunca se suben (se crean en un directorio
#                     temporal fuera de ci-out/).
#   .github/ci/asroot pruebas que se ejecutan como root ("<ruta>  # motivo"): verifican
#                     comportamiento exclusivo de root (el runner no permite a un usuario normal usar unshare -r)
#   .github/ci/timeouts límites de tiempo por prueba, en segundos: "<ruta> <segundos>  # motivo", uno por
#                     línea (ruta tal como la lista la búsqueda de pruebas, con o sin ./). Una prueba que no
#                     aparece en la lista recibe el límite predeterminado de 600 s; una prueba que lo excede se termina
#                     y se cuenta como falla.
# Entorno: Debian 13 incluye PHP 8.4; un repositorio cuyas pruebas necesitan php declara
#          php-cli (y las extensiones) en .github/ci/deps o en las Build-Depends de debian/control
#          (apt-get build-dep las instala antes de la construcción).
# Salida: ci-out/ (los paquetes .deb, el paquete fuente: .dsc y sus tarballs, SHA256SUMS
#         de esos archivos de paquete (lo que verifica repo/collect.sh de tlania-distro), los .changes
#         y .buildinfo, la bitácora de construcción, el reporte de lintian y la salida de las pruebas que
#         fallan).
set -uo pipefail
top=$(pwd)
out=$top/ci-out
mkdir -p "$out"
export DEBIAN_FRONTEND=noninteractive
group() { echo "::group::$*"; }
endgroup() { echo "::endgroup::"; }
die() { echo "::error::$*"; exit 1; }
nocomment() { [ -f "$1" ] && sed -e 's/#.*//' -e 's/[[:space:]]*$//' "$1" | grep -v '^[[:space:]]*$' || true; }

group "Packages"
apt-get -qq update || die "apt-get update"
apt-get -y -qq install build-essential devscripts lintian fakeroot sudo procps \
    bash findutils diffutils file util-linux tar gzip git python3 || die "base packages"
deps=$(nocomment .github/ci/deps | xargs)
[ -z "$deps" ] || apt-get -y -qq install $deps || die "deps: $deps"
[ -f debian/control ] || die "no debian/control in $(pwd)"
apt-get -y -qq build-dep ./ || die "apt-get build-dep (debian/control)"
php -v 2>/dev/null | head -1 || echo "php: not installed (no php tests expected)"
endgroup

# .github/ci/standins (opcional): paquetes de sustitución vacíos para las dependencias que la CI no construye
standins=$(nocomment .github/ci/standins)
if [ -n "$standins" ]; then
    group "Stand-in packages (.github/ci/standins)"
    sdir=$(mktemp -d)
    sdebs=""
    while read -r spkg sver _; do
        sver=${sver:-9999~ci}
        printf '%s\n' "$spkg" | grep -Eqx '[a-z0-9][a-z0-9+.-]+' || die "standins: bad package name '$spkg'"
        printf '%s\n' "$sver" | grep -Eqx '([0-9]+:)?[0-9][A-Za-z0-9.+~-]*' || die "standins: bad version '$sver' for $spkg"
        mkdir -p "$sdir/$spkg/DEBIAN"
        cat > "$sdir/$spkg/DEBIAN/control" <<EOF_STANDIN
Package: $spkg
Version: $sver
Architecture: all
Maintainer: Tlania CI <ci@invalid>
Section: misc
Priority: optional
Description: CI stand-in for $spkg (not the real package)
 Empty package built by .github/ci/deb13.sh from .github/ci/standins so that the
 Depends on $spkg resolve in the CI container. It installs no files.
EOF_STANDIN
        dpkg-deb --root-owner-group -Zgzip --build "$sdir/$spkg" "$sdir/${spkg}_${sver#*:}_all.deb" >/dev/null \
            || die "standins: dpkg-deb $spkg"
        sdebs="$sdebs $sdir/${spkg}_${sver#*:}_all.deb"
        echo "stand-in $spkg $sver"
    done <<< "$standins"
    apt-get -y -qq install $sdebs || die "install of the stand-in packages"
    endgroup
fi

# .github/ci/siblings (opcional): repositorios hermanos (clonados junto a este por el flujo de trabajo)
# cuyos paquetes necesita este repositorio instalados (Depends), en orden de construcción. Se construyen primero en
# ci-out/siblings/, se instalan junto con los paquetes de este repositorio y aquí no se revisan con lintian.
sibs=$(nocomment .github/ci/siblings | awk '{print $1}' | xargs)
if [ -n "$sibs" ]; then
    group "Sibling packages"
    mkdir -p "$out/siblings"
    for sib in $sibs; do
        [ -f "../$sib/debian/control" ] || die "sibling $sib: no ../$sib/debian/control (not cloned?)"
        if ! (cd "../$sib" && apt-get -y -qq build-dep ./ && dpkg-buildpackage -us -uc -b) > "$out/sibling-$sib.log" 2>&1; then
            tail -40 "$out/sibling-$sib.log"; endgroup; die "sibling $sib build failed (ci-out/sibling-$sib.log)"
        fi
        mv ../*.deb "$out/siblings/"
        rm -f ../*.changes ../*.buildinfo
        echo "sibling $sib built"; for f in "$out"/siblings/*.deb; do echo "  $(basename "$f")"; done
    done
    endgroup
fi

group "Build the source and binary packages"
# .github/ci/prebuild (opcional, ejecutable): prepara un árbol de código fuente que no es el
# repositorio mismo (un paquete 3.0 (quilt) con tarballs orig del origen). Recibe un
# directorio de trabajo vacío como $1, puede imprimir el avance en stderr e imprime en stdout el
# directorio donde construir, que debe contener debian/.
build_dir=$top
if [ -x .github/ci/prebuild ]; then
    work=$(dirname "$top")/ci-src
    mkdir -p "$work"
    build_dir=$(.github/ci/prebuild "$work" | tail -1) || die ".github/ci/prebuild failed"
    [ -d "$build_dir/debian" ] || die ".github/ci/prebuild: no debian/ in '$build_dir'"
    echo "building in $build_dir (.github/ci/prebuild)"
fi
# Construcción completa (fuente + binario): la publicación (repo/collect.sh de tlania-distro) toma el .dsc y
# sus tarballs junto con los paquetes .deb. -sa: el .changes siempre nombra los tarballs orig
# de un paquete 3.0 (quilt), también para una revisión posterior de Debian. -I: las exclusiones
# predeterminadas de dpkg-source (directorios de control de versiones); -Ici-out: la salida de este script nunca entra en un
# tarball fuente nativo.
if ! (cd "$build_dir" && dpkg-buildpackage -us -uc -sa -I -Ici-out) > "$out/build.log" 2>&1; then
    tail -40 "$out/build.log"; endgroup; die "dpkg-buildpackage failed (ci-out/build.log)"
fi
src=$(cd "$build_dir" && dpkg-parsechangelog -S Source) ver=$(cd "$build_dir" && dpkg-parsechangelog -S Version)
changes=$(ls "$build_dir/../${src}_${ver#*:}_"*.changes 2>/dev/null)
[ "$(echo "$changes" | wc -w)" = 1 ] || die "expected one ${src}_${ver#*:}_*.changes next to $build_dir: $changes"
# todos los archivos que nombra el .changes (paquete fuente, binarios, .buildinfo) y el propio .changes
for f in $(awk '/^Files:/ {f = 1; next} /^[^ ]/ {f = 0} f && NF == 5 {print $5}' "$changes"); do
    cp "$build_dir/../$f" "$out/" || die "missing build output $f"
done
cp "$changes" "$out/"
for dsc in "$out"/*.dsc; do # los archivos que nombra el .dsc (tarballs orig y debian)
    for f in $(awk '/^Checksums-Sha256:/ {f = 1; next} /^[^ ]/ {f = 0} f && NF == 3 {print $3}' "$dsc"); do
        [ -f "$out/$f" ] || die "${dsc##*/} names $f, not in the build output"
    done
done
# SHA256SUMS: los archivos de paquete de esta construcción (.deb, .udeb, .dsc, tarballs), con nombres simples
pkgfiles=""
for f in "$out"/*.deb "$out"/*.udeb "$out"/*.dsc "$out"/*.tar.* "$out"/*.diff.gz; do
    [ -f "$f" ] && pkgfiles="$pkgfiles ${f##*/}"
done
(cd "$out" && sha256sum -- $pkgfiles > SHA256SUMS) || die "SHA256SUMS"
grep -q '\.dsc$' "$out/SHA256SUMS" || die "no .dsc in the build output"
cat "$out/SHA256SUMS"
endgroup

group "Lintian (errors fail, warnings are reported)"
if ! lintian --fail-on error --info "$out"/*.changes > "$out/lintian.txt" 2>&1; then
    tail -40 "$out/lintian.txt"; endgroup; die "lintian errors (ci-out/lintian.txt)"
fi
grep -E '^[WE]:' "$out/lintian.txt" || echo "lintian: no errors, no warnings"
endgroup

group "Install the built packages"
for deb in "$out"/*.deb; do echo "installing $(basename "$deb")"; done
# .github/ci/noinstall: paquetes binarios construidos y probados pero no instalados aquí (sus
# dependencias provienen de otros repositorios, p. ej. un metapaquete)
noinst=$(nocomment .github/ci/noinstall | awk '{print $1}' | xargs)
debs=""
for deb in "$out"/*.deb; do
    pkg=$(basename "$deb"); pkg=${pkg%%_*}
    case " $noinst " in *" $pkg "*) echo "not installed: $pkg (.github/ci/noinstall)"; continue ;; esac
    debs="$debs $deb"
done
sibdebs=""
for f in "$out"/siblings/*.deb; do [ -e "$f" ] && sibdebs="$sibdebs $f"; done
apt-get -y -qq install $sibdebs $debs || die "install of the built .deb packages"
for deb in $debs; do
    pkg=$(basename "$deb"); pkg=${pkg%%_*}
    dpkg-query -W -f='${Package} ${Version} ${Status}\n' "$pkg" || die "$pkg not installed after install step"
done
endgroup

# las pruebas se ejecutan como usuario normal, igual que en una máquina de desarrollo
# el espacio de trabajo: este repositorio y los clones hermanos junto a él
ws=$(dirname "$top")
ws_uid=$(stat -c %u "$ws"); ws_gid=$(stat -c %g "$ws")
if [ "$ws_uid" != 0 ]; then
    # ci toma el uid y el gid del dueño del espacio montado: sus archivos no cambian de dueño en el
    # anfitrión; solo pasa a ci lo que este script creó como root (ci-src, ci-out, ...)
    getent group ci >/dev/null || groupadd -o -g "$ws_gid" ci
    id ci >/dev/null 2>&1 || useradd -m -o -u "$ws_uid" -g "$ws_gid" ci
    find "$ws" -xdev -user 0 -exec chown -h ci:ci {} +
else
    useradd -m ci 2>/dev/null || true
    chown -R ci: "$ws"
fi
skip=$(nocomment .github/ci/skip | awk '{print $1}')
asroot=$(nocomment .github/ci/asroot | awk '{print $1}' | xargs)
# .github/ci/timeouts (opcional): "<ruta> <segundos>" por prueba, predeterminado 600 s
timeouts=$(nocomment .github/ci/timeouts)
while read -r tpath tsecs _; do
    [ -n "$tpath" ] || continue
    printf '%s\n' "$tsecs" | grep -Eqx '[1-9][0-9]*' || die "timeouts: bad seconds '$tsecs' for $tpath"
done <<< "$timeouts"
timeout_of() {
    local tpath tsecs
    while read -r tpath tsecs _; do
        [ "./${tpath#./}" = "$1" ] && { echo "$tsecs"; return; }
    done <<< "$timeouts"
    echo 600
}
skipped() { local s; for s in $skip; do case "$1" in "./${s%/}"|"./${s%/}/"*) return 0;; esac; done; return 1; }
tests=$(find . -path ./.git -prune -o -path ./ci-out -prune -o -type f \
    \( -name '*_test.php' -o -name '*_test.sh' -o -name 'check-*.sh' -o -name 'check_*.sh' \
       -o -name 'test_*.py' -o -name '*_test.lua' \) -print | sort)
# los paquetes construidos, para las pruebas que los inspeccionan (dpkg-deb -c / -I, objdump)
export TLANIA_DEB_DIR=$out
pass=0; fail=0; nskip=0; failed=""
for t in $tests; do
    if skipped "$t"; then nskip=$((nskip+1)); echo "SKIP $t"; continue; fi
    case $t in
        *.php) cmd="php -d error_reporting=-1 $t" ;;
        *.sh)  cmd="bash $t" ;;
        *.py)  cmd="python3 $t" ;;
        *.lua) cmd="lua5.4 $t" ;;
    esac
    log="$out/test-$(echo "${t#./}" | tr '/' '_').log"
    runas="sudo -u ci -H env HOME=/home/ci TLANIA_DEB_DIR=$out"
    case " $asroot " in *" ${t#./} "*) runas="" ;; esac
    limit=$(timeout_of "$t")
    if $runas timeout "$limit" $cmd > "$log" 2>&1; then
        pass=$((pass+1)); echo "PASS $t"; rm -f "$log"
    else
        rc=$?
        fail=$((fail+1)); failed="$failed $t"
        if [ "$rc" = 124 ]; then echo "FAIL $t (killed after the ${limit} s limit, .github/ci/timeouts)"; else echo "FAIL $t"; fi
        group "output of $t"; tail -40 "$log"; endgroup
    fi
done
echo "tests: pass=$pass fail=$fail skip=$nskip (Debian 13)"
[ "$fail" = 0 ] || die "failing tests:$failed"
