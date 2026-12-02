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
import socket
from tlania.BaseEndpoint import BaseEndpoint
from tlania.telnetclient import TelnetClient
from tlania.vendor import _webclient
import re
from xml.dom.minidom import parse

class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Escene', amipool, dbpool, sServerIP, sIP, mac)
        self._bridge = False
        self._timeZone = 12

    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'bridge' in param: self._bridge = param['bridge']
        if 'timezone' in param: self._timeZone = param['timezone']
        return True

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Escene 

        El teléfono es un pequeño sistema Linux. El inicio de sesión por telnet, si tiene éxito,
        deja en un indicador de shell de busybox. El comando cat está disponible y el
        modelo específico del teléfono está en /mnt/system/PhoneType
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
            telnet.write('root\r\n') # Username
            telnet.read_until('Password: ', 10)
            telnet.write('root\r\n') # Password            
            
            idx, m, text = telnet.expect([r'login: ', r'\# '], 10)
            if idx == 0:
                # Falló el inicio de sesión
                telnet.close()
                return
            telnet.write('cat /mnt/system/PhoneType\r\n')
            text = telnet.read_until('# ', 10)
            telnet.write('exit\r\n')
            telnet.close()
            
            m = re.search(r'type=(\w+)', text)
            if m != None: sModel = m.group(1)
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        
        # Si no se identificó el modelo, podría ser un teléfono RCA con el
        # prefijo MAC de Escene
        if sModel == None:
            http_username = 'root'
            http_password = 'root'
            opener = _webclient.auth_opener('http://' + self._ip + '/',
                http_username, http_password)
            try:
                response = opener.open('http://' + self._ip + '/overview.asp')
                htmlbody = _webclient.read_text(response)
                #<tr><td align="center" valign="middle" height="80"><p class="BB"><strong><span class="style16"><font face="Arial">
                #
                #IP115
                #
                # </font></span></strong><br>
                m = re.search(r'<font face="\w+">\s+(\w+)\s+</font>', htmlbody, re.IGNORECASE | re.DOTALL)
                if m != None:
                    self._saveVendor('RCA')
                    sModel = m.group(1)
            except Exception as e:
                pass
        
        if sModel != None: self._saveModel(sModel)
    
    def updateLocalConfig(self):
        return self._updateLocalConfig_Escene(
                self._endpointdir + '/tpl/Escene_template.xml',
                self._endpointdir + '/tpl/Escene_Extern_template.xml')
    
    def _updateLocalConfig_Escene(self, templatepath, extrtemplatepath):
        '''Configuración de los endpoints Escene (local)

        El archivo XXXXXXXXXXXX.xml contiene la configuración SIP en texto plano. Aquí
        XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en minúsculas. 
        Tras escribir el archivo XML se abre una sesión telnet para que el teléfono
        obtenga el archivo de configuración mediante TFTP y lo almacene como su nuevo 
        archivo de configuración.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify reboot-yealink {$IP}. Verificado con Escene ES620.
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        # Generar el archivo de configuración principal
        sConfigFile = (self._mac.replace(':', '').lower()) + '.xml'
        if not self._replaceXMLConfigVariables(templatepath, sConfigFile):
            return False
        sExternFile = (self._mac.replace(':', '').lower()) + '_Extern.xml'
        if not self._replaceXMLExternVariables(extrtemplatepath, sExternFile):
            return False

        try:
            telnet = TelnetClient()
            telnet.open(self._ip, timeout=5)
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
            telnet.read_until('login:', 10)
            if self._telnet_username != None: telnet.write(self._telnet_username + '\r\n')
            telnet.read_until('Password:', 10)
            if self._telnet_password != None: telnet.write(self._telnet_password + '\r\n')

            # Esperar el prompt o el prompt de inicio de sesión
            idx, m, text = telnet.expect([r'login:', r'# '], 10)
            if idx == 0:
                telnet.close()
                logging.error('Endpoint %s@%s detected ACCESS DENIED on telnet connect' %
                    (self._vendorname, self._ip))
                return False
            else:
                # Escribir todos los comandos
                telnetQueue = [
                    'cd /mnt/sip',
                    'tftp -g ' + self._serverip + ' -r ' + sConfigFile,
                    'mv ' + sConfigFile + ' ESConfig.xml',
                    'tftp -g ' + self._serverip + ' -r ' + sExternFile,
                    'mv ' + sExternFile + ' Extern.xml',
                    'reboot'
                ]
                for cmd in telnetQueue:
                    telnet.write(cmd + '\r\n')
                    idx, m, text = telnet.expect([r'# '], 10)
                telnet.close()
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        
        # Reiniciar el teléfono.
        self._amireboot('reboot-yealink')
        self._unregister()
        self._setConfigured()
        return True

    def _replaceXMLConfigVariables(self, templatepath, sConfigFile):
        sConfigPath = self._tftpdir + '/' + sConfigFile
        
        # Cargar el DOM y sustituir las variables pertinentes
        dom = parse(templatepath)
        for network in dom.getElementsByTagName('network'):
            network.setAttribute('NetConfigType', '2')
            network.setAttribute('IPAddress', '')
            network.setAttribute('SubnetMask', '')
            network.setAttribute('DefaultGateways', '')
            network.setAttribute('IPDNS', '')
            network.setAttribute('SecondDNS', '')
            if not self._dhcp:
                network.setAttribute('NetConfigType', '0')
                if self._static_ip != None: network.setAttribute('IPAddress', self._static_ip)
                if self._static_mask != None: network.setAttribute('SubnetMask', self._static_mask)
                if self._static_gw != None: network.setAttribute('DefaultGateways', self._static_gw)
                if self._static_dns1 != None: network.setAttribute('IPDNS', self._static_dns1)
                if self._static_dns2 != None: network.setAttribute('SecondDNS', self._static_dns2)
        for systime in dom.getElementsByTagName('systime'):
            systime.setAttribute('TimeZoneType', str(self._timeZone))
        for nat in dom.getElementsByTagName('nat'):
            nat.setAttribute('PCPortMode', str(1 - int(self._bridge)))
        for privision in dom.getElementsByTagName('privision'): # (sic)
            privision.setAttribute('Firmware', 'TFTP://' + self._serverip)
        # Esto asume que todas las cuentas a configurar son SIP
        for sipUser in dom.getElementsByTagName('sipUser'):
            idx = int(sipUser.getAttribute('id'))
            sipUser.setAttribute('EnableAccount', '0')
            sipUser.setAttribute('Describe', '')
            sipUser.setAttribute('DomainName', self._serverip)
            sipUser.setAttribute('Password', '')
            sipUser.setAttribute('UserName', '')
            sipUser.setAttribute('UserNumber', '')
            sipUser.setAttribute('approveName', '')
            if idx < len(self._accounts):
                extension = self._accounts[idx]
                sipUser.setAttribute('EnableAccount', '1')
                sipUser.setAttribute('Describe', extension.description)
                sipUser.setAttribute('Password', extension.secret)
                sipUser.setAttribute('UserName', extension.account)
                sipUser.setAttribute('UserNumber', extension.extension)
                sipUser.setAttribute('approveName', extension.account)
        
        try:
            self._writeContent(sConfigPath, dom.toxml())
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        dom.unlink()
        dom = None
        
        return True

    def _replaceXMLExternVariables(self, templatepath, sConfigFile):
        sConfigPath = self._tftpdir + '/' + sConfigFile
        
        # Cargar el DOM y sustituir las variables pertinentes
        dom = parse(templatepath)
        for programbutton in dom.getElementsByTagName('Programbutton'):
            idx = int(programbutton.getAttribute('id'))
            programbutton.setAttribute('Num', '')
            programbutton.setAttribute('Name', '')
            programbutton.setAttribute('SipAccounts', '0')
            programbutton.setAttribute('Type', '0')
            if idx < len(self._accounts):
                programbutton.setAttribute('SipAccounts', str(idx))
        
        try:
            self._writeContent(sConfigPath, dom.toxml())
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        dom.unlink()
        dom = None
        
        return True
