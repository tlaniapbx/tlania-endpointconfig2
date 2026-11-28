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
# Source gate of the Tlania rename (T5.5, S8): fails when a tracked file name or file content
# contains `issabel` (any case) outside the allowlist keep.txt.
#
# Usage: bash no_issabel_test.sh [REPO_DIR]   (default: the git repository this script lives in)
#
# Layout: the checker and the allowlist travel with the script, so the gate runs in every component
# repo's CI without the tlania-distro umbrella checked out:
#   component repos  tests/no_issabel_test.sh + tests/no_issabel/{keep.txt,no_issabel_check.py}
#   tlania-distro    rename/gate/no_issabel_test.sh + rename/gate/{keep.txt,no_issabel_check.py}
# keep.txt and no_issabel_check.py are generated copies of rename/keep.txt and rename/tlania-rename
# (`tlania-rename --export-gate DIR`); never edit the copies.
# Exit: 0 clean, 1 hits found, 2 setup error. Needs bash, git and python3 (stdlib only).
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
data=$here/no_issabel
[ -f "$data/no_issabel_check.py" ] || data=$here
repo=${1:-$(git -C "$here" rev-parse --show-toplevel 2>/dev/null)}
if [ -z "$repo" ] || [ ! -f "$data/no_issabel_check.py" ] || [ ! -f "$data/keep.txt" ]; then
    echo "no_issabel_test: cannot find the repository or $data/{no_issabel_check.py,keep.txt}" >&2
    exit 2
fi
python3 -I "$data/no_issabel_check.py" --check --keep "$data/keep.txt" --show "${NO_ISSABEL_SHOW:-40}" "$repo"
