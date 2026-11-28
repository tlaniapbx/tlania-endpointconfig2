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
 * "Forget selected" en el módulo endpoint_configurator. Encontrado por la
 * ejecución funcional de la GUI: un endpoint cargado desde un archivo CSV y nunca detectado
 * en la red (sin last_known_ipv4) no podía olvidarse, porque
 * --clearconfig se ejecutaba siempre y falla cuando ningún endpoint seleccionado tiene IP.
 *
 * Covered:
 *  - selección sin endpoint detectado: sin --clearconfig, filas eliminadas;
 *  - selección con un endpoint detectado: --clearconfig sigue ejecutándose primero y un
 *    fallo conserva las filas (aquí el programa no está instalado, así que falla).
 *
 * Uso: php tests/web_forget_test.php   (EPC_REPO=<copia> para probar otro árbol)
 * Termina con 1 cuando alguna verificación falla. Los temporales viven bajo el directorio temporal del sistema.
 */
error_reporting(E_ALL);
$php_messages = array();
set_error_handler(function ($errno, $errstr, $errfile, $errline) {
    $GLOBALS['php_messages'][] = "$errstr at ".basename($errfile).":$errline";
    return true;
});
$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$scratch = rtrim(sys_get_temp_dir(), '/').'/epc-forget-'.bin2hex(random_bytes(6));
mkdir("$scratch/libs", 0700, TRUE);
register_shutdown_function(function () use ($scratch) { exec('rm -rf '.escapeshellarg($scratch)); });
file_put_contents("$scratch/libs/misc.lib.php", '<?php
if (!function_exists("generarDSNSistema")) { function generarDSNSistema($u, $d, $b = "") { return "fake://$d"; } }
if (!function_exists("_tr")) { function _tr($s) { return $s; } }
');
set_include_path($scratch.PATH_SEPARATOR.get_include_path());

$failures = 0;
function check($name, $ok, $detail = '')
{
    global $failures;
    echo ($ok ? 'PASS' : 'FAIL').": $name".((!$ok && $detail !== '') ? "\n  $detail" : '')."\n";
    if (!$ok) $failures++;
}

/* tabla endpoint en memoria: id => last_known_ipv4 */
class paloDB
{
    public $errMsg = '';
    static $endpoints = array();
    static $selected = array();
    static $deleted = array();
    function __construct($dsn = NULL) {}
    function genQuery($sql, $params = array()) {
        if (preg_match('/^UPDATE endpoint SET selected = 0$/', $sql)) self::$selected = array();
        elseif (strpos($sql, 'UPDATE endpoint SET selected = 1 WHERE id = ? AND last_known_ipv4 IS NOT NULL') === 0) {
            $id = (int)$params[0];
            if (isset(self::$endpoints[$id]) && !is_null(self::$endpoints[$id])) self::$selected[$id] = TRUE;
        } elseif (strpos($sql, 'DELETE FROM endpoint WHERE id = ?') === 0) {
            self::$deleted[] = (int)$params[0];
            unset(self::$endpoints[(int)$params[0]]);
        }
        return TRUE;
    }
    function getFirstRowQuery($sql, $assoc = FALSE, $params = array()) {
        if (strpos($sql, 'SELECT COUNT(*) FROM endpoint WHERE selected = 1') === 0) return array(count(self::$selected));
        return array();
    }
    function fetchTable($sql, $assoc = FALSE, $params = array()) { return array(); }
}
require_once "$repo/modules/endpoint_configurator/libs/paloSantoEndpoints.class.php";

$haveTool = is_executable('/usr/bin/tlania-endpointconfig');

paloDB::$endpoints = array(7 => NULL);
paloDB::$deleted = array();
$o = new paloSantoEndpoints();
$r = $o->olvidarSeleccionEndpoints(array('7'));
check('endpoint never detected (no IP) is forgotten', $r === TRUE && paloDB::$deleted === array(7), $o->getErrMsg());

if ($haveTool) {
    echo "SKIP: /usr/bin/tlania-endpointconfig installed, detected-endpoint case not run\n";
} else {
    paloDB::$endpoints = array(8 => '192.0.2.10');
    paloDB::$deleted = array();
    $o = new paloSantoEndpoints();
    $r = $o->olvidarSeleccionEndpoints(array('8'));
    check('detected endpoint: --clearconfig runs first and its failure keeps the row',
        $r === FALSE && paloDB::$deleted === array() && isset(paloDB::$endpoints[8]));
}
check('no PHP warnings, notices or deprecations', count($php_messages) == 0, implode("\n  ", $php_messages));
exit($failures ? 1 : 0);
