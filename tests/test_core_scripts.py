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

'''Pruebas de setup/usr/bin/tlania-endpointconfig y
setup/usr/share/tlania/privileged/detect_endpoints (cargados como módulos).

Run: python3 -m unittest discover -s tests -p 'test_core_*.py'
'''
import sys
sys.dont_write_bytecode = True  # mantener el árbol de fuentes libre de __pycache__

import importlib.machinery
import importlib.util
import logging
import os
import socket
import stat
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_core_ami  # noqa: E402  (instala los stubs y la ruta de clases)
from tlania import ami  # noqa: E402


def setUpModule():
    logging.disable(logging.CRITICAL)


def tearDownModule():
    logging.disable(logging.NOTSET)

SETUP = os.environ.get('EC_SETUP_DIR', os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'setup', 'usr'))


def load_script(name, relpath):
    path = os.path.join(SETUP, relpath)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


endpointconfig = load_script('ec_endpointconfig', 'bin/tlania-endpointconfig')
detect = load_script('ec_detect_endpoints', 'share/tlania/privileged/detect_endpoints')


class Account(object):
    def __init__(self, tech, account):
        self.tech = tech
        self.account = account
        self.registered = False


class ScriptedAMI(object):
    def __init__(self, contacts_fail=False, iax_fail=False):
        self.contacts_fail = contacts_fail
        self.iax_fail = iax_fail
        self.calls = []

    def is_connected(self):
        return True

    def action_list(self, name, headers=None):
        self.calls.append(name)
        if self.contacts_fail:
            raise ami.AMIError('broken pipe')
        return (ami.Message([('Response', 'Success'), ('EventList', 'start')]),
                [ami.Message([('ObjectName', '1001/sip:1001@10.0.0.5:5060'), ('Endpoint', '1001'),
                              ('ViaAddr', '10.0.0.5'), ('Status', 'Avail')]),
                 ami.Message([('ObjectName', '1002/sip:1002@10.0.0.6:5060'), ('Endpoint', '1002'),
                              ('ViaAddr', '10.0.0.6'), ('Status', 'Avail')])])

    def command(self, cmd):
        self.calls.append(cmd)
        if self.iax_fail:
            raise ami.AMIError("AMI command 'iax2 show peers' failed: No such command")
        return ['Name/Username    Host                 Mask             Port          Status',
                '3000             10.0.0.7        (D)  255.255.255.255  4569          OK (5 ms)']


class Pool(object):
    def __init__(self, obj):
        self.obj = obj

    def get(self):
        if isinstance(self.obj, Exception):
            raise self.obj
        return self.obj

    def put(self, o):
        pass


def endpoint_list():
    return {
        '10.0.0.5': {'accounts': [Account('pjsip', '1001'), Account('iax2', '1001')]},
        '10.0.0.6': {'accounts': [Account('sip', '1002')]},
        '10.0.0.7': {'accounts': [Account('iax2', '3000')]},
    }


class QueryRegisteredAccountsTest(unittest.TestCase):

    def test_pjsip_contacts_and_iax2(self):
        el = endpoint_list()
        a = ScriptedAMI()
        endpointconfig.queryRegisteredAccounts(Pool(a), el)
        self.assertEqual(a.calls, ['PJSIPShowContacts', 'iax2 show peers'])
        self.assertTrue(el['10.0.0.5']['accounts'][0].registered)
        self.assertFalse(el['10.0.0.5']['accounts'][1].registered)
        # fila 'sip' heredada comparada con el endpoint PJSIP del mismo nombre
        self.assertTrue(el['10.0.0.6']['accounts'][0].registered)
        self.assertTrue(el['10.0.0.7']['accounts'][0].registered)

    def test_no_chan_sip_command(self):
        a = ScriptedAMI()
        endpointconfig.queryRegisteredAccounts(Pool(a), endpoint_list())
        self.assertFalse(any('sip show' in c for c in a.calls))

    def test_one_failing_query_does_not_abort(self):
        el = endpoint_list()
        endpointconfig.queryRegisteredAccounts(Pool(ScriptedAMI(contacts_fail=True)), el)
        self.assertFalse(el['10.0.0.5']['accounts'][0].registered)
        self.assertTrue(el['10.0.0.7']['accounts'][0].registered)

        el = endpoint_list()
        endpointconfig.queryRegisteredAccounts(Pool(ScriptedAMI(iax_fail=True)), el)
        self.assertTrue(el['10.0.0.5']['accounts'][0].registered)
        self.assertFalse(el['10.0.0.7']['accounts'][0].registered)

    def test_ami_unreachable_does_not_abort(self):
        el = endpoint_list()
        endpointconfig.queryRegisteredAccounts(Pool(ConnectionRefusedError(111, 'refused')), el)
        self.assertFalse(any(a.registered for v in el.values() for a in v['accounts']))


class CredentialsTest(unittest.TestCase):

    def test_amportal_conf(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'amportal.conf')
            with open(p, 'w') as f:
                f.write('# comment\nAMPDBHOST=localhost\nAMPDBUSER=asteriskuser \nAMPDBPASS = s3cr3t\n')
            self.assertEqual(endpointconfig.getDatabaseCredentials(p), ['asteriskuser', 's3cr3t'])
            self.assertEqual(detect.get_database_credentials(p), ['asteriskuser', 's3cr3t'])


class SpawnEndpointTest(unittest.TestCase):

    def test_exception_in_one_endpoint_returns_false(self):
        class E(object):
            def updateLocalConfig(self):
                raise RuntimeError('boom')

            def getIP(self):
                return '10.0.0.5'
        info = {'manufacturer': 'X', 'ip': '10.0.0.5', 'id': 1, 'endpoint': E()}
        self.assertFalse(endpointconfig.spawnEndpoint(info))


class DetectEndpointsTest(unittest.TestCase):

    def setUp(self):
        detect.cancelprobe.clear()
        detect.clients.clear()
        del detect.endpointChangeLog[:]

    def test_netmask_validation(self):
        self.assertTrue(detect.valid_netmask('192.168.1.0/24'))
        for bad in ('192.168.1.0', '192.168.1.0/24; rm -rf /', '300.1.1.1/24',
                    '192.168.1.0/33', '-oX/24', '192.168.1.0/24 -iL /etc/shadow'):
            self.assertFalse(detect.valid_netmask(bad), bad)

    def test_format_change(self):
        self.assertEqual(detect.format_change(('insert', 12)), b'insert 12\n')
        self.assertEqual(detect.format_change((b'delete', 3)), b'delete 3\n')

    def test_socket_dir_is_private_and_unpredictable(self):
        group = None
        try:
            import grp
            group = grp.getgrgid(os.getgid()).gr_name
        except (ImportError, KeyError):
            pass
        with tempfile.TemporaryDirectory() as base:
            d1, p1, gid = detect.create_socket_dir(base, group)
            d2, p2, _ = detect.create_socket_dir(base, group)
            self.assertNotEqual(d1, d2)
            self.assertEqual(os.path.dirname(p1), d1)
            mode = stat.S_IMODE(os.stat(d1).st_mode)
            self.assertEqual(mode, 0o710 if gid is not None else 0o700)
            srv = detect.bind_socket(p1, gid)
            self.assertEqual(stat.S_IMODE(os.stat(p1).st_mode),
                             0o660 if gid is not None else 0o600)
            srv.close()
            detect.remove_socket_dir(d1, p1)
            detect.remove_socket_dir(d2, p2)
            self.assertEqual(os.listdir(base), [])

    def test_socket_dir_without_group_stays_0700(self):
        with tempfile.TemporaryDirectory() as base:
            d, p, gid = detect.create_socket_dir(base, 'no-such-group-xyz')
            self.assertIsNone(gid)
            self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700)
            os.rmdir(d)

    def read_lines(self, sock, until=b'quit\n'):
        data = b''
        sock.settimeout(5)
        while not data.endswith(until):
            chunk = sock.recv(1024)
            if not chunk:
                break
            data += chunk
        return data

    def test_client_gets_backlog_changes_and_quit_at_end(self):
        detect.broadcast_change(('insert', 1))
        detect.broadcast_change(('insert', 1))      # los duplicados no se repiten
        running = {'n': 1}
        server_side, client_side = socket.socketpair()
        t = threading.Thread(target=detect.process_client,
                             args=(server_side, lambda: running['n']))
        t.start()
        client_side.settimeout(5)
        self.assertEqual(client_side.recv(1024), b'insert 1\n')
        # esperar hasta que esté registrado, luego difundir un cambio en vivo
        for _ in range(100):
            if detect.clients:
                break
            threading.Event().wait(0.01)
        detect.broadcast_change(('update', 2))
        running['n'] = 0
        data = self.read_lines(client_side)
        t.join(5)
        self.assertEqual(data, b'update 2\nquit\n')
        self.assertFalse(detect.cancelprobe.is_set())
        self.assertEqual(detect.clients, set())
        client_side.close()

    def test_client_quit_cancels_probe(self):
        server_side, client_side = socket.socketpair()
        t = threading.Thread(target=detect.process_client, args=(server_side, lambda: 1))
        t.start()
        client_side.sendall(b'quit\n')
        data = self.read_lines(client_side)
        t.join(5)
        self.assertEqual(data, b'quit\n')
        self.assertTrue(detect.cancelprobe.is_set())
        client_side.close()

    def test_nmap_argv_unchanged(self):
        import inspect
        src = inspect.getsource(detect.list_mac_ips)
        self.assertIn("['/usr/bin/nmap', '-T4', '-sP', '-n', netmask]", src)


if __name__ == '__main__':
    unittest.main()
