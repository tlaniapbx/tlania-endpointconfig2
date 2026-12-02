#!/usr/bin/env bash
# Verificación de licencias: cada componente de terceros listado en THIRD_PARTY.md tiene
# una licencia conocida (sin "not stated" en la columna License), y cada texto de licencia del origen
# distribuido junto a una copia incluida (<nombre>.LICENSE.txt) contiene una licencia y está listado en
# THIRD_PARTY.md. El mismo archivo existe en varios repositorios de componentes de Tlania.
#
# Uso: bash tests/third_party_licenses_test.sh [raíz-del-repositorio]
# Termina con 0 cuando todo está limpio; de lo contrario, 1 y una línea por cada problema.
set -uo pipefail
root=${1:-$(cd "$(dirname "$0")/.." && pwd)}
cd "$root" || { echo "FAIL: cannot enter $root"; exit 2; }
inv=THIRD_PARTY.md
[ -f "$inv" ] || { echo "FAIL: $inv missing"; exit 1; }
bad=0

# Table rows: | Component | Version | License | Path |
while IFS= read -r row; do
    lic=$(awk -F'|' '{gsub(/^[ \t]+|[ \t]+$/, "", $4); print $4}' <<<"$row")
    case "$lic" in
        "not stated"*) echo "FAIL: license not stated: ${row:0:120}"; bad=1 ;;
    esac
done < <(grep -E '^\|' "$inv" | grep -Ev '^\|[- |]+\|$|^\| *(Component|License text) *\|')

while IFS= read -r -d '' f; do
    if ! grep -Eiq 'permission is hereby granted|apache license|mozilla public license|gnu (lesser )?general public license|sil open font license' "$f"; then
        echo "FAIL: $f holds no recognised license text"; bad=1
    fi
    if ! grep -Fq "${f##*/}" "$inv"; then
        echo "FAIL: $f is not listed in $inv"; bad=1
    fi
done < <(find . -path ./.git -prune -o -path ./ci-out -prune -o -type f -name '*.LICENSE.txt' -print0)

if [ $bad -ne 0 ]; then
    echo "FAIL: third-party license inventory incomplete"
    exit 1
fi
echo "PASS: every third-party component has a known license and its shipped license text"
