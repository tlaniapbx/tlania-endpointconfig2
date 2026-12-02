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
from tlania.BaseEndpoint import BaseEndpoint
import tlania.vendor.Escene
import socket
import http.client
import re
import xml.dom.minidom
import paramiko
from tlania.vendor import _webclient
from tlania.vendor._webclient import urlencode

class Endpoint(tlania.vendor.Escene.Endpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'RCA', amipool, dbpool, sServerIP, sIP, mac)
        self._bridge = False
        self._timeZone = 12

    def probeModel(self):
        ''' Sondea el modelo específico del teléfono RCA (que no es un Escene con otra marca)

        Se envía una petición HTTP al teléfono. La pantalla de bienvenida expone el
        modelo del teléfono. 
        '''
        sModel = None
        try:
            response = _webclient.urlopen('http://' + self._ip + '/console/start')
            htmlbody = _webclient.read_text(response)
            if response.code == 200:
                # Ajustes del RCA IP150 (Glass.GB.2.0/4085)
                m = re.search(r'RCA (\w+)', htmlbody)
                if m != None: sModel = m.group(1)
        except _webclient.HTTPError as e:
            if e.code == 401 and 'WWW-Authenticate' in e.headers:
                m = re.search(r'realm="RCA (\w+)"', e.headers['WWW-Authenticate'])
                if m != None:
                    sModel = m.group(1)
        except Exception as e:
            pass

        if sModel != None: self._saveModel(sModel)

    def updateLocalConfig(self):
        if self._model in ('IP150',):
            return self._updateLocalConfig_IP150()
        elif self._model in ('IP160s',):
            return self._updateLocalConfig_IP160s()
        else:
            return self._updateLocalConfig_Escene(
                        self._endpointdir + '/tpl/RCA_template.xml',
                        self._endpointdir + '/tpl/RCA_Extern_template.xml')
        
    
    def _updateLocalConfig_IP150(self):
        '''Configuración de los endpoints RCA IP150 (local)

        El archivo voip-XXXXXXXXXXXX.xml contiene la configuración SIP en texto plano. 
        Aquí XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en minúsculas. 
        Tras escribir el archivo XML es necesario configurar el aprovisionamiento
        estático mediante un único POST autenticado y luego simular una 
        restauración de la configuración mediante otro POST. Esto aplica los cambios
        de inmediato.
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        sConfigFile = 'voip-' + (self._mac.replace(':', '').lower()) + '.xml'
        sConfigPath = self._tftpdir + '/' + sConfigFile
        
        # Guardar el contenido XML para el POST, escribir en el directorio TFTP
        xmlcontent = self._buildXMLConfig()
        try:
            self._writeContent(sConfigPath, xmlcontent)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        
        # Enviar la configuración XML al teléfono por HTTP
        if not self._sendPhoneConfiguration(xmlcontent):
            return False
        
        self._unregister()
        self._setConfigured()
        return True

    def _buildXMLConfig(self):
        stdvars = self._prepareVarList()
        
        # Construir el DOM desde cero.
        dom = xml.dom.minidom.parseString('<configuration/>')
        xml_system = dom.createElement('system')
        
        # Los siguientes valores se dejan vacíos
        for s in ('address1', 'address2', 'address3', 'city', 'state', 'zip',\
                  'country', 'company', 'appStoreUserName'):
            self._addSetting(dom, xml_system, s, '')
        
        # Establecer los ajustes de todo el endpoint
        self._addSetting(dom, xml_system, 'dhcp_option_protocol', 'TFTP')
        if self._dhcp:
            self._addSetting(dom, xml_system, 'dhcp', 'T')
        else:
            self._addSetting(dom, xml_system, 'dhcp', 'F')
            self._addSetting(dom, xml_system, 'static', stdvars['static_ip'])
            self._addSetting(dom, xml_system, 'netMask', stdvars['static_mask'])
            self._addSetting(dom, xml_system, 'gateway', stdvars['static_gateway'])
            self._addSetting(dom, xml_system, 'dns1', stdvars['static_dns1'])
            if stdvars['static_dns2'] != None:
                self._addSetting(dom, xml_system, 'dns2', stdvars['static_dns2'])
        self._addSetting(dom, xml_system, 'displayName', stdvars['sip'][0].description)
        self._addSetting(dom, xml_system, 'displayNumber', stdvars['sip'][0].extension)
        self._addSetting(dom, xml_system, 'timeZone', 'America/Bogota')
        dom.documentElement.appendChild(xml_system)

        
        # Establecer los ajustes del endpoint
        xml_voip = dom.createElement('voip')
        for account in stdvars['sip']:
            xml_line = dom.createElement('line')
            self._addSetting(dom, xml_line, 'description', account.description)
            self._addSetting(dom, xml_line, 'username', account.account)
            self._addSetting(dom, xml_line, 'password', account.secret)
            self._addSetting(dom, xml_line, 'server', stdvars['server_ip'])
            for s in ('authUsername', 'domain', 'voiceMail'):
                self._addSetting(dom, xml_line, s, '')
            self._addSetting(dom, xml_line, 'outboundTransferAllowed', 'T')
            xml_voip.appendChild(xml_line)        
        dom.documentElement.appendChild(xml_voip)

        xmlcontent = dom.toxml('UTF-8')
        dom.unlink()
        dom = None
        return xmlcontent

    def _addSetting(self, dom, xml_container, name, value):
        xml_setting = dom.createElement('setting')
        xml_setting.setAttribute('name', name)
        xml_setting.setAttribute('value', value)
        xml_container.appendChild(xml_setting)

    def _sendPhoneConfiguration(self, xmlcontent):
        try:
            # Iniciar sesión en la interfaz
            opener = _webclient.cookie_opener()
            response = opener.open('http://' + self._ip + '/console/j_security_check',
                urlencode({
                    'submit' : 'Login',
                    'j_username' : self._http_username,
                    'j_password' : self._http_password
                }))
            body = _webclient.read_text(response)
            if not '/console/start' in body:
                logging.error('Endpoint %s@%s - j_security_check failed login' %
                    (self._vendorname, self._ip))
                return False
            
            # Construir una petición personalizada con datos de formulario
            boundary = '------------------ENDPOINTCONFIG'
            postdata = _webclient.multipart_body(boundary, [
                (['Content-Disposition: form-data; name="COMMAND"'], 'RX'),
                (['Content-Disposition: form-data; name="RX"; filename="config.xml"',
                  'Content-Type: text/xml'],
                 xmlcontent),
            ])
            filerequest = _webclient.Request(
                'http://' + self._ip + '/console/configuration',
                postdata, {'Content-Type': 'multipart/form-data; boundary=' + boundary})
            # Se sabe que la restauración de la configuración del teléfono se cuelga durante 25-30 segundos
            response = opener.open(filerequest, timeout=40)
            body = _webclient.read_text(response)
                
            if not 'Configuration restore complete' in body:
                logging.error('Endpoint %s@%s - configuration post failed' %
                    (self._vendorname, self._ip))
                return False
            
            # Intentar establecer solo el servidor de aprovisionamiento
            response = opener.open('http://' + self._ip + '/console/general',
                urlencode({
                    'COMMAND' : 'AP',
                    '@p.provisioningServer' : self._serverip,
                    '@dhcp_option_protocol' : 'TFTP'
                }))
            body = _webclient.read_text(response)
            
            # Dado que la interfaz web NO aplica de inmediato los cambios
            # de red, necesitamos ir en bruto y entrar por ssh al teléfono. Además,
            # si estamos cambiando el ajuste de red de DHCP a estática o 
            # viceversa, esperamos que la conexión SSH se desconecte a
            # mitad de la actualización. Un timeout de 5 segundos debería bastar.
            if self._dhcp:
                command = '/root/dhcp-configure.sh'
            else:
                dns2 ='none'
                if self._static_dns2 != None:
                    dns2 = self._static_dns2
                command = '/root/staticip-configure.sh %s %s %s %s %s' %\
                    (self._static_ip, self._static_mask, self._static_gw, self._static_dns1, dns2)
            ssh = paramiko.SSHClient()
            # Los teléfonos regeneran su clave de host al restablecer de fábrica y no hay
            # lista de claves confiables contra la cual verificar: se aceptan claves desconocidas y se registra una
            # advertencia (WarningPolicy), como siempre hizo el configurador de endpoints.
            ssh.set_missing_host_key_policy(paramiko.WarningPolicy())
            ssh.connect(self._ip, username=self._ssh_username, password=self._ssh_password, timeout=5)
            stdin, stdout, stderr = ssh.exec_command(command)
            stdout.channel.settimeout(5)
            try:
                s = stdout.read()
                logging.info('Endpoint %s@%s - answer follows:\n%s' %
                    (self._vendorname, self._ip, s.decode('utf-8', 'replace'),))
            except socket.error as e:
                pass
            ssh.close()
            return True
        except paramiko.AuthenticationException as e:
            logging.error('Endpoint %s@%s failed to authenticate ssh - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except paramiko.SSHException as e:
            logging.error('Endpoint %s@%s ssh failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except _webclient.URLError as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except (socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

    def _updateLocalConfig_IP160s(self):
        # La configuración de este teléfono es verbosa en la red. 
        
        # No porque requiera autenticación Digest...
        # ...sino porque no hay manera de enviar toda la 
        # configuración de una vez, como un archivo de configuración. Por lo tanto
        # el siguiente código necesita enviar cada parte de la configuración en una
        # petición separada:
        
        # Eliminar cada una de las configuraciones de cuenta existentes, una por una:
        for idx in range(self._max_sip_accounts, -1, -1):
            if not self._doAuthGet('/cgi-bin/cgiwebgen.cgi?PageId=5&account_id=%d' % (idx,)):
                return False
        
        # Ahora, enviar de nuevo las nuevas configuraciones de cuenta, una por una:
        stdvars = self._prepareVarList()
        postvars = [
            ('PageId', '55'),
            ('h_account_id', None),
            ('o_AccountActive', '1'),
            ('t_AccountName', None),
            ('t_SipServer', stdvars['server_ip']),
            ('t_SipServerPort', '5060'),
            ('t_UserName', None),
            ('t_RegisteredName', None),
            ('t_Password', None),
            ('o_EnableOutProxyServer', '0'),
            ('t_OutProxyServer', ''),
            ('t_OutProxyServerPort', '5060'),
            ('t_NetVoiceMailAccessNum', ''),
            ('o_Codec0', '9'),
            ('o_Codec1', '0'),
            ('o_Codec2', '8'),
            ('o_Codec3', '18'),
            ('o_Codec4', '2'),
            ('o_Codec5', '98'),
            ('o_Codec6', '99'),
            ('o_Codec7', '-1'),
            ('o_Transport', '0'),
            ('t_UdpPort', '5060'),
            ('t_TcpPort', '5060'),
            ('t_TlsPort', '5060'),
            ('o_DtmfMode', '2'),
            ('o_FwdAlways', '0'),
            ('t_FwdAlwaysTarget', ''),
            ('t_FwdAlwaysOn', ''),
            ('t_FwdAlwaysOff', ''),
            ('o_FwdNoAns', '0'),
            ('t_FwdNoAnsAfterRingTime', '5'),
            ('t_FwdNoAnsTarget', ''),
            ('t_FwdNoAnsOn', ''),
            ('t_FwdNoAnsOff', ''),
            ('o_FwdBusy', '0'),
            ('t_FwdBusyTarget', ''),
            ('t_FwdBusyOn', ''),
            ('t_FwdBusyOff', ''),
            ('o_EnableDnd', '0'),
            ('t_DndOn', ''),
            ('t_DndOff', ''),
            ('o_ConferenceType', '0'),
            ('t_ConferenceURI', ''),
            ('o_EnableStun', '0'),
            ('t_StunAddr', ''),
            ('t_StunPort', '3478'),
            ('o_VoiceEncrypt', '0'),
            ('o_Unreg_Single_Contact', '0'),
            ('t_LoginExpireSeconds', '3600'),
            ('o_SubscribeForMwi', '1'),
            ('t_MWI_Subscribe_Expiry', '3600'),
            ('o_UseNaptr', '0'),
            ('o_UsePrack', '0'),
            ('o_Update', '0'),
            ('o_UseSessionTimer', '0'),
            ('o_broadsoft_profile', '0'),
            ('o_Callee_ID', '1'),
            ('t_SiteIp', '0.0.0.0'),
            ('o_udpKeepAliveEnable', '1'),
            ('t_udpKeepAliveTimeout', '30'),
            ('o_featureKeySyncEnable', '0'),
        ]
        for idx in range(len(stdvars['sip'])):
            self._updateList(postvars, {
                'h_account_id': idx,
                't_AccountName': stdvars['sip'][idx].description,
                't_UserName': stdvars['sip'][idx].account,
                't_RegisteredName': stdvars['sip'][idx].account,
                't_Password': stdvars['sip'][idx].secret,
            })
            if not self._doAuthPostIP160s('/cgi-bin/cgiwebgen.cgi', postvars):
                return False
        
        # Enviar la configuración de red AL FINAL
        if self._dhcp:
            postvars = [
                ('PageId', '54'),
                ('r_dhcp', 'wantype_dhcp'),
            ]
        else:
            postvars = [
                ('PageId', '54'),
                ('r_static_ip', 'wantype_static_ip'),
                ('t_wan_ip', stdvars['static_ip']),
                ('t_subnet_mask', stdvars['static_mask']),
                ('t_gateway', stdvars['static_gateway']),
                ('t_pri_dns', stdvars['static_dns1']),
                ('t_sec_dns', ''),
            ]
            if stdvars['static_dns2'] != None:
                self._updateList(postvars, { 't_sec_dns': stdvars['static_dns2'] })
        if not self._doAuthPostIP160s('/cgi-bin/cgiwebgen.cgi', postvars):
            return False
        
        self._unregister()
        self._setConfigured()
        return True

    def _updateList(self, postvars, updatevars):
        for i in range(len(postvars)):
            if postvars[i][0] in updatevars:
                postvars[i] = (postvars[i][0], updatevars[postvars[i][0]])
    
    def _doAuthPostIP160s(self, urlpath, postvars):
        '''Envía una petición POST al teléfono IP160s, de la forma especial que requiere.

        El firmware del IP160s tiene una implementación deficiente del procesamiento de
        peticiones POST. Al procesar una petición POST, el firmware espera que cada una de
        las variables del formulario aparezca en una posición específica de la cadena
        de codificación que envía el navegador, en lugar de apoyarse en la estructura
        clave/valor que implica el protocolo de codificación. Este firmware funciona
        con los navegadores web ordinarios porque, por pura casualidad, envían
        las variables en el orden del formulario. Sin embargo, si se usa urllib para codificar un
        diccionario ordinario de variables, no hay garantía de orden (en
        Python 2.4) y las variables se envían desordenadas. El firmware
        establece entonces las variables según la posición recibida, lo que resulta
        en una configuración dañada.

        Un OrderedDict sería ideal para esto, pero por ahora se construye manualmente
        un arreglo de tuplas de 2 elementos y se usa para codificar los datos del POST.
        '''
        postdata = []
        for tuple in postvars:
            postdata.append(_webclient.quote_plus(tuple[0]) + '=' + _webclient.quote_plus(str(tuple[1])))
        return self._doAuthPost(urlpath, '&'.join(postdata))
