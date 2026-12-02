# vim: set fileencoding=utf-8 :
# Tlania PBX
# Open Source IP Telephony and Unified Communications
# https://github.com/tlaniapbx
# Based on Issabel 5
#
# Modifications Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
# Modified for Tlania: first modification 2026-11-16, last modification 2026-11-21.
#
# SPDX-FileCopyrightText: Copyright (c) 2006 Palosanto Solutions S. A.
# SPDX-FileCopyrightText: The Initial Developer of the Original Code is PaloSanto Solutions
# SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
# SPDX-License-Identifier: GPL-2.0-only
# vim: set expandtab tabstop=4 softtabstop=4 shiftwidth=4:
# Codificación: UTF-8
# +----------------------------------------------------------------------+
# | Issabel version 4.0.4                                                |
# | http://www.issabel.org                                               |
# +----------------------------------------------------------------------+
# | Copyright (c) 2006 Palosanto Solutions S. A.                         |
# +----------------------------------------------------------------------+
# | Cdla. Nueva Kennedy Calle E 222 y 9na. Este                          |
# | Telfs. 2283-268, 2294-440, 2284-356                                  |
# | Guayaquil - Ecuador                                                  |
# | http://www.palosanto.com                                             |
# +----------------------------------------------------------------------+
# | The contents of this file are subject to the General Public License  |
# | (GPL) Version 2 (the "License"); you may not use this file except in |
# | compliance with the License. You may obtain a copy of the License at |
# | http://www.opensource.org/licenses/gpl-license.php                   |
# |                                                                      |
# | Software distributed under the License is distributed on an "AS IS"  |
# | basis, WITHOUT WARRANTY OF ANY KIND, either express or implied. See  |
# | the License for the specific language governing rights and           |
# | limitations under the License.                                       |
# +----------------------------------------------------------------------+
# | The Initial Developer of the Original Code is PaloSanto Solutions    |
# +----------------------------------------------------------------------+
# $Id: dialerd,v 1.2 2008/09/08 18:29:36 alex Exp $
import logging

# Asterisk 22/24 no tiene chan_sip: las cuentas 'sip' y 'pjsip' son ambas PJSIP.
SIP_TECHS = ('sip', 'pjsip')

class Extension:
    def __init__(self, dbconn, tech, exten):
        '''Inicializa la información de la extensión desde la base de datos.

        Esta implementación lee los datos de configuración de la base de datos
        'asterisk' de FreePBX y supone que account == extension.
        '''        
        self.registered = False
        self.tech = tech
        self.extension = exten
        self.secret = None
        self.description = None
        
        # Esto se sobrescribirá con el valor de la base de datos
        self.account = exten

        sth = dbconn.cursor()
        sth.execute('SELECT tech, description FROM asterisk.devices WHERE id = %s',
                    (exten,))
        row = sth.fetchone()
        if row == None:
            logging.error('Extension %s not found in freepbx database' % (exten,))
            self.tech = None
            self.account = None
            self.extension = None
        elif self.tech != row[0] and not (self.tech in SIP_TECHS and row[0] in SIP_TECHS):
            logging.warning('Extension %s requested as %s but shows up in freepbx as %s' % (exten, tech, row[0]))
        else:
            # Las filas 'sip' heredadas de un dispositivo PJSIP toman la tecnología del dispositivo, de modo que
            # la coincidencia de registro (contactos PJSIP) las encuentre.
            self.tech = tech = row[0]
            techmap = {'sip' : 'sip', 'iax2' : 'iax', 'pjsip' : 'sip'}
            self.description = row[1]
            sth.execute(('SELECT keyword, data FROM asterisk.' + techmap[tech] + 
                         " WHERE id = %s AND (keyword = 'secret' OR keyword = 'account')"),
                        (exten,))
            for row in sth.fetchall():
                setattr(self, row[0], row[1])

        # Establecer el puerto desde la tabla {tech}settings. Asterisk 22/24 no tiene chan_sip:
        # las filas 'sip' son endpoints PJSIP y usan el puerto de enlace de PJSIP.
        if tech in ('sip', 'pjsip'):
            self.server_port = self._readSetting(sth, 'pjsipsettings', '5060')
        elif tech == 'iax2':
            self.server_port = self._readSetting(sth, 'iaxsettings', '4569')
        sth.execute(
            'SELECT property_key, property_value ' +
            'FROM endpoint_account_properties, endpoint_account ' +
            'WHERE endpoint_account_properties.id_endpoint_account = endpoint_account.id ' +
                'AND endpoint_account.account = %s',
            (exten,))
        for row in sth.fetchall():
            setattr(self, row[0], row[1])

    @staticmethod
    def _readSetting(sth, table, default):
        '''Lee la palabra clave bindport de una tabla {tech}settings de tlaniaPBX'''
        try:
            sth.execute('SELECT data FROM asterisk.' + table +
                        " WHERE keyword = 'bindport' LIMIT 1")
            row = sth.fetchone()
        except Exception as e:
            # tabla ausente (módulo settings no instalado): canal por defecto
            logging.warning('Cannot read asterisk.%s bindport (%s), using %s' % (table, e, default))
            return default
        if row is None or row[0] is None or str(row[0]).strip() == '':
            return default
        return str(row[0])
