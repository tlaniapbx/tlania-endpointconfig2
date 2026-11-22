#!/bin/bash
# Deb13 CI for the Tlania component repositories (the same file in every repository).
#
# In a debian:13 container: builds the binary .deb packages of the repository with
# dpkg-buildpackage (build dependencies resolved from debian/control), checks them
# with lintian (errors fail, warnings are reported), installs the built packages
# and then runs the repository tests as an unprivileged user:
#   *_test.php  *_test.sh  check-*.sh  check_*.sh  test_*.py  *_test.lua
# Optional per-repository files (same as the EL10 runner):
#   .github/ci/deps   extra packages the tests need, one per line
#   .github/ci/skip   tests that do not run here: "<path or dir/>  # reason" (they need
#                     a live PBX, the lab VM or network access)
#   .github/ci/siblings sibling repositories whose packages are built and installed first
#   .github/ci/prebuild executable that prepares a separate source tree (quilt packages)
#   .github/ci/noinstall binary packages built and tested but not installed by the install step
#                     (their dependencies come from other repositories, e.g. a metapackage)
#   .github/ci/asroot tests that run as root ("<path>  # reason"): they check root-only
#                     behaviour (the runner does not let a regular user use unshare -r)
# Environment: Debian 13 ships PHP 8.4; a repository whose tests need php declares
#              php-cli (and the extensions) in .github/ci/deps or in debian/control
#              Build-Depends (apt-get build-dep installs them before the build).
# Output: ci-out/ (the .deb packages, build log, lintian report and the output of
#         the tests that fail).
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

group "Build binary packages"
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
if ! (cd "$build_dir" && dpkg-buildpackage -us -uc -b) > "$out/build.log" 2>&1; then
    tail -40 "$out/build.log"; endgroup; die "dpkg-buildpackage failed (ci-out/build.log)"
fi
cp "$build_dir"/../*.deb "$build_dir"/../*.changes "$build_dir"/../*.buildinfo "$out/"
ls -1 "$out"/*.deb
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
    if $runas timeout 600 $cmd > "$log" 2>&1; then
        pass=$((pass+1)); echo "PASS $t"; rm -f "$log"
    else
        fail=$((fail+1)); failed="$failed $t"; echo "FAIL $t"
        group "output of $t"; tail -40 "$log"; endgroup
    fi
done
echo "tests: pass=$pass fail=$fail skip=$nskip (Debian 13)"
[ "$fail" = 0 ] || die "failing tests:$failed"
