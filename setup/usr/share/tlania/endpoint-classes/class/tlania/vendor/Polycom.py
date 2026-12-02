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
import tlania.BaseEndpoint
from tlania.BaseEndpoint import BaseEndpoint
import os
import errno

class Endpoint(BaseEndpoint):
    _global_serverip = None
    
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Polycom', amipool, dbpool, sServerIP, sIP, mac)
        if Endpoint._global_serverip == None:
            Endpoint._global_serverip = sServerIP
        elif Endpoint._global_serverip != sServerIP:
            logging.warning(('global server IP is %s but endpoint %s requires ' +
                'server IP %s - this endpoint might not work correctly.') %
                (Endpoint._global_serverip, sIP, sServerIP))

    # FIXME: actualmente no se conoce una forma de sondear el modelo del teléfono de forma remota

    @staticmethod
    def updateGlobalConfig(serveriplist, amipool, endpoints):
        '''Configuración de los endpoints Polycom (global):

        Las rutas son relativas al directorio TFTP de la plataforma (dir.tftp_root).
        La definición del servidor va en server.cfg
        La definición SIP global va en sip.cfg
        Requiere los directorios polycom/{logs,overrides,contacts}
        '''
        for sDir in ('/polycom/logs', '/polycom/overrides', '/polycom/contacts'):
            try:
                # Sin permiso de escritura para todos: el teléfono escribe solo en los archivos de registro y
                # de override creados previamente más abajo con modo 0o666.
                os.makedirs(tlania.BaseEndpoint.TFTP_DIR + sDir, 0o775)
            except OSError as e:
                # ignorar "already exists", volver a lanzar cualquier otro error
                if e.errno != errno.EEXIST: 
                    logging.error('Failed to create directory for Polycom - %s' % (str(e),))
                    return False
        vars = {
            'server_ip' : Endpoint._global_serverip,
            'phonesrv'  : BaseEndpoint._buildPhoneProv(Endpoint._global_serverip, 'Polycom', 'GLOBAL'),
        }
        
        for sConfigFile, sTemplate in (
            ('server.cfg', 'Polycom_global_server.tpl'),
            ('sip_1.cfg', 'Polycom_global_sip_1.tpl'),
            ('sip_2.cfg', 'Polycom_global_sip_2.tpl'),
            ):
            try:
                sConfigPath = tlania.BaseEndpoint.TFTP_DIR + '/' + sConfigFile
                BaseEndpoint._writeTemplate(sTemplate, vars, sConfigPath)
            except IOError as e:
                logging.error('Failed to write %s for Polycom - %s' % (sConfigFile, str(e),))
                return False
        return True

    def updateLocalConfig(self):
        '''Configuración de los endpoints Polycom (local):

        Deben crearse dos archivos por cada endpoint. El archivo XXXXXXXXXXXX.cfg
        hace referencia a server.cfg, sip.cfg y a la configuración detallada, que se
        escribe en XXXXXXXXXXXXreg.cfg. Aquí XXXXXXXXXXXX se reemplaza por la
        dirección MAC del teléfono en minúsculas.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify polycom-check-cfg {$IP}. Verificado con IP 330.
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        mac = self._mac.replace(':', '').lower()
        
        # Escribir los archivos de configuración
        sConfigFile = mac + '.cfg'
        sConfigPath = self._tftpdir + '/' + sConfigFile
        vars = {
            'config_filename'   :   mac + 'reg.cfg',
            'microbrowser_cfg'  :   mac + 'microbrowser.cfg',
        }
        if self._model in ('IP 301', 'IP 501', 'IP 601'):
            vars['sip_cfg'] = 'sip_1.cfg'
        else:
            vars['sip_cfg'] = 'sip_2.cfg'
        try:
            self._writeTemplate('Polycom_local_header.tpl', vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        vars = self._prepareVarList()
        sConfigFile = mac + 'reg.cfg'
        sConfigPath = self._tftpdir + '/' + sConfigFile
        try:
            self._writeTemplate('Polycom_local_reg.tpl', vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        sConfigFile = mac + 'microbrowser.cfg'
        sConfigPath = self._tftpdir + '/' + sConfigFile
        try:
            self._writeTemplate('Polycom_local_microbrowser.tpl', vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        # Crear archivos de registro útiles en los directorios estándar
        for logpath in (
            '/polycom/overrides/' + mac + '-phone.cfg',
            '/polycom/logs/' + mac + '-boot.log',
            '/polycom/logs/' + mac + '-app.log',):
            try:
                f = open(self._tftpdir + logpath, 'a')
                f.close()
                os.chmod(self._tftpdir + logpath, 0o666)
            except IOError as e:
                logging.error('Endpoint %s@%s failed to create logfile - %s' %
                    (self._vendorname, self._ip, str(e)))
                return False

        self._amireboot('polycom-check-cfg')
        self._unregister()
        self._setConfigured()
        return True
        