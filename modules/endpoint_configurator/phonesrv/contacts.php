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
  $Id: contacts.php, Wed 25 Oct 2023 11:46:02 AM EDT, nicolas@issabel.com
*/

define('TLANIA_BASE', '/var/www/html/');
require_once(TLANIA_BASE.'libs/misc.lib.php');
require_once(TLANIA_BASE.'configs/default.conf.php');
require_once(TLANIA_BASE.'libs/paloSantoDB.class.php');
include_once(TLANIA_BASE."libs/paloSantoACL.class.php");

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
$pdbACL  = new paloDB($arrConf["tlania_dsn"]["acl"]);
$pACL = new paloACL($pdbACL);

$endpoint_id = NULL;
// AUTHTOKEN es EXTENSION:PASSWORD del usuario de Tlania que posee la extensión
$partes = explode(':', $sAuthToken, 2);
if (count($partes) != 2 || !preg_match('/^[0-9]{1,20}$/D', $partes[0]) || $partes[1] === '') {
     header('HTTP/1.1 403 Forbidden');
     print 'Invalid hash';
     exit;
}
$exten = $partes[0];
// El usuario llamado EXTENSION también debe poseer esa extensión (acl_user.extension)
if (!$pACL->checkPassword($exten, $partes[1]) || (string)$pACL->getUserExtension($exten) !== $exten) {
     header('HTTP/1.1 403 Forbidden');
     print 'Invalid hash';
     exit;
} else {
    // Catálogos del framework y del módulo para el idioma configurado del sistema
    load_language(TLANIA_BASE);
    load_language_module('endpoint_configurator', TLANIA_BASE);
    $dsn = generarDSNSistema('asteriskuser', 'endpointconfig', TLANIA_BASE);
    $db = new paloDB($dsn);
    $vendor = new $sManufacturer($db, 'http://'.$_SERVER['SERVER_ADDR'].'/modules/endpoint_configurator/phonesrv/contacts.php/'.$sManufacturer.'/'.$sAuthToken);
    $vendor->handle("exten$exten", $pathList);
}
?>
