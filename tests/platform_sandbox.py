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

'''Platform layer for the Python tests (Sandbox pattern; not a test module itself).

tlania.BaseEndpoint reads dir.tftp_root from the platform data file when it is imported. On a
test host the installed file (/usr/share/tlania/platform.d/debian13.conf) is absent, so the
tests point TLANIA_PLATFORM_FILE (honoured only when not running as root, as in
/usr/share/tlania/platform.sh) at a private copy of the sibling checkout's data file:
../tlania-config_helpers/platform/platform.d/debian13.conf. The copy is removed at exit.
'''
import atexit
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LAYER = os.path.abspath(os.path.join(HERE, '..', '..', 'tlania-config_helpers', 'platform'))
DATA_DIR = os.path.join(LAYER, 'platform.d')
FIXTURE_DIR = os.path.abspath(os.path.join(LAYER, '..', 'tests', 'fixtures', 'platform.d'))
PLATFORM_SH = os.path.join(LAYER, 'platform.sh')

_scratch = []


def require_layer():
    '''Exit with a clear message when the sibling checkout is missing.'''
    data = os.path.join(DATA_DIR, 'debian13.conf')
    if not (os.path.isfile(data) and os.path.isfile(PLATFORM_SH)):
        sys.stderr.write(
            'FAIL: platform layer not found in the sibling checkout ../tlania-config_helpers '
            '(missing %s): clone tlania-config_helpers next to tlania-endpointconfig2 '
            '(branch debian13)\n' % LAYER)
        sys.exit(1)
    return data


def private_copy(path):
    '''Copy of a data file owned by whoever runs the tests, in a private directory.'''
    if not _scratch:
        _scratch.append(tempfile.mkdtemp(prefix='ec-platform-'))
        atexit.register(shutil.rmtree, _scratch[0], True)
    dst = os.path.join(_scratch[0], os.path.basename(path))
    shutil.copyfile(path, dst)
    os.chmod(dst, 0o644)
    return dst


def install():
    '''Point the reader at the sibling debian13.conf before tlania.BaseEndpoint is imported.'''
    data = require_layer()
    if os.geteuid() == 0 and not os.path.isfile('/usr/share/tlania/platform.d/debian13.conf'):
        sys.stderr.write('FAIL: run the Python tests as a non-root user: as root the platform '
                         'reader ignores TLANIA_PLATFORM_FILE and /usr/share/tlania is not '
                         'installed here\n')
        sys.exit(1)
    if 'TLANIA_PLATFORM_FILE' not in os.environ:
        os.environ['TLANIA_PLATFORM_FILE'] = private_copy(data)
