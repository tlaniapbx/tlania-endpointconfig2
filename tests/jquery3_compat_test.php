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
 * Compatibilidad con jQuery 3 / Chart.js 4 del código web de los módulos (el framework
 * incluye jQuery 3.7 + jquery-migrate 3, jQuery UI 1.14 y Chart.js 4.6).
 *
 * Verifica cada archivo .js/.tpl/.php/.html bajo el árbol de módulos del repositorio
 * (modules/, o control_panel/ en tlania-control-panel):
 *  - ninguna API eliminada en jQuery 3 / jQuery UI 1.12+: $.browser, .andSelf(),
 *    .size(), .live()/.die(), $.parseJSON(), .unload()/.load(fn)/.error(fn),
 *    .buttonset(); jQuery.event.fixHooks solo detrás de una guarda;
 *  - sin $.isArray/$.isFunction/$.trim/$.proxy (obsoletas en jQuery 3.2/3.3);
 *  - sin enlace de eventos abreviado (.click(function ...) y similares, obsoleto
 *    en jQuery 3.3) y sin .bind()/.unbind() con un nombre de evento;
 *  - sin copia de jquery.ibutton / jquery.metadata, sin copia de jQuery en el módulo, sin
 *    copia de Chart.js 2.x (los módulos cargan libs/js/chart.js/chart.umd.min.js);
 *  - todo módulo cuyo script solicita lang/datatables.<lang>.json incluye
 *    datatables.en.json y recurre al inglés para los idiomas sin un
 *    archivo de traducción.
 * Las bibliotecas minificadas de terceros que no usan jQuery (pdfmake, jsPDF,
 * JSZip, moment, amCharts, ...) se omiten en las verificaciones de API.
 *
 * Uso: php tests/jquery3_compat_test.php
 *        JQ3_REPO=<otra copia> php tests/jquery3_compat_test.php
 * Imprime una línea PASS/FAIL por verificación; termina con 1 cuando alguna falla.
 */

$repo = getenv('JQ3_REPO') ?: dirname(__DIR__);
$root = is_dir("$repo/modules") ? "$repo/modules" : "$repo/control_panel";
$failures = 0;

function check($ok, $label, $detail = '')
{
    global $failures;
    if (!$ok) $failures++;
    echo ($ok ? 'PASS' : 'FAIL').": $label".(($ok || $detail === '') ? '' : " -- $detail")."\n";
}

if (!is_dir($root)) {
    check(FALSE, "module tree found under $repo");
    exit(1);
}

$files = array();
$it = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($root, FilesystemIterator::SKIP_DOTS));
foreach ($it as $f) {
    if ($f->isFile()) $files[] = $f->getPathname();
}
sort($files);
$rel = function ($p) use ($repo) { return substr($p, strlen($repo) + 1); };

// Bibliotecas que nunca llaman a jQuery; sus propios .size()/.load() no son los de jQuery.
$nonJQuery = '/(pdfmake|vfs_fonts|jszip|jspdf|moment|amplitude|amcharts|chart\.umd|chartjs-|handlebars-)[^\/]*\.js$/i';

// Se eliminan los comentarios /* */ y // para que la documentación de una API eliminada no cuente.
function stripComments($s)
{
    $s = preg_replace('#/\*.*?\*/#s', '', $s);
    return preg_replace('#(^|[^:\'"\\\\])//[^\n]*#', '$1', $s);
}

$removed = array(
    '$.browser / jQuery.browser'    => '/(\$|jQuery)\.browser\b/',
    '.andSelf()'                    => '/\.andSelf\(/',
    '.size()'                       => '/\.size\(\)/',
    '.live() / .die()'              => '/\.(live|die)\(/',
    '$.parseJSON()'                 => '/\.parseJSON\(/',
    '.unload() / .load(fn) / .error(fn)' => '/\.unload\(|\.(load|error)\(\s*function\b/',
    '.buttonset()'                  => '/\.buttonset\(/',
);
$deprecated = array(
    'event shorthand binding (.click(function ...))' =>
        '/\.(blur|focus|focusin|focusout|resize|scroll|click|dblclick|mousedown|mouseup|mousemove|mouseover|mouseout|mouseenter|mouseleave|change|select|submit|keydown|keypress|keyup|contextmenu|hover)\(\s*function\b/',
    '.bind()/.unbind() of an event' => '/\.(bind|unbind)\(\s*[\'"]|\.unbind\(\s*\)/',
    '$.isArray / $.isFunction / $.trim / $.proxy' => '/(\$|jQuery)\.(isArray|isFunction|trim|proxy)\(/',
);

$hits = array();
foreach ($files as $f) {
    if (!preg_match('/\.(js|tpl|php|html?)$/i', $f)) continue;
    $src = file_get_contents($f);
    if (preg_match('/\.js$/i', $f) && preg_match($nonJQuery, $f)) continue;
    // Archivos minificados de terceros: solo aplican las verificaciones de API eliminadas.
    $minified = preg_match('/\.min\.js$/i', $f) || preg_match('/^[^\n]{2000,}/m', $src);
    $code = stripComments($src);
    foreach ($removed as $label => $rx) {
        if (preg_match_all($rx, $code, $m)) $hits["removed: $label"][] = $rel($f).' ('.count($m[0]).')';
    }
    if (strpos($code, 'fixHooks') !== FALSE
        && substr_count($code, 'fixHooks[') > preg_match_all('/\.event\.fixHooks\s*\)\s*\{/', $code)) {
        $hits['removed: unguarded jQuery.event.fixHooks'][] = $rel($f);
    }
    // Plugins de jQuery minificados: sus enlaces abreviados (".hover(H,D)",
    // ".click(fn)") también imprimen advertencias de JQMIGRATE; un disparador ".click()" es válido.
    if ($minified && preg_match('/\bjQuery\b|\$\.fn\b|\(jQuery\)/', $code)
        && preg_match_all('/\.(hover|click)\(\s*[A-Za-z_$]/', $code, $m)) {
        $hits['deprecated: event shorthand binding in a minified jQuery plugin'][] = $rel($f).' ('.count($m[0]).')';
    }
    if ($minified) continue;
    foreach ($deprecated as $label => $rx) {
        if (preg_match_all($rx, $code, $m)) $hits["deprecated: $label"][] = $rel($f).' ('.count($m[0]).')';
    }
}
foreach (array_merge(array_keys($removed), array('unguarded jQuery.event.fixHooks')) as $label) {
    $k = "removed: $label";
    check(!isset($hits[$k]), "no $label in module web code", isset($hits[$k]) ? implode(', ', $hits[$k]) : '');
}
foreach (array_keys($deprecated) as $label) {
    $k = "deprecated: $label";
    check(!isset($hits[$k]), "no $label in first-party module code", isset($hits[$k]) ? implode(', ', $hits[$k]) : '');
}
$k = 'deprecated: event shorthand binding in a minified jQuery plugin';
check(!isset($hits[$k]), 'no event shorthand binding in minified jQuery plugins', isset($hits[$k]) ? implode(', ', $hits[$k]) : '');

// Copias incluidas que el framework ahora provee o que fallan con jQuery 3.
$copies = array('ibutton' => array(), 'jquery.metadata' => array(), 'jquery core' => array(), 'Chart.js 2' => array());
foreach ($files as $f) {
    $b = basename($f);
    if (stripos($b, 'ibutton') !== FALSE) $copies['ibutton'][] = $rel($f);
    if (strcasecmp($b, 'jquery.metadata.js') == 0) $copies['jquery.metadata'][] = $rel($f);
    if (preg_match('/^jquery-\d[\d.]*(\.min)?\.js$/i', $b)) $copies['jquery core'][] = $rel($f);
    if (preg_match('/\.js$/i', $b)) {
        $head = file_get_contents($f, FALSE, NULL, 0, 400);
        if (preg_match('/Chart\.js/i', $head) && preg_match('/Version:\s*2\./', $head)) $copies['Chart.js 2'][] = $rel($f);
    }
    if (preg_match('/\.(js|tpl)$/i', $b) && preg_match('/\.iButton\(/', file_get_contents($f))) $copies['ibutton'][] = $rel($f).' (call)';
}
check(count($copies['ibutton']) == 0, 'no jquery.ibutton plugin, stylesheet, sprite or call', implode(', ', $copies['ibutton']));
check(count($copies['jquery.metadata']) == 0, 'no jquery.metadata copy', implode(', ', $copies['jquery.metadata']));
check(count($copies['jquery core']) == 0, 'no module copy of jQuery itself', implode(', ', $copies['jquery core']));
check(count($copies['Chart.js 2']) == 0, 'no Chart.js 2.x copy (use libs/js/chart.js)', implode(', ', $copies['Chart.js 2']));

// Las páginas que usan el interruptor de encendido/apagado incluyen juntos su script y su hoja de estilos.
foreach ($files as $f) {
    if (basename($f) !== 'onoff_switch.js') continue;
    $css = dirname(dirname($f)).'/css/onoff_switch.css';
    check(is_file($css), $rel($f).' has its onoff_switch.css');
}

// Los usuarios de Chart.js cargan explícitamente la copia del framework.
foreach ($files as $f) {
    if (!preg_match('/\.(js|php)$/i', $f) || preg_match('/\.min\.js$/i', $f)) continue;
    if (!preg_match('/new Chart\(/', file_get_contents($f))) continue;
    $mod = preg_replace('#^(.*?/(modules|control_panel)/[^/]+)/.*$#', '$1', $f);
    if (basename(dirname($mod)) === 'control_panel') $mod = $root;
    $loads = FALSE;
    foreach (glob("$mod/{themes/default/*.tpl,index.php,themes/default/js/*.js}", GLOB_BRACE) as $g) {
        if (strpos(file_get_contents($g), 'libs/js/chart.js/chart.umd.min.js') !== FALSE) $loads = TRUE;
    }
    check($loads, $rel($f).': module loads libs/js/chart.js/chart.umd.min.js');
    $code = file_get_contents($f);
    check(!preg_match('/\b(xAxes|yAxes)\s*:|^\s*tooltips\s*:/m', $code),
        $rel($f).': Chart.js 4 options (scales.x/y, plugins.tooltip)');
}

// Archivos de traducción de DataTables solicitados por los scripts de los módulos.
foreach ($files as $f) {
    if (!preg_match('/\.js$/i', $f) || strpos(file_get_contents($f), '/lang/datatables.') === FALSE) continue;
    if (preg_match('#^(.*?/modules/[^/]+)/#', $f, $m) !== 1) continue;
    $mod = $m[1];
    check(is_file("$mod/lang/datatables.en.json")
        && json_decode(file_get_contents("$mod/lang/datatables.en.json")) !== NULL,
        basename($mod).': lang/datatables.en.json exists and is valid JSON');
    $index = is_file("$mod/index.php") ? file_get_contents("$mod/index.php") : '';
    check(strpos($index, 'is_file(__DIR__."/lang/datatables.$lang.json")') !== FALSE,
        basename($mod).': languages without lang/datatables.<lang>.json fall back to English');
}

exit($failures ? 1 : 0);
