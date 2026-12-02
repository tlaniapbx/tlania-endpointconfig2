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
import glob
import os.path
import re
import socket
import tlania.BaseEndpoint
from tlania.BaseEndpoint import BaseEndpoint
from tlania.telnetclient import TelnetClient
from tlania.vendor import _webclient

# Contraseña telnet de fábrica del firmware SIP de Cisco 79xx. Se usa solo cuando
# el endpoint no tiene telnet_password configurada.
CISCO_DEFAULT_TELNET_PASSWORD = 'cisco'


class Endpoint(BaseEndpoint):
    _global_serverip = None
    
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Cisco', amipool, dbpool, sServerIP, sIP, mac)
        
        self._timeZone = "SA Eastern Standard Time"

        if Endpoint._global_serverip == None:
            Endpoint._global_serverip = sServerIP
        elif Endpoint._global_serverip != sServerIP:
            logging.warning(('global server IP is %s but endpoint %s requires ' +
                'server IP %s - this endpoint might not work correctly.') %
                (Endpoint._global_serverip, sIP, sServerIP))

    # TODO: podría ser posible derivar el modelo del rango de MAC, requiere un cambio en la base de datos


    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'timeZone' in param: self._timeZone = param['timeZone']
        return True


    def probeModel(self):
        ''' Sondea el modelo específico del teléfono Cisco

        Este sondeo intenta primero obtener el modelo mediante telnet. Si eso falla,
        recurre a extraer el modelo de la página web.
        '''
        sModel = None
        
        sModel = self._probeModelTelnet()
        
        if not sModel:
            sModel = self._probeModelWeb()

        if sModel:
            self._saveModel(sModel)


    def _probeModelTelnet(self):
        '''Sondea el modelo específico del teléfono Cisco mediante telnet'''
        sModel = None
        telnet = TelnetClient()
        try:
            telnet.open(self._ip, timeout=10)

            # Intentar el inicio de sesión con la contraseña configurada, o la de fábrica
            password = self._telnet_password
            if password is None:
                password = CISCO_DEFAULT_TELNET_PASSWORD
            telnet.read_until('Password :', 10)
            telnet.write(password + '\r\n')
            
            idx, m, text = telnet.expect([r'Password :', r'> '], 10)
            if idx == 0:
                raise Exception('Telnet login failed.')

            telnet.write('show config\r\n')
            text = telnet.read_until('> ', 10)
            telnet.write('exit\r\n')
            
            m = re.search(r'IP Phone CP-(\w+)', text)
            if m:
                sModel = m.group(1)
        
        except Exception as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
        finally:
            telnet.close()

        return sModel

    
    def _probeModelWeb(self):
        '''Sondea el modelo específico del teléfono Cisco desde su página web'''
        sModel = None
        try:
            response = _webclient.urlopen('http://' + self._ip + '/')
            htmlbody = _webclient.read_text(response)

            # Buscar el texto que contiene el modelo del teléfono Cisco
            model_match = re.search(r'IP Phone CP-(\w+)', htmlbody, re.IGNORECASE)

            if model_match:
                sModel = model_match.group(1)
        except Exception as e:
            logging.error('Endpoint %s@%s web connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
        
        return sModel
        

    @staticmethod
    def updateGlobalConfig(serveriplist, amipool, endpoints):
        '''Configuración de los endpoints Cisco (global)

        La definición SIP global va en SIPDefault.cnf del directorio TFTP de la plataforma
        (dir.tftp_root) y tiene una
        referencia a un archivo de firmware P0S*.sb2. Si hay varios archivos, se
        selecciona la versión más alta.
        '''
        sFirmwareVersion = None
        for sPathName in glob.glob(tlania.BaseEndpoint.TFTP_DIR + '/P0S*.sb2'):
            sVersion, ext = os.path.splitext(os.path.basename(sPathName))
            if sFirmwareVersion == None or sFirmwareVersion < sVersion:
                sFirmwareVersion = sVersion
        if sFirmwareVersion == None:
            logging.error('Failed to find firmware file P0S*.sb2 in ' + tlania.BaseEndpoint.TFTP_DIR)
            return False
        
        vars = {
            'firmware_version'  : sFirmwareVersion,
            'phonesrv'          : BaseEndpoint._buildPhoneProv(Endpoint._global_serverip, 'Cisco', 'GLOBAL'),
        }
        try:
            sConfigFile = 'SIPDefault.cnf'
            sConfigPath = tlania.BaseEndpoint.TFTP_DIR + '/' + sConfigFile
            BaseEndpoint._writeTemplate('Cisco_global_SIPDefault.tpl', vars, sConfigPath)
            return True
        except IOError as e:
            logging.error('Failed to write global config for Cisco - %s' % (str(e),))
            return False


    def updateLocalConfig(self):
        '''Actualiza la configuración local de los endpoints Cisco

        La función genera el archivo de configuración de los endpoints Cisco según la dirección MAC del teléfono.

        Para los modelos compatibles con XML, el archivo de configuración se llama SEPXXXXXXXXXXXX.cnf.xml,
        donde XXXXXXXXXXXX es la dirección MAC del teléfono en MAYÚSCULAS.

        Para los modelos no compatibles con XML, el archivo de configuración se llama SIPXXXXXXXXXXXX.cnf,
        con el mismo formato de dirección MAC.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify cisco-check-cfg {$EXTENSION}. Verificado con Cisco 7960.
        '''
        try:
            # Verificar que haya al menos una cuenta para configurar
            if not self._accounts:
                raise ValueError('Endpoint %s@%s has no accounts to configure' %
                    (self._vendorname, self._ip))

            # Es necesario calcular la versión en MAYÚSCULAS de la dirección MAC sin dos puntos
            uppercase_mac = self._mac.replace(':', '').upper()
            config_file_name ='SEP' + uppercase_mac + '.cnf.xml'
            config_file_template = 'Cisco_local_SEP.tpl'

            if self._is_xml_incompatible():
                config_file_name = 'SIP' + uppercase_mac + '.cnf'
                config_file_template = 'Cisco_local_SIP.tpl'
        
            config_file_path = self._tftpdir + '/' + config_file_name

            vars = self._prepareVarList()
            # La plantilla SEP lee time_zone; timeZone se conserva para plantillas
            # personalizadas escritas con el nombre antiguo. El puerto SIP es el
            # puerto de enlace PJSIP leído para la cuenta (5060 cuando se desconoce).
            vars.update({
                'timeZone'      :   self._timeZone,
                'time_zone'     :   self._timeZone,
                'server_port'   :   getattr(self._accounts[0], 'server_port', 5060),
            })


            self._writeTemplate(config_file_template, vars, config_file_path)

            # Se debe ejecutar cisco-check-cfg con la extensión, no con la IP
            if self._hasRegisteredExtension():
                self._amireboot('cisco-check-cfg')
            elif self._telnet_password != None and not self._rebootbytelnet():
                return False
            
            self._unregister()
            self._setConfigured()
            return True
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except Exception as e:
            logging.error('Endpoint %s@%s failed to update local configuration - %s' %
                      (self._vendorname, self._ip, str(e)))
        return False

    def _is_xml_incompatible(self):
        # Implementar la lógica para determinar si el modelo es incompatible con XML
        # Por ejemplo, verificar el nombre o el número del modelo
        # Devolver True para los modelos Cisco incompatibles con XML, False en caso contrario
        # Con fines de demostración, se asume que los modelos 7960 y 7940 son incompatibles con XML
        # return self._model in ['7960', '7940']
        return False 

    def _rebootbytelnet(self):
        '''Inicia el reinicio del teléfono Cisco mediante telnet'''
        try:
            telnet = TelnetClient()
            telnet.open(self._ip, timeout=10)
        except socket.timeout as e:
            logging.error('Endpoint %s@%s failed to telnet - timeout (%s)' %
                (self._vendorname, self._ip, str(e)))
            return False
        except socket.error as e:
            logging.error('Endpoint %s@%s failed to telnet - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        try:
            # Intentar el inicio de sesión con las credenciales por defecto
            telnet.read_until('Password :', 10)
            if self._telnet_password != None: telnet.write(self._telnet_password + '\r\n')
            
            idx, m, text = telnet.expect([r'Password :', r'> '], 10)
            if idx == 0:
                # Falló el inicio de sesión
                telnet.close()
                logging.error('Endpoint %s@%s detected ACCESS DENIED on telnet connect' %
                              (self._vendorname, self._ip))
                return False
            telnet.write('reset\r\n')
            telnet.close()
            
            return True
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        
