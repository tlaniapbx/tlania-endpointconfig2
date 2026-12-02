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

'''Pruebas de tlania.telnetclient (el reemplazo de telnetlib) y de los flujos telnet de los
fabricantes que lo usan.

Ejecutar: python3 -m unittest discover -s tests -p 'test_vendor_*.py'
Un servidor telnet falso en 127.0.0.1 hace el papel del teléfono; no se usa red.
'''
import sys
sys.dont_write_bytecode = True  # mantener el árbol de fuentes libre de __pycache__

import os
import socket
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_vendor_modules import install_stubs, make_endpoint, make_account  # noqa: E402

install_stubs()
from tlania import telnetclient  # noqa: E402
from tlania.telnetclient import TelnetClient, IAC, DO, DONT, WILL, WONT, SB, SE  # noqa: E402


class FakeTelnetServer(object):
    '''Servidor de una conexión que ejecuta script(conn, server) en un hilo.

    Todo lo que envía el cliente se acumula en self.received (bytes).
    '''

    def __init__(self, script):
        self.script = script
        self.received = b''
        self.error = None
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(('127.0.0.1', 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        try:
            conn, addr = self.listener.accept()
            conn.settimeout(5)
            try:
                self.script(conn, self)
            finally:
                conn.close()
        except Exception as e:  # informado por la prueba mediante self.error
            self.error = e
        finally:
            self.listener.close()

    def recv_until(self, conn, needle):
        while needle not in self.received:
            data = conn.recv(4096)
            if not data:
                break
            self.received += data
        return self.received

    def join(self):
        self.thread.join(5)


class TelnetClientTest(unittest.TestCase):
    def test_refuses_negotiation_and_strips_commands(self):
        def script(conn, server):
            conn.sendall(bytes((IAC, DO, 1, IAC, WILL, 3)) + b'Welc' +
                         bytes((IAC, SB, 24, 1, IAC, SE)) + b'ome\r\nPass' +
                         bytes((IAC,)))
            time.sleep(0.05)  # dividir un escape IAC IAC en dos segmentos
            conn.sendall(bytes((IAC,)) + b'word :')
            server.recv_until(conn, b'secret\r\n')

        server = FakeTelnetServer(script)
        t = TelnetClient()
        t.open('127.0.0.1', server.port, timeout=5)
        text = t.read_until('word :', 5)
        self.assertEqual(text, 'Welcome\r\nPass\xffword :')
        t.write('secret\r\n')
        server.join()
        t.close()
        self.assertIsNone(server.error)
        self.assertIn(bytes((IAC, WONT, 1)), server.received)
        self.assertIn(bytes((IAC, DONT, 3)), server.received)
        self.assertTrue(server.received.endswith(b'secret\r\n'))

    def test_expect_returns_index_match_and_text(self):
        def script(conn, server):
            conn.sendall(b'Grandstream GXP2160 Password:')
            server.recv_until(conn, b'x')

        server = FakeTelnetServer(script)
        t = TelnetClient('127.0.0.1', server.port, timeout=5)
        idx, m, text = t.expect([r'Login:', r'Grandstream (\S+)\s'], 5)
        self.assertEqual(idx, 1)
        self.assertEqual(m.group(1), 'GXP2160')
        self.assertEqual(text, 'Grandstream GXP2160 ')
        self.assertEqual(t.read_until(b'Password:', 5), 'Password:')
        t.write(b'x')
        server.join()
        t.close()

    def test_timeout_returns_what_was_read(self):
        def script(conn, server):
            conn.sendall(b'partial')
            server.recv_until(conn, b'done')

        server = FakeTelnetServer(script)
        t = TelnetClient('127.0.0.1', server.port, timeout=5)
        start = time.monotonic()
        self.assertEqual(t.expect([r'never'], 0.3), (-1, None, 'partial'))
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(t.read_until('never', 0.2), '')
        t.write('done')
        server.join()
        t.close()

    def test_write_escapes_iac(self):
        def script(conn, server):
            server.recv_until(conn, b'end')

        server = FakeTelnetServer(script)
        t = TelnetClient('127.0.0.1', server.port, timeout=5)
        t.write(b'a\xffb end')
        server.join()
        t.close()
        self.assertEqual(server.received, b'a\xff\xffb end')

    def test_eof_raises_connection_error(self):
        def script(conn, server):
            pass  # cerrar de inmediato

        server = FakeTelnetServer(script)
        t = TelnetClient('127.0.0.1', server.port, timeout=5)
        server.join()
        with self.assertRaises(ConnectionError):
            t.expect([r'Password:'], 2)
        self.assertTrue(issubclass(ConnectionError, socket.error))
        t.close()

    def test_eof_after_data_returns_data(self):
        def script(conn, server):
            conn.sendall(b'Rebooting now')

        server = FakeTelnetServer(script)
        t = TelnetClient('127.0.0.1', server.port, timeout=5)
        server.join()
        self.assertEqual(t.read_all(), 'Rebooting now')
        t.close()

    def test_connect_refused_raises_socket_error(self):
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(socket.error):
            TelnetClient().open('127.0.0.1', port, timeout=2)


def redirecting_client(port):
    '''Clase TelnetClient cuyo open() va al puerto del servidor falso.'''
    class Redirect(TelnetClient):
        def open(self, host, port_=telnetclient.DEFAULT_PORT, timeout=telnetclient.DEFAULT_TIMEOUT):
            TelnetClient.open(self, '127.0.0.1', port, timeout)
    return Redirect


class VendorTelnetFlowTest(unittest.TestCase):
    def _run_with_server(self, vendor_module, script):
        from unittest import mock
        server = FakeTelnetServer(script)
        patcher = mock.patch.object(vendor_module, 'TelnetClient', redirecting_client(server.port))
        patcher.start()
        self.addCleanup(patcher.stop)
        return server

    def test_cisco_reboot_uses_configured_telnet_password(self):
        import tlania.vendor.Cisco as Cisco

        def script(conn, server):
            conn.sendall(b'Password :')
            server.recv_until(conn, b'\r\n')
            conn.sendall(b'SIP Phone> ')
            server.recv_until(conn, b'reset\r\n')

        server = self._run_with_server(Cisco, script)
        ep = make_endpoint('Cisco', accounts=[make_account(200)],
                           params={'telnet_password': 'n0tcisco'})
        self.assertTrue(ep._rebootbytelnet())
        server.join()
        self.assertIsNone(server.error)
        self.assertEqual(server.received, b'n0tcisco\r\nreset\r\n')

    def test_cisco_probe_falls_back_to_factory_password(self):
        import tlania.vendor.Cisco as Cisco

        def script(conn, server):
            conn.sendall(b'Password :')
            server.recv_until(conn, b'\r\n')
            conn.sendall(b'SIP Phone> ')
            server.recv_until(conn, b'show config\r\n')
            conn.sendall(b'Cisco IP Phone CP-7960 ...\r\nSIP Phone> ')
            server.recv_until(conn, b'exit\r\n')

        server = self._run_with_server(Cisco, script)
        ep = make_endpoint('Cisco')
        self.assertEqual(ep._probeModelTelnet(), '7960')
        server.join()
        self.assertTrue(server.received.startswith(b'cisco\r\n'))

    def test_atcom_at530_transfer_sends_tftp_download(self):
        import tlania.vendor.Atcom as Atcom

        def script(conn, server):
            conn.sendall(b'Login:')
            server.recv_until(conn, b'pw\r\n')
            conn.sendall(b'AT530# ')
            server.recv_until(conn, b'.cfg\r\n')
            conn.sendall(b'ok\r\nAT530# ')
            server.recv_until(conn, b'save\r\n')
            conn.sendall(b'AT530# ')
            server.recv_until(conn, b'reload\r\n')
            conn.sendall(b'reload')

        server = self._run_with_server(Atcom, script)
        ep = make_endpoint('Atcom', model='AT530', accounts=[make_account(201)],
                           params={'telnet_username': 'admin', 'telnet_password': 'pw'})
        self.assertTrue(ep._transferConfig2Phone('atc001122aabbcc.cfg'))
        server.join()
        self.assertIn(b'download tftp -ip 192.0.2.1 -file atc001122aabbcc.cfg\r\n', server.received)


if __name__ == '__main__':
    unittest.main()
