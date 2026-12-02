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

'''Pruebas del núcleo de aprovisionamiento: tlania.BaseEndpoint y tlania.Extension.

Ejecutar: python3 -m unittest discover -s tests -p 'test_core_*.py'
MySQLdb, tempita y AMI se reemplazan por simulaciones dentro del proceso.
'''
import sys
sys.dont_write_bytecode = True  # mantener el árbol de fuentes libre de __pycache__

import http.server
import logging
import os
import re
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_core_ami  # noqa: E402  (instala los stubs y la ruta de clases)

import tlania  # noqa: E402


def setUpModule():
    logging.disable(logging.CRITICAL)


def tearDownModule():
    logging.disable(logging.NOTSET)
from tlania import BaseEndpoint as BE  # noqa: E402


class Resp(dict):
    def __init__(self, ok=True, msg=''):
        dict.__init__(self, Response='Success' if ok else 'Error', Message=msg)

    def is_success(self):
        return self['Response'] == 'Success'

    def get_ci(self, k, d=None):
        return self.get(k, d)


class FakeAMI(object):
    def __init__(self, ok=True):
        self.actions = []
        self.commands = []
        self.ok = ok

    def action(self, name, headers=None, variables=None):
        self.actions.append((name, list(headers or []), dict(variables or {})))
        return Resp(self.ok, 'refused')

    def command(self, cmd):
        self.commands.append(cmd)
        return []


class FakePool(object):
    def __init__(self, obj):
        self.obj = obj

    def get(self):
        return self.obj

    def put(self, o):
        pass


class FakeCursor(object):
    '''Responde SQL por expresión regular; registra cada sentencia.'''
    def __init__(self, rules):
        self.rules = rules
        self.executed = []
        self._rows = []
        self.lastrowid = 1

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        self._rows = []
        for pattern, rows in self.rules:
            if re.search(pattern, sql):
                self._rows = list(rows(params) if callable(rows) else rows)
                break

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class FakeConn(object):
    def __init__(self, rules=()):
        self.cur = FakeCursor(list(rules))
        self.commits = 0

    def cursor(self):
        return self.cur

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


class Account(object):
    def __init__(self, tech, account, registered):
        self.tech = tech
        self.account = account
        self.registered = registered


def endpoint(accounts=(), ami_ok=True, dbconn=None):
    fake = FakeAMI(ami_ok)
    e = BE.BaseEndpoint('Test', FakePool(fake), FakePool(dbconn or FakeConn()),
                        '10.0.0.1', '10.0.0.50', '00:11:22:33:44:55')
    e._accounts = list(accounts)
    return e, fake


class ImportTest(unittest.TestCase):

    def test_no_eventlet_urllib3_or_pyasterisk(self):
        import ast
        mods = (BE, tlania.ami, sys.modules['tlania.Extension'], sys.modules['tlania'])
        for mod in mods:
            with open(mod.__file__) as f:
                tree = ast.parse(f.read())
            names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names.update(a.name.split('.')[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names.add(node.module.split('.')[0])
            for bad in ('eventlet', 'urllib3', 'Asterisk', 'telnetlib', 'asynchat', 'asyncore', 'imp', 'distutils'):
                self.assertNotIn(bad, names, '%s imports %s' % (mod.__name__, bad))
        self.assertEqual(BE.urllib.request.HTTPBasicAuthHandler.__module__, 'urllib.request')


class TftpDirTest(unittest.TestCase):

    def test_endpoint_uses_the_platform_tftp_root(self):
        # dir.tftp_root de la capa de plataforma (debian13.conf hermano en las pruebas)
        self.assertEqual(BE.TFTP_DIR, '/srv/tftp')
        e, _ = endpoint()
        self.assertEqual(e._tftpdir, BE.TFTP_DIR)

    def test_delete_content_removes_the_mac_files_of_the_tftp_root(self):
        d = tempfile.mkdtemp()
        try:
            for name in ('001122334455.cfg', '001122334455-x.xml', 'other.cfg'):
                open(os.path.join(d, name), 'w').close()
            e, _ = endpoint()
            with mock.patch.object(BE, 'TFTP_DIR', d):
                e.deleteContent()
            self.assertEqual(sorted(os.listdir(d)), ['other.cfg'])
        finally:
            for name in os.listdir(d):
                os.unlink(os.path.join(d, name))
            os.rmdir(d)


class WriteContentTest(unittest.TestCase):

    def test_str_is_written_as_utf8(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'cfg.xml')
            BE.BaseEndpoint._writeContent(p, 'línea <a/>\n')
            with open(p, 'rb') as f:
                self.assertEqual(f.read(), 'línea <a/>\n'.encode('utf-8'))

    def test_bytes_are_written_unchanged_and_file_replaced(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'cfg.bin')
            with open(p, 'w') as f:
                f.write('old content that is longer')
            BE.BaseEndpoint._writeContent(p, b'\x00\xffnew')
            with open(p, 'rb') as f:
                self.assertEqual(f.read(), b'\x00\xffnew')


class TokenTest(unittest.TestCase):

    def test_token_is_40_hex_from_csprng(self):
        tokens = set(BE.generateAuthToken() for _ in range(50))
        self.assertEqual(len(tokens), 50)
        for t in tokens:
            self.assertRegex(t, r'^[0-9a-f]{40}$')

    def test_prepare_var_list_stores_token(self):
        conn = FakeConn([(r'SELECT id FROM endpoint', [(7,)])])
        e, _ = endpoint(dbconn=conn)
        e._model = 'M1'
        v = e._prepareVarList()
        self.assertRegex(e._authtoken_sha1, r'^[0-9a-f]{40}$')
        self.assertTrue(v['phonesrv'].endswith('/Test/' + e._authtoken_sha1))
        updates = [p for s, p in conn.cur.executed if s.startswith('UPDATE endpoint SET authtoken_sha1')]
        self.assertEqual(updates, [(e._authtoken_sha1, 7)])
        self.assertEqual(conn.commits, 1)


class RebootTest(unittest.TestCase):

    def test_event_map_matches_tlaniapbx(self):
        expected = {
            'aastra-check-cfg': 'check-sync',
            'grandstream-check-cfg': 'check-sync',
            'reboot-snom': 'reboot',
            'cisco-check-cfg': 'check-sync',
            'polycom-check-cfg': 'check-sync',
            'reboot-yealink': 'check-sync;reboot=true',
        }
        for notify, event in expected.items():
            e, ami = endpoint([Account('pjsip', '1001', True)])
            self.assertTrue(e._amireboot(notify))
            self.assertEqual(ami.actions, [('PJSIPNotify', [('Endpoint', '1001')], {'Event': event})])

    def test_legacy_sip_account_is_notified_as_pjsip(self):
        e, ami = endpoint([Account('iax2', '3000', True), Account('sip', '1002', True)])
        e._amireboot('reboot-snom')
        self.assertEqual(ami.actions[0][1], [('Endpoint', '1002')])
        self.assertEqual(ami.commands, [])

    def test_unregistered_phone_is_notified_by_uri(self):
        e, ami = endpoint([Account('pjsip', '1001', False)])
        e._amireboot('polycom-check-cfg')
        self.assertEqual(ami.actions[0][1], [('URI', 'sip:10.0.0.50')])

    def test_unknown_notify_sends_nothing(self):
        e, ami = endpoint([Account('pjsip', '1001', True)])
        self.assertFalse(e._amireboot('digium-check-cfg'))
        self.assertEqual(ami.actions, [])

    def test_refused_notify_returns_false(self):
        e, ami = endpoint([Account('pjsip', '1001', True)], ami_ok=False)
        self.assertFalse(e._amireboot('reboot-yealink'))

    def test_ami_failure_does_not_raise(self):
        class Broken(object):
            def get(self):
                raise tlania.ami.AMIError('connection refused')
        e, _ = endpoint([Account('pjsip', '1001', True)])
        e._amipool = Broken()
        self.assertFalse(e._amireboot('reboot-yealink'))

    def test_has_registered_extension_counts_pjsip(self):
        e, _ = endpoint([Account('pjsip', '1001', True)])
        self.assertTrue(e._hasRegisteredExtension())
        e, _ = endpoint([Account('pjsip', '1001', False)])
        self.assertFalse(e._hasRegisteredExtension())


class UnregisterTest(unittest.TestCase):

    def test_pjsip_is_left_alone_and_iax2_unregistered(self):
        e, ami = endpoint([Account('pjsip', '1001', True), Account('sip', '1002', True),
                           Account('iax2', '3000', True), Account('iax2', '3001', False)])
        e._unregister()
        self.assertEqual(ami.commands, ['iax2 unregister 3000'])
        self.assertFalse(any('sip' in c and 'iax2' not in c for c in ami.commands))


class DoAuthPostTest(unittest.TestCase):

    def test_post_sends_encoded_body(self):
        got = {}

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers['Content-Length'])
                got['body'] = self.rfile.read(n)
                got['path'] = self.path
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(('127.0.0.1', 0), H)
        t = threading.Thread(target=srv.handle_request, daemon=True)
        t.start()
        e, _ = endpoint()
        e._ip = '127.0.0.1:%d' % srv.server_port
        e._http_username, e._http_password = 'admin', 'admin'
        self.assertTrue(e._doAuthPost('/cgi-bin/x', {'a': '1', 'b': 'c d'}))
        t.join(5)
        srv.server_close()
        self.assertEqual(got['path'], '/cgi-bin/x')
        self.assertEqual(got['body'], b'a=1&b=c+d')

    def test_connection_error_returns_false(self):
        e, _ = endpoint()
        e._ip = '127.0.0.1:1'
        self.assertFalse(e._doAuthGet('/'))


class ExtensionTest(unittest.TestCase):

    def rules(self, devtech, settings_table=None, port=None):
        r = [(r'FROM asterisk.devices', [(devtech, 'Phone 1')]),
             (r"FROM asterisk\.(sip|iax) WHERE", [('secret', 'pw'), ('account', 'acct')])]
        if settings_table:
            r.append((r'FROM asterisk.' + settings_table, [(port,)] if port else []))
        r.append((r'endpoint_account_properties', []))
        return r

    def test_sip_row_of_pjsip_device_uses_pjsip_port(self):
        ext = tlania.Extension(FakeConn(self.rules('pjsip', 'pjsipsettings', '5070')), 'sip', '1001')
        self.assertEqual(ext.tech, 'pjsip')
        self.assertEqual(ext.secret, 'pw')
        self.assertEqual(ext.server_port, '5070')

    def test_pjsip_port_default_5060(self):
        ext = tlania.Extension(FakeConn(self.rules('pjsip', 'pjsipsettings')), 'pjsip', '1001')
        self.assertEqual(ext.server_port, '5060')

    def test_iax2_port_is_not_a_stale_row(self):
        ext = tlania.Extension(FakeConn(self.rules('iax2', 'iaxsettings')), 'iax2', '3000')
        self.assertEqual(ext.server_port, '4569')
        ext = tlania.Extension(FakeConn(self.rules('iax2', 'iaxsettings', '4570')), 'iax2', '3000')
        self.assertEqual(ext.server_port, '4570')

    def test_unknown_extension(self):
        conn = FakeConn([(r'endpoint_account_properties', [])])
        ext = tlania.Extension(conn, 'pjsip', '9999')
        self.assertIsNone(ext.tech)


class ConfigExceptionTest(unittest.TestCase):

    def test_message_in_str_and_msg(self):
        e = tlania.ConfigException('boom')
        self.assertEqual(e.msg, 'boom')
        self.assertEqual(str(e), 'boom')


class ThreadConnectionPoolTest(unittest.TestCase):

    def test_one_connection_per_thread(self):
        made = []

        class C(object):
            closed = False

            def close(self):
                self.closed = True

        def connect():
            c = C()
            made.append(c)
            return c

        pool = tlania.ThreadConnectionPool(connect)
        main = pool.get()
        self.assertIs(pool.get(), main)
        other = []
        t = threading.Thread(target=lambda: other.append(pool.get()))
        t.start()
        t.join()
        self.assertIsNot(other[0], main)
        pool.close()
        self.assertTrue(all(c.closed for c in made))
        self.assertEqual(len(made), 2)


class ReadSettingTest(unittest.TestCase):
    '''Una tabla {tech}settings ausente recurre al puerto predeterminado del canal'''

    def test_missing_table_uses_default(self):
        class Cursor(object):
            def execute(self, sql, params=None):
                raise Exception("(1146, \"Table 'asterisk.pjsipsettings' doesn't exist\")")

            def fetchone(self):
                return None
        Extension = sys.modules['tlania.Extension'].Extension
        self.assertEqual(Extension._readSetting(Cursor(), 'pjsipsettings', '5060'), '5060')


if __name__ == '__main__':
    unittest.main()
