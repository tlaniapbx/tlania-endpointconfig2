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
# Compuerta: ningún archivo distribuido puede apuntar a los servidores del origen
# (issabel.org, issabel.com, issabel.guru) ni a servicios de terceros que el código llegó a
# consultar (ipwhois.app) o a promocionar (patreon.com). Un servidor de Tlania no debe enviar datos a terceros (phone-home).
# El mismo archivo existe en todos los repositorios de componentes de Tlania.
#
# Se permite de forma intencional: los bloques de comentarios de encabezado de licencia o copyright (el primer bloque
# de comentarios de un archivo), el %changelog de un spec, la frase de créditos ("basada en Issabel",
# "based on Issabel") y el crédito "Language-Team:" de los traductores en archivos .po,
# LICENSE/COPYING/NOTICE/AUTHORS/THIRD_PARTY.md, los árboles heredados build/ y el código
# de terceros incluido (incluidos los archivos lock de npm, que listan enlaces de financiamiento del origen).
#
# Uso: bash tests/no_external_endpoints_test.sh [raíz-del-repositorio]
# Termina con 0 cuando todo está limpio; de lo contrario, 1 y una línea "ruta:línea: texto" por cada línea que infringe.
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
        # datos de la compuerta de código fuente no-issabel: lista a propósito los hosts de origen conservados
        tests/no_issabel_test.sh|tests/no_issabel/*) return 0 ;;
        # lectores de migración: coinciden con las URL antiguas del sistema de origen para
        # eliminarlas (sin phone-home) o para leer el sistema de origen basado en RPM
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

# Imprime las líneas que infringen de un archivo. El encabezado es la secuencia inicial de líneas en blanco,
# aperturas de PHP/XML/shebang y comentarios (comentarios de línea y bloques /* */, <!-- -->, {* *}).
offending_lines() {
    # pat se pasa por el entorno: awk -v procesaría sus barras invertidas
    PAT=$pat LC_ALL=C awk -v f="$1" '
    BEGIN { pat = ENVIRON["PAT"]; header = 1; block = ""; changelog = 0; spec = (f ~ /\.spec$/) }
    {
        line = $0; if (NR == 1) sub(/^\357\273\277/, "", line)   # BOM de UTF-8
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
