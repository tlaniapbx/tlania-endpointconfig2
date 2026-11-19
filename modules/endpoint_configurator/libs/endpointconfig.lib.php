<?php
/* vim: set expandtab tabstop=4 softtabstop=4 shiftwidth=4:
  Codificación: UTF-8
  +----------------------------------------------------------------------+
  | Issabel version 5.0                                                  |
  | http://www.issabel.org                                               |
  +----------------------------------------------------------------------+
  | The contents of this file are subject to the General Public License  |
  | (GPL) Version 2 (the "License"); you may not use this file except in |
  | compliance with the License. You may obtain a copy of the License at |
  | http://www.opensource.org/licenses/gpl-license.php                   |
  +----------------------------------------------------------------------+
*/

/*
 * Helpers shared by the endpoint_configurator module: CSRF token, anchored
 * MAC/IPv4 validation, the private locations of the configuration progress
 * log and of the network scan socket, and the collection of the accounts
 * registered in Asterisk (PJSIP contacts and IAX2 peers) through AMI.
 */

if (!defined('ENDPOINTCONFIG_CSRF_KEY')) define('ENDPOINTCONFIG_CSRF_KEY', 'endpointconfig_csrf');
if (!defined('ENDPOINTCONFIG_AGI_MANAGER')) define('ENDPOINTCONFIG_AGI_MANAGER', '/var/lib/asterisk/agi-bin/phpagi-asmanager.php');

/* ------------------------------------------------------------------ CSRF */

/* Per-session token that every state-changing request must send back. */
function endpointconfigCsrfToken()
{
    if (!isset($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) || !is_string($_SESSION[ENDPOINTCONFIG_CSRF_KEY])
        || strlen($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) < 32) {
        $_SESSION[ENDPOINTCONFIG_CSRF_KEY] = bin2hex(random_bytes(32));
    }
    return $_SESSION[ENDPOINTCONFIG_CSRF_KEY];
}

function endpointconfigCsrfValid($token)
{
    return is_string($token) && $token !== ''
        && isset($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) && is_string($_SESSION[ENDPOINTCONFIG_CSRF_KEY])
        && $_SESSION[ENDPOINTCONFIG_CSRF_KEY] !== ''
        && hash_equals($_SESSION[ENDPOINTCONFIG_CSRF_KEY], $token);
}

/* Token sent by the request: header X-CSRF-Token or POST field (never the
 * query string, which reaches logs and Referer headers). */
function endpointconfigCsrfFromRequest()
{
    if (isset($_SERVER['HTTP_X_CSRF_TOKEN']) && is_string($_SERVER['HTTP_X_CSRF_TOKEN']))
        return $_SERVER['HTTP_X_CSRF_TOKEN'];
    if (isset($_POST[ENDPOINTCONFIG_CSRF_KEY]) && is_string($_POST[ENDPOINTCONFIG_CSRF_KEY]))
        return $_POST[ENDPOINTCONFIG_CSRF_KEY];
    return NULL;
}

/* Token of the event streams. EventSource can only send it in the URL, so it
 * is derived from the session token (HMAC: it cannot be turned back into the
 * write token) and only opens the read-only progress streams. */
function endpointconfigStreamToken()
{
    return hash_hmac('sha256', 'endpointconfig-event-stream', endpointconfigCsrfToken());
}

/* Actions that only read data: allowed with GET and without token. */
function endpointconfigReadOnlyActions()
{
    return array('loadModels', 'loadStatus', 'loadEndpoints', 'loadUnassignedAccounts',
        'getConfigLog', 'download');
}

/* Event streams: token required (query string allowed), any method. */
function endpointconfigStreamActions()
{
    return array('scanStatus', 'configStatus');
}

/*
 * Checks the request for $action. NULL means the main report page. Read-only
 * actions (and the loadDetails of each dialog) pass; every other action must
 * be a POST carrying the session token. Returns NULL when allowed, or the
 * error message.
 */
function endpointconfigCsrfGuard($action, $method = NULL)
{
    if (is_null($method))
        $method = isset($_SERVER['REQUEST_METHOD']) ? $_SERVER['REQUEST_METHOD'] : 'GET';
    if (is_null($action)) return NULL;
    if (!is_string($action)) return _tr('Invalid or missing security token. Reload the page and try again.');

    if (in_array($action, endpointconfigReadOnlyActions(), TRUE)
        || preg_match('/^\w+_loadDetails$/D', $action)) return NULL;

    if (in_array($action, endpointconfigStreamActions(), TRUE)) {
        $s = isset($_GET['endpointconfig_stream']) ? $_GET['endpointconfig_stream'] : NULL;
        $ok = endpointconfigCsrfValid(endpointconfigCsrfFromRequest())
            || (is_string($s) && isset($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) && is_string($_SESSION[ENDPOINTCONFIG_CSRF_KEY])
                && strlen($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) >= 32 && hash_equals(endpointconfigStreamToken(), $s));
        return $ok ? NULL : _tr('Invalid or missing security token. Reload the page and try again.');
    }

    if (strtoupper((string)$method) !== 'POST')
        return _tr('This action requires a POST request');
    if (!endpointconfigCsrfValid(endpointconfigCsrfFromRequest()))
        return _tr('Invalid or missing security token. Reload the page and try again.');
    return NULL;
}

/* Hidden form field carrying the token. */
function endpointconfigCsrfInput()
{
    return "<input type='hidden' name='".ENDPOINTCONFIG_CSRF_KEY."' value='".
        htmlspecialchars(endpointconfigCsrfToken(), ENT_QUOTES, 'UTF-8')."' />";
}

/* ------------------------------------------------------------ validation */

/* MAC address as stored by the module: six hex pairs separated by colons. */
function endpointconfigValidMac($s)
{
    return is_string($s) && preg_match('/^([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}$/D', $s) === 1;
}

/* Dotted-quad IPv4 address, every octet 0-255, nothing else. */
function endpointconfigValidIPv4($s)
{
    if (!is_string($s) || preg_match('/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/D', $s, $regs) !== 1)
        return FALSE;
    for ($i = 1; $i <= 4; $i++) if ((int)$regs[$i] > 255) return FALSE;
    return TRUE;
}

/* Network to scan: IPv4/prefix, first octet not 0, prefix 0-32. */
function endpointconfigValidScanMask($s)
{
    if (!is_string($s) || preg_match('/^([0-9.]+)\/(\d{1,2})$/D', $s, $regs) !== 1) return FALSE;
    if (!endpointconfigValidIPv4($regs[1]) || (int)$regs[1] == 0) return FALSE;
    return ((int)$regs[2] <= 32);
}

/* ------------------------------------------------- session client state */

/* Value of $key in the server-side client state of $module_name, or NULL. */
function endpointconfigSessionState($module_name, $key)
{
    if (!isset($_SESSION[$module_name]) || !is_array($_SESSION[$module_name])) return NULL;
    if (!isset($_SESSION[$module_name]['estadoCliente']) || !is_array($_SESSION[$module_name]['estadoCliente']))
        return NULL;
    return isset($_SESSION[$module_name]['estadoCliente'][$key])
        ? $_SESSION[$module_name]['estadoCliente'][$key] : NULL;
}

/* Socket of the network scan still running for this session, or NULL. The
 * scan daemon removes its private directory when it ends; a session whose
 * scan ended without the browser following its progress is cleared here, so
 * it does not block later scans or configurations until logout. */
function endpointconfigActiveScanSocket($module_name)
{
    $sock = endpointconfigSessionState($module_name, 'scanSocket');
    if (is_null($sock)) return NULL;
    if (endpointconfigIsScanSocketPath($sock) && is_dir(dirname($sock))) return $sock;
    endpointconfigClearScanSocket($module_name);
    return NULL;
}

/* Progress log of the endpoint configuration still running for this session,
 * or NULL. A configuration that ended without the browser following its
 * progress is finished here like the progress stream does: $onFinished gets
 * the whole log (stored as the last log), the file is removed and the state
 * cleared, so it does not block later scans or configurations until logout. */
function endpointconfigActiveConfigLog($module_name, $onFinished = NULL)
{
    $log = endpointconfigSessionState($module_name, 'configLog');
    if (is_null($log)) return NULL;
    if (endpointconfigIsConfigLogPath($log) && is_file($log)) {
        $s = (string)@file_get_contents($log);
        if (strpos($s, 'END ENDPOINT CONFIGURATION') === FALSE) return $log;
        if (is_callable($onFinished)) call_user_func($onFinished, $s);
        @unlink($log);
    }
    $_SESSION[$module_name]['estadoCliente']['configLog'] = NULL;
    $_SESSION[$module_name]['estadoCliente']['logOffset'] = 0;
    return NULL;
}

function endpointconfigClearScanSocket($module_name)
{
    if (isset($_SESSION[$module_name]['estadoCliente']) && is_array($_SESSION[$module_name]['estadoCliente']))
        $_SESSION[$module_name]['estadoCliente']['scanSocket'] = NULL;
}

/* ----------------------------------------- configuration progress log */

/* Private directory (0700, owned by the web server user) for progress logs. */
function endpointconfigPrivateDir()
{
    return rtrim(sys_get_temp_dir(), '/').'/issabel-endpointconfig';
}

function endpointconfigProcessUid()
{
    return function_exists('posix_geteuid') ? posix_geteuid() : NULL;
}

/* Creates or checks the private directory; returns its path or NULL. */
function endpointconfigEnsurePrivateDir()
{
    $dir = endpointconfigPrivateDir();
    if (!file_exists($dir) && !is_link($dir)) {
        $old = umask(077);
        @mkdir($dir, 0700);
        umask($old);
    }
    clearstatcache(TRUE, $dir);
    if (is_link($dir) || !is_dir($dir)) return NULL;
    $uid = endpointconfigProcessUid();
    if (!is_null($uid) && fileowner($dir) !== $uid) return NULL;
    if ((fileperms($dir) & 0077) != 0 && !@chmod($dir, 0700)) return NULL;
    return $dir;
}

/* TRUE when $path names a progress log this module creates (tempnam). */
function endpointconfigIsConfigLogPath($path)
{
    if (!is_string($path)) return FALSE;
    $dir = endpointconfigPrivateDir();
    if (preg_match('#^'.preg_quote($dir, '#').'/endpointconfig-[A-Za-z0-9]{6,32}$#D', $path) !== 1)
        return FALSE;
    return !is_link($path) && (!file_exists($path) || is_file($path));
}

/* New empty progress log in the private directory, or NULL. */
function endpointconfigNewConfigLog()
{
    $dir = endpointconfigEnsurePrivateDir();
    if (is_null($dir)) return NULL;
    $path = @tempnam($dir, 'endpointconfig-');
    if ($path === FALSE) return NULL;
    if (!endpointconfigIsConfigLogPath($path)) {
        // tempnam() fell back to another directory: never use that file
        if (dirname($path) === $dir) @unlink($path);
        return NULL;
    }
    return $path;
}

/* ---------------------------------------------------- scan control socket */

/*
 * TRUE when $path is a detect_endpoints control socket. detect_endpoints (run
 * as root through issabel-helper) prints the socket path on the first line of
 * its output; the socket lives in a private mkdtemp directory:
 * /run/detect_endpoints-XXXXXXXX/scan.sock (dir 0710 root:asterisk, socket
 * 0660). Any other location, a symlink or a non-socket file is refused.
 */
function endpointconfigIsScanSocketPath($path)
{
    if (!is_string($path)) return FALSE;
    if (preg_match('#\A/run/detect_endpoints-[A-Za-z0-9_]{8}/scan\.sock\z#', $path) !== 1) return FALSE;
    if (is_link($path) || is_link(dirname($path))) return FALSE;
    return (!file_exists($path) || filetype($path) === 'socket');
}

/* ------------------------------------------------ registered accounts */

/* Bucket used for the per-tech account limits: pjsip shares the SIP limit. */
function endpointconfigTechBucket($tech)
{
    return ($tech == 'pjsip') ? 'sip' : $tech;
}

/* Host part (IPv4 only) of a SIP URI such as sip:101@192.168.1.50:5060;ob */
function endpointconfigUriHost($uri)
{
    if (!is_string($uri)) return NULL;
    if (preg_match('/^<?sips?:(?:[^@;>]*@)?([0-9.]+)(?::\d+)?(?:[;>?].*)?$/Ds', $uri, $regs) !== 1)
        return NULL;
    return endpointconfigValidIPv4($regs[1]) ? $regs[1] : NULL;
}

/* Host part of a ViaAddr value such as 192.168.1.50:5060 */
function endpointconfigViaHost($via)
{
    if (!is_string($via) || preg_match('/^([0-9.]+)(?::\d+)?$/D', trim($via), $regs) !== 1) return NULL;
    return endpointconfigValidIPv4($regs[1]) ? $regs[1] : NULL;
}

/* Account names as used by issabelPBX devices (no separators, no spaces). */
function endpointconfigValidAccountName($s)
{
    return is_string($s) && preg_match('/^[A-Za-z0-9_.+*#-]{1,80}$/D', $s) === 1;
}

/*
 * Rows array(tech, account, ip) from the ContactList events of
 * PJSIPShowContacts. Unreachable or removed contacts are skipped.
 */
function endpointconfigParsePJSIPContacts(array $events)
{
    $rows = array();
    foreach ($events as $ev) {
        if (!is_array($ev) || !isset($ev['Event']) || strcasecmp($ev['Event'], 'ContactList') != 0) continue;
        $status = isset($ev['Status']) ? $ev['Status'] : '';
        if (in_array($status, array('Unreachable', 'Unavailable', 'Removed'), TRUE)) continue;

        $account = (isset($ev['Endpoint']) && trim($ev['Endpoint']) !== '') ? trim($ev['Endpoint']) : NULL;
        if (is_null($account) && isset($ev['ObjectName'])) {
            $p = explode(';@', $ev['ObjectName'], 2);
            $account = trim($p[0]);
        }
        if (!endpointconfigValidAccountName($account)) continue;

        $ip = isset($ev['Uri']) ? endpointconfigUriHost($ev['Uri']) : NULL;
        if (is_null($ip) && isset($ev['ViaAddr'])) $ip = endpointconfigViaHost($ev['ViaAddr']);
        if (is_null($ip)) continue;

        $rows[] = array('tech' => 'pjsip', 'account' => $account, 'ip' => $ip);
    }
    return $rows;
}

/*
 * Fallback: rows from the EndpointList events of PJSIPShowEndpoints, whose
 * Contacts field lists "aor/uri," pairs of the registered contacts.
 */
function endpointconfigParsePJSIPEndpoints(array $events)
{
    $rows = array();
    foreach ($events as $ev) {
        if (!is_array($ev) || !isset($ev['Event']) || strcasecmp($ev['Event'], 'EndpointList') != 0) continue;
        $account = isset($ev['ObjectName']) ? trim($ev['ObjectName']) : NULL;
        if (!endpointconfigValidAccountName($account) || !isset($ev['Contacts'])) continue;
        foreach (explode(',', $ev['Contacts']) as $c) {
            $c = trim($c);
            if ($c === '') continue;
            $p = explode('/', $c, 2);
            if (count($p) < 2) continue;
            $ip = endpointconfigUriHost($p[1]);
            if (!is_null($ip)) $rows[] = array('tech' => 'pjsip', 'account' => $account, 'ip' => $ip);
        }
    }
    return $rows;
}

/* Rows from the text of "iax2 show peers" (peers with status OK). */
function endpointconfigParseIAX2Peers($text)
{
    $rows = array();
    if (!is_string($text)) return $rows;
    foreach (explode("\n", $text) as $s) {
        // 2002   127.0.0.1  (D)  255.255.255.255  40001    OK (1 ms)
        $l = preg_split('/\s+/', trim($s));
        if (count($l) > 5 && endpointconfigValidIPv4($l[1]) && $l[5] == 'OK') {
            $p = explode('/', $l[0]);
            if (endpointconfigValidAccountName($p[0]))
                $rows[] = array('tech' => 'iax2', 'account' => $p[0], 'ip' => $l[1]);
        }
    }
    return $rows;
}

/*
 * Runs an AMI list action and returns its item events, or NULL when the
 * action is refused. Events are read until the completion event.
 */
function endpointconfigAmiList($astman, $action, $itemEvent, $completeEvent, $maxEvents = 20000)
{
    $actionid = 'endpointconfig-'.bin2hex(random_bytes(6));
    $r = $astman->send_request($action, array('ActionID' => $actionid));
    if (!is_array($r) || !isset($r['Response']) || $r['Response'] != 'Success') return NULL;

    $events = array();
    $empty = 0;
    for ($i = 0; $i < $maxEvents; $i++) {
        $ev = $astman->wait_response(TRUE, TRUE);
        if (!is_array($ev) || count($ev) <= 0) {
            if (++$empty >= 3) break;   // timeout or closed connection
            continue;
        }
        if (!isset($ev['Event'])) continue;
        if (isset($ev['ActionID']) && $ev['ActionID'] !== $actionid) continue;
        if (strcasecmp($ev['Event'], $completeEvent) == 0) break;
        if (strcasecmp($ev['Event'], $itemEvent) == 0) $events[] = $ev;
    }
    return $events;
}

/*
 * Accounts registered in Asterisk as rows array(tech, account, ip): PJSIP
 * contacts (PJSIPShowContacts, falling back to PJSIPShowEndpoints) and IAX2
 * peers. chan_sip is not used (Asterisk 21+ has no chan_sip).
 */
function endpointconfigCollectRegistered($astman)
{
    $rows = array();
    $events = endpointconfigAmiList($astman, 'PJSIPShowContacts', 'ContactList', 'ContactListComplete');
    if (is_array($events)) {
        $rows = array_merge($rows, endpointconfigParsePJSIPContacts($events));
    } else {
        $events = endpointconfigAmiList($astman, 'PJSIPShowEndpoints', 'EndpointList', 'EndpointListComplete');
        if (is_array($events)) $rows = array_merge($rows, endpointconfigParsePJSIPEndpoints($events));
    }

    $r = $astman->Command('iax2 show peers');
    if (is_array($r) && isset($r['data']) && (!isset($r['Response']) || $r['Response'] != 'Error'))
        $rows = array_merge($rows, endpointconfigParseIAX2Peers($r['data']));
    return $rows;
}

/* array(ip => array(tech => list of accounts)) */
function endpointconfigRegisteredByIP(array $rows)
{
    $r = array();
    foreach ($rows as $row) {
        if (!isset($r[$row['ip']]))
            $r[$row['ip']] = array('sip' => array(), 'iax2' => array(), 'pjsip' => array());
        if (!in_array($row['account'], $r[$row['ip']][$row['tech']], TRUE))
            $r[$row['ip']][$row['tech']][] = $row['account'];
    }
    return $r;
}

/* array(tech => array(account => ip)) */
function endpointconfigRegisteredByAccount(array $rows)
{
    $r = array('sip' => array(), 'iax2' => array(), 'pjsip' => array());
    foreach ($rows as $row) $r[$row['tech']][$row['account']] = $row['ip'];
    return $r;
}

/* Logged-in AMI connection to the local Asterisk (events off), or NULL. */
function endpointconfigAmiConnect()
{
    if (!class_exists('AGI_AsteriskManager') && is_file(ENDPOINTCONFIG_AGI_MANAGER))
        require_once ENDPOINTCONFIG_AGI_MANAGER;
    if (!class_exists('AGI_AsteriskManager') || !function_exists('obtenerClaveAMIAdmin')) return NULL;
    $astman = new AGI_AsteriskManager();
    if (!$astman->connect('127.0.0.1', 'admin', obtenerClaveAMIAdmin(), 'off')) return NULL;
    return $astman;
}

/* Registered accounts from the local Asterisk, or NULL when AMI is unavailable. */
function endpointconfigRegisteredAccounts()
{
    $astman = endpointconfigAmiConnect();
    if (is_null($astman)) return NULL;
    $rows = endpointconfigCollectRegistered($astman);
    $astman->disconnect();
    return $rows;
}
?>
