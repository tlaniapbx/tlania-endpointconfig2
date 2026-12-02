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

'''Pruebas del lector de la capa de plataforma de tlania.BaseEndpoint (TFTP).

Ejecutar: python3 -m unittest discover -s tests -p 'test_core_*.py'
tlania.BaseEndpoint.platform_get() es un lector mínimo en Python del archivo de datos de la plataforma de Tlania
(/usr/share/tlania/platform.d/debian13.conf, propiedad de tlania-config_helpers): debe aceptar y
rechazar exactamente lo que acepta y rechaza /usr/share/tlania/platform.sh. TFTP_DIR proviene de
dir.tftp_root. Los archivos de datos provienen del clon hermano ../tlania-config_helpers.
'''
import sys
sys.dont_write_bytecode = True  # mantener el árbol de fuentes libre de __pycache__

import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_core_ami  # noqa: E402,F401  (instala los stubs, la ruta de clases y la capa)
import platform_sandbox  # noqa: E402

from tlania import BaseEndpoint as BE  # noqa: E402

DEBIAN = platform_sandbox.require_layer()
EL10 = os.path.join(platform_sandbox.FIXTURE_DIR, 'test-el10.conf')
PARSER = os.path.join(platform_sandbox.FIXTURE_DIR, 'parser.conf')


def shell_get(path, key):
    '''(código de salida, stdout) de platform_get CLAVE en /usr/share/tlania/platform.sh (copia hermana).'''
    env = dict(os.environ, TLANIA_PLATFORM_FILE=path)
    p = subprocess.run(['sh', '-c', '. "$0"; platform_get "$1"', platform_sandbox.PLATFORM_SH, key],
                       env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stdout.decode('utf-8').rstrip('\n')


class PlatformReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, text, name='data.conf', mode=0o644):
        path = os.path.join(self.tmp, name)
        with open(path, 'wb') as f:
            f.write(text.encode('utf-8'))
        os.chmod(path, mode)
        return path

    def test_tftp_dir_comes_from_the_layer(self):
        # el módulo lee TLANIA_PLATFORM_FILE (una copia del debian13.conf hermano) al importarse
        self.assertEqual(BE.TFTP_DIR, '/srv/tftp')
        self.assertEqual(BE.TFTP_DIR, BE.platform_get('dir.tftp_root'))

    def test_debian_and_el10_values(self):
        self.assertEqual(BE.platform_get('dir.tftp_root', path=DEBIAN), '/srv/tftp')
        self.assertTrue(os.path.isfile(EL10), 'EL10 fixture missing: %s' % EL10)
        self.assertEqual(BE.platform_get('dir.tftp_root', path=EL10), '/tftpboot')

    def test_same_values_as_platform_sh(self):
        for path in (DEBIAN, EL10, PARSER):
            copy = platform_sandbox.private_copy(path)
            with open(copy, 'rb') as f:
                keys = [l.split(b'=', 1)[0].strip(b' \t').decode()
                        for l in f.read().split(b'\n')
                        if l.strip(b' \t\r') and not l.lstrip(b' \t').startswith(b'#')]
            self.assertTrue(keys)
            for key in keys:
                rc, out = shell_get(copy, key)
                if rc == 0:
                    self.assertEqual(BE.platform_get(key, path=copy), out, '%s %s' % (path, key))
                else:  # un valor vacío es un error en ambos lectores
                    with self.assertRaises(RuntimeError):
                        BE.platform_get(key, path=copy)

    def test_refuses_what_platform_sh_refuses(self):
        cases = {
            'no equals sign': 'a=1\njust words\n',
            'invalid key': 'a b=1\n',
            'duplicate key': 'a=1\na=2\n',
            'empty value': 'a=\n',
            'unknown key': 'b=1\n',
        }
        for name, text in cases.items():
            path = self.write(text)
            rc, _ = shell_get(path, 'a')
            self.assertEqual(rc, 2, 'platform.sh accepted: %s' % name)
            with self.assertRaises(RuntimeError, msg=name) as cm:
                BE.platform_get('a', path=path)
            self.assertIn("'a'", str(cm.exception), name)
        missing = os.path.join(self.tmp, 'absent.conf')
        with self.assertRaises(RuntimeError):
            BE.platform_get('a', path=missing)
        with self.assertRaises(RuntimeError):
            BE.platform_get('a', path=self.tmp)  # un directorio no es un archivo de datos

    def test_crlf_blanks_comments_and_equals_in_value(self):
        path = self.write('# c\r\n\r\n  # indented\n  k . x = v=w # not a comment \t\r\nz=1')
        with self.assertRaises(RuntimeError):  # "k . x" no es una clave válida
            BE.platform_get('z', path=path)
        path = self.write('# c\r\n\r\n  # indented\n  k.x = v=w # kept \t\r\nz=1')
        self.assertEqual(BE.platform_get('k.x', path=path), 'v=w # kept')
        self.assertEqual(BE.platform_get('z', path=path), '1')
        self.assertEqual(shell_get(path, 'k.x'), (0, 'v=w # kept'))

    def test_one_cr_is_the_line_ending(self):
        # un CR justo antes del salto de línea es el fin de línea (CRLF); cualquier
        # otro CR es dato, igual en Python, platform.sh y TlaniaPlatform
        path = self.write('crlf.key=1\r\ncr2.key=1\r\r\nlf.key=1\n')
        self.assertEqual(BE.platform_get('crlf.key', path=path), '1')
        self.assertEqual(BE.platform_get('cr2.key', path=path), '1\r')
        self.assertEqual(BE.platform_get('lf.key', path=path), '1')
        for key in ('crlf.key', 'cr2.key', 'lf.key'):
            self.assertEqual(shell_get(path, key), (0, BE.platform_get(key, path=path)), key)
        path = self.write('a=1\n\r\r\n')  # dos CR no son una línea en blanco
        with self.assertRaises(RuntimeError):
            BE.platform_get('a', path=path)
        self.assertEqual(shell_get(path, 'a')[0], 2)

    def test_root_rule(self):
        ok = self.write('a=1\n', 'ok.conf', 0o644)
        self.assertEqual(BE.platform_get('a', path=ok, euid=1000), '1')
        # como root: el archivo debe pertenecer a root y no ser escribible por grupo ni por otros
        if os.geteuid() != 0:
            with self.assertRaises(RuntimeError) as cm:
                BE.platform_get('a', path=ok, euid=0)
            self.assertIn('not owned by root', str(cm.exception))
        for mode in (0o664, 0o646):
            bad = self.write('a=1\n', 'w%o.conf' % mode, mode)
            with self.assertRaises(RuntimeError) as cm:
                BE.platform_get('a', path=bad, euid=0)
            self.assertIn('writable', str(cm.exception))
            self.assertEqual(BE.platform_get('a', path=bad, euid=1000), '1')

    def test_environment_override_ignored_as_root(self):
        other = self.write('dir.tftp_root=/elsewhere\n', 'other.conf')
        absent = os.path.join(self.tmp, 'installed.conf')
        with mock.patch.dict(os.environ, {'TLANIA_PLATFORM_FILE': other}), \
                mock.patch.object(BE, 'PLATFORM_FILE', absent):
            self.assertEqual(BE.platform_get('dir.tftp_root', euid=1000), '/elsewhere')
            with self.assertRaises(RuntimeError) as cm:
                BE.platform_get('dir.tftp_root', euid=0)
            self.assertIn(absent, str(cm.exception))
            self.assertNotIn(other, str(cm.exception))

    def test_installed_file_is_the_default(self):
        self.assertEqual(BE.PLATFORM_FILE, '/usr/share/tlania/platform.d/debian13.conf')


if __name__ == '__main__':
    unittest.main()
