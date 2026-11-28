<?php
/*
 * Tlania PBX
 * Open Source IP Telephony and Unified Communications
 * https://github.com/tlaniapbx
 * Based on Issabel 5
 *
 * Modifications Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 * Modified for Tlania: first modification 2026-11-16, last modification 2026-11-27.
 *
 * SPDX-FileCopyrightText: Copyright (c) 2006 Palosanto Solutions S. A.
 * SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 * SPDX-License-Identifier: GPL-2.0-only
 */
/*
  vim: set expandtab tabstop=4 softtabstop=4 shiftwidth=4:
  Codificación: UTF-8
  +----------------------------------------------------------------------+
  | Issabel version 1.0                                                  |
  | http://www.issabel.org                                               |
  +----------------------------------------------------------------------+
  | Copyright (c) 2006 Palosanto Solutions S. A.                         |
  +----------------------------------------------------------------------+
  | The contents of this file are subject to the General Public License  |
  | (GPL) Version 2 (the "License"); you may not use this file except in |
  | compliance with the License. You may obtain a copy of the License at |
  | http://www.opensource.org/licenses/gpl-license.php                   |
  |                                                                      |
  | Software distributed under the License is distributed on an "AS IS"  |
  | basis, WITHOUT WARRANTY OF ANY KIND, either express or implied. See  |
  | the License for the specific language governing rights and           |
  | limitations under the License.                                       |
  +----------------------------------------------------------------------+
  | Autores: Alex Villacís Lasso <a_villacis@palosanto.com>              |
  +----------------------------------------------------------------------+
  $Id: index.php,v 1.1 2007/01/09 23:49:36 alex Exp $
*/

define('TLANIA_BASE', '/var/www/html/');
require_once(TLANIA_BASE.'libs/misc.lib.php');
require_once(TLANIA_BASE.'configs/default.conf.php');
require_once(TLANIA_BASE.'libs/paloSantoDB.class.php');

load_default_timezone();

if (!isset($_SERVER['PATH_INFO'])) {
    header('HTTP/1.1 404 Not Found');
    print 'No path info for phone resource! Expected /VENDOR/AUTHTOKEN/resource';
	exit;
}
$pathList = explode('/', $_SERVER['PATH_INFO']);
array_shift($pathList);

// Los primeros 2 elementos son VENDOR, AUTHTOKEN
if (count($pathList) < 2) {
    header('HTTP/1.1 404 Not Found');
    print 'No path info for phone resource! Expected /VENDOR/AUTHTOKEN/resource';
    exit;
}

$sManufacturer = array_shift($pathList);
$sAuthToken = array_shift($pathList);

if (!preg_match('/^\w+$/', $sManufacturer)) {
    header('HTTP/1.1 404 Not Found');
    print 'Unimplemented manufacturer';
    exit;
}

$sVendorPath = "vendor/$sManufacturer.class.php";
if (!file_exists($sVendorPath)) {
    header('HTTP/1.1 404 Not Found');
    print 'Unimplemented manufacturer';
    exit;
}
require_once $sVendorPath;

// Conexión a la base de datos
$dsn = generarDSNSistema('asteriskuser', 'endpointconfig', TLANIA_BASE);
$db = new paloDB($dsn);
if ($db->errMsg != '') {
    // Los errores de DB van al log del servidor, nunca al teléfono
    error_log('endpointconfig phonesrv: database connection failed: '.$db->errMsg);
    header('HTTP/1.1 500 Internal Server Error');
    print 'Internal error';
    exit;
}
$db->genQuery('SET NAMES utf8');

// Buscar el endpoint con el hash indicado
/* Autenticación: un token por endpoint (cadena hexadecimal generada para cada
 * endpoint aprovisionado) identifica al endpoint. El token literal GLOBAL
 * no identifica a ningún endpoint ni usuario: solo da acceso a las
 * pantallas compartidas y al directorio de extensiones internas. */
$endpoint_id = NULL;
$bGlobalScope = ($sAuthToken === 'GLOBAL');
if (!$bGlobalScope) {
    if (!preg_match('/^[0-9A-Fa-f]{32,128}$/D', $sAuthToken)) {
        header('HTTP/1.1 403 Forbidden');
        print 'Invalid hash';
        exit;
    }
    $tupla = $db->getFirstRowQuery(
        'SELECT manufacturer.name, endpoint.id FROM manufacturer, endpoint '.
        'WHERE manufacturer.id = endpoint.id_manufacturer AND endpoint.authtoken_sha1 = ?',
        TRUE, array($sAuthToken));
    if (!is_array($tupla)) {
        error_log('endpointconfig phonesrv: failed to look up endpoint token: '.$db->errMsg);
        header('HTTP/1.1 500 Internal Server Error');
        print 'Internal error';
        exit;
    }
    if (count($tupla) <= 0) {
    	header('HTTP/1.1 403 Forbidden');
        print 'Invalid hash';
        exit;
    }
    if ($tupla['name'] != $sManufacturer) {
        header('HTTP/1.1 404 Not Found');
        print 'Manufacturer or model mismatch';
        exit;
    }
    $endpoint_id = $tupla['id'];
}

// Catálogos del framework y del módulo para el idioma configurado del sistema
// (inglés si no hay traducción); sin sesión: el teléfono no inicia sesión.
load_language(TLANIA_BASE);
load_language_module('endpoint_configurator', TLANIA_BASE);

$vendor = new $sManufacturer($db, 'http://'.$_SERVER['SERVER_ADDR'].'/modules/endpoint_configurator/phonesrv/phonesrv.php/'.$sManufacturer.'/'.$sAuthToken);
$vendor->setGlobalScope($bGlobalScope);
$vendor->handle($endpoint_id, $pathList);
?>