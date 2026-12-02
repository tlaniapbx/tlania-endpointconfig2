#!/usr/bin/env python3
# Tlania PBX
# Open Source IP Telephony and Unified Communications
# https://github.com/tlaniapbx
# Based on Issabel 5
#
# Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
# SPDX-License-Identifier: GPL-2.0-or-later

"""tlania-rename: la única herramienta que renombra issabel -> tlania.

Las reglas provienen de dos archivos revisados junto a este script:
  map.tsv   reglas de renombrado ordenadas que conservan mayúsculas y minúsculas (tokens), paradas y aserciones autoverificadas
  keep.txt  lista de excepciones: lo que conserva la palabra (encabezados de licencia, %changelog, hosts, historial...)

Modos (uno por ejecución):
  --dry-run  informa por repositorio: renombrados, coincidencias por clase, coincidencias permitidas y sin clasificar
  --apply    git mv + reescritura de contenido; se rehúsa ante un árbol sucio, coincidencias sin clasificar o errores;
             escribe un informe JSON (por omisión <git-dir>/rename-report.json, nunca dentro del árbol)
  --check    compuerta de código fuente: cuenta cada `issabel` (en cualquier capitalización) en nombres y contenidos rastreados fuera de keep.txt
  --validate carga y autoverifica map.tsv y keep.txt
  --export-gate DIR  escribe las copias de la compuerta DIR/keep.txt y DIR/no_issabel_check.py

Solo biblioteca estándar de Python 3. El texto se maneja como bytes, por lo que cualquier codificación se conserva byte por byte.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

TOOL = 'tlania-rename'
VERSION = '1.0.0'
WORD = re.compile(rb'issabel', re.I)
HERE = os.path.dirname(os.path.abspath(__file__))


class ConfigError(Exception):
    pass


# ---------------------------------------------------------------- patrones glob

def _glob_body(g):
    out, i = [], 0
    while i < len(g):
        if g.startswith('**/', i):
            out.append('(?:.*/)?'); i += 3
        elif g.startswith('**', i):
            out.append('.*'); i += 2
        elif g[i] == '*':
            out.append('[^/]*'); i += 1
        elif g[i] == '?':
            out.append('[^/]'); i += 1
        elif g[i] == '{':
            j = g.index('}', i)
            out.append('(?:' + '|'.join(_glob_body(a) for a in g[i + 1:j].split(',')) + ')'); i = j + 1
        else:
            out.append(re.escape(g[i])); i += 1
    return ''.join(out)


def glob_re(glob):
    return re.compile('^' + _glob_body(glob) + '$')


# ---------------------------------------------------------------- map.tsv

class RenameMap:
    def __init__(self, path):
        self.path = path
        self.tokens = []      # (origen, destino, ámbito, número de línea)
        self.stops = []       # (regex en cadena, ámbito, número de línea)
        self.asserts = []     # (tipo, origen, destino, ámbito, persistido, motivo, número de línea)
        self.order = []       # ('t', idx) | ('s', idx) en el orden del archivo
        self.wordstart = set()  # wtoken: índices de tokens que solo coinciden al inicio de una palabra
        with open(path, encoding='utf-8') as fh:
            rows = fh.read().split('\n')
        for n, raw in enumerate(rows, 1):
            if not raw.strip() or raw.startswith('#') or n == 1 and raw.startswith('kind\t'):
                continue
            cols = raw.split('\t')
            if len(cols) != 6 or not cols[5].strip():
                raise ConfigError(f'{path}:{n}: need 6 tab-separated columns with a reason')
            kind, frm, to, scope, persisted, reason = cols
            if scope not in ('all', 'names', 'content'):
                raise ConfigError(f'{path}:{n}: bad scope {scope!r}')
            if kind in ('token', 'wtoken'):
                if not WORD.search(frm.encode()):
                    raise ConfigError(f'{path}:{n}: token {frm!r} does not contain the word')
                self.order.append(('t', len(self.tokens)))
                self.tokens.append((frm, to, scope, n))
                self.wordstart.add(len(self.tokens) - 1) if kind == 'wtoken' else None
            elif kind == 'stop':
                try:
                    re.compile(frm)
                except re.error as e:
                    raise ConfigError(f'{path}:{n}: bad regex: {e}')
                self.order.append(('s', len(self.stops)))
                self.stops.append((frm, scope, n))
            elif kind in ('assert', 'asset'):
                self.asserts.append((kind, frm, to, scope, persisted, reason, n))
            else:
                raise ConfigError(f'{path}:{n}: unknown kind {kind!r}')
        # una entrada posterior que comienza con una anterior nunca podría coincidir: se rechaza el mapa
        seen = []
        for typ, idx in self.order:
            if typ == 't':
                frm, _, _, n = self.tokens[idx]
                for etyp, eidx in seen:
                    if etyp == 't' and frm.startswith(self.tokens[eidx][0]):
                        raise ConfigError(f'{path}:{n}: token {frm!r} is shadowed by the earlier token '
                                          f'{self.tokens[eidx][0]!r} (line {self.tokens[eidx][3]})')
            seen.append((typ, idx))
        self.regex = {s: self._compile(s) for s in ('names', 'content')}
        self.to = {frm.encode(): to.encode() for frm, to, _, _ in self.tokens}
        for kind, frm, to, scope, _, _, n in self.asserts:
            sc = 'names' if scope == 'names' else 'content'
            got = self.rewrite(frm.encode(), [], sc)[0].decode()
            if got != to:
                raise ConfigError(f'{path}:{n}: {kind} {frm!r} -> {to!r}, but the tokens give {got!r}')

    def _compile(self, scope):
        """Dos regex por ámbito: los tokens en el orden del archivo y las paradas (se revisan primero, véase rewrite)."""
        toks, stops = [], []
        for typ, idx in self.order:
            if typ == 't':
                frm, _, sc, _ = self.tokens[idx]
                if sc in ('all', scope):
                    lb = '(?<![A-Za-z0-9_])' if idx in self.wordstart else ''
                    toks.append(f'(?P<t{idx}>{lb}{re.escape(frm)})')
            else:
                rx, sc, _ = self.stops[idx]
                if sc in ('all', scope):
                    stops.append(f'(?P<s{idx}>{rx})')
        return tuple(re.compile('|'.join(p).encode()) if p else None for p in (toks, stops))

    def rewrite(self, text, protect, scope):
        """Devuelve (new_text, hits); hits = [(pos, status, detail)], status renamed|kept|unclassified.

        Las paradas ganan a cualquier token: una coincidencia de token que se traslapa con una parada se descarta,
        salvo que cubra toda la coincidencia de la parada (una entrada explícita como panel-issabel5 nombra el
        propio texto detenido). Por ello "an Issabel5" va a la parada de Issabel5, no al token del artículo."""
        hit_pos = [m.start() for m in WORD.finditer(text)]
        if not hit_pos:
            return text, []
        trx, srx = self.regex[scope]
        prot = lambda s, e: any(s < pe and ps < e for ps, pe, _ in protect)
        stops = [(m.start(), m.end(), 'stop:' + str(self.stops[int(m.lastgroup[1:])][2]))
                 for m in (srx.finditer(text) if srx else ()) if m.end() > m.start() and not prot(*m.span())]
        renamed = []           # (s, e, origen, destino)
        pos = 0
        while trx:
            m = trx.search(text, pos)
            if not m:
                break
            s, e = m.span()
            frm, to, _, _ = self.tokens[int(m.lastgroup[1:])]
            if prot(s, e) or any(s < se and ss < e and not (s <= ss and se <= e) for ss, se, _ in stops):
                pos = s + 1    # descartado: un token posterior o más corto aún puede coincidir dentro de él
                continue
            renamed.append((s, e, frm, to))
            pos = e
        stops = [st for st in stops if not any(s <= st[0] and st[1] <= e for s, e, _, _ in renamed)]
        out, last = [], 0
        for s, e, _, to in renamed:
            out.append(text[last:s]); out.append(to.encode()); last = e
        out.append(text[last:])
        covered = [(s, e, 'renamed', frm) for s, e, frm, _ in renamed] + [(s, e, 'unclassified', d) for s, e, d in stops]
        hits = []
        for p in hit_pos:
            for ps, pe, kid in protect:
                if ps <= p < pe:
                    hits.append((p, 'kept', kid)); break
            else:
                for s, e, st, det in covered:
                    if s <= p < e:
                        hits.append((p, st, det)); break
                else:
                    hits.append((p, 'unclassified', 'no-rule'))
        return b''.join(out), hits


class NoMap:
    """--check: sin reglas de renombrado; cuenta toda coincidencia fuera de keep.txt."""
    asserts = ()

    def rewrite(self, text, protect, scope):
        hits = []
        for m in WORD.finditer(text):
            p = m.start()
            kid = next((k for ps, pe, k in protect if ps <= p < pe), None)
            hits.append((p, 'kept', kid) if kid else (p, 'unclassified', 'no-rule'))
        return text, hits


# ---------------------------------------------------------------- keep.txt

class Keep:
    def __init__(self, path):
        self.path = path
        self.files, self.names, self.lines, self.spans = [], [], [], []
        self.header = self.changelog = self.specdeps = self.binary = None
        self.reasons = {}
        with open(path, encoding='utf-8') as fh:
            rows = fh.read().split('\n')
        for n, raw in enumerate(rows, 1):
            s = raw.strip()
            if not s or s.startswith('#'):
                continue
            if ' # ' not in s or not s.split(' # ', 1)[1].strip():
                raise ConfigError(f'{path}:{n}: entry without a `# reason`')
            body, reason = s.split(' # ', 1)
            words = body.split()
            kind, args = words[0], words[1:]
            kid = f'keep.txt:{n}'
            self.reasons[kid] = f'{kind} ' + ' '.join(args)[:60] + f' — {reason.strip()[:80]}'
            opts = {}
            while args and re.match(r'^(in|before)=', args[-1]):
                k, v = args.pop().split('=', 1); opts[k] = v
            within = glob_re(opts['in']) if 'in' in opts else None
            try:
                if kind == 'file' and len(args) == 1:
                    self.files.append((glob_re(args[0]), kid))
                elif kind == 'name' and len(args) == 1:
                    self.names.append((glob_re(args[0]), kid))
                elif kind == 'line' and len(args) == 1:
                    self.lines.append((re.compile(args[0].encode()), within, kid))
                elif kind == 'span' and len(args) == 1:
                    self.spans.append((re.compile(args[0].encode()), within, kid))
                elif kind == 'rule' and args and args[0] == 'header' and len(args) == 2:
                    self.header = (re.compile(args[1].encode()), kid)
                elif kind == 'rule' and args == ['changelog']:
                    cut = opts.get('before')
                    if cut and not re.match(r'^\d{4}-\d{2}-\d{2}$', cut):
                        raise ConfigError(f'{path}:{n}: before=YYYY-MM-DD')
                    self.changelog = (cut, kid)
                elif kind == 'rule' and args and args[0] == 'spec-deps' and len(args) == 2:
                    self.specdeps = (re.compile(args[1].encode()), kid)
                elif kind == 'rule' and args == ['binary']:
                    self.binary = kid
                else:
                    raise ConfigError(f'{path}:{n}: cannot parse entry {body!r}')
            except re.error as e:
                raise ConfigError(f'{path}:{n}: bad regex: {e}')

    def file_kept(self, path):
        return next((k for g, k in self.files if g.match(path)), None)

    def name_kept(self, path):
        return self.file_kept(path) or next((k for g, k in self.names if g.match(path)), None)

    def dir_kept(self, d):
        """Un directorio conserva su nombre solo cuando una entrada nombra al directorio mismo o a su árbol (dir/**);
        una entrada que coincide con un archivo debajo de él (**/LICENSE*) conserva únicamente el nombre de ese archivo."""
        return self.name_kept(d) or self.name_kept(d + '/')

    def line_kept(self, path, line):
        for rx, within, kid in self.lines:
            if (within is None or within.match(path)) and rx.search(line):
                return kid, within is not None
        return None, False

    def protect(self, path, line, scoped_only=False):
        out = []
        for rx, within, kid in self.spans:
            if within is None and scoped_only:
                continue
            if within is None or within.match(path):
                out.extend((m.start(), m.end(), kid) for m in rx.finditer(line) if m.end() > m.start())
        return out


# ---------------------------------------------------------------- utilidades de archivos

COMMENT_START = re.compile(rb'^\s*(/\*|\*|//|#|;|--|<!--|\||\{\*|dnl\b|rem\b)', re.I)
SPEC_SECTION = re.compile(rb'^%(package|description|prep|build|install|check|clean|files|changelog|pre|post|preun|'
                          rb'postun|pretrans|posttrans|preuntrans|postuntrans|trigger\w*|filetrigger\w*|'
                          rb'transfiletrigger\w*|verifyscript|generate_buildrequires|conf|sourcelist|patchlist)\b')
CL_DATE = re.compile(rb'^\*\s+\w{3}\s+(\w{3})\s+(\d{1,2})\s+(\d{4})')
MONTHS = {m: i for i, m in enumerate(b'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(), 1)}
# un literal de cadena renombrado en una línea que recorta o rellena con una longitud fija: el número ya no coincide
LENGTH_FN = re.compile(rb'\b(?:substr|mb_substr|strncmp|strncasecmp|str_pad|substr_compare)\s*\([^;]*?,\s*-?\d+')
STR_LIT = re.compile(rb"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
PO_KEY = re.compile(rb'^\s*(msgid|msgid_plural|msgstr|msgctxt)\b')


def header_lines(lines):
    """Índices del primer bloque de comentarios del archivo (el encabezado de licencia o copyright).

    Se omiten las líneas en blanco, `<?php` y un shebang previo; el bloque termina en la primera línea
    que no es comentario ni está dentro de uno, y en la primera línea en blanco una vez visto un comentario,
    de modo que un segundo bloque de comentarios más abajo es texto ordinario."""
    idx, in_block, seen = set(), False, False
    for i, l in enumerate(lines[:120]):
        s = l.strip()
        if in_block:
            idx.add(i)
            if b'*/' in s or b'-->' in s or b'*}' in s:
                in_block = False
            continue
        if not s:
            if seen:
                break
            continue
        if s.startswith(b'<?php') or s.startswith(b'#!') or s == b'<?':
            if s.startswith(b'<?php') and b'/*' in s:
                idx.add(i); seen = True; in_block = b'*/' not in s.split(b'/*', 1)[1]
            continue
        if s.startswith(b'/*') or s.startswith(b'<!--') or s.startswith(b'{*'):
            idx.add(i); seen = True
            in_block = not (b'*/' in s[2:] or b'-->' in s[4:] or b'*}' in s[2:])
            continue
        if COMMENT_START.match(l):
            idx.add(i); seen = True
            continue
        break
    return idx


def file_class(path):
    p = path.lower()
    base = os.path.basename(p)
    ext = base.rsplit('.', 1)[-1] if '.' in base else ''
    if ext == 'spec':
        return 'spec'
    if ext in ('po', 'pot'):
        return 'po'
    if ext == 'mo':
        return 'mo'
    if ext == 'lang':
        return 'lang'
    if p.startswith('tests/') or '/tests/' in p:
        return 'tests'
    if p.startswith('.github/') or 'dockerfile' in base:
        return 'ci'
    return {'php': 'php', 'inc': 'php', 'module': 'php', 'class': 'php', 'js': 'js', 'css': 'css', 'scss': 'css',
            'less': 'css', 'tpl': 'tpl', 'hlp': 'help', 'sh': 'shell', 'bash': 'shell', 'py': 'python',
            'sql': 'sql', 'db': 'sql', 'xml': 'xml', 'html': 'html', 'htm': 'html', 'md': 'docs', 'txt': 'docs',
            'rst': 'docs', 'conf': 'conf', 'ini': 'conf', 'cfg': 'conf', 'cnf': 'conf', 'lua': 'conf',
            'service': 'systemd', 'timer': 'systemd', 'socket': 'systemd', 'path': 'systemd', 'te': 'selinux',
            'fc': 'selinux', 'if': 'selinux', 'cil': 'selinux', 'nft': 'nft', 'json': 'json', 'csv': 'csv',
            'agi': 'asterisk'}.get(ext, 'other')


def git(repo, *args, check=True):
    p = subprocess.run(['git', '-C', repo, *args], capture_output=True)
    if check and p.returncode:
        raise RuntimeError(f'git {" ".join(args)}: {p.stderr.decode(errors="replace").strip()}')
    return p.stdout


def tracked(repo):
    out = []
    for rec in git(repo, 'ls-files', '-s', '-z').split(b'\0'):
        if not rec:
            continue
        meta, path = rec.split(b'\t', 1)
        mode = meta.split()[0].decode()
        if mode == '160000':
            continue
        out.append((path.decode('utf-8', 'surrogateescape'), mode))
    return out


def sha256(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


# ---------------------------------------------------------------- planificación

class RepoPlan:
    def __init__(self, repo, rmap, keep):
        self.repo, self.rmap, self.keep = repo, rmap, keep
        self.r = {'repo': os.path.basename(os.path.abspath(repo)), 'head': '', 'renames': 0, 'changes': 0,
                  'renamed_hits': 0, 'allowlisted_hits': 0, 'unclassified_hits': 0, 'hits_by_class': {},
                  'renamed_by_rule': {}, 'allowlisted_by_rule': {}, 'persisted_hits': {}, 'unclassified': [],
                  'binary_with_hits': [], 'mo_regenerate': [], 'po_msgid_kept': [], 'length_dependent': [], 'errors': [],
                  'renamed_paths': []}
        self.moves = {}        # anterior -> nuevo
        self.contents = {}     # ruta anterior -> bytes nuevos
        self.links = {}        # ruta anterior -> destino nuevo
        self.kept_blob = []    # texto de código conservado por reglas con alcance de ruta (llamadores de msgid de .po)

    def count(self, cls, path, lineno, line, hits):
        r = self.r
        for pos, st, det in hits:
            r['hits_by_class'][cls] = r['hits_by_class'].get(cls, 0) + 1
            if st == 'renamed':
                r['renamed_hits'] += 1
                r['renamed_by_rule'][det] = r['renamed_by_rule'].get(det, 0) + 1
            elif st == 'kept':
                r['allowlisted_hits'] += 1
                r['allowlisted_by_rule'][det] = r['allowlisted_by_rule'].get(det, 0) + 1
            else:
                r['unclassified_hits'] += 1
                text = line[max(0, pos - 50):pos + 60].decode('utf-8', 'replace').strip()
                r['unclassified'].append({'path': path, 'line': lineno, 'why': det, 'text': text})

    def plan(self):
        r = self.r
        r['head'] = git(self.repo, 'rev-parse', '--short', 'HEAD', check=False).decode().strip()
        files = tracked(self.repo)
        paths = {p for p, _ in files}
        # nombres: por cada componente de ruta único
        comp_seen = {}
        for path, mode in files:
            parts = path.split('/')
            new_parts = []
            for i, comp in enumerate(parts):
                prefix = '/'.join(parts[:i + 1])
                cb = comp.encode('utf-8', 'surrogateescape')
                # cada componente se decide por su propia ruta: el archivo por su entrada, un directorio por dir_kept
                kid = self.keep.name_kept(path) if i == len(parts) - 1 else self.keep.dir_kept(prefix)
                if kid:
                    hits = [(m.start(), 'kept', kid) for m in WORD.finditer(cb)]
                    new = cb
                else:
                    new, hits = self.rmap.rewrite(cb, self.keep.protect(path, cb), 'names')
                if prefix not in comp_seen:
                    comp_seen[prefix] = True
                    self.count('name', path, 0, cb, hits)
                new_parts.append(new.decode('utf-8', 'surrogateescape'))
            newpath = '/'.join(new_parts)
            if newpath != path:
                self.moves[path] = newpath
        targets = {}
        for old, new in self.moves.items():
            if new in targets or (new in paths and new not in self.moves):
                r['errors'].append(f'rename target exists twice or already tracked: {old} -> {new}')
            targets[new] = old
        # contenidos: primero todo salvo .po/.pot (necesitan los llamadores conservados), después .po/.pot
        order = sorted(files, key=lambda f: f[0].lower().endswith(('.po', '.pot')))
        for path, mode in order:
            full = os.path.join(self.repo, path)
            if mode == '120000':
                self.plan_link(path, full)
                continue
            try:
                with open(full, 'rb') as fh:
                    data = fh.read()
            except OSError as e:
                r['errors'].append(f'cannot read {path}: {e}')
                continue
            self.plan_file(path, data)
        self.check_spec_files(files)
        changed = set(self.moves) | set(self.contents) | set(self.links)
        r['renames'] = len(self.moves)
        r['changes'] = len(changed)
        r['renamed_paths'] = sorted([o, n] for o, n in self.moves.items())
        return r

    def plan_link(self, path, full):
        target = os.readlink(full).encode('utf-8', 'surrogateescape')
        if self.keep.file_kept(path):
            self.count('symlink', path, 0, target, [(m.start(), 'kept', self.keep.file_kept(path))
                                                    for m in WORD.finditer(target)])
            return
        new, hits = self.rmap.rewrite(target, [], 'names')
        self.count('symlink', path, 0, target, hits)
        if new != target:
            self.links[path] = new.decode('utf-8', 'surrogateescape')

    def plan_file(self, path, data):
        r, keep = self.r, self.keep
        cls = file_class(path)
        kid = keep.file_kept(path)
        if kid:
            if WORD.search(data):
                self.kept_blob.append(data)
            self.count(cls, path, 0, b'', [(m.start(), 'kept', kid) for m in WORD.finditer(data)])
            return
        is_binary = b'\0' in data[:8192] or path.lower().endswith('.mo')
        if is_binary and keep.binary:
            hits = [(m.start(), 'kept', keep.binary) for m in WORD.finditer(data)]
            if hits:
                r['binary_with_hits'].append(path)
                if path.lower().endswith('.mo'):
                    r['mo_regenerate'].append(path)
            self.count(cls, path, 0, b'', hits)
            return
        if not WORD.search(data):
            return
        lines = data.split(b'\n')
        hdr = header_lines(lines) if keep.header else set()
        is_spec, is_po = cls == 'spec', cls == 'po'
        section, cl_date, po_state = None, None, None
        blob = b'\n'.join(self.kept_blob) if is_po else b''
        new_lines, changed = [], False
        for i, line in enumerate(lines):
            if is_spec:
                m = SPEC_SECTION.match(line)
                if m:
                    section = m.group(1).decode()
                    cl_date = None
                elif section == 'changelog':
                    d = CL_DATE.match(line)
                    if d and d.group(1) in MONTHS:
                        cl_date = f'{int(d.group(3)):04d}-{MONTHS[d.group(1)]:02d}-{int(d.group(2)):02d}'
            if is_po:
                k = PO_KEY.match(line)
                if k:
                    po_state = k.group(1).decode()
                elif not line.startswith(b'"'):
                    po_state = None
            if not WORD.search(line):
                new_lines.append(line)
                continue
            kept_by, scoped = None, False
            if i in hdr and keep.header[0].search(line):
                kept_by = keep.header[1]
            elif is_spec and section == 'changelog' and keep.changelog and (
                    keep.changelog[0] is None or cl_date is None or cl_date < keep.changelog[0]):
                kept_by = keep.changelog[1]
            elif is_spec and keep.specdeps and keep.specdeps[0].search(line):
                kept_by = keep.specdeps[1]
            else:
                kept_by, scoped = keep.line_kept(path, line)
                if kept_by and is_spec and section == 'files':
                    r['errors'].append(f'{path}:{i + 1}: keep entry {kept_by} keeps a %files path while the '
                                       f'installed file is renamed (spec %files consistency)')
            if kept_by:
                if scoped and not is_po:
                    self.kept_blob.append(line)
                self.count(cls, path, i + 1, line, [(m.start(), 'kept', kept_by) for m in WORD.finditer(line)])
                new_lines.append(line)
                continue
            protect = keep.protect(path, line)
            if not is_po:
                for s, e, _ in keep.protect(path, line, scoped_only=True):
                    self.kept_blob.append(line[s:e])
            new, hits = self.rmap.rewrite(line, protect, 'content')
            if is_po and po_state in ('msgid', 'msgid_plural') and new != line:
                q = line.find(b'"')
                frag = line[q + 1:line.rfind(b'"')] if q >= 0 else b''
                # el llamador escribe el msgid como literal entrecomillado: solo cuenta una copia entrecomillada en el texto conservado
                if frag and WORD.search(frag) and (b'"' + frag + b'"' in blob or b"'" + frag + b"'" in blob):
                    r['po_msgid_kept'].append(f'{path}:{i + 1}')
                    hits = [(p, 'kept', 'po-msgid-caller-kept') for p, _, _ in hits]
                    new = line
            if new != line and LENGTH_FN.search(line):
                lits = [m.span() for m in STR_LIT.finditer(line)]
                inlit = lambda p: any(a < p < b for a, b in lits)
                if any(st == 'renamed' and inlit(p) for p, st, _ in hits):
                    # estas líneas se corrigen a mano; --apply --allow-length-dependent las renombra de todos modos
                    r['length_dependent'].append(f'{path}:{i + 1}')
                    hits = [(p, 'unclassified', 'length-dependent') if st == 'renamed' and inlit(p) else (p, st, d)
                            for p, st, d in hits]
            self.count(cls, path, i + 1, line, hits)
            for kind, frm, to, scope, persisted, reason, n in self.rmap.asserts:
                if persisted in ('P7', 'ext') and frm.encode() in line and new != line:
                    c = self.r['persisted_hits']
                    c[frm] = c.get(frm, 0) + line.count(frm.encode())
            changed |= new != line
            new_lines.append(new)
        if changed:
            self.contents[path] = b'\n'.join(new_lines)

    def check_spec_files(self, files):
        """Una ruta instalada por %files debe renombrarse exactamente igual que el archivo rastreado que la provee."""
        for path, _ in files:
            if not path.endswith('.spec') or self.keep.file_kept(path):
                continue
            data = self.contents.get(path)
            try:
                with open(os.path.join(self.repo, path), 'rb') as fh:
                    old = fh.read()
            except OSError:
                continue
            new = data if data is not None else old
            olines, nlines = old.split(b'\n'), new.split(b'\n')
            if len(olines) != len(nlines):
                continue
            section = None
            for i, (ol, nl) in enumerate(zip(olines, nlines)):
                m = SPEC_SECTION.match(ol)
                if m:
                    section = m.group(1).decode(); continue
                if section != 'files' or not WORD.search(ol):
                    continue
                for otok, ntok in zip(ol.split(), nl.split()):
                    if not otok.startswith(b'/') or b'%' in otok or b'*' in otok:
                        continue
                    suffix_o = otok.decode('utf-8', 'replace').lstrip('/')
                    suffix_n = ntok.decode('utf-8', 'replace').lstrip('/')
                    for tp, _ in files:
                        if tp.endswith('/' + suffix_o) or tp == suffix_o:
                            tn = self.moves.get(tp, tp)
                            if not (tn.endswith('/' + suffix_n) or tn == suffix_n):
                                self.r['errors'].append(f'{path}:{i + 1}: %files {suffix_o} -> {suffix_n} but the '
                                                        f'source {tp} -> {tn}')


# ---------------------------------------------------------------- aplicación

def apply_plan(pl):
    repo = pl.repo
    for old in sorted(pl.moves, key=lambda p: (-p.count('/'), p)):        # primero los más profundos
        new = pl.moves[old]
        os.makedirs(os.path.join(repo, os.path.dirname(new)) or repo, exist_ok=True)
        git(repo, 'mv', '--', old, new)
    for old in pl.moves:                                                # se eliminan los directorios vaciados
        d = os.path.dirname(old)
        while d and os.path.isdir(os.path.join(repo, d)) and not os.listdir(os.path.join(repo, d)):
            os.rmdir(os.path.join(repo, d))
            d = os.path.dirname(d)
    for old, data in pl.contents.items():
        full = os.path.join(repo, pl.moves.get(old, old))
        with open(full, 'r+b') as fh:                                   # mismo inodo: se conserva el modo
            fh.write(data)
            fh.truncate()
    for old, target in pl.links.items():
        full = os.path.join(repo, pl.moves.get(old, old))
        os.unlink(full)
        os.symlink(target, full)
    touched = sorted({pl.moves.get(p, p) for p in set(pl.contents) | set(pl.links)})
    for i in range(0, len(touched), 200):
        git(repo, 'add', '--', *touched[i:i + 200])


def dirty(repo):
    return git(repo, 'status', '--porcelain').strip() != b''


# ---------------------------------------------------------------- CLI

def print_table(reports, mode):
    hdr = f"{'repo':24} {'renames':>7} {'changes':>7} {'hits':>7} {'renamed':>7} {'kept':>7} {'unclass':>7} {'errors':>6}"
    print(f'{TOOL} {VERSION} {mode}')
    print(hdr)
    for r in reports:
        tot = r['renamed_hits'] + r['allowlisted_hits'] + r['unclassified_hits']
        print(f"{r['repo']:24} {r['renames']:7} {r['changes']:7} {tot:7} {r['renamed_hits']:7} "
              f"{r['allowlisted_hits']:7} {r['unclassified_hits']:7} {len(r['errors']):6}")


def export_gate(dest, keep_path):
    os.makedirs(dest, exist_ok=True)
    shutil.copyfile(keep_path, os.path.join(dest, 'keep.txt'))
    shutil.copyfile(os.path.abspath(__file__), os.path.join(dest, 'no_issabel_check.py'))
    print(f'wrote {dest}/keep.txt and {dest}/no_issabel_check.py')


def main(argv=None):
    ap = argparse.ArgumentParser(prog=TOOL, description=__doc__.split('\n')[0])
    ap.add_argument('--map', default=os.path.join(HERE, 'map.tsv'))
    ap.add_argument('--keep', default=os.path.join(HERE, 'keep.txt'))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--dry-run', action='store_true')
    g.add_argument('--apply', action='store_true')
    g.add_argument('--check', action='store_true')
    g.add_argument('--validate', action='store_true')
    g.add_argument('--export-gate', metavar='DIR')
    ap.add_argument('--json', metavar='FILE', help='dry-run/check: write the full report as JSON')
    ap.add_argument('--allow-length-dependent', action='store_true',
                    help='apply: rename the length-dependent literals too (they stay listed in the report as '
                         'length_dependent for a hand fix)')
    ap.add_argument('--report', metavar='FILE', help='apply: report path (default <git-dir>/rename-report.json)')
    ap.add_argument('--show', type=int, default=20, help='unclassified/check examples printed per repo')
    ap.add_argument('--version', action='version', version=f'{TOOL} {VERSION}')
    ap.add_argument('repos', nargs='*')
    a = ap.parse_args(argv)
    try:
        keep = Keep(a.keep)
        rmap = NoMap() if a.check else RenameMap(a.map)
    except (ConfigError, OSError) as e:
        print(f'{TOOL}: {e}', file=sys.stderr)
        return 2
    if a.validate:
        print(f'{TOOL}: map {len(rmap.tokens)} tokens, {len(rmap.stops)} stops, {len(rmap.asserts)} assertions ok; '
              f'keep {len(keep.reasons)} entries ok')
        return 0
    if a.export_gate:
        export_gate(a.export_gate, a.keep)
        return 0
    if not a.repos:
        ap.error('no repository given')
    mode = 'check' if a.check else 'apply' if a.apply else 'dry-run'
    reports, plans = [], []
    for repo in a.repos:
        if not os.path.isdir(os.path.join(repo, '.git')) and git(repo, 'rev-parse', '--git-dir', check=False) == b'':
            print(f'{TOOL}: {repo}: not a git repository', file=sys.stderr)
            return 2
        if not a.check and dirty(repo):
            print(f'{TOOL}: {repo}: dirty tree (commit or stash first); refusing', file=sys.stderr)
            return 2
        pl = RepoPlan(repo, rmap, keep)
        reports.append(pl.plan())
        plans.append(pl)
    doc = {'tool': TOOL, 'version': VERSION, 'mode': mode, 'map_sha256': '' if a.check else sha256(a.map),
           'keep_sha256': sha256(a.keep), 'keep_reasons': keep.reasons, 'repos': reports}
    if a.check:
        bad = 0
        for r in reports:
            n = r['unclassified_hits']
            bad += n
            print(f"{r['repo']}: {n} issabel hit(s) outside keep.txt")
            for u in r['unclassified'][:a.show]:
                print(f"  {u['path']}:{u['line']}: {u['text']}")
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(doc, fh, indent=1)
        return 1 if bad else 0
    print_table(reports, mode)
    for r in reports:
        for u in r['unclassified'][:a.show]:
            print(f"  unclassified {r['repo']}/{u['path']}:{u['line']} [{u['why']}] {u['text']}")
        for ld in r['length_dependent']:
            print(f"  length-dependent {r['repo']}/{ld}")
        for e in r['errors'][:a.show]:
            print(f"  error {r['repo']}: {e}")
    if a.dry_run:
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(doc, fh, indent=1)
        return 0
    def blocking(r):
        n = r['unclassified_hits']
        if a.allow_length_dependent:
            n -= sum(1 for u in r['unclassified'] if u['why'] == 'length-dependent')
        return n or r['errors']
    blocked = [r['repo'] for r in reports if blocking(r)]
    if blocked:
        print(f'{TOOL}: refusing --apply: unclassified hits or errors in {", ".join(blocked)}', file=sys.stderr)
        return 1
    for pl in plans:
        apply_plan(pl)
        if not a.report:          # un informe por repositorio, dentro de su directorio git
            out = os.path.join(pl.repo, git(pl.repo, 'rev-parse', '--git-dir').decode().strip(), 'rename-report.json')
            with open(out, 'w') as fh:
                json.dump(dict(doc, repos=[pl.r]), fh, indent=1)
    if a.report:                  # un informe para todos los repositorios de la ejecución
        with open(a.report, 'w') as fh:
            json.dump(doc, fh, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
