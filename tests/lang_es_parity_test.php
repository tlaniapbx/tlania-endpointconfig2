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
 * Paridad en español de los catálogos lang/*.lang: la interfaz carga lang/en.lang y encima el
 * lang/es.lang del mismo directorio (load_language() / load_language_module() del framework), así que
 * una clave de en.lang ausente en es.lang se muestra en inglés. Esta prueba exige, para cada
 * lang/en.lang del repositorio:
 *   - un lang/es.lang hermano con cada clave de en.lang y una traducción no vacía;
 *   - que la traducción no repita el texto en inglés cuando este es prosa (salvo $SAME_OK:
 *     nombres propios, siglas o textos que en.lang ya tiene en español);
 *   - que ningún texto en español use tuteo ni voseo: la interfaz trata al usuario de «usted».
 * Además, $HARDCODED lista textos en inglés que no deben volver a escribirse fijos en el código
 * (alert(), atributos title, mensajes) en lugar de pasar por el catálogo.
 *
 * Uso: php tests/lang_es_parity_test.php   (termina con 1 ante cualquier FAIL)
 */
error_reporting(E_ALL);

/* claves cuyo texto en español puede ser idéntico al de en.lang */
$SAME_OK = array();
/* archivo => textos en inglés que no deben quedar fijos en el código */
$HARDCODED = array(
    'modules/endpoint_configurator/dialogs/standard/js/javascript.js' => array('alert("Conflict with reserved property!")'),
);

$fails = 0; $checked = 0;
function check($name, $ok, $detail = '')
{
    global $fails;
    if (!$ok) {
        echo "FAIL: $name".($detail === '' ? '' : " -- $detail")."\n";
        $fails++;
    }
}

$top = dirname(__DIR__);

/* clave => traducción de un archivo lang/*.lang ($arrLang o $arrLangModule) */
function lang_entries($file)
{
    if (!is_file($file)) return array();
    unset($GLOBALS['arrLang'], $GLOBALS['arrLangModule']);
    $arrLang = $arrLangModule = NULL;
    include $file;
    $out = array();
    foreach (array($GLOBALS['arrLang'] ?? NULL, $GLOBALS['arrLangModule'] ?? NULL, $arrLang, $arrLangModule) as $a) {
        if (is_array($a)) $out = $a + $out;
    }
    unset($GLOBALS['arrLang'], $GLOBALS['arrLangModule']);
    return $out;
}

/* formas de tuteo y voseo; los imperativos solo cuentan al inicio de una oración ("Selecciona ...") */
function informal_form($s)
{
    $w = '(?<![\p{L}\p{N}_])';
    $e = '(?![\p{L}\p{N}_])';
    $words = 'vos|tenés|podés|querés|sabés|debés|hacé|elegí|seleccioná|ingresá|presioná|escribí|verificá|'
           . 'asegurate|asegúrate|haz|puedes|debes|tienes|quieres|deseas|necesitas|tu|tus|contigo';
    if (preg_match("/$w($words)$e/iu", $s, $m)) return $m[1];
    $imper = 'Selecciona|Ingresa|Escribe|Presiona|Pulsa|Elige|Introduce|Verifica|Comprueba|Revisa|Intenta|'
           . 'Usa|Agrega|Añade|Cambia|Guarda|Configura|Consulta|Vuelve|Espera|Recuerda|Contacta|Haz';
    if (preg_match("/(?:^|[.!?¡¿:]\s+|^\s*)($imper)$e/u", $s, $m)) return $m[1];
    return NULL;
}

/* prosa en inglés: al menos dos palabras de letras ASCII, una de ellas en minúsculas */
function english_prose($s)
{
    return (bool)preg_match('/\b[A-Za-z]{2,}\b.*\b[a-z]{2,}\b/', $s) && !preg_match('/[áéíóúñÁÉÍÓÚÑ¿¡]/u', $s);
}

$it = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($top, FilesystemIterator::SKIP_DOTS));
$enFiles = array();
foreach ($it as $f) {
    $p = $f->getPathname();
    if (strpos($p, "$top/.git/") === 0 || strpos($p, "$top/tests/") === 0) continue;
    if (preg_match('#/lang/en\.lang$#', $p)) $enFiles[] = $p;
}
sort($enFiles);
check('at least one lang/en.lang found', count($enFiles) > 0);

foreach ($enFiles as $enFile) {
    $rel = substr(dirname($enFile), strlen($top) + 1);
    $esFile = dirname($enFile).'/es.lang';
    check("$rel/es.lang exists", is_file($esFile));
    $en = lang_entries($enFile);
    $es = lang_entries($esFile);
    foreach ($en as $k => $v) {
        $checked++;
        if (!isset($es[$k]) || $es[$k] === '') {
            check("$rel/es.lang: Spanish entry for '$k'", FALSE);
            continue;
        }
        if (is_string($v) && $es[$k] === $v && english_prose($v) && !in_array($k, $SAME_OK, TRUE)) {
            check("$rel/es.lang: '$k' is translated", FALSE, "still English: '$v'");
        }
    }
    foreach ($es as $k => $v) {
        if (!is_string($v)) continue;
        $form = informal_form($v);
        check("$rel/es.lang: '$k' uses «usted»", $form === NULL, "informal form «{$form}» in '$v'");
    }
}

foreach ($HARDCODED as $file => $literals) {
    $src = @file_get_contents("$top/$file");
    check("$file exists", $src !== FALSE);
    if ($src === FALSE) continue;
    foreach ($literals as $lit) {
        $checked++;
        check("$file: no hard-coded English '$lit'", strpos($src, $lit) === FALSE);
    }
}

echo "$checked entries checked, $fails failed\n";
echo $fails ? "FAILED\n" : "PASS\n";
exit($fails ? 1 : 0);
