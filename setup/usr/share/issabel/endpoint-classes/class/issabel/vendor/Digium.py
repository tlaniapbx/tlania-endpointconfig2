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
'''Digium phones are not supported on Asterisk 22/24.

The Digium vendor class configured the phones through DPMA (res_digium_phone):
it rewrote /etc/asterisk/res_digium_phone.conf and sip_general_custom.conf and
reloaded chan_sip. Asterisk 22/24 ships neither chan_sip nor a DPMA build, so
that support was removed (decision D4 of the EL10 port).

The class is kept so that endpoint rows still assigned to the Digium
manufacturer (databases upgraded from older versions) do not break the whole
configuration run: loading the vendor works, global configuration is a no-op,
and each Digium endpoint fails on its own with a clear error.
'''
import logging
from issabel.BaseEndpoint import BaseEndpoint

UNSUPPORTED_MESSAGE = ('Digium phones (DPMA, res_digium_phone) are not supported '
    'on Asterisk 22/24 - endpoint not configured')


class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Digium', amipool, dbpool, sServerIP, sIP, mac)

    def probeModel(self):
        logging.warning('Endpoint %s@%s: %s' % (self._vendorname, self._ip, UNSUPPORTED_MESSAGE))

    @staticmethod
    def updateGlobalConfig(serveriplist, amipool, endpoints):
        if len(endpoints) > 0:
            logging.warning('Digium: %s' % (UNSUPPORTED_MESSAGE,))
        return True

    @staticmethod
    def deleteGlobalContent(serveriplist, amipool, endpoints):
        return True

    def updateLocalConfig(self):
        logging.error('Endpoint %s@%s: %s' % (self._vendorname, self._ip, UNSUPPORTED_MESSAGE))
        return False
