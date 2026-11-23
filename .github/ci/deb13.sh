#!/bin/bash
# Deb13 CI for the Tlania component repositories (the same file in every repository).
#
# In a debian:13 container: builds the source package and the binary .deb packages of
# the repository with dpkg-buildpackage (full build; build dependencies resolved from
# debian/control), checks them with lintian (errors fail, warnings are reported),
# installs the built packages and then runs the repository tests as an unprivileged user:
#   *_test.php  *_test.sh  check-*.sh  check_*.sh  test_*.py  *_test.lua
# Optional per-repository files (same as the EL10 runner):
#   .github/ci/deps   extra packages the tests need, one per line
#   .github/ci/skip   tests that do not run here: "<path or dir/>  # reason" (they need
#                     a live PBX, the lab VM or network access)
#   .github/ci/siblings sibling repositories whose packages are built and installed first
#   .github/ci/prebuild executable that prepares a separate source tree (quilt packages)
#   .github/ci/noinstall binary packages built and tested but not installed by the install step
#                     (their dependencies come from other repositories, e.g. a metapackage)
#   .github/ci/standins packages this CI does not build (e.g. tlania-asterisk, a 45-minute
#                     build): "<package> [version]  # reason", one per line. An empty stand-in
#                     .deb (Architecture: all, no files, no dependencies, Description "CI
#                     stand-in"; default version 9999~ci) is built for each with dpkg-deb and
#                     installed before the siblings are built, so the Depends of the siblings
#                     and of this repository resolve. Stand-ins are never linted, never
#                     installed outside this container and never uploaded (a temporary
#                     directory outside ci-out/).
#   .github/ci/asroot tests that run as root ("<path>  # reason"): they check root-only
#                     behaviour (the runner does not let a regular user use unshare -r)
#   .github/ci/timeouts per-test time limits in seconds: "<path> <seconds>  # reason", one per
#                     line (path as listed by the test search, with or without ./). A test not
#                     listed gets the default limit of 600 s; a test over its limit is killed
#                     and counted as a failure.
# Environment: Debian 13 ships PHP 8.4; a repository whose tests need php declares
#              php-cli (and the extensions) in .github/ci/deps or in debian/control
#              Build-Depends (apt-get build-dep installs them before the build).
# Output: ci-out/ (the .deb packages, the source package: .dsc and its tarballs, SHA256SUMS
#         over those package files (what tlania-distro repo/collect.sh checks), the .changes
#         and .buildinfo, the build log, the lintian report and the output of the tests that
#         fail).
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

# .github/ci/standins (optional): empty stand-in packages for dependencies the CI does not build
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

# .github/ci/siblings (optional): sibling repositories (cloned next to this one by the workflow)
# whose packages this one needs installed (Depends), in build order. They are built first into
# ci-out/siblings/, installed together with this repository's packages and not linted here.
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
# .github/ci/prebuild (optional, executable): prepares a source tree that is not the
# repository itself (a 3.0 (quilt) package with upstream orig tarballs, D41). It gets an
# empty work directory as $1, may print progress on stderr, and prints on stdout the
# directory to build in, which must hold debian/.
build_dir=$top
if [ -x .github/ci/prebuild ]; then
    work=$(dirname "$top")/ci-src
    mkdir -p "$work"
    build_dir=$(.github/ci/prebuild "$work" | tail -1) || die ".github/ci/prebuild failed"
    [ -d "$build_dir/debian" ] || die ".github/ci/prebuild: no debian/ in '$build_dir'"
    echo "building in $build_dir (.github/ci/prebuild)"
fi
# Full build (source + binary): the release (tlania-distro repo/collect.sh) takes the .dsc and
# its tarballs together with the .deb packages. -sa: the .changes always names the orig
# tarballs of a 3.0 (quilt) package, also for a later Debian revision. -I: the default
# dpkg-source exclusions (VCS directories); -Ici-out: this script's output never goes into a
# native source tarball.
if ! (cd "$build_dir" && dpkg-buildpackage -us -uc -sa -I -Ici-out) > "$out/build.log" 2>&1; then
    tail -40 "$out/build.log"; endgroup; die "dpkg-buildpackage failed (ci-out/build.log)"
fi
src=$(cd "$build_dir" && dpkg-parsechangelog -S Source) ver=$(cd "$build_dir" && dpkg-parsechangelog -S Version)
changes=$(ls "$build_dir/../${src}_${ver#*:}_"*.changes 2>/dev/null)
[ "$(echo "$changes" | wc -w)" = 1 ] || die "expected one ${src}_${ver#*:}_*.changes next to $build_dir: $changes"
# every file the .changes names (source package, binaries, .buildinfo) and the .changes itself
for f in $(awk '/^Files:/ {f = 1; next} /^[^ ]/ {f = 0} f && NF == 5 {print $5}' "$changes"); do
    cp "$build_dir/../$f" "$out/" || die "missing build output $f"
done
cp "$changes" "$out/"
for dsc in "$out"/*.dsc; do # the files the .dsc names (orig and debian tarballs)
    for f in $(awk '/^Checksums-Sha256:/ {f = 1; next} /^[^ ]/ {f = 0} f && NF == 3 {print $3}' "$dsc"); do
        [ -f "$out/$f" ] || die "${dsc##*/} names $f, not in the build output"
    done
done
# SHA256SUMS: the package files of this build (.deb, .udeb, .dsc, tarballs), plain names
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
# .github/ci/noinstall: binary packages built and tested but not installed here (their
# dependencies come from other repositories, e.g. a metapackage)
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

# the tests run as a regular user, as on a development machine
useradd -m ci 2>/dev/null || true
# the workspace: this repository and the sibling clones next to it
chown -R ci: "$(dirname "$top")"
skip=$(nocomment .github/ci/skip | awk '{print $1}')
asroot=$(nocomment .github/ci/asroot | awk '{print $1}' | xargs)
# .github/ci/timeouts (optional): "<path> <seconds>" per test, default 600 s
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
# the built packages, for tests that inspect them (dpkg-deb -c / -I, objdump)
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
