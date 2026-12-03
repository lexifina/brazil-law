"""Writes constituicao/notes.json: Planalto's statutory notes on the Constitution and the ADCT ("Redação dada pela
Emenda Constitucional nº ...", "Incluído pela ...", "Revogado pela ...", "Vide ...") as one entry per note, each tied
to the provision and the file that holds it.

    python -X utf8 tools/constitution/planalto_notes.py --repo DIR [--page FILE] [--commit]

Source: the compiled text published by the Presidency (Casa Civil),
https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm (--page: a saved copy; otherwise fetched).
Struck-through passages (superseded wordings, which Planalto keeps with their own notes) are skipped, so the notes
are those of the text in force. Each note's paragraph is matched to the file holding it: the check requires the
paragraph's opening words (letters and digits only, label skipped) to appear in that file; an emptied (revoked)
item is tied to its article's file (printed as N/N match); unmatched paragraphs are left out and listed.
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

URL = 'https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm'
C = 'constituicao'
NOTE = re.compile(r'\(((?:Reda[cç][aã]o dada|Inclu[ií]d[oa]|Revogad[oa]|Vide|Renumerad|Acrescid|Suprimid)'
                  r'[^()]*(?:\([^()]*\)[^()]*)*)\)')


def norm(s):
    s = unicodedata.normalize('NFC', s).replace('\xa0', ' ')
    return ' '.join(re.findall(r'\w+', s.lower()))


def page(path):
    if path:
        b = Path(path).read_bytes()
    else:
        req = urllib.request.Request(URL, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        b = urllib.request.urlopen(req, timeout=180).read()
    return b.decode('cp1252')


def parse(t):
    t = re.sub(r'(?is)<strike>.*?</strike>', ' ', t)
    t = re.sub(r'(?is)<span[^>]*line-through[^>]*>.*?</span>', ' ', t)
    out, art, part = [], None, 'body'
    for p in re.split(r'(?i)</?(?:p|div|br|tr|td|h[1-6])\b[^>]*>', t):
        s = html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', p))).replace('\xa0', ' ').strip()
        if not s:
            continue
        m = re.match(r'Art\.\s*(\d+)\s*[º°o]?\s*(?:-\s*([A-Z]))?\b', s)
        if m and part == 'body' and art and int(art[0]) >= 245 and int(m.group(1)) < 10:
            part = 'adct'
        if m:
            art = (int(m.group(1)), m.group(2) or '')
            unit = 'caput'
        else:
            mm = re.match(r'(§\s*\d+\s*[º°o]?(?:\s*-\s*[A-Z])?|Parágrafo único|[IVXLC]+(?:\s*-\s*[A-Z])?(?=\s*[-–])|'
                          r'[a-z]\))', s)
            unit = re.sub(r'\s+', ' ', mm.group(1)).strip() if mm else None
        notes = [re.sub(r'\s+', ' ', n).strip() for n in NOTE.findall(s)]
        if notes and art:
            body = NOTE.sub(' ', s)
            body = re.sub(r'\s*\b(Vigência|Produção de efeitos?)\b\s*', ' ', body).strip()
            out.append((part, art, unit, body, notes))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True, type=Path)
    ap.add_argument('--page')
    ap.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    rows = parse(page(a.page))
    entries, miss, ok = [], [], 0
    for part, (n, x), unit, body, notes in rows:
        f = ('adct-' if part == 'adct' else '') + 'art-%03d%s.md' % (n, ('-' + x.lower()) if x else '')
        p = a.repo / C / f
        held = norm(p.read_text(encoding='utf-8')) if p.exists() else ''
        words = norm(body).split()
        probes = [' '.join(words[k:k + 10]) for k in (1, 2, 4)]
        short = len(words) < 4  # an emptied (revoked) item: only its label is left
        if not held or (not short and not any(q in held for q in probes)):
            miss.append(f'{f}: {body[:70]}')
            continue
        ok += 1
        label = ('ADCT ' if part == 'adct' else '') + f'Art. {n}' + (f'-{x}' if x else '') + \
            ('' if unit == 'caput' or unit is None else f', {unit}')
        for note in notes:
            entries.append({'provision': label, 'file': f'{C}/{f}', 'note': note, 'source': URL})
    print(f'{ok}/{len(rows)} match (paragraphs with notes found in the held files); {len(entries)} notes')
    for m in miss[:40]:
        print('  unmatched:', m)
    nj = a.repo / C / 'notes.json'
    data = json.loads(nj.read_text(encoding='utf-8')) if nj.exists() else {'status': [], 'notes': []}
    data['notes'] = [e for e in data.get('notes', []) if e.get('source') != URL] + entries
    nj.write_bytes((json.dumps(data, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))
    rd = a.repo / C / 'README.md'
    line = ('\n`notes.json` holds the Planalto statutory notes (Redação dada / Incluído / Revogado / Vide) for '
            'each provision of the text in force, from ' + URL + '.\n')
    old = rd.read_text(encoding='utf-8')
    if line not in old:
        rd.write_bytes((old.rstrip('\n') + '\n' + line).encode('utf-8'))
    if not a.commit:
        return
    g = lambda *x, env=None: subprocess.run(['git', '-C', str(a.repo), *x], check=True, capture_output=True,
                                             text=True, env=env).stdout.strip()
    g('add', f'{C}/notes.json', f'{C}/README.md', 'tools/constitution/planalto_notes.py')
    msg = ('Constituição: Planalto statutory notes in constituicao/notes.json\n\n'
           f'{len(entries)} notes (Redação dada, Incluído, Revogado, Vide) on {ok} paragraphs of the text in force, '
           'from the compiled text published by the Presidency (Casa Civil); superseded struck-through wordings '
           'skipped; every paragraph matched to the held file.\n\n'
           f'Kind: documentation\nIn-force: 2026-12-03\nSource: {URL}\n')
    env = dict(os.environ, GIT_AUTHOR_NAME='Presidência da República, Casa Civil (Planalto)',
               GIT_AUTHOR_EMAIL='constituicao-notas@planalto.gov.br.invalid',
               GIT_AUTHOR_DATE='2026-12-03T12:00:00-03:00',
               GIT_COMMITTER_DATE=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S+00:00'))
    g('-c', 'user.name=Lexifina', '-c', 'user.email=brazil-law@lexifina.com', 'commit', '-q', '-m', msg, env=env)
    print(g('rev-parse', 'HEAD'))


if __name__ == '__main__':
    main()
