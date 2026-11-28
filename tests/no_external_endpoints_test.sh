#!/usr/bin/env bash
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
# Gate (Tlania D12, T3.0): no shipped file may point at the upstream servers
# (issabel.org, issabel.com, issabel.guru) nor at third-party endpoints the code used
# to call (ipwhois.app) or advertise (patreon.com). A Tlania server must not phone home.
# The same file lives in every Tlania component repository.
#
# Allowed on purpose (S9): license/copyright header comment blocks (the first comment
# block of a file), the %changelog of a spec, the credits sentence ("basada en Issabel",
# "based on Issabel") and the translators' "Language-Team:" credit of .po files,
# LICENSE/COPYING/NOTICE/AUTHORS/THIRD_PARTY.md, the legacy build/ trees and vendored
# third-party code (including npm lock files, which list upstream funding links).
#
# Usage: bash tests/no_external_endpoints_test.sh [repo-root]
# Exit 0 when clean; 1 and one "path:line: text" per offending line otherwise.
set -uo pipefail
root=${1:-$(cd "$(dirname "$0")/.." && pwd)}
cd "$root" || { echo "FAIL: cannot enter $root"; exit 2; }
self=tests/no_external_endpoints_test.sh
pat='issabel\.(org|com|guru)|ipwhois\.app|patreon\.com'

list_files() {
    if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        git ls-files -z
    else
        find . -path ./.git -prune -o -path ./ci-out -prune -o -type f -printf '%P\0'
    fi
}

allowed_path() {
    case "$1" in
        "$self"|build/*|ci-out/*) return 0 ;;
        # data of the no-issabel source gate: it lists the kept upstream hosts on purpose
        tests/no_issabel_test.sh|tests/no_issabel/*) return 0 ;;
        # migration readers: they match the old upstream URLs of the source system in order to
        # remove them (D12, no phone-home) or read the RPM source system (T18.2, T18.4)
        additionals/usr/bin/tlania-export|additionals/usr/share/tlania/migration/*) return 0 ;;
        tests/tlania_export_test.sh|tests/migration_statements_test.sh|tests/backup_issabel5_restore_test.php) return 0 ;;
        tests/fixtures/export/*|tests/fixtures/issabel5/*) return 0 ;;
        *.min.js|*/node_modules/*|node_modules/*|package-lock.json|*/package-lock.json) return 0 ;;
        */libs/smarty/*|*tcpdf*|*/pear/*|*jquery*|*oauth-php*|*geoip-api-c*|*/pbxapi/lib/*) return 0 ;;
    esac
    case "${1##*/}" in
        LICENSE*|COPYING*|NOTICE*|AUTHORS*|THIRD_PARTY.md) return 0 ;;
    esac
    return 1
}

# Prints the offending lines of one file. The header is the leading run of blank lines,
# PHP/XML/shebang openers and comments (line comments and /* */, <!-- -->, {* *} blocks).
offending_lines() {
    # pat goes through the environment: awk -v would process its backslashes
    PAT=$pat LC_ALL=C awk -v f="$1" '
    BEGIN { pat = ENVIRON["PAT"]; header = 1; block = ""; changelog = 0; spec = (f ~ /\.spec$/) }
    {
        line = $0; if (NR == 1) sub(/^\357\273\277/, "", line)   # UTF-8 BOM
        low = tolower(line); comment = 0
        if (block != "") {
            comment = 1
            if (index(line, block) > 0) block = ""
        } else if (line ~ /^[[:space:]]*\/\*/) {
            comment = 1; if (index(substr(line, index(line, "/*") + 2), "*/") == 0) block = "*/"
        } else if (line ~ /^[[:space:]]*<!--/) {
            comment = 1; if (index(substr(line, index(line, "<!--") + 4), "-->") == 0) block = "-->"
        } else if (line ~ /^[[:space:]]*\{\*/) {
            comment = 1; if (index(substr(line, index(line, "{*") + 2), "*}") == 0) block = "*}"
        } else if (line ~ /^[[:space:]]*(#|\/\/|;|--|\*|dnl[[:space:]]|REM[[:space:]])/) {
            comment = 1
        }
        if (header && !comment && line !~ /^[[:space:]]*$/ && line !~ /^[[:space:]]*(<\?php|<\?xml|<\?|#!)/) header = 0
        if (spec && line ~ /^%changelog/) changelog = 1
        if (low !~ pat) next
        if (header && comment) next
        if (changelog) next
        if (low ~ /basad[oa] en|based on/) next
        if (f ~ /\.pot?$/ && line ~ /^"Language-Team:/) next
        printf "%s:%d: %s\n", f, NR, substr(line, 1, 160)
    }' "$1"
}

found=0
while IFS= read -r -d '' file; do
    allowed_path "$file" && continue
    out=$(offending_lines "$file")
    [ -z "$out" ] && continue
    printf '%s\n' "$out"
    found=$((found + $(printf '%s\n' "$out" | wc -l)))
done < <(list_files | xargs -0 -r grep -lIiE -- "$pat" 2>/dev/null | tr '\n' '\0')

if [ "$found" -eq 0 ]; then
    echo "PASS: no upstream or third-party endpoint outside the allowlist"
    exit 0
fi
echo "FAIL: $found line(s) reference issabel.org/.com/.guru, ipwhois.app or patreon.com"
exit 1
