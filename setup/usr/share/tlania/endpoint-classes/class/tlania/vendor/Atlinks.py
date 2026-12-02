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
import http.client
from tlania.BaseEndpoint import BaseEndpoint
from tlania.vendor import _webclient

class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Atlinks', amipool, dbpool, sServerIP, sIP, mac)
        self._bridge = True
        
        # Zona horaria, desfase horario respecto a GMT (asumido por similitud con Yealink)
        self._timeZone = '%g' % (BaseEndpoint.getTimezoneOffset() / 3600.0)
        self._language = 'Spanish'

    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'bridge' in param: self._bridge = param['bridge']
        if 'timezone' in param: self._timeZone = param['timezone']
        if 'language' in param: self._language = param['language']
        return True

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Atlinks

        La interfaz web de administración de Atlinks usa autenticación Basic para el control
        de acceso. El realm de autenticación expone el modelo del teléfono así:
        
        HTTP/1.1 401 Unauthorized
        Server: mini_httpd/1.19 19dec2003
        Date: Fri, 01 Feb 2013 21:00:31 GMT
        Cache-Control: no-cache,no-store
        WWW-Authenticate: Basic realm="Atlinks Temporis IP800"
        Content-Type: text/html; charset=%s
        Connection: close
        
        '''
        sModel = None
        try:
            # No se espera que esto tenga éxito. Solo interesa la excepción.
            _webclient.urlopen('http://' + self._ip + '/')
        except _webclient.HTTPError as e:
            if e.code == 401 and 'WWW-Authenticate' in e.headers:
                m = re.search(r'realm="Atlinks (.+)"', e.headers['WWW-Authenticate'])
                if m != None: sModel = m.group(1)
        except Exception as e:
            pass
        
        if sModel != None: self._saveModel(sModel)

    def updateLocalConfig(self):
        '''Configuración de los endpoints Atlinks (local)

        El archivo XXXXXXXXXXXX.cfg contiene la configuración SIP en texto plano. Aquí
        XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en minúsculas.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify reboot-yealink {$IP}. Verificado con Atlinks Temporis IP800.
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
            'language'          :   self._language,
        })
        try:
            self._writeTemplate('Atlinks_local_cfg.tpl', vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        # Intentar forzar el aprovisionamiento ESTÁTICO hacia este servidor. Esto permite que
        # el sistema apunte el teléfono hacia nosotros aunque no seamos el DHCP maestro.
        # De lo contrario, el servidor DHCP podría tener que publicar la opción 160.
        if not self._setProvisioningServer_Atlinks():
            return False
        
        # Reiniciar el teléfono.
        self._amireboot('reboot-yealink')
        self._unregister()
        self._setConfigured()
        return True

    def _setProvisioningServer_Atlinks(self):
        separator = 'þ'
        provvars = ('1','tftp://'+ self._serverip,'','********','','********',
                    '1','','00:00','00:00','','********','1','1','1','3')

        # El firmware de Atlinks (derivado de Yealink) es muy estricto con el orden 
        # de las variables del POST. La variable PAGEID debe aparecer *antes* de 
        # CONFIG_DATA. Por lo tanto, urlencode() no puede usarse tal cual, 
        # porque coloca las variables en orden alfabético.
        postvars =  'PAGEID=16&CONFIG_DATA=' + _webclient.quote_plus(separator + separator.join(provvars))         

        try:
            if not self._doAuthPost('/cgi-bin/ConfigManApp.com', postvars):
                return False
        except http.client.BadStatusLine as e:
            # Al parecer un POST exitoso inicia el aprovisionamiento de inmediato
            logging.error('Endpoint %s@%s failed to set provisioning server - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        return True
    
