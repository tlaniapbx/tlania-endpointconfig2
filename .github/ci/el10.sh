#!/bin/bash
# EL10 CI for the Issabel modernization forks (the same file in every repo).
#
# In an AlmaLinux 10 container: builds the RPM(s) of the repo's .spec the way
# the AlmaLinux 10 lab does (Source0 = <name>-<version>.tar.gz of the tree),
# then runs the repo's tests as an unprivileged user:
#   *_test.php  *_test.sh  check-*.sh  check_*.sh  test_*.py  *_test.lua
# Optional per-repo files:
#   .github/ci/deps   extra packages the tests need, one per line
#   .github/ci/skip   tests not run here: "<path or dir/>  # reason" (they need
#                     a live PBX, the lab VM or network access)
#   .github/ci/asroot tests that run as root ("<path>  # reason"): they check
#                     root-only behaviour (unshare -r is refused to plain users
#                     on the runner)
# Env: PHP_STREAM  remi-8.5 (default, production), remi-8.4, or appstream
#                  (AlmaLinux's own PHP, the oldest one the code supports)
# Output: ci-out/ (RPMs, build log, failing test output).
set -uo pipefail
PHP_STREAM=${PHP_STREAM:-remi-8.5}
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
# Remi is always there (GeoIP and other packages AlmaLinux 10 lacks come from
# it); only its PHP module stream is optional
dnf -y -q install https://rpms.remirepo.net/enterprise/remi-release-10.rpm || die "remi-release"
case $PHP_STREAM in
    appstream) ;;
    remi-*) dnf -y -q module enable "php:$PHP_STREAM" || die "remi $PHP_STREAM" ;;
    *) die "unknown PHP_STREAM $PHP_STREAM" ;;
esac
dnf -y -q install rpm-build rpmdevtools tar gzip findutils which diffutils file sudo \
    php-cli php-common php-xml php-mbstring php-pdo php-process php-intl php-gd php-mysqlnd \
    php-sodium php-soap sqlite python3 perl-interpreter util-linux || die "base packages"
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

# tests run as a plain user, like on a developer machine
useradd -m ci 2>/dev/null || true
# the workspace: this repo and the sibling forks checked out next to it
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
