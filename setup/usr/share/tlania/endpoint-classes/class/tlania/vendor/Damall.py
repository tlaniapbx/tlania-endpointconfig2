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
import tlania.BaseEndpoint
from tlania.BaseEndpoint import BaseEndpoint
from tlania.vendor import _webclient

class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Damall', amipool, dbpool, sServerIP, sIP, mac)
        self._bridge = True
        self._timeZone = 12

    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'bridge' in param: self._bridge = param['bridge']
        if 'timezone' in param: self._timeZone = param['timezone']
        return True

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Damall

        La interfaz web de administración de Damall usa autenticación Basic para el control
        de acceso. El realm de autenticación expone el modelo del teléfono así:
        
        HTTP/1.1 401 Unauthorized
        Server: Damall-WebServer
        Date: Mon Feb  4 12:08:59 2013
        WWW-Authenticate: Digest realm="Damall_D-3310", domain="localhost",qop="auth", nonce="a1a380054430dc40c69b69809ef6b140", opaque="5ccc069c403ebaf9f0171e9517f40e41",algorithm="MD5", stale="FALSE"
        Pragma: no-cache
        Cache-Control: no-cache
        Content-Type: text/html
        
        '''
        sModel = None
        try:
            # No se espera que esto tenga éxito. Solo interesa la excepción.
            _webclient.urlopen('http://' + self._ip + '/')
        except _webclient.HTTPError as e:
            if e.code == 401 and 'WWW-Authenticate' in e.headers:
                m = re.search(r'realm="Damall_([\w-]+)"', e.headers['WWW-Authenticate'])
                if m != None: sModel = m.group(1)
        except Exception as e:
            pass
        
        if sModel != None: self._saveModel(sModel)
    
    def updateLocalConfig(self):
        '''Configuración de los endpoints Damall (local)

        El archivo XXXXXXXXXXXX.cfg contiene la configuración SIP en texto plano. Aquí
        XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en minúsculas.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify reboot-yealink {$IP}. Verificado con Damall D-3310.
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        sConfigFile = (self._mac.replace(':', '').lower()) + '.cfg'
        sConfigPath = self._tftpdir + '/' + sConfigFile
        vars = self._prepareVarList()
        vars.update({
            'enable_bridge'     :   int(self._bridge),
            'time_zone'         :   self._timeZone,
            'config_filename'   :   sConfigFile,
        })
        try:
            self._writeTemplate('Damall_local_cfg.tpl', vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        # Intentar forzar el aprovisionamiento ESTÁTICO hacia este servidor. Esto permite que
        # el sistema apunte el teléfono hacia nosotros aunque no seamos el DHCP maestro.
        # De lo contrario, el servidor DHCP podría tener que publicar la opción 160.
        postvars = {
            'ServerType1'   :   1,
            'ServerAddress1':   self._serverip,
            'FileName1'     :   sConfigFile,
            'Import'        :   'Update',
        }
        #try:
        if not self._doAuthPost('/goform/set_import_config', postvars):
            return False
        #except http.client.BadStatusLine as e:
        #    # Apparently a successful POST will start provisioning immediately
        #    pass
        
        # Reiniciar el teléfono.
        self._amireboot('reboot-yealink')
        self._unregister()
        self._setConfigured()
        return True
    
