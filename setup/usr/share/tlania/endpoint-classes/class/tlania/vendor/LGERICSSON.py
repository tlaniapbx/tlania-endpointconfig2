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
from tlania.BaseEndpoint import BaseEndpoint
from tlania.telnetclient import TelnetClient

class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'LG-ERICSSON', amipool, dbpool, sServerIP, sIP, mac)
        self._timeZone = None

    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'timezone' in param: self._timeZone = param['timezone']
        return True

    def probeModel(self):
        '''Sondea el modelo específico del teléfono LG-Ericsson

        Para sondear el modelo específico se intenta una sesión telnet. El 
        banner de inicio de sesión expone el modelo del teléfono.
        '''
        try:
            telnet = TelnetClient()
            telnet.open(self._ip, 6000, timeout=5)
        except socket.timeout as e:
            logging.error('Endpoint %s@%s failed to telnet - timeout (%s)' %
                (self._vendorname, self._ip, str(e)))
            return
        except socket.error as e:
            logging.error('Endpoint %s@%s failed to telnet - %s' %
                (self._vendorname, self._ip, str(e)))
            return

        sModel = None

        try:
            idx, m, text = telnet.expect([r'Login:'], 10)
            telnet.close()
            
            m = re.search(r'Welcome to LG-Ericsson (\w+)', text)
            if m != None:
                sModel = m.group(1)
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        
        if sModel != None: self._saveModel(sModel)

    def updateLocalConfig(self):
        '''Configuración de los endpoints LG-ERICSSON (local):

        El archivo XXXXXXXXXXXX (sin extensión) contiene la configuración SIP.
        Aquí XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en minúsculas.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify reboot-yealink {$EXTENSION}. Verificado con IP8802A.
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        sConfigFile = (self._mac.replace(':', '').lower())
        sConfigPath = self._tftpdir + '/' + sConfigFile
        
        vars = self._prepareVarList()
        vars['time_zone'] = self._timeZone
        try:
            self._writeTemplate('LG-ERICSSON_local_IP8802A.tpl', vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        # TODO: apuntar el aprovisionamiento TFTP estáticamente hacia nosotros

        # Verificar si hay al menos una extensión registrada. Esto es necesario
        # para que sip notify funcione
        #if self._hasRegisteredExtension():
        #    self._amireboot('reboot-yealink')
        #elif not self._rebootbytelnet():
        #    return False
        if not self._rebootbytelnet():
            return False            
        
        self._unregister()
        self._setConfigured()
        return True

    def _rebootbytelnet(self):
        '''Inicia el reinicio del teléfono LG-Ericsson mediante telnet'''
        try:
            telnet = TelnetClient()
            telnet.open(self._ip, 6000, timeout=10)
        except socket.timeout as e:
            logging.error('Endpoint %s@%s failed to telnet - timeout (%s)' %
                (self._vendorname, self._ip, str(e)))
            return False
        except socket.error as e:
            logging.error('Endpoint %s@%s failed to telnet - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        # Intentar iniciar sesión en el telnet de administración
        try:
            telnet.read_until('Login:', 10)
            if self._telnet_username != None: telnet.write(self._telnet_username + '\r\n')
            telnet.read_until('Password:', 10)
            if self._telnet_password != None: telnet.write(self._telnet_password + '\r\n')

            # Esperar el prompt o el prompt de inicio de sesión
            idx, m, text = telnet.expect([r'Login:', r':>\s'], 10)
            if idx == 0:
                telnet.close()
                logging.error('Endpoint %s@%s detected ACCESS DENIED on telnet connect' %
                    (self._vendorname, self._ip))
                return False
            else:
                if self._dhcp:
                    telnet.write('Config/Lan/Change nmod dhcp\r\n')
                else:
                    telnet.write('Config/Lan/Change nmod static\r\n')
                    telnet.write('Config/Lan/Change ip ' + self._static_ip + '\r\n')
                    telnet.write('Config/Lan/Change nm ' + self._static_mask + '\r\n')
                    telnet.write('Config/Lan/Change gw ' + (self._static_gw or '') + '\r\n')
                    telnet.write('Config/Lan/Change dns1 ' + (self._static_dns1 or '') + '\r\n')
                    telnet.write('Config/Lan/Change dns2 ' + (self._static_dns2 or '') + '\r\n')
                telnet.write('Config/Update/Change tftp ' + self._serverip + '\r\n')
                telnet.write('System/Reboot\r\ny\r\n')
                idx, m, text = telnet.expect([r'Reboot msg'], 10)
                telnet.close()
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        return True        
