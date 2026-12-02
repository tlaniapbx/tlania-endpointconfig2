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
import http.client
import urllib.request
from tlania.BaseEndpoint import BaseEndpoint
from tlania.vendor import _webclient

class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Yealink', amipool, dbpool, sServerIP, sIP, mac)
        self._bridge = True
        
        # Zona horaria, desfase horario respecto a GMT
        self._timeZone = '%g' % (BaseEndpoint.getTimezoneOffset() / 3600.0)

    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'bridge' in param: self._bridge = param['bridge']
        if 'timezone' in param: self._timeZone = param['timezone']
        return True

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Yealink

        La interfaz web de administración de Yealink usa autenticación Basic para el control
        de acceso. El realm de autenticación expone el modelo del teléfono así:
        
        HTTP/1.0 401 Unauthorized
        Server: mini_httpd/1.19 19dec2003
        Date: Wed, 13 Feb 2013 22:54:25 GMT
        Cache-Control: no-cache,no-store
        WWW-Authenticate: Basic realm="Enterprise IP phone SIP-T20P"
        Content-Type: text/html; charset=%s
        Connection: close
        
        Si no hay información suficiente en el realm de autenticación, o si la
        petición a la URL no provoca una excepción 401 Unauthorized, se intenta
        recuperar el archivo de configuración mediante HTTP. Dentro del archivo binario
        hay una cadena "UserAgent = (Yealink) $MODEL $FW_VER" que se puede 
        usar para obtener el modelo del teléfono.
        
        '''
        sModel = None
        realm = None
        try:
            # Intentar provocar un 401 Unauthorized del servidor
            response = _webclient.urlopen('http://' + self._ip + '/cgi-bin/')
            htmlbody = _webclient.read_text(response)
            urlmatch = re.findall(r'<a href="(.+?)">', htmlbody, re.IGNORECASE)
            for url in urlmatch:
                response = _webclient.urlopen('http://' + self._ip + '/cgi-bin/' + url)
                htmlbody = _webclient.read_text(response)
        except _webclient.HTTPError as e:
            if e.code == 401 and 'WWW-Authenticate' in e.headers:
                m = re.search(r'realm="(.+)"', e.headers['WWW-Authenticate'])
                if m != None: realm = m.group(1)
                
                relist = (r'realm="Enterprise IP phone (.+)"', r'realm="Gigabit Color IP Phone (.+)"')                
                for regexp in relist:
                    m = re.search(regexp, e.headers['WWW-Authenticate'])
                    if m != None:
                        sModel = m.group(1)
                        break
                if sModel == None:
                    logging.warning('Endpoint %s@%s failed to identify model from WWW-Authenticate: %s' %
                            (self._vendorname, self._ip, e.headers['WWW-Authenticate']))
            else:
                logging.warning('Endpoint %s@%s failed to identify model from WWW-Authenticate: %s' %
                        (self._vendorname, self._ip, str(e)))
        except Exception as e:
            #print str(e)
            pass
        
        if sModel == None:
            if realm != None:
                # El 401 Unauthorized dio un realm poco útil. Intentar obtener la configuración del teléfono
                configSources = (
                    (
                        '/cgi-bin/ConfigManApp.com?Id=26',
                    ),            
                    (
                        '/cgi-bin/cgiServer.exx?command=msgSendMessage(%22app_vpPhone%22,%220x30007%22,%220%22,%221%22)',
                        '/cgi-bin/cgiServer.exx?command=getDownloadConfig(%221%22)',
                        '/cgi-bin/cgiServer.exx?download=/tmp/config.bin',
                    ),
                )
                for sourceList in configSources:
                    basic_auth_handler = urllib.request.HTTPBasicAuthHandler()
                    basic_auth_handler.add_password(
                        realm=realm,
                        uri='http://' + self._ip + '/',
                        user='admin',
                        passwd='admin')
                    opener = _webclient.build_opener(basic_auth_handler)
                    try:
                        for sourceUrl in sourceList:
                            response = opener.open('http://' + self._ip + sourceUrl)
                            # config.bin es binario: la decodificación reemplaza los
                            # bytes que no son texto, la línea ASCII UserAgent sobrevive
                            htmlbody = _webclient.read_text(response)
                            m = re.search(r'UserAgent\s*=\s*(Yealink)?\s*(\S+)', htmlbody)
                            if (m != None): sModel = m.group(2)
                    except _webclient.HTTPError as e:
                        if e.code != 404:
                            logging.warning('Endpoint %s@%s failed to identify model from WWW-Authenticate: %s' %
                                    (self._vendorname, self._ip, str(e)))
                            break
                    except Exception as e:
                        #print str(e)
                        break
                    if sModel != None: break
            else:
                # No se pudo provocar el 401 unauthorized. Firmware más reciente con inicio de sesión por formulario
                try:
                    response = _webclient.urlopen('http://' + self._ip + '/servlet?p=login&q=loginForm&jumpto=status')
                    htmlbody = _webclient.read_text(response)
                    m = re.search(r'T\("Enterprise IP phone (\S+)"\)', htmlbody, re.IGNORECASE)
                    if (m != None): sModel = m.group(1)
                except _webclient.HTTPError as e:
                    logging.warning('Endpoint %s@%s failed to identify model from form login: %s' %
                            (self._vendorname, self._ip, str(e)))
                except Exception as e:
                    #print str(e)
                    pass
        
        if sModel != None:
            # Quitar la 'P' final de SIP-T28P y VP530P
            if re.search(r'^SIP-T(\d+)P$', sModel):
                sModel = sModel[0:-1]
            if re.search(r'^VP(\d+)P$', sModel):
                sModel = sModel[0:-1]
            modelmap = {
                'SIP-T20': 'SIP-T20/T20P',
                'SIP-T22': 'SIP-T22/T22P',
                'SIP-T26': 'SIP-T26/T26P',
                'SIP-T28': 'SIP-T28/T28P',
            }
            if sModel in modelmap: sModel = modelmap[sModel]
            self._saveModel(sModel)

    def updateLocalConfig(self):
        '''Configuración de los endpoints Yealink (local):

        El archivo XXXXXXXXXXXX.cfg contiene la configuración SIP. Aquí 
        XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en minúsculas. El 
        formato del archivo es distinto para el SIP-T2x y el VP530, y la 
        diferencia se resuelve en las plantillas.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify reboot-yealink {$IP}
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        # Seleccionar la plantilla según el modelo del teléfono
        if self._model in ('VP530', 'SIP-T38G'):
            sTemplate = 'Yealink_local_VP530.tpl'
        else:
            sTemplate = 'Yealink_local_SIP-T2x.tpl'

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        sConfigFile = (self._mac.replace(':', '').lower()) + '.cfg'
        sConfigPath = self._tftpdir + '/' + sConfigFile
        vars = self._prepareVarList()
        vars.update({
            'enable_bridge'     :   int(self._bridge),
            'time_zone'         :   self._timeZone,
        })
        try:
            self._writeTemplate(sTemplate, vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        # Intentar forzar el aprovisionamiento ESTÁTICO hacia este servidor. Esto permite que
        # el sistema apunte el teléfono hacia nosotros aunque no seamos el DHCP maestro.
        # De lo contrario, el servidor DHCP podría tener que publicar la opción 160.
        if self._model in ('VP530', 'SIP-T38G'):
            success = self._setProvisioningServer_VP530()
        else:
            success = self._setProvisioningServer_SIPT2x()
        if not success: return False
        
        # Reiniciar el teléfono.
        self._amireboot('reboot-yealink')
        self._unregister()
        self._setConfigured()
        return True

    def _setProvisioningServer_SIPT2x(self):
        separator = 'þ'
        provvars = ('1','tftp://'+ self._serverip,'','********','','********',
                    '1','','00:00','00:00','','********','1','1','5','3', '', '1')

        # El firmware de Yealink es muy estricto con el orden de las variables 
        # del POST. La variable PAGEID debe aparecer *antes* de CONFIG_DATA.
        # Por lo tanto, urllib.urlencode() no puede usarse tal cual, porque 
        # coloca las variables en orden alfabético.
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
    
    def _setProvisioningServer_VP530(self):
        syspath = ''
        if self._model in ('VP530',):
            syspath = '/config/system/system.ini'
        elif self._model in ('SIP-T38G',):
            syspath = '/phone/config/system.ini'
        postvars = {
            'command'   :   'regSetString("' + syspath + '","AutoProvision","strServerURL","tftp://' + self._serverip +'")'
        }
        return self._doAuthPost('/cgi-bin/cgiServer.exx', postvars)
