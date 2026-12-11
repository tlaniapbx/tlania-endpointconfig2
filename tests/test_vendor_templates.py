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

'''Pruebas de renderizado de plantillas de las principales familias de teléfonos.

Ejecutar: python3 -m unittest discover -s tests -p 'test_vendor_*.py'
Cada prueba ejecuta updateGlobalConfig()/updateLocalConfig() del fabricante contra un
directorio TFTP temporal y verifica los bytes escritos. Requiere el
tempita real (python3-tempita); se omite cuando solo está disponible el stub de pruebas.
'''
import sys
sys.dont_write_bytecode = True  # mantener el árbol de fuentes libre de __pycache__

import os
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_vendor_modules import (install_stubs, make_endpoint, make_account,  # noqa: E402
    load_vendor, TPL_DIR)

install_stubs()
import tempita  # noqa: E402
import tlania.BaseEndpoint  # noqa: E402

REAL_TEMPITA = hasattr(tempita, 'sub')


def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


@unittest.skipUnless(REAL_TEMPITA, 'python3-tempita is not installed')
class TemplateRenderTest(unittest.TestCase):
    def setUp(self):
        self.tftp = tempfile.mkdtemp()
        self.addCleanup(self._cleanup)
        for name, value in (('TFTP_DIR', self.tftp),
                            ('ENDPOINT_DIR', os.path.dirname(TPL_DIR)),
                            ('ENDPOINT_CUSTOM_DIR', os.path.join(self.tftp, 'no-custom-dir'))):
            patcher = mock.patch.object(tlania.BaseEndpoint, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _cleanup(self):
        for root, dirs, files in os.walk(self.tftp, topdown=False):
            for name in files:
                os.unlink(os.path.join(root, name))
            for name in dirs:
                os.rmdir(os.path.join(root, name))
        os.rmdir(self.tftp)

    def accounts(self):
        return [make_account(301, server_port='5070'), make_account(302, tech='sip', server_port='5070')]

    def test_yealink_t2x(self):
        ep = make_endpoint('Yealink', model='SIP-T21P', accounts=self.accounts(), tftpdir=self.tftp)
        self.assertTrue(ep.updateLocalConfig())
        data = read_bytes(os.path.join(self.tftp, '001122aabbcc.cfg'))
        self.assertIn(b'SIPServerPort = 5070', data)
        self.assertIn(b'secret301', data)
        self.assertIn(b'secret302', data)
        self.assertIn(b'192.0.2.1', data)
        ep._amireboot.assert_called_once_with('reboot-yealink')
        # El POST al servidor de aprovisionamiento mantiene PAGEID primero y el separador UTF-8
        postvars = ep._doAuthPost.call_args[0][1]
        self.assertTrue(postvars.startswith('PAGEID=16&CONFIG_DATA=%C3%BE1%C3%BEtftp%3A%2F%2F192.0.2.1'))

    def test_yealink_vp530(self):
        ep = make_endpoint('Yealink', model='VP530', accounts=self.accounts(), tftpdir=self.tftp)
        self.assertTrue(ep.updateLocalConfig())
        data = read_bytes(os.path.join(self.tftp, '001122aabbcc.cfg'))
        self.assertIn(b'sip_server_port = 5070', data)
        self.assertIn(b'secret302', data)

    def test_polycom_global_and_local(self):
        Polycom = load_vendor('Polycom')
        Polycom.Endpoint._global_serverip = None
        ep = make_endpoint('Polycom', model='IP 331', accounts=self.accounts(), tftpdir=self.tftp)
        self.assertTrue(Polycom.Endpoint.updateGlobalConfig({}, None, [ep]))
        for name in ('server.cfg', 'sip_1.cfg', 'sip_2.cfg'):
            self.assertTrue(os.path.getsize(os.path.join(self.tftp, name)) > 0, name)
        self.assertIn(b'192.0.2.1', read_bytes(os.path.join(self.tftp, 'server.cfg')))
        logs = os.path.join(self.tftp, 'polycom', 'logs')
        self.assertTrue(os.path.isdir(logs))
        self.assertEqual(os.stat(logs).st_mode & 0o002, 0, 'polycom/logs must not be world-writable')

        self.assertTrue(ep.updateLocalConfig())
        header = read_bytes(os.path.join(self.tftp, '001122aabbcc.cfg'))
        self.assertIn(b'001122aabbccreg.cfg', header)
        self.assertIn(b'sip_2.cfg', header)
        reg = read_bytes(os.path.join(self.tftp, '001122aabbccreg.cfg'))
        self.assertIn(b'server.1.port="5070"', reg)
        self.assertIn(b'secret301', reg)
        applog = os.path.join(self.tftp, 'polycom', 'logs', '001122aabbcc-app.log')
        self.assertEqual(os.stat(applog).st_mode & 0o777, 0o666)
        ep._amireboot.assert_called_once_with('polycom-check-cfg')

    def test_cisco_global_and_sep(self):
        Cisco = load_vendor('Cisco')
        Cisco.Endpoint._global_serverip = None
        with open(os.path.join(self.tftp, 'P0S3-8-12-00.sb2'), 'wb') as f:
            f.write(b'firmware')
        ep = make_endpoint('Cisco', model='7960', accounts=self.accounts(), tftpdir=self.tftp,
                           params={'timeZone': 'SA Pacific Standard Time'})
        self.assertTrue(Cisco.Endpoint.updateGlobalConfig({}, None, [ep]))
        self.assertIn(b'P0S3-8-12-00', read_bytes(os.path.join(self.tftp, 'SIPDefault.cnf')))

        self.assertTrue(ep.updateLocalConfig())
        data = read_bytes(os.path.join(self.tftp, 'SEP001122AABBCC.cnf.xml'))
        self.assertIn(b'<timeZone>SA Pacific Standard Time</timeZone>', data)
        self.assertIn(b'<port>5070</port>', data)
        self.assertIn(b'secret302', data)

    # UL-058 E-4: el paquete ya no trae los fondos de pantalla de los fabricantes. La configuración solo
    # apunta al fondo cuando el administrador lo copió al directorio TFTP.
    def _put(self, relpath):
        path = os.path.join(self.tftp, relpath)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(b'image')

    def _fanvil_cfg(self):
        ep = make_endpoint('Fanvil', model='X4', accounts=self.accounts(), tftpdir=self.tftp)
        ep._fetchOldConfigVersion = mock.Mock(return_value='2.0001')
        ep._transferConfig2Phone = mock.Mock(return_value=True)
        self.assertTrue(ep.updateLocalConfig())
        return read_bytes(os.path.join(self.tftp, '001122aabbcc.cfg'))

    def test_fanvil_background_url_only_when_the_image_is_present(self):
        data = self._fanvil_cfg()
        self.assertIn(b'Auto Etc Url       :\n', data.replace(b'\r\n', b'\n'))
        self.assertNotIn(b'BACKGROUND.bmp', data)
        self._put('backgrounds/fanvil/X4/BACKGROUND.bmp')
        self.assertIn(b'Auto Etc Url       :tftp://192.0.2.1/backgrounds/fanvil/X4/BACKGROUND.bmp', self._fanvil_cfg())

    def test_grandstream_gxp2160_background_only_when_the_image_is_present(self):
        ep = make_endpoint('Grandstream', model='GXP2160', accounts=self.accounts(), tftpdir=self.tftp)
        stdvars = {'server_ip': '192.0.2.1'}
        vars = {}
        ep._updateVarsByModel(stdvars, vars)
        self.assertEqual(vars, {'P33': '*97'})
        self._put('backgrounds/grandstream/gxp21xx.jpg')
        vars = {}
        ep._updateVarsByModel(stdvars, vars)
        self.assertEqual(vars, {'P2916': '1', 'P2917': 'tftp://192.0.2.1/backgrounds/grandstream/gxp21xx.jpg',
                                'P33': '*97'})

    def test_grandstream_other_models_unchanged(self):
        ep = make_endpoint('Grandstream', model='GXP280', accounts=self.accounts(), tftpdir=self.tftp)
        vars = {}
        ep._updateVarsByModel({'server_ip': '192.0.2.1'}, vars)
        self.assertEqual(vars, {'P73': '1'})


if __name__ == '__main__':
    unittest.main()
