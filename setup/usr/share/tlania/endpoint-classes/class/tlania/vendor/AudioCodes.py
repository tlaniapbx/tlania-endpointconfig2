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
        BaseEndpoint.__init__(self, 'AudioCodes', amipool, dbpool, sServerIP, sIP, mac)

        # Calcular la zona horaria, desfase GMT en minutos
        tzoffset = BaseEndpoint.getTimezoneOffset() // 60
        self._timeZone = ''
        if tzoffset < 0: self._timeZone = '-'
        self._timeZone = self._timeZone + ('%02d:%02d' % (abs(tzoffset) // 60, abs(tzoffset) % 60))
        self._language = 'SPANISH'

    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'timezone' in param: self._timeZone = param['timezone']
        if 'language' in param: self._language = param['language']
        return True

    def probeModel(self):
        '''Sondea el modelo específico del teléfono AudioCodes

        El teléfono es un pequeño sistema Linux. El inicio de sesión por telnet, si tiene éxito,
        deja en un indicador de shell de busybox. El comando grep está disponible y
        el archivo de configuración del teléfono está en /phone/etc/main.cfg
        '''
        try:
            telnet = TelnetClient()
            telnet.open(self._ip, timeout=10)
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
            # Intentar el inicio de sesión con las credenciales por defecto
            telnet.read_until('login: ', 10)
            telnet.write('admin\r\n') # Username
            telnet.read_until('Password: ', 10)
            telnet.write('1234\r\n') # Password            
            
            idx, m, text = telnet.expect([r'login: ', r'\$ '], 10)
            if idx == 0:
                # Falló el inicio de sesión
                telnet.close()
                return
            telnet.write('grep system/type /phone/etc/main.cfg\r\n')
            text = telnet.read_until('$ ', 10)
            telnet.write('exit\r\n')
            telnet.close()
            
            m = re.search(r'system/type=(\S+)', text)
            if m != None: sModel = m.group(1)
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        
        if sModel != None: self._saveModel(sModel)

    def updateLocalConfig(self):
        '''Configuración de los endpoints AudioCodes (local):

        El archivo XXXXXXXXXXXX.cfg contiene la configuración SIP. Aquí
        XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en minúsculas.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify polycom-check-cfg {$IP}. Sí, esto también puede reiniciar un
        teléfono AudioCodes. Probado con un 310HD.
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
            'config_filename': sConfigFile,
            'timezone': self._timeZone,
            'language': self._language
        })
        try:
            self._writeTemplate('AudioCodes_local_cfg.tpl', vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        # El firmware de AudioCodes tiene estado, de una forma molesta. Enviar simplemente
        # un POST a la URL de autoaprovisionamiento desde la configuración de fábrica solo
        # devolverá una respuesta 301 Found, y los ajustes NO se aplicarán.
        # Para aplicar realmente los ajustes, se requiere hacer un GET ficticio
        # a /mainform.cgi/info.htm, descartar lo que devuelva, y solo entonces
        # realizar el POST.
        if not self._doAuthGet('/mainform.cgi/info.htm'):
            return False

        # Intentar forzar el aprovisionamiento ESTÁTICO hacia este servidor. Esto permite que
        # el sistema apunte el teléfono hacia nosotros aunque no seamos el DHCP maestro.
        # De lo contrario, el servidor DHCP podría tener que publicar la opción 160.
        postvars = {
            'ASU_METHOD'    :   2,  # 0 es deshabilitado, 1 es DHCP, 2 es estática
            'FW_URL'        :   'tftp://' + self._serverip + '/' + sConfigFile,
            'NOW_FW'        :   0,
            'CFG_URL'       :   'tftp://' + self._serverip + '/' + sConfigFile,
            'NOW_CFG'       :   0,
            'FW_DYN'        :   0,
            'CFG_DYN'       :   0,
            'OPTVAL'        :   160,    # opción dhcp para el caso dinámico
            'ASU_PERIOD'    :   3,      # solo al encender
            'ASU_HOURS'     :   24,
            'ASU_EDTIME'    :   0,
            'ASU_EDWDAY'    :   0,
            'ASU_EDWTIME'   :   0,
            'ASU_RANDOM'    :   120,
        }
        if not self._doAuthPost('/mainform.cgi/Auto_Provision.htm', postvars):
            return False
        
        # Reiniciar el teléfono.
        self._amireboot('polycom-check-cfg')
        self._unregister()
        self._setConfigured()
        return True
        