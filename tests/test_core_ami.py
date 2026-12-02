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

'''Pruebas del cliente AMI del repositorio (endpoint-classes/class/tlania/ami.py).

Ejecutar: python3 -m unittest discover -s tests -p 'test_core_*.py'
Un servidor AMI falso en 127.0.0.1 responde las acciones; no se necesita Asterisk.
'''
import sys
sys.dont_write_bytecode = True  # mantener el árbol de fuentes libre de __pycache__

import os
import re
import socket
import sys
import tempfile
import threading
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CLASS_DIR = os.environ.get('EC_CLASS_DIR', os.path.join(
    HERE, '..', 'setup', 'usr', 'share', 'tlania', 'endpoint-classes', 'class'))


def install_stubs():
    '''Sustitutos de los paquetes de EL10 que faltan en el equipo de pruebas.'''
    for name in ('tempita', 'MySQLdb', 'daemon'):
        try:
            __import__(name)
            continue
        except ImportError:
            pass
        mod = types.ModuleType(name)
        if name == 'MySQLdb':
            class Error(Exception):
                pass
            mod.Error = Error
            mod.connect = lambda **kw: None
        elif name == 'tempita':
            class Template(object):
                @staticmethod
                def from_filename(path):
                    raise IOError(path)
            mod.Template = Template
        elif name == 'daemon':
            class DaemonContext(object):
                def open(self):
                    pass
            mod.DaemonContext = DaemonContext
        sys.modules[name] = mod
    if CLASS_DIR not in sys.path:
        sys.path.insert(0, os.path.abspath(CLASS_DIR))
    # tlania.BaseEndpoint lee la capa de plataforma al importarse
    import platform_sandbox
    platform_sandbox.install()


install_stubs()
from tlania import ami  # noqa: E402


class FakeAMIServer(object):
    '''Servidor AMI de una conexión, dirigido por un manejador handler(action_dict) -> str.'''

    def __init__(self, handler, banner='Asterisk Call Manager/11.0.0\r\n'):
        self.handler = handler
        self.banner = banner
        self.received = []
        self.raw = b''
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        conn, _ = self.srv.accept()
        conn.sendall(self.banner.encode())
        buf = b''
        try:
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                self.raw += chunk
                buf += chunk
                while b'\r\n\r\n' in buf:
                    block, buf = buf.split(b'\r\n\r\n', 1)
                    action = {}
                    for line in block.decode().split('\r\n'):
                        k, v = line.split(': ', 1)
                        action.setdefault(k, v)
                    self.received.append(action)
                    out = self.handler(action)
                    if out:
                        conn.sendall(out.encode())
                    if action.get('Action') == 'Logoff':
                        return
        finally:
            conn.close()
            self.srv.close()


def standard_handler(extra):
    def handler(a):
        aid = a.get('ActionID', '')
        if a['Action'] == 'Login':
            ok = a.get('Secret') == 'good'
            return ('Response: %s\r\nActionID: %s\r\nMessage: %s\r\n\r\n' %
                    ('Success' if ok else 'Error', aid,
                     'Authentication accepted' if ok else 'Authentication failed'))
        if a['Action'] == 'Logoff':
            return 'Response: Goodbye\r\nActionID: %s\r\n\r\n' % aid
        return extra(a, aid)
    return handler


def make_client(handler):
    srv = FakeAMIServer(handler)
    c = ami.AMIClient('127.0.0.1', srv.port, timeout=5)
    c.connect()
    return srv, c


class AMIClientTest(unittest.TestCase):

    def test_login_success_and_events_off(self):
        srv, c = make_client(standard_handler(lambda a, aid: None))
        c.login('admin', 'good')
        login = srv.received[0]
        self.assertEqual(login['Username'], 'admin')
        self.assertEqual(login['Events'], 'off')
        c.logoff()
        self.assertFalse(c.is_connected())

    def test_login_failure_raises(self):
        srv, c = make_client(standard_handler(lambda a, aid: None))
        with self.assertRaises(ami.AMIError):
            c.login('admin', 'bad')
        c.close()

    def test_bad_banner_raises(self):
        srv = FakeAMIServer(lambda a: None, banner='HTTP/1.1 400 Bad\r\n')
        c = ami.AMIClient('127.0.0.1', srv.port, timeout=5)
        with self.assertRaises(ami.AMIError):
            c.connect()

    def test_command_output_headers(self):
        # Forma de Asterisk >= 14 (22/24): una cabecera Output por línea
        def extra(a, aid):
            return ('Response: Success\r\nActionID: %s\r\nMessage: Command output follows\r\n'
                    'Output: Name/ID  Host\r\nOutput: 2002   127.0.0.1  (D)  255.255.255.255  40001    OK (1 ms)\r\n\r\n' % aid)
        srv, c = make_client(standard_handler(extra))
        lines = c.command('iax2 show peers')
        self.assertEqual(lines[1], '2002   127.0.0.1  (D)  255.255.255.255  40001    OK (1 ms)')
        self.assertEqual(srv.received[-1]['Command'], 'iax2 show peers')
        # ortografía de py-Asterisk conservada para las clases de fabricante
        self.assertEqual(c.Command('iax2 show peers'), lines)
        c.close()

    def test_command_legacy_follows(self):
        def extra(a, aid):
            return ('Response: Follows\r\nPrivilege: Command\r\nActionID: %s\r\n'
                    'Version: 1.2 raw line\r\n\r\n  second raw line\r\n--END COMMAND--\r\n\r\n' % aid)
        srv, c = make_client(standard_handler(extra))
        lines = c.command('core show version')
        self.assertIn('Version: 1.2 raw line', lines)
        self.assertIn('  second raw line', lines)
        c.close()

    def test_command_error_raises(self):
        def extra(a, aid):
            return 'Response: Error\r\nActionID: %s\r\nMessage: Command not found\r\n\r\n' % aid
        srv, c = make_client(standard_handler(extra))
        with self.assertRaises(ami.AMIError):
            c.command('sip show peers')
        c.close()

    def test_unrelated_messages_are_skipped(self):
        def extra(a, aid):
            return ('Event: FullyBooted\r\nStatus: Fully Booted\r\n\r\n'
                    'Response: Success\r\nActionID: other\r\n\r\n'
                    'Response: Success\r\nActionID: %s\r\nPing: Pong\r\n\r\n' % aid)
        srv, c = make_client(standard_handler(extra))
        r = c.action('Ping')
        self.assertEqual(r['Ping'], 'Pong')
        c.close()

    def test_event_list_until_complete(self):
        def extra(a, aid):
            return ('Response: Success\r\nActionID: %(a)s\r\nEventList: start\r\nMessage: follows\r\n\r\n'
                    'Event: ContactList\r\nActionID: %(a)s\r\nObjectName: 1001/sip:1001@10.0.0.5:5060\r\n\r\n'
                    'Event: ContactList\r\nActionID: %(a)s\r\nObjectName: 1002/sip:1002@10.0.0.6:5060\r\n\r\n'
                    'Event: ContactListComplete\r\nActionID: %(a)s\r\nEventList: Complete\r\nListItems: 2\r\n\r\n'
                    % {'a': aid})
        srv, c = make_client(standard_handler(extra))
        r, events = c.action_list('PJSIPShowContacts')
        self.assertTrue(r.is_success())
        self.assertEqual([e['ObjectName'].split('/')[0] for e in events], ['1001', '1002'])
        c.close()

    def test_variables_are_sent_as_variable_headers(self):
        srv, c = make_client(standard_handler(
            lambda a, aid: 'Response: Success\r\nActionID: %s\r\n\r\n' % aid))
        c.action('PJSIPNotify', [('Endpoint', '1001')], {'Event': 'check-sync;reboot=true'})
        self.assertIn(b'Variable: Event=check-sync;reboot=true\r\n', srv.raw)
        c.close()


class HeaderInjectionTest(unittest.TestCase):

    def test_crlf_in_value_rejected(self):
        for bad in ('1001\r\nAction: Originate', '1001\nX', '1001\rX'):
            with self.assertRaises(ValueError):
                ami.build_action('PJSIPNotify', [('Endpoint', bad)])

    def test_crlf_in_variable_rejected(self):
        with self.assertRaises(ValueError):
            ami.build_action('PJSIPNotify', None, {'Event': 'reboot\r\nAction: Logoff'})

    def test_bad_header_name_rejected(self):
        for bad in ('Bad: Name', 'Bad\nName', ''):
            with self.assertRaises(ValueError):
                ami.build_action('Ping', [(bad, 'x')])

    def test_nul_rejected_in_name_value_and_variable(self):
        with self.assertRaises(ValueError):
            ami.build_action('PJSIPNotify', [('Endpoint', '1001\x00Action: Originate')])
        with self.assertRaises(ValueError):
            ami.build_action('Ping', [('Bad\x00Name', 'x')])
        with self.assertRaises(ValueError):
            ami.build_action('PJSIPNotify', None, {'Event': 'reboot\x00'})

    def test_ordinary_values_still_accepted(self):
        data = ami.build_action('PJSIPNotify', [('Endpoint', '1001')], {'Event': 'check-sync;reboot=true'})
        self.assertIn(b'Endpoint: 1001\r\n', data)

    def test_command_with_crlf_never_reaches_the_socket(self):
        srv, c = make_client(standard_handler(
            lambda a, aid: 'Response: Success\r\nActionID: %s\r\n\r\n' % aid))
        with self.assertRaises(ValueError):
            c.command('core show version\r\nAction: Originate')
        self.assertNotIn(b'Originate', srv.raw)
        c.close()


class PJSIPParsingTest(unittest.TestCase):

    def ev(self, **kw):
        return ami.Message(list(kw.items()))

    def test_contacts_endpoint_and_via_addr(self):
        events = [
            self.ev(ObjectName='1001/sip:1001@192.168.1.5:5060', Endpoint='1001',
                    ViaAddr='192.168.1.5', Uri='sip:1001@192.168.1.5:5060', Status='Avail'),
            # Sin Endpoint/ViaAddr: AOR de ObjectName, IP de la Uri
            self.ev(ObjectName='1002/sip:1002@192.168.1.6:5062;ob',
                    Uri='sip:1002@192.168.1.6:5062;ob', Status='NonQual'),
            # Los contactos inalcanzables no son teléfonos registrados
            self.ev(ObjectName='1003/sip:1003@192.168.1.7', Endpoint='1003',
                    Uri='sip:1003@192.168.1.7', Status='Unavail'),
        ]
        self.assertEqual(ami.parse_pjsip_contacts(events),
                         [('1001', '192.168.1.5'), ('1002', '192.168.1.6')])

    def test_endpoints_fallback(self):
        events = [
            self.ev(ObjectName='1001', DeviceState='Not in use',
                    Contacts='1001/sip:1001@10.1.1.2:5060,'),
            self.ev(ObjectName='1002', DeviceState='Unavailable', Contacts=''),
        ]
        self.assertEqual(ami.parse_pjsip_endpoints(events), [('1001', '10.1.1.2')])

    def test_registered_contacts_falls_back_to_endpoints(self):
        class FakeClient(object):
            def action_list(self, name, headers=None):
                if name == 'PJSIPShowContacts':
                    return ami.Message([('Response', 'Error'), ('Message', 'Invalid/unknown command')]), []
                return (ami.Message([('Response', 'Success'), ('EventList', 'start')]),
                        [ami.Message([('ObjectName', '2001'), ('DeviceState', 'Not in use'),
                                      ('Contacts', '2001/sip:2001@10.0.0.9:5060,')])])
        self.assertEqual(ami.pjsip_registered_contacts(FakeClient()), [('2001', '10.0.0.9')])

    def test_iax2_peers(self):
        lines = ['Name/Username    Host                 Mask             Port          Status',
                 '2002             127.0.0.1       (D)  255.255.255.255  40001         OK (1 ms)',
                 '2003             (Unspecified)   (D)  0.0.0.0          0             UNKNOWN',
                 '2 iax2 peers [1 online, 1 offline, 0 unmonitored]']
        self.assertEqual(ami.parse_iax2_peers(lines), [('2002', '127.0.0.1')])


class CredentialsTest(unittest.TestCase):

    def write(self, d, name, text):
        p = os.path.join(d, name)
        with open(p, 'w') as f:
            f.write(text)
        return p

    def test_admin_section_is_chosen_not_first_section(self):
        with tempfile.TemporaryDirectory() as d:
            mc = self.write(d, 'manager.conf',
                            '[general]\nenabled = yes\nport = 5039\nbindaddr = 127.0.0.1\n'
                            '#include manager_additional.conf\n\n'
                            '[otheruser]\nsecret = wrong\n\n'
                            '[admin](+)\nsecret = s3cret ; comment\nread = all\n')
            addr, cred = ami.get_admin_credentials(mc, os.path.join(d, 'missing.conf'))
        self.assertEqual(addr, ('127.0.0.1', 5039))
        self.assertEqual(cred, ('admin', 's3cret'))

    def test_tlania_conf_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            mc = self.write(d, 'manager.conf', '[general]\nport = 5038\n')
            ic = self.write(d, 'tlania.conf', 'mysqlrootpwd=x\namiadminpwd=fromconf\n')
            addr, cred = ami.get_admin_credentials(mc, ic)
        self.assertEqual(cred, ('admin', 'fromconf'))
        self.assertEqual(addr[1], 5038)


if __name__ == '__main__':
    unittest.main()
