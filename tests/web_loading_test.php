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
 * PBX-002: la tabla del Configurador de Endpoint (aplicación Ember) tarda en
 * dibujarse. La página muestra un indicador de carga (#loadAnimation) desde que
 * llega el HTML; el script lo oculta al recibir la lista de endpoints o si la carga falla.
 *
 * Uso: php tests/web_loading_test.php   (EPC_REPO=<otra copia> para probar otro árbol)
 * Imprime una línea PASS/FAIL por aserción; termina con 1 cuando alguna aserción falla.
 */

$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$module = "$repo/modules/endpoint_configurator";
$failures = 0;
function check($name, $ok, $detail = '')
{
    global $failures;
    echo ($ok ? 'PASS' : 'FAIL').": $name".((!$ok && $detail !== '') ? "\n  $detail" : '')."\n";
    if (!$ok) $failures++;
}

$tpl = file_get_contents("$module/themes/default/reporte_endpoints.tpl");
$js = file_get_contents("$module/themes/default/js/javascript.js");
$idx = file_get_contents("$module/index.php");

$p = strpos($tpl, '<div id="loadAnimation"');
check('page has a visible loading indicator before the Ember root', $p !== FALSE
    && $p < strpos($tpl, '<div id="endpointConfigApplication"')
    && preg_match('/<div id="loadAnimation"[^>]*>\s*<img src="images\/loading\.gif" alt="" [^>]*\/>\s*\{\$LBL_LOADING\|escape:\'html\'\}\s*<\/div>/', $tpl) === 1);
check('indicator text assigned from a translated label', strpos($idx, "'LBL_LOADING'               =>  _tr('Loading endpoint list...'),") !== FALSE);
$arrLangModule = array();
include "$module/lang/es.lang";
check('es.lang translates the indicator text', isset($arrLangModule['Loading endpoint list...'])
    && $arrLangModule['Loading endpoint list...'] !== 'Loading endpoint list...');
// comportamiento previo: la lista recibida oculta el indicador
check('endpoint list still hides the indicator', strpos($js, "this.set('loading', false);\n\t\t\t\n\t\t\t$('#loadAnimation').hide();") !== FALSE);
check('a failed load hides the indicator too', preg_match("/App\.EndpointsRoute = Ember\.Route\.extend\(\{.*?actions: \{\s*error: function \(\) \{\s*(\/\/[^\n]*\s*)?\\$\('#loadAnimation'\)\.hide\(\);\s*return true;/s", $js) === 1);

exit($failures == 0 ? 0 : 1);
