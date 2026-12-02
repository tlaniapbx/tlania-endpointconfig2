<?php
/*
 * Tlania PBX
 * Open Source IP Telephony and Unified Communications
 * https://github.com/tlaniapbx
 * Based on Issabel 5
 *
 * Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
/*
 * Prueba de regresión de la detección de cuentas registradas PJSIP del
 * módulo endpoint_configurator (Asterisk 21+ sin chan_sip).
 *
 * Cubre:
 *  - Eventos ContactList de PJSIPShowContacts: nombre del endpoint (o AOR de
 *    ObjectName), host IPv4 de la URI del contacto (alternativa ViaAddr), contactos
 *    inalcanzables omitidos, valores hostiles rechazados.
 *  - Alternativa PJSIPShowEndpoints (campo Contacts), análisis de iax2 show peers,
 *    eventos de otros ActionID ignorados.
 *  - paloEndpointScanStatus asigna las cuentas registradas desde la IP de un
 *    endpoint a ese endpoint (el código antiguo indexaba el resultado por tecnología
 *    en lugar de IP y nunca coincidía); pjsip cuenta contra max_sip_accounts.
 *  - paloSantoEndpoints::leerCuentasNoAsignadas() informa la IP de registro de
 *    una cuenta pjsip.
 *  - Sin advertencias, avisos ni deprecaciones de PHP (E_ALL).
 *
 * AGI_AsteriskManager y paloDB se reemplazan por simulaciones; no se necesita instalación de
 * Asterisk ni de base de datos.
 *
 * Uso: php tests/web_pjsip_test.php
 *        EPC_REPO=<otra copia> php tests/web_pjsip_test.php   (probar otro árbol)
 * Imprime una línea PASS/FAIL por aserción; termina con 1 cuando alguna aserción falla.
 * Los archivos temporales viven en un directorio nuevo bajo el directorio temporal del sistema y se
 * eliminan al salir.
 */

error_reporting(E_ALL);
$php_messages = array();
set_error_handler(function ($errno, $errstr, $errfile, $errline) {
    if (!(error_reporting() & $errno)) return true;
    $GLOBALS['php_messages'][] = "$errstr at ".basename($errfile).":$errline";
    return true;
});

$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$module = "$repo/modules/endpoint_configurator";
$scratch = rtrim(sys_get_temp_dir(), '/').'/epc-pjsip-'.bin2hex(random_bytes(6));
mkdir("$scratch/libs", 0700, TRUE);
register_shutdown_function(function () use ($scratch) { exec('rm -rf '.escapeshellarg($scratch)); });

$failures = 0;
function check($name, $ok, $detail = '')
{
    global $failures;
    echo ($ok ? 'PASS' : 'FAIL').": $name".((!$ok && $detail !== '') ? "\n  $detail" : '')."\n";
    if (!$ok) $failures++;
}

function section($name, callable $fn)
{
    $GLOBALS['php_messages'] = array();
    try {
        $fn();
    } catch (Throwable $e) {
        check("$name: checks ran without errors", FALSE,
            get_class($e).': '.$e->getMessage().' at '.basename($e->getFile()).':'.$e->getLine());
    }
    check("$name: no PHP warnings, notices or deprecations", count($GLOBALS['php_messages']) == 0,
        implode("\n  ", $GLOBALS['php_messages']));
}

/* ----------------------------------------------------------------- simulaciones */

file_put_contents("$scratch/libs/misc.lib.php", '<?php
if (!function_exists("_tr")) { function _tr($s) { return $s; } }
if (!function_exists("generarDSNSistema")) { function generarDSNSistema($u, $d, $b = "") { return "fake://$d"; } }
if (!function_exists("obtenerClaveAMIAdmin")) { function obtenerClaveAMIAdmin() { return "secret"; } }
');
set_include_path("$scratch".PATH_SEPARATOR.get_include_path());

$ami_actions = array();
$ami_events = array();
$ami_contacts_ok = TRUE;

// Sustituye a /var/lib/asterisk/agi-bin/phpagi-asmanager.php de tlaniaPBX
class AGI_AsteriskManager
{
    function connect($server = NULL, $username = NULL, $secret = NULL, $events = 'on')
    {
        $GLOBALS['ami_actions'][] = "connect $server $username events=$events";
        return TRUE;
    }
    function disconnect() {}
    function send_request($action, $parameters = array(), $retry = TRUE)
    {
        $GLOBALS['ami_actions'][] = $action;
        $id = isset($parameters['ActionID']) ? $parameters['ActionID'] : '';
        if ($action == 'PJSIPShowContacts') {
            if (!$GLOBALS['ami_contacts_ok']) return array('Response' => 'Error', 'Message' => 'Invalid/unknown command');
            $GLOBALS['ami_events'] = array(
                array('Event' => 'PeerStatus', 'Peer' => 'PJSIP/999'),
                array('Event' => 'ContactList', 'ActionID' => $id, 'ObjectName' => '101;@aa11',
                    'Endpoint' => '101', 'Uri' => 'sip:101@192.168.1.50:5060;ob', 'ViaAddr' => '192.168.1.50:5060',
                    'Status' => 'Reachable'),
                array('Event' => 'ContactList', 'ActionID' => $id, 'ObjectName' => '102;@bb22',
                    'Endpoint' => '102', 'Uri' => 'sip:102@192.168.1.50:5060', 'Status' => 'Unreachable'),
                array('Event' => 'ContactList', 'ActionID' => $id, 'ObjectName' => '103;@cc33',
                    'Endpoint' => '', 'Uri' => 'sip:103@[2001:db8::1]:5060', 'ViaAddr' => '192.168.1.51:5062',
                    'Status' => 'NonQualified'),
                array('Event' => 'ContactList', 'ActionID' => $id, 'ObjectName' => "104\r\nAction: Originate;@dd",
                    'Endpoint' => "104\r\nAction: Originate", 'Uri' => 'sip:104@192.168.1.52', 'Status' => 'Reachable'),
                array('Event' => 'ContactList', 'ActionID' => 'someone-else', 'Endpoint' => '105',
                    'Uri' => 'sip:105@192.168.1.53', 'Status' => 'Reachable'),
                array('Event' => 'ContactListComplete', 'ActionID' => $id, 'ListItems' => '4'),
            );
            return array('Response' => 'Success', 'EventList' => 'start');
        }
        if ($action == 'PJSIPShowEndpoints') {
            $GLOBALS['ami_events'] = array(
                array('Event' => 'EndpointList', 'ActionID' => $id, 'ObjectName' => '101',
                    'Contacts' => '101/sip:101@192.168.1.50:5060;ob,'),
                array('Event' => 'EndpointList', 'ActionID' => $id, 'ObjectName' => '106', 'Contacts' => ''),
                array('Event' => 'EndpointListComplete', 'ActionID' => $id),
            );
            return array('Response' => 'Success', 'EventList' => 'start');
        }
        return array('Response' => 'Error');
    }
    function wait_response($allow_timeout = FALSE, $return_on_event = FALSE)
    {
        $ev = array_shift($GLOBALS['ami_events']);
        return is_null($ev) ? array() : $ev;
    }
    function Command($command, $actionid = NULL)
    {
        $GLOBALS['ami_actions'][] = "Command $command";
        if ($command == 'iax2 show peers') return array('Response' => 'Success', 'data' =>
            "Name/Username    Host                 Mask             Port          Status\n".
            "2002             192.168.1.60    (D)  255.255.255.255  4569          OK (1 ms)\n".
            "2003             (Unspecified)   (D)  255.255.255.255  0             UNKNOWN\n");
        return array('Response' => 'Error', 'data' => 'No such command');
    }
}

class paloDB
{
    public $errMsg = '';
    public $writes = array();
    public $rowFn = NULL;
    public $tableFn = NULL;
    function __construct($dsn = NULL) {}
    function genQuery($sql, $params = array()) {
        if (preg_match('/^\s*(INSERT|UPDATE|DELETE)/i', $sql)) $this->writes[] = array($sql, $params);
        return TRUE;
    }
    function getFirstRowQuery($sql, $assoc = FALSE, $params = array()) {
        return $this->rowFn ? call_user_func($this->rowFn, $sql, $params) : array();
    }
    function fetchTable($sql, $assoc = FALSE, $params = array()) {
        return $this->tableFn ? call_user_func($this->tableFn, $sql, $params) : array();
    }
    function getLastInsertId() { return 1; }
    function beginTransaction() {}
    function commit() {}
    function rollBack() {}
}

require_once 'libs/misc.lib.php';
require_once "$module/libs/paloInterfaceSSE.class.php";
require_once "$module/libs/paloEndpointScanStatus.class.php";
require_once "$module/libs/paloSantoEndpoints.class.php";

function rows_sorted($rows)
{
    $r = array_map(function ($x) { return $x['tech'].'/'.$x['account'].'@'.$x['ip']; }, $rows);
    sort($r);
    return $r;
}

/* ----------------------------------------------------------------- tests */

section('pjsip parsing', function () {
    check('collector exists', function_exists('endpointconfigCollectRegistered'));
    if (!function_exists('endpointconfigCollectRegistered')) return;

    $GLOBALS['ami_contacts_ok'] = TRUE;
    $GLOBALS['ami_actions'] = array();
    $rows = endpointconfigCollectRegistered(new AGI_AsteriskManager());
    check('PJSIP contacts and IAX2 peers collected',
        rows_sorted($rows) === array('iax2/2002@192.168.1.60', 'pjsip/101@192.168.1.50', 'pjsip/103@192.168.1.51'),
        json_encode(rows_sorted($rows)));
    check('chan_sip commands not used', !in_array('Command sip show peers', $GLOBALS['ami_actions'], TRUE));

    $GLOBALS['ami_contacts_ok'] = FALSE;
    $rows = endpointconfigCollectRegistered(new AGI_AsteriskManager());
    check('PJSIPShowEndpoints fallback', rows_sorted($rows) === array('iax2/2002@192.168.1.60', 'pjsip/101@192.168.1.50'),
        json_encode(rows_sorted($rows)));
    $GLOBALS['ami_contacts_ok'] = TRUE;

    $byip = endpointconfigRegisteredByIP(array(array('tech' => 'pjsip', 'account' => '101', 'ip' => '10.0.0.5')));
    check('indexed by IP', isset($byip['10.0.0.5']['pjsip']) && $byip['10.0.0.5']['pjsip'] === array('101'), json_encode($byip));
    check('URI host parsing', endpointconfigUriHost('sip:101@10.1.2.3:5060;transport=udp') === '10.1.2.3'
        && endpointconfigUriHost('sip:10.1.2.3') === '10.1.2.3'
        && is_null(endpointconfigUriHost("sip:101@10.1.2.3\n")));
});

section('scan assigns registered accounts', function () {
    $db = new paloDB();
    $db->rowFn = function ($sql, $params) {
        if (strpos($sql, 'last_known_ipv4 = ?') !== FALSE)
            return ($params[0] == '192.168.1.50')
                ? array('endpoint_id' => 9, 'model_id' => 3, 'max_accounts' => 2) : array();
        return array();
    };
    $db->tableFn = function ($sql, $params) {
        if (strpos($sql, 'FROM model_properties') !== FALSE)
            return array(array('property_key' => 'max_sip_accounts', 'property_value' => '2'));
        return array();
    };
    $mon = new paloEndpointScanStatus();
    $rp = new ReflectionProperty('paloEndpointScanStatus', '_db');
    $rp->setValue($mon, $db);
    $rm = new ReflectionMethod('paloEndpointScanStatus', '_revisarCuentasRegistradasAsterisk');
    $rm->invoke($mon);
    $inserted = array();
    foreach ($db->writes as $w) if (strpos($w[0], 'INSERT INTO endpoint_account') === 0) $inserted[] = $w[1];
    check('pjsip account 101 registered from 192.168.1.50 assigned to endpoint 9',
        $inserted === array(array('pjsip', '101', 1, 9)), json_encode($db->writes));
});

section('unassigned accounts register IP', function () {
    $db = new paloDB();
    $db->tableFn = function ($sql, $params) {
        if (strpos($sql, 'FROM asterisk.devices') !== FALSE) return array(
            array('extension' => '101', 'account' => '101', 'tech' => 'pjsip', 'description' => 'A', 'registerip' => NULL),
            array('extension' => '106', 'account' => '106', 'tech' => 'pjsip', 'description' => 'B', 'registerip' => NULL),
        );
        return array();
    };
    $o = new paloSantoEndpoints();
    $rp = new ReflectionProperty('paloSantoEndpoints', '_db');
    $rp->setValue($o, $db);
    $r = $o->leerCuentasNoAsignadas();
    check('pjsip 101 shows its register IP', is_array($r) && $r[0]['registerip'] === '192.168.1.50', json_encode($r));
    check('unregistered 106 has no IP', is_array($r) && is_null($r[1]['registerip']));
});

exit($failures == 0 ? 0 : 1);
