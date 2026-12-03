"""Appends Emenda Constitucional nº 142, de 2026 (public security, SUSP) to constituicao/ (one new commit on main).

    python -X utf8 append.py --repo DIR [--src DIR] [--dry-run]

EC 142 (DOU 3.12.2026, edição extra; in force on publication) amends arts. 5º, 15, 22, 23, 24, 40, 49, 84, 103-B,
130-A and 144 and ADCT art. 76, adds arts. 144-A and 144-B and ADCT arts. 139 and 140, revokes art. 144, III and
§ 3º, and splits Capítulo III of Título V into Seções I-III. The script:

1. downloads (or reads from --src) Planalto's consolidated Constitution and the text of EC 142, and checks the
   sha256 recorded below (Planalto republishes the consolidated page; a later copy will differ, so keep the sources);
2. reads the consolidated page paragraph by paragraph (struck text and annotation links dropped) into one list of
   lines per article, as the files hold them;
3. for each article EC 142 touches, compares the consolidated lines with the file on main and takes a changed or new
   line only when it appears word for word in EC 142 itself; every other difference (old formatting quirks of the
   consolidated page) keeps main's line. New articles are taken whole, and each of their lines must appear in EC 142;
4. adds the three Seção headings to titulos.md, updates constituicao/README.md and makes one commit dated noon
   America/Sao_Paulo on 2026-12-03, committer Lexifina, with In-force, Source and Kind trailers.
"""
import argparse
import difflib
import hashlib
import html
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CONS = 'https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm'
EC = 'https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc142.htm'
SHA = {'constituicao.htm': 'd146aee0d7955efe5e96f059cbb47ab41646fe88d820d9eca12e174652231655',
       'emc142.htm': 'cc0e32a474b53f237934c5f5949afc6626bb12d8814f8b996d6803948a818cb5'}
DAY = '2026-12-03'
CHG = ['art-005', 'art-015', 'art-022', 'art-023', 'art-024', 'art-040', 'art-049', 'art-084', 'art-103-b',
       'art-130-a', 'art-144', 'adct-art-076']
NEW = ['art-144-a', 'art-144-b', 'adct-art-139', 'adct-art-140']
ROWS = {'art-144-a': ('Art. 144-A', 'art-144'), 'art-144-b': ('Art. 144-B', 'art-144-a'),
        'adct-art-139': ('ADCT Art. 139', 'adct-art-138'), 'adct-art-140': ('ADCT Art. 140', 'adct-art-139')}
SECOES = ['Seção I', 'Disposições Gerais', 'Seção II', 'Do Sistema Único de Segurança Pública', 'Seção III',
          'Do Sistema de Políticas Penais']


def paras(raw):
    t = raw.decode('cp1252', 'replace')
    t = re.sub(r'(?is)<(script|style)\b.*?</\1>', '', t)
    t = re.sub(r'(?is)<!--.*?-->', '', t)
    for _ in range(3):
        t = re.sub(r'(?is)<(strike|s|del)\b[^>]*>.*?</\1\s*>', '', t)
    # annotation links: anchor whose text is a parenthetical
    def ann(m):
        inner = re.sub(r'<[^>]+>', '', m.group(2))
        inner = re.sub(r'\s+', ' ', html.unescape(inner)).strip()
        return '' if inner.startswith('(') and inner.endswith(')') else m.group(0)
    t = re.sub(r'(?is)<a\b([^>]*)>(.*?)</a\s*>', ann, t)
    out = []
    for m in re.finditer(r'(?is)<p\b([^>]*)>(.*?)(?=<p\b|</body)', t):
        attrs, body = m.group(1), m.group(2)
        center = bool(re.search(r'(?i)align\s*=\s*"?center', attrs))
        for chunk in re.split(r'(?i)<br\s*/?>', body):
            s = html.unescape(re.sub(r'<[^>]+>', ' ', chunk)).replace('\xa0', ' ')
            s = re.sub(r'\s+', ' ', s).strip()
            s = re.sub(r' ([,;:.])', r'\1', s)
            if s:
                out.append((center, s))
    return out


ANN = re.compile(r'\s*\((Regulamento|Vide [^)]*|Redação dada [^)]*|Incluíd[oa] [^)]*|Produção de efeito[^)]*|'
                 r'Promulgação[^)]*)\)\s*$')


def articles(raw):
    arts, cur, adct = {}, None, False
    for center, s in paras(raw):
        if s.startswith('ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS'):
            adct, cur = True, None
            continue
        if center:
            continue
        if adct and s.startswith('Brasília, 5 de outubro de 1988'):
            break
        m = re.match(r'Art\. (\d+)(?:º|°|o)?(?:-([A-Z]))?\.?\s', s)
        if m:
            n = int(m.group(1))
            key = ('adct-' if adct else '') + f'art-{n:03d}' + (f'-{m.group(2).lower()}' if m.group(2) else '')
            if key in arts:
                key = key + '#dup'
            cur = key
            arts[cur] = []
        if cur is None:
            continue
        while True:
            s2 = ANN.sub('', s).strip()
            if s2 == s:
                break
            s = s2
        if s:
            arts[cur].append(s)
    return arts




def fetch(src, name, url):
    p = src / name
    if not p.exists():
        req = urllib.request.Request(url.replace('https://', 'http://'), headers={'User-Agent': 'Mozilla/5.0'})
        p.write_bytes(urllib.request.urlopen(req, timeout=180).read())
    got = hashlib.sha256(p.read_bytes()).hexdigest()
    if got != SHA[name]:
        sys.exit(f'{name}: sha256 {got} != {SHA[name]} (a newer copy: check it, then update SHA)')
    return p.read_bytes()


def lab(l):
    m = re.match(r'^(Art\. \d+\S*|§ \d+\S*|Parágrafo único|[IVXLC]+(?:-[A-Z])?(?= |$)|[a-z]\))', l)
    return re.sub(r'[.\-–°º]+$', '', m.group(1)).replace('°', 'º') if m else None


def build(raw, ecraw, repo):
    ec = re.sub(r'(?is)<(script|style).*?</\1>', '', ecraw.decode('cp1252', 'replace'))
    ec = re.sub(r'<[^>]+>', '', re.sub(r'(?i)<br\s*/?>|</p>', '\n', ec))
    N = lambda x: re.sub(r'\s+', ' ', html.unescape(x).replace('\xa0', ' ').replace('"', ' ')
                         .replace('(NR)', ' ')).strip()
    ecn = N(ec)
    inec = lambda l: len(N(l)) > 3 and N(l) in ecn
    arts = articles(raw)
    out, report = {}, []
    for k in NEW:
        bad = [l for l in arts[k] if not inec(l)]
        if bad:
            sys.exit(f'{k}: lines not in EC 142: {bad[:2]}')
        out[k] = arts[k]
    for k in CHG:
        want = (repo / f'{k}.md').read_text(encoding='utf-8').splitlines()
        got = arts[k]
        res, applied, skipped = [], 0, []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, want, got, autojunk=False).get_opcodes():
            if op == 'equal':
                res += want[i1:i2]
            elif j2 > j1 and all(inec(l) for l in got[j1:j2]):
                res += got[j1:j2]; applied += 1
            elif op == 'replace' and any(inec(l) for l in got[j1:j2]):
                W = list(want[i1:i2]); wl = [lab(w) for w in W]
                last = -1
                for g in got[j1:j2]:
                    if not inec(g):
                        if lab(g) in wl: last = wl.index(lab(g))
                        continue
                    if lab(g) in wl:
                        last = wl.index(lab(g)); W[last] = g
                    else:
                        W.insert(last + 1, g); wl.insert(last + 1, lab(g)); last += 1
                res += W; applied += 1
                skipped.append(('merged', [w[:40] for w in want[i1:i2]], [w[:40] for w in W]))
            else:
                res += want[i1:i2]
                skipped.append((op, [w[:50] for w in want[i1:i2]][:2], [g[:50] for g in got[j1:j2]][:2]))
        out[k] = res
        report.append(f'{k}: applied {applied} hunks, skipped {len(skipped)}')
        for s in skipped:
            report.append('   skip ' + repr(s)[:300])

    return out, report


def git(repo, *a, env=None):
    return subprocess.run(['git', '-C', str(repo), *a], check=True, capture_output=True, text=True,
                          env=env).stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True, type=Path)
    ap.add_argument('--src', type=Path, default=Path('src'))
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    a.src.mkdir(parents=True, exist_ok=True)
    raw, ecraw = fetch(a.src, 'constituicao.htm', CONS), fetch(a.src, 'emc142.htm', EC)
    cdir = a.repo / 'constituicao'
    if (cdir / 'art-144-a.md').exists():
        sys.exit('main already holds EC 142')
    out, report = build(raw, ecraw, cdir)
    print('\n'.join(l for l in report if not l.startswith(' ')))
    if a.dry_run:
        return
    for k, v in out.items():
        (cdir / f'{k}.md').write_bytes(('\n'.join(v) + '\n').encode('utf-8'))
    t = (cdir / 'titulos.md').read_text(encoding='utf-8').splitlines()
    i = t.index('DA SEGURANÇA PÚBLICA')
    t[i + 1:i + 1] = SECOES
    (cdir / 'titulos.md').write_bytes(('\n'.join(t) + '\n').encode('utf-8'))
    r = (cdir / 'README.md').read_text(encoding='utf-8')
    m = re.search(r'CF/88 · (\d+) versions, from 1988-10-05 \(latest in force: [0-9-]+\)', r)
    r = r.replace(m.group(0), f'CF/88 · {int(m.group(1)) + 1} versions, from 1988-10-05 (latest in force: {DAY})')
    for k in CHG + ['titulos']:
        r = re.sub(r'(\[' + re.escape(k) + r'\.md\]\(' + re.escape(k) + r'\.md\) \| )(\d+)( \| )[0-9-]*( \|)',
                   lambda m: f'{m.group(1)}{int(m.group(2)) + 1}{m.group(3)}{DAY}{m.group(4)}', r, count=1)
    for k, (name, after) in ROWS.items():
        lines = r.split('\n')
        j = next(n for n, l in enumerate(lines) if f'[{after}.md]' in l)
        lines.insert(j + 1, f'| {name} | [{k}.md]({k}.md) | 1 | {DAY} |')
        r = '\n'.join(lines)
    r = r.rstrip('\n') + f"""

Latest change: Emenda Constitucional nº 142, de 3 de dezembro de 2026 (DOU 3.12.2026, edição extra), in force
{DAY}. Official text: <{EC}> (sha256 `{SHA['emc142.htm']}`); consolidated text: <{CONS}> (sha256
`{SHA['constituicao.htm']}`), retrieved 2026-12-10. Recreated by `tools/constitution/append.py`.
"""
    (cdir / 'README.md').write_bytes(r.encode('utf-8'))
    git(a.repo, 'add', 'constituicao', 'tools/constitution/append.py')
    env = dict(os.environ, GIT_AUTHOR_NAME='Emenda Constitucional nº 142, de 2026',
               GIT_AUTHOR_EMAIL='ec-142-2026@planalto.invalid', GIT_AUTHOR_DATE=f'{DAY}T12:00:00-03:00',
               GIT_COMMITTER_DATE=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S+00:00'))
    git(a.repo, '-c', 'user.name=Lexifina', '-c', 'user.email=brazil-law@lexifina.com', 'commit', '-q', '-m', MSG,
        env=env)
    print(git(a.repo, 'rev-parse', 'HEAD'))


MSG = f"""CF/88: Arts. 5º, 15, 22, 23, 24, 40, 49, 84, 103-B, 130-A, 144, 144-A, 144-B; ADCT 76, 139, 140 (Emenda Constitucional nº 142, de 2026)

Altera os arts. 5º, 15, 22, 23, 24, 40, 49, 84, 103-B, 130-A e 144 da Constituição Federal e o art. 76 do ADCT;
acrescenta os arts. 144-A e 144-B à Constituição Federal e os arts. 139 e 140 ao ADCT (segurança pública: Sistema
Único de Segurança Pública, polícias municipais, Sistema de Políticas Penais). Revoga o inciso III do caput e o
§ 3º do art. 144. Capítulo III do Título V passa a ter as Seções I a III.

CF/88, changed: Arts. 5º, 15, 22, 23, 24, 40, 49, 84, 103-B, 130-A, 144; ADCT Art. 76; titles
CF/88, added: Arts. 144-A, 144-B; ADCT Arts. 139, 140

Law: Emenda Constitucional nº 142, de 2026
Kind: constitution
Enacted: 2026-12-03
Published: 2026-12-03
In-force: {DAY}
Source: {EC}
Consolidated: {CONS}
"""

if __name__ == '__main__':
    main()
