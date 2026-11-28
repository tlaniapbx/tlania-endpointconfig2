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
 * Los flujos de eventos del configurador de endpoints (scanStatus, configStatus)
 * esperaban eventos con la sesión PHP abierta, es decir, bloqueada: toda otra
 * petición del mismo usuario a Tlania se bloqueaba hasta por dos minutos. El bloqueo
 * ahora se libera durante la espera y la sesión se reabre (sin enviar
 * cabeceras de nuevo) para leer el estado actual y almacenar el nuevo hash.
 * Ejecutar: php tests/web_sse_lock_test.php   (salida 1 ante cualquier fallo)
 */
$fails = 0;
function check($name, $ok, $detail = '')
{
    global $fails;
    echo ($ok ? 'PASS' : 'FAIL').": $name".((!$ok && $detail !== '') ? "\n  $detail" : '')."\n";
    if (!$ok) $fails++;
}
$module = dirname(__DIR__).'/modules/endpoint_configurator';
$scratch = sys_get_temp_dir().'/epc-sse-lock-'.bin2hex(random_bytes(6));
mkdir($scratch, 0700);
register_shutdown_function(function () use ($scratch) { exec('rm -rf '.escapeshellarg($scratch)); });

// Sustitutos del framework, encontrados mediante include_path como libs/*.php
mkdir("$scratch/fake/libs", 0700, TRUE);
file_put_contents("$scratch/fake/libs/misc.lib.php", '<?php
if (!function_exists("getParameter")) { function getParameter($k) { return isset($_POST[$k]) ? $_POST[$k] : (isset($_GET[$k]) ? $_GET[$k] : NULL); } }
');
file_put_contents("$scratch/fake/libs/paloSantoJSON.class.php", '<?php
if (!class_exists("Services_JSON")) { class Services_JSON { function encode($v) { return json_encode($v); } } }
');
set_include_path("$scratch/fake".PATH_SEPARATOR.get_include_path());
mkdir("$scratch/sessions", 0700);
require_once "$module/libs/paloInterfaceSSE.class.php";
require_once "$module/libs/paloServerSentEvents.class.php";

class LockProbeSSE extends paloInterfaceSSE
{
    public static $statusDuringWait = array();
    public static $seenAfterWait = NULL;
    function findInitialStateDifferences(&$state, &$jsonResponse) { return TRUE; }
    function waitForEvents()
    {
        self::$statusDuringWait[] = session_status();
        // otra petición del mismo usuario cambia el estado entretanto
        $other = session_status() !== PHP_SESSION_ACTIVE;
        if ($other) {
            session_start();
            $_SESSION['endpoint_configurator']['other_request'] = 'done';
            session_write_close();
        }
        return TRUE;
    }
    function findEventStateDifferences(&$state, &$jsonResponse)
    {
        self::$seenAfterWait = isset($_SESSION['endpoint_configurator']['other_request'])
            ? $_SESSION['endpoint_configurator']['other_request'] : NULL;
        $jsonResponse['endpointchanges'] = array(array('quit', NULL));
        return FALSE;
    }
}

ini_set('session.save_path', "$scratch/sessions");
ini_set('session.use_cookies', '0');
session_id('ssetest'.bin2hex(random_bytes(4)));
session_start();
$state = array('endpoints' => array(), 'configLog' => NULL, 'logOffset' => 0, 'scanSocket' => NULL);
$_POST = array('clientstatehash' => paloServerSentEvents::generarEstadoHash('endpoint_configurator', $state));

ob_start(); ob_start();   // handle() vacía un nivel: mantener la salida en el externo
$sse = new paloServerSentEvents('endpoint_configurator', 'LockProbeSSE');
$sse->handle();
$inner = ob_get_clean();
$out = ob_get_clean().$inner;

check('the session is not locked while waiting for events',
    count(LockProbeSSE::$statusDuringWait) > 0 && !in_array(PHP_SESSION_ACTIVE, LockProbeSSE::$statusDuringWait, TRUE),
    json_encode(LockProbeSSE::$statusDuringWait));
check('after the wait the current session state is read (change made by another request)',
    LockProbeSSE::$seenAfterWait === 'done', var_export(LockProbeSSE::$seenAfterWait, TRUE));
check('the answer carries a new state hash', preg_match('/"estadoClienteHash":"[0-9a-f]{32}"/', $out) === 1, $out);
if (session_status() === PHP_SESSION_ACTIVE) session_write_close();
$saved = (string)@file_get_contents("$scratch/sessions/sess_".session_id());
check('the new state hash is stored in the session', strpos($saved, 'estadoClienteHash') !== FALSE, $saved);

echo $fails ? "$fails FAILED\n" : "ALL PASS\n";
exit($fails ? 1 : 0);
