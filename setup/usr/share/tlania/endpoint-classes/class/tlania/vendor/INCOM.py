# vim: set fileencoding=utf-8 :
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
import re
import socket
import http.client
import json
from tlania.vendor import _webclient
from tlania.vendor._webclient import urlencode
from tlania.BaseEndpoint import BaseEndpoint

class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'INCOM', amipool, dbpool, sServerIP, sIP, mac)

    def probeModel(self):
        '''Sondea el modelo específico del teléfono INCOM

        Para sondear el modelo específico se obtiene la página index.htm. El
        modelo del teléfono se encuentra como una cadena en la respuesta HTML.
        '''
        sModel = None
        try:
            response = _webclient.urlopen('http://' + self._ip + ':8080/index.htm')
            htmlbody = _webclient.read_text(response)
            if response.code == 200:
                # <title>ICW-1000</title>
                m = re.search(r'<title>(ICW-\w+)</title>', htmlbody, re.IGNORECASE)
                if m != None: sModel = m.group(1)
        except Exception as e:
            pass

        if sModel != None: self._saveModel(sModel)

    def updateLocalConfig(self):
        '''Configuración de los endpoints INCOM (local):

        El siguiente procedimiento se desarrolló para el teléfono inalámbrico ICW-1000.

        Toda la interacción debe hacerse por HTTP sin cifrar en el puerto 8080.
        La interfaz del teléfono requiere un inicio de sesión de administrador en /s_login.htm . El
        POST es inusual porque aparentemente necesita el signo de interrogación que normalmente
        separaría una petición GET de sus parámetros. Sin embargo, las pruebas muestran
        que un GET funciona igual de bien para iniciar sesión. La sesión se basa en la IP y tiene
        un tiempo de espera. 200 OK en caso de éxito, 500 en caso de error.

        La consulta /xpdb.uds?mode=list&db=config lista todo el catálogo de las
        variables de configuración conocidas, como una estructura JSON. Esta estructura
        consiste en un objeto con un miembro "section" y un miembro "entry". El
        miembro "section" es un arreglo de objetos que describen cada uno una sección,
        con un miembro "name" y un miembro "sid". El valor "sid" de una sección dada
        debe elegirse para un POST posterior.

        El miembro "entry" de nivel superior es un arreglo de objetos que describen cada uno una
        variable de configuración escalar. Cada variable tiene un número "sid",
        un número "eid" y una descripción "name". El valor "eid" de una variable dada
        debe elegirse para un POST posterior.

        Para cambiar un conjunto de variables debe hacerse un POST a /xpdb.uds con
        las siguientes variables: ?mode=change&db=config&... Cada variable por
        actualizar debe establecer sidN=###&eidN=###&valN=### para cada N contando desde
        0. Además, al final debe establecerse una variable "cnt" con el número
        de variables modificadas. Si tiene éxito, devuelve 200 OK y un listado de las
        variables actualizadas.

        USER ACCOUNT/Displayname
        USER ACCOUNT/Phone Number
        USER ACCOUNT/User ID
        USER ACCOUNT/User Password
        USER ACCOUNT/URL Scheme

        SERVER SETTINGS/1st Proxy
        SERVER SETTINGS/Domain Realm

        Para reiniciar el teléfono es necesario hacer un POST a /s_reboot.htm mientras se está
        autenticado.
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        try:
            # Iniciar sesión en la interfaz
            response = _webclient.urlopen('http://' + self._ip + ':8080/s_login.htm',
                urlencode({'id' : self._http_username, 'password' : self._http_password}))
            body = response.read()

            # El cuerpo es JSON pero el Content-Type es text/plain
            response = _webclient.urlopen('http://' + self._ip + ':8080/xpdb.uds?mode=list&db=config')
            body = _webclient.read_text(response)
            jsonvars = json.loads(body)

            # Usar el mapa JSON para averiguar los valores de sid y eid
            varmap = {
                'USER ACCOUNT': {
                    'Displayname'   : None,
                    'Phone Number'  : None,
                    'User ID'       : None,
                    'User Password' : None,
                    'URL Scheme'    : None,
                },
                'SERVER SETTINGS': {
                    '1st Proxy'     : None,
                    'Domain Realm'  : None,
                },
            }

            # El ICW-1000 tiene hasta 12 configuraciones de red, etiquetadas de NETWORK1 a
            # NETWORK12. La que debe configurarse es la que contiene
            # la IP actual usada para acceder al dispositivo.
            for i in range(1,13):
                k_sid = 'NETWORK' + str(i)
                varmap[k_sid] = {
                    'Enable DHCP'   : None,
                    'Address'       : None,
                    'Netmask'       : None,
                    'Gateway'       : None,
                    'DNS1'          : None,
                    'DNS2'          : None,
                }
            for k_sid in varmap:
                v_sid = self._sectionFromName(jsonvars, k_sid)
                if v_sid == None:
                    logging.error('Endpoint %s@%s received invalid JSON - cannot locate sid for %s' %
                        (self._vendorname, self._ip, k_sid))
                    return False
                for k_entry in varmap[k_sid]:
                    v_entry = self._entryFromName(jsonvars, v_sid, k_entry)
                    if v_entry == None:
                        logging.error('Endpoint %s@%s received invalid JSON - cannot locate eid for %s' %
                            (self._vendorname, self._ip, k_entry))
                        return False
                    varmap[k_sid][k_entry] = v_entry
            current_network = None
            for i in range(1,13):
                k_sid = 'NETWORK' + str(i)
                #logging.info('Endpoint %s@%s - %s Address %s looking for %s' %
                #    (self._vendorname, self._ip, k_sid, varmap[k_sid]['Address'], self._ip))
                if varmap[k_sid]['Address']['value'] == self._ip:
                    current_network = k_sid
                    break
            if current_network == None:
                logging.warning('Endpoint %s@%s - cannot locate network for %s, cannot update network settings' %
                    (self._vendorname, self._ip, self._ip))
                return False

            vars = self._prepareVarList()
            postvars = {'mode': 'change', 'db': 'config'}
            postvars.update(self._createPOSTVar(varmap, 0, 'SERVER SETTINGS', '1st Proxy', vars['server_ip']))
            postvars.update(self._createPOSTVar(varmap, 1, 'SERVER SETTINGS', 'Domain Realm', vars['server_ip']))
            postvars.update(self._createPOSTVar(varmap, 2, 'USER ACCOUNT', 'Displayname', vars['sip'][0].description))
            postvars.update(self._createPOSTVar(varmap, 3, 'USER ACCOUNT', 'Phone Number', vars['sip'][0].extension))
            postvars.update(self._createPOSTVar(varmap, 4, 'USER ACCOUNT', 'User ID', vars['sip'][0].account))
            postvars.update(self._createPOSTVar(varmap, 5, 'USER ACCOUNT', 'User Password', vars['sip'][0].secret))
            postvars.update(self._createPOSTVar(varmap, 6, 'USER ACCOUNT', 'URL Scheme', 'SIP'))
            postvar_count = 7
            postvars.update({'cnt': postvar_count})

            # Enviar las variables actualizadas
            response = _webclient.urlopen('http://' + self._ip + ':8080/xpdb.uds',
                urlencode(postvars))
            body = response.read()

            # Al parecer el ICW-1000 no admite establecer la cuenta del teléfono
            # y los ajustes de red en una sola petición
            if current_network != None:
                postvars = {'mode': 'change', 'db': 'config'}
                postvars.update(self._createPOSTVar(varmap, 0, current_network, 'Enable DHCP', vars['enable_dhcp']))
                postvar_count = 1
                if not self._dhcp:
                    postvars.update(self._createPOSTVar(varmap, 1, current_network, 'Address', vars['static_ip']))
                    postvars.update(self._createPOSTVar(varmap, 2, current_network, 'Netmask', vars['static_mask']))
                    postvars.update(self._createPOSTVar(varmap, 3, current_network, 'Gateway', vars['static_gateway']))
                    postvars.update(self._createPOSTVar(varmap, 4, current_network, 'DNS1', vars['static_dns1']))
                    postvars.update(self._createPOSTVar(varmap, 5, current_network, 'DNS1', vars['static_dns2']))
                    postvar_count += 5
                postvars.update({'cnt': postvar_count})
                # Enviar las variables actualizadas
                response = _webclient.urlopen('http://' + self._ip + ':8080/xpdb.uds',
                    urlencode(postvars))
                body = response.read()

            # Reiniciar el teléfono
            response = _webclient.urlopen('http://' + self._ip + ':8080/s_reboot.htm', '')
            body = response.read()

            self._unregister()
            self._setConfigured()
            return True
        except ValueError as e:
            logging.error('Endpoint %s@%s received invalid JSON - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except _webclient.HTTPError as e:
            logging.error('Endpoint %s@%s failed to send vars to interface - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except (socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

    def _sectionFromName(self, jsonvars, name):
        for section in jsonvars['section']:
            if section['name'] == name:
                return section['sid']
        return None

    def _entryFromName(self, jsonvars, sid, name):
        for entry in jsonvars['entry']:
            if entry['sid'] == sid and entry['name'] == name:
                return entry
        return None

    def _createPOSTVar(self, varmap, index, k_sid, k_eid, val):
        e = varmap[k_sid][k_eid]
        return {
            'sid' + str(index): e['sid'],
            'eid' + str(index): e['eid'],
            'val' + str(index): val,
        }
