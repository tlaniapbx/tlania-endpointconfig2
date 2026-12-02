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

'''Pruebas de las clases de fabricantes de teléfonos (endpoint-classes/class/tlania/vendor).

Ejecutar: python3 -m unittest discover -s tests -p 'test_vendor_*.py'
No se usa red, base de datos ni Asterisk: MySQLdb, el pool de AMI y las
interfaces HTTP de los teléfonos se reemplazan por simulaciones dentro del proceso. Los paquetes
faltantes de EL10 (tempita, MySQLdb, paramiko) se simulan para que los módulos aún puedan importarse
en un equipo de desarrollo.
'''
import sys
sys.dont_write_bytecode = True  # mantener el árbol de fuentes libre de __pycache__

import glob
import importlib
import os
import struct
import tempfile
import types
import unittest
import warnings
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
CLASS_DIR = os.path.abspath(os.environ.get('EC_CLASS_DIR', os.path.join(
    HERE, '..', 'setup', 'usr', 'share', 'tlania', 'endpoint-classes', 'class')))
VENDOR_DIR = os.path.join(CLASS_DIR, 'tlania', 'vendor')
TPL_DIR = os.path.abspath(os.path.join(CLASS_DIR, '..', 'tpl'))


def install_stubs():
    '''Sustitutos de los paquetes de EL10 que faltan en el equipo de pruebas.'''
    for name in ('tempita', 'MySQLdb', 'paramiko'):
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
        elif name == 'tempita':
            class Template(object):
                @staticmethod
                def from_filename(path, *args, **kwargs):
                    raise IOError(path)
            mod.Template = Template
        elif name == 'paramiko':
            class SSHException(Exception):
                pass
            class AuthenticationException(SSHException):
                pass
            mod.SSHException = SSHException
            mod.AuthenticationException = AuthenticationException
        sys.modules[name] = mod
    if CLASS_DIR not in sys.path:
        sys.path.insert(0, CLASS_DIR)
    # tlania.BaseEndpoint lee la capa de plataforma al importarse
    import platform_sandbox
    platform_sandbox.install()


def vendor_names():
    return sorted(os.path.splitext(os.path.basename(p))[0]
                  for p in glob.glob(os.path.join(VENDOR_DIR, '*.py'))
                  if not os.path.basename(p).startswith('_'))


def load_vendor(name):
    '''Importa un fabricante como lo hace tlania-endpointconfig.'''
    pkg = 'tlania.vendor.' + name
    return __import__(pkg, {}, {}, pkg.split('.')[:-1])


class FakeCursor(object):
    def __init__(self):
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def close(self):
        pass


class FakeConnection(object):
    def __init__(self):
        self.cursors = []

    def cursor(self):
        c = FakeCursor()
        self.cursors.append(c)
        return c

    def commit(self):
        pass

    def rollback(self):
        pass


class FakePool(object):
    '''Pool que devuelve un objeto falso; se usa tanto para el pool de BD como para el de AMI.'''
    def __init__(self, item=None):
        self.item = item if item is not None else FakeConnection()

    def get(self):
        return self.item

    def put(self, item):
        pass


def make_account(n, tech='pjsip', server_port='5060', registered=False):
    return types.SimpleNamespace(
        tech=tech, extension=str(n), account=str(n), secret='secret%d' % n,
        description='Ext %d' % n, registered=registered, server_port=server_port)


def make_endpoint(vendor, model=None, accounts=(), tftpdir=None, ip='192.0.2.10',
                  mac='00:11:22:AA:BB:CC', params=None):
    '''Construye un Endpoint de fabricante con pools falsos y los efectos secundarios de red deshabilitados.'''
    module = load_vendor(vendor)
    ep = module.Endpoint(FakePool(), FakePool(), '192.0.2.1', ip, mac)
    if model is not None:
        ep.setModel(model)
    p = {'max_sip_accounts': 6, 'max_iax2_accounts': 0, 'dhcp': 1}
    if params:
        p.update(params)
    ep.max_accounts = 6
    if not ep.setExtraParameters(p):
        raise AssertionError('setExtraParameters rejected %r' % (p,))
    ep.setAccountList(list(accounts))
    if tftpdir is not None:
        ep._tftpdir = tftpdir
    for method in ('_amireboot', '_unregister', '_setConfigured', '_doAuthPost', '_doAuthGet'):
        setattr(ep, method, mock.Mock(return_value=True))
    return ep


install_stubs()


class VendorImportTest(unittest.TestCase):
    def test_every_vendor_module_imports_without_syntax_warnings(self):
        names = vendor_names()
        self.assertIn('Polycom', names)
        self.assertGreaterEqual(len(names), 23)
        for name in names + ['_webclient']:
            with self.subTest(vendor=name):
                with warnings.catch_warnings():
                    warnings.simplefilter('error', SyntaxWarning)
                    path = os.path.join(VENDOR_DIR, name + '.py')
                    with open(path, encoding='utf-8') as f:
                        compile(f.read(), path, 'exec')
                    module = importlib.import_module('tlania.vendor.' + name)
                if not name.startswith('_'):
                    from tlania.BaseEndpoint import BaseEndpoint
                    self.assertTrue(issubclass(module.Endpoint, BaseEndpoint))

    def test_no_python2_or_removed_modules_are_referenced(self):
        banned = ('eventlet', 'urllib3', 'urllib2', 'telnetlib', 'requests',
                  'httplib', 'cookielib', 'asyncore', 'imp', 'distutils', 'cjson')
        for path in glob.glob(os.path.join(VENDOR_DIR, '*.py')):
            with open(path, encoding='utf-8') as f:
                source = f.read()
            for mod in banned:
                with self.subTest(file=os.path.basename(path), module=mod):
                    self.assertNotRegex(source, r'(?m)^\s*(import|from)\s+%s\b' % mod)
                    self.assertNotRegex(source, r'\b%s\.[A-Za-z_]' % mod)

    def test_vendor_loader_resolves_dashed_manufacturer(self):
        # tlania-endpointconfig quita '-' del nombre del fabricante
        module = load_vendor('LG-ERICSSON'.replace('-', ''))
        self.assertTrue(hasattr(module, 'Endpoint'))


class DigiumUnsupportedTest(unittest.TestCase):
    def test_digium_is_a_clear_per_endpoint_error(self):
        with tempfile.TemporaryDirectory() as tftp:
            ep = make_endpoint('Digium', accounts=[make_account(100)], tftpdir=tftp)
            Digium = load_vendor('Digium')
            with self.assertLogs(level='WARNING') as global_logs:
                self.assertTrue(Digium.Endpoint.updateGlobalConfig({}, FakePool(), [ep]))
            self.assertIn('Asterisk 22/24', '\n'.join(global_logs.output))
            with self.assertLogs(level='ERROR') as logs:
                self.assertFalse(ep.updateLocalConfig())
            self.assertIn('not supported', '\n'.join(logs.output))
            self.assertEqual(os.listdir(tftp), [])
            self.assertTrue(Digium.Endpoint.deleteGlobalContent({}, FakePool(), [ep]))

    def test_digium_class_no_longer_touches_chan_sip_or_dpma(self):
        with open(os.path.join(VENDOR_DIR, 'Digium.py'), encoding='utf-8') as f:
            source = f.read()
        # Sin escrituras de archivos ni comandos AMI (module reload chan_sip.so,
        # digium_phones reconfigure) en la clase
        for needle in ('open(', '.command(', '.action(', 'amipool.get'):
            self.assertNotIn(needle, source)


def grandstream_words_sum(blob):
    return sum(struct.unpack('>%dH' % (len(blob) // 2), blob)) & 0xFFFF


class GrandstreamEncodingTest(unittest.TestCase):
    def test_binary_config_checksum_and_layout(self):
        ep = make_endpoint('Grandstream', model='GXP2160', accounts=[make_account(101)])
        for vars in ({'P47': '192.0.2.1', 'P35': '101'},            # longitud de carga impar
                     {'P47': '192.0.2.1', 'P35': '1010'}):          # longitud de carga par
            blob = ep._encodeGrandstreamConfig(dict(vars))
            self.assertIsInstance(blob, bytes)
            self.assertEqual(len(blob) % 2, 0)
            self.assertEqual(grandstream_words_sum(blob), 0)
            length, checksum, mac = struct.unpack('>LH6s', blob[:12])
            self.assertEqual(mac, bytes.fromhex('001122aabbcc'))
            self.assertEqual(blob[12:16], b'\r\n\r\n')
            self.assertEqual(length * 2, len(blob))
            payload = blob[16:].rstrip(b'\x00')
            self.assertTrue(payload.endswith(b'&gnkey=0b82'))

    def test_update_local_config_writes_binary_file(self):
        with tempfile.TemporaryDirectory() as tftp:
            ep = make_endpoint('Grandstream', model='GXP2160',
                               accounts=[make_account(101), make_account(102, tech='sip')],
                               tftpdir=tftp, params={'http_password': 'admin'})
            ep._enableStaticProvisioning = mock.Mock(return_value=True)
            ep._rebootbyhttp = mock.Mock(return_value=True)
            self.assertTrue(ep.updateLocalConfig())
            with open(os.path.join(tftp, 'cfg001122aabbcc'), 'rb') as f:
                blob = f.read()
            self.assertEqual(grandstream_words_sum(blob), 0)
            self.assertIn(b'P35=101', blob)
            self.assertIn(b'P404=102', blob)
            self.assertIn(b'P34=secret101', blob)
            ep._rebootbyhttp.assert_called_once_with()
            ep._setConfigured.assert_called_once_with()


class TimezoneFormatTest(unittest.TestCase):
    def test_offsets_are_integers_as_on_python2(self):
        from tlania.BaseEndpoint import BaseEndpoint
        with mock.patch.object(BaseEndpoint, 'getTimezoneOffset', staticmethod(lambda: -18000)):
            self.assertEqual(make_endpoint('AudioCodes')._timeZone, '-05:00')
            self.assertEqual(make_endpoint('CiscoSPA')._timeZone, 'GMT-05:00')
            self.assertEqual(make_endpoint('Linksys')._timeZone, 'GMT-05:00')
            self.assertEqual(make_endpoint('Fanvil')._timeZone, -20)


class SipTechTest(unittest.TestCase):
    def test_pjsip_accounts_count_as_sip_for_atcom(self):
        ep = make_endpoint('Atcom', model='AT530', accounts=[make_account(103, tech='pjsip')])
        captured = {}
        ep._writeTemplate = lambda tpl, vars, path: captured.update(vars)
        ep._prepareVarList = lambda: {}
        ep._writeAtcom530Template('2.0001', 'atc001122aabbcc.cfg', 'Atcom_local_530_v2.tpl')
        self.assertEqual(captured['default_protocol'], 2)


class GrandstreamFailoverTest(unittest.TestCase):
    """Un teléfono movido desde otra PBX conservó esa PBX como su servidor SIP de respaldo
    (P2312/P2412): lo registraba a través del proxy saliente de Tlania, el
    registro adicional fallaba y fail2ban bloqueaba el teléfono (GXP1610 real)."""

    def test_failover_servers_cleared(self):
        with tempfile.TemporaryDirectory() as tftp:
            ep = make_endpoint('Grandstream', model='GXP1610', accounts=[make_account(7904)],
                               tftpdir=tftp, params={'http_password': 'admin', 'max_sip_accounts': 2})
            sent = {}
            def capture(vars):
                sent.update(vars)
                return True
            ep._enableStaticProvisioning = capture
            ep._rebootbyhttp = mock.Mock(return_value=True)
            self.assertTrue(ep.updateLocalConfig())
            with open(os.path.join(tftp, 'cfg001122aabbcc'), 'rb') as f:
                blob = f.read()
        for key in (b'P2312', b'P2412'):
            self.assertIn(b'&' + key + b'=&', blob.replace(b'\r\n\r\n', b'&'))
        self.assertIn(b'P35=7904', blob)


class GrandstreamJsonLoginTest(unittest.TestCase):
    """El firmware actual de GXP16xx (GXP1610 1.0.7.13, teléfono real) responde 403 a
    /cgi-bin/dologin y /cgi-bin/api.values.post sin un Referer del mismo sitio:
    la configuración fallaba con "HTTP Error 403: Forbidden"."""

    def test_gxp140x_json_sends_referer(self):
        import http.server, json as _json, threading, urllib.parse
        seen = []

        class Phone(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = urllib.parse.parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())
                seen.append((self.path, self.headers.get('Referer'), body))
                if not (self.headers.get('Referer') or '').startswith('http://%s/' % self.headers['Host']):
                    self.send_response(403); self.end_headers(); self.wfile.write(b'Forbidden'); return
                if self.path == '/cgi-bin/dologin':
                    ok = body.get('password') == ['s3cret']
                    out = {'response': 'success', 'body': {'sid': 'abc123'}} if ok else {'response': 'error', 'body': 'error'}
                else:
                    ok = body.get('sid') == ['abc123']
                    out = {'response': 'success', 'body': {'status': 'right' if ok else 'wrong'}}
                data = _json.dumps(out).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers(); self.wfile.write(data)

        srv = http.server.HTTPServer(('127.0.0.1', 0), Phone)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            ep = make_endpoint('Grandstream', model='GXP1610', ip='127.0.0.1:%d' % srv.server_port)
            ep._http_password = 's3cret'
            self.assertTrue(ep._enableStaticProvisioning_GXP140x({'P237': '192.0.2.1'}), seen)
        finally:
            srv.shutdown()
        self.assertEqual([x[0] for x in seen], ['/cgi-bin/dologin', '/cgi-bin/api.values.post'])
        self.assertEqual(seen[1][2].get('P237'), ['192.0.2.1'])


if __name__ == '__main__':
    unittest.main()
