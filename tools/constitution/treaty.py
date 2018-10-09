"""Adds a treaty that Brazil approved under Art. 5 § 3 of the Constitution (rank of a constitutional amendment) to the
brazil-law repository as a reference text, from the original publication of its promulgating decree as the Câmara
dos Deputados' legislation database (LegIn) carries it (append-only: one new commit on HEAD, made with git plumbing,
so no checkout is needed).

    python -X utf8 tools/constitution/treaty.py --repo DIR --src DIR --treaty crpd [--commit]

1. Fetches into --src (unless already there) the decree's "Publicação Original" page (TREATIES[...]['url']) and
   checks its sha256.
2. Turns the page's text block (between its "texto" and "rodapeTexto" blocks) into lines: one per paragraph, table
   row or line break; the alínea markers the page sets in a cell of their own ("a)") are put before their text.
3. Splits it: decreto.md (the decree, to its signatures), then each instrument annexed (the title lines in
   PARTS): its preamble (preambulo.md) and one file per "Artigo N" (art-NNN.md, "# Artigo N" and the article's
   own heading, when the page prints one, on the next line).
4. Checks: articles 1..N of each instrument once, in order, N as in PARTS; the words written are all the words of
   the text block, in order, nothing left over or added.
5. Writes them under FOLDER with a README.md into a new tree on top of HEAD's (git mktree, reading only the trees on
   the new paths), and with --commit commits: authored by the promulgating decree, dated noon Brasília time on the day the decree was
   published in the Diário Oficial da União (it enters into force on publication, its own art. 3); committer
   Lexifina, dated now, never earlier than HEAD's committer date. Kind: reference. The branch ref is moved; nothing
   is pushed.
"""
import argparse
import collections
import datetime as dt
import hashlib
import html
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

TREATIES = {
    'crpd': {
        'url': 'https://www2.camara.leg.br/legin/fed/decret/2009/'
               'decreto-6949-25-agosto-2009-590871-publicacaooriginal-115983-pe.html',
        'sha256': '60ae4c8b6c40a3686ccb1ce7cca40c15d978a4853abd1423631426aa9c46491e',
        'folder': 'international/convencao-direitos-pessoas-com-deficiencia',
        'title': 'Convenção sobre os Direitos das Pessoas com Deficiência e seu Protocolo Facultativo',
        'decree': 'Decreto nº 6.949, de 25 de agosto de 2009', 'email': 'decreto-6949-2009',
        'published': '2009-08-26', 'dou': 'Diário Oficial da União, Seção 1, 26/8/2009, p. 3',
        'approval': 'Decreto Legislativo nº 186, de 9 de julho de 2008 (procedimento do § 3º do art. 5º)',
        'parts': [('CONVENÇÃO SOBRE OS DIREITOS DAS PESSOAS COM DEFICIÊNCIA', '', 50),
                  ('PROTOCOLO FACULTATIVO À CONVENÇÃO SOBRE OS DIREITOS DAS PESSOAS COM DEFICIÊNCIA',
                   'protocolo-facultativo', 18)],
    },
    'marrakesh': {
        'url': 'https://www2.camara.leg.br/legin/fed/decret/2018/'
               'decreto-9522-8-outubro-2018-787228-publicacaooriginal-156549-pe.html',
        'sha256': '00adea27b89c5c803cd7303d5fd45ee7f5e99176d944d46b32087d017d1815cd',
        'folder': 'international/tratado-de-marraqueche',
        'title': 'Tratado de Marraqueche para Facilitar o Acesso a Obras Publicadas às Pessoas Cegas, com Deficiência '
                 'Visual ou com Outras Dificuldades para Ter Acesso ao Texto Impresso',
        'decree': 'Decreto nº 9.522, de 8 de outubro de 2018', 'email': 'decreto-9522-2018',
        'published': '2018-10-09', 'dou': 'Diário Oficial da União, Seção 1, 9/10/2018, p. 1',
        'approval': 'Decreto Legislativo nº 261, de 25 de novembro de 2015 (procedimento do § 3º do art. 5º)',
        'parts': [('Marraqueche, 17 a 28 de junho de 2013', '', 22)],
    },
    'racism': {
        'url': 'https://www2.camara.leg.br/legin/fed/decret/2022/'
               'decreto-10932-10-janeiro-2022-792226-publicacaooriginal-164370-pe.html',
        'sha256': '4c21275aa2d3fb9cc4660348e2aa4d7cb063b4d78165b5fca7509488fdabe004',
        'folder': 'international/convencao-interamericana-contra-o-racismo',
        'title': 'Convenção Interamericana contra o Racismo, a Discriminação Racial e Formas Correlatas de '
                 'Intolerância',
        'decree': 'Decreto nº 10.932, de 10 de janeiro de 2022', 'email': 'decreto-10932-2022',
        'published': '2022-01-11', 'dou': 'Diário Oficial da União, Seção 1, 11/1/2022, p. 1',
        'approval': 'Decreto Legislativo nº 1, de 18 de fevereiro de 2021 (procedimento do § 3º do art. 5º)',
        'parts': [('CONVENÇÃO INTERAMERICANA CONTRA O RACISMO, A DISCRIMINAÇÃO RACIAL E', '', 22)],
    },
}
MARK = re.compile(r'^(?:[a-zA-Z]{1,2}|[ivxlcIVXLC]+|\d{1,2})\)$')
WORD = re.compile(r'\w+')
# an article heading: a whole line "Artigo 1º", or the marked unit "\x00Artigo 1\x01Propósito"
ART = re.compile(r'^(?:\x00)?(Artigo (\d+)º?)(?:\x01(.*))?$')


def text_lines(page: str) -> list:
    t = re.sub(r'<script.*?</script>|<style.*?</style>|<!--.*?-->', '', page, flags=re.S | re.I)
    i = t.index('class="texto"')
    j = t.rindex('<', i, t.index('rodapeTexto', i))
    t = t[t.index('>', i) + 1:j]
    # an article heading "<STRONG>Artigo 1<BR>Propósito</STRONG>" stays one unit
    t = re.sub(r'<strong>\s*(Artigo\s+\d+)\s*(?:<br\s*/?>\s*)?(.*?)</strong>',
               lambda m: '\n\x00' + m.group(1) + '\x01' + re.sub(r'<br\s*/?>', ' ', m.group(2)) + '\n', t,
               flags=re.S | re.I)
    t = re.sub(r'<\s*(br|p|tr|div|h\d|li)\b[^>]*>', '\n', t, flags=re.I)
    t = html.unescape(re.sub(r'<[^>]+>', ' ', t)).replace('\xa0', ' ')
    out = []
    for raw in t.split('\n'):
        line = ' '.join(raw.split())
        if not line:
            continue
        if out and MARK.match(out[-1]):
            out[-1] += ' ' + line
        else:
            out.append(line)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True, type=Path)
    ap.add_argument('--src', required=True, type=Path)
    ap.add_argument('--treaty', required=True, choices=sorted(TREATIES))
    ap.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    T = TREATIES[a.treaty]
    f = a.src / (a.treaty + '.html')
    if not f.exists():
        a.src.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(T['url'], headers={'User-Agent': 'Mozilla/5.0'})
        f.write_bytes(urllib.request.urlopen(req, timeout=120).read())
    raw = f.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != T['sha256']:
        sys.exit(f'{f}: sha256 {sha} differs from {T["sha256"]}')
    lines = text_lines(raw.decode('utf-8'))
    starts = [lines.index(title) for title, _, _ in T['parts']]
    files = {'decreto.md': f'# {T["decree"]}\n' + '\n'.join(lines[:starts[0]]) + '\n'}
    for k, (title, sub, n) in enumerate(T['parts']):
        seg = lines[starts[k]:starts[k + 1] if k + 1 < len(starts) else len(lines)]
        prefix = f'{sub}/' if sub else ''
        # footnotes printed after the instrument ("Notas de rodapé") go to notas.md
        if 'Notas de rodapé' in seg:
            x = seg.index('Notas de rodapé')
            files[f'{prefix}notas.md'] = '\n'.join(['# ' + seg[x], *seg[x + 1:]]) + '\n'
            seg = seg[:x]
        # chapter headings ("CAPÍTULO I" and the line naming it) go to titulos.md, with the article they precede
        chap, titulos = set(), []
        for i, l in enumerate(seg):
            if re.match(r'^CAP[ÍI]TULO [IVXLC]+$', l):
                chap |= {i, i + 1}
        heads = [i for i, l in enumerate(seg) if ART.match(l)]
        nums = [int(ART.match(seg[i]).group(2)) for i in heads]
        if nums != list(range(1, n + 1)):
            sys.exit(f'{title}: articles {nums[:5]}... not 1..{n}')
        files[f'{prefix}preambulo.md'] = '\n'.join([f'# {seg[0]}', *[l for k, l in enumerate(seg[1:heads[0]], 1)
                                                                      if k not in chap]]) + '\n'
        first = [seg[k] for k in sorted(chap) if k < heads[0]]
        if first:
            titulos.append(f'{" ".join(first)} (antes do Artigo 1)')
        for m, i in enumerate(heads):
            mm = ART.match(seg[i])
            label, head = mm.group(1), (mm.group(3) or '').strip()
            end = heads[m + 1] if m + 1 < len(heads) else len(seg)
            body = [l for k, l in enumerate(seg[i + 1:end], i + 1) if k not in chap]
            nxt = [seg[k] for k in sorted(chap) if i < k < end]
            if nxt:
                titulos.append(f'{" ".join(nxt)} (antes do Artigo {nums[m] + 1})')
            if mm.group(3) is None and body and len(body[0]) < 80 and not re.search(r'[.;:,]$', body[0]) \
                    and not re.match(r'^[(\d]', body[0]):
                head, body = body[0], body[1:]  # a plain "Artigo 1º" with its heading on the next line
            files[f'{prefix}art-{nums[m]:03d}.md'] = '\n'.join([f'# {label}', *([head] if head else []),
                                                                 *body]) + '\n'
        if titulos:
            files[f'{prefix}titulos.md'] = '# Capítulos\n' + '\n'.join(titulos) + '\n'
    want = collections.Counter(WORD.findall(' '.join(lines)))
    got_plain = collections.Counter(WORD.findall(' '.join(files.values()).replace('# ' + T['decree'], '', 1)))
    for t in (files.get('titulos.md', ''), files.get('protocolo-facultativo/titulos.md', '')):
        got_plain -= collections.Counter(WORD.findall(' '.join(re.findall(r'\(antes do Artigo \d+\)', t))))
        got_plain -= collections.Counter(['Capítulos'] if t else [])
    if got_plain != want:
        sys.exit(f'the words written differ from the page ({len(got_plain)} vs {len(want)})')
    counts = ', '.join(f'{sub or "tratado"}: {n} artigos' for _, sub, n in T['parts'])
    files['README.md'] = (
        f'# {T["title"]}\n\n'
        f'Texto de referência: tratado aprovado pelo Congresso Nacional pelo {T["approval"]}, por isso equivalente a '
        f'emenda constitucional (art. 5º, § 3º, da Constituição; [`constituicao/`](../../constituicao/)). Promulgado '
        f'pelo {T["decree"]} ({T["dou"]}), em vigor na data da publicação.\n\n'
        f'- Fonte: publicação original do decreto na base de legislação da Câmara dos Deputados, <{T["url"]}> '
        f'(consultada em 2026-12-10); sha256 da página: `{sha}`.\n'
        f'- Ficheiros: `decreto.md` (o decreto), e por instrumento o preâmbulo e um ficheiro por artigo ({counts}).\n'
        '- Reproduzir: `python -X utf8 tools/constitution/treaty.py --repo . --src DIR --treaty '
        f'{a.treaty} --commit`.\n')
    print(f'{a.treaty}: {len(files)} files; {sum(got_plain.values())}/{sum(want.values())} words match')
    git = lambda *x, env=None, inp=None: subprocess.run(['git', '-C', str(a.repo), *x], check=True, capture_output=True,
                                                         env=env, input=inp).stdout.decode('utf-8').strip()
    out = Path(tempfile.mkdtemp())
    for name, t in files.items():
        p = out / T['folder'] / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t, encoding='utf-8', newline='\n')
    print(f'written to {out / T["folder"]}')
    if not a.commit:
        return
    tool = Path(__file__).resolve()
    adds = {f'{T["folder"]}/{n}': t.encode('utf-8') for n, t in files.items()}
    adds['tools/constitution/treaty.py'] = tool.read_bytes().replace(b'\r\n', b'\n')

    def build(tree, items: dict) -> str:  # one tree level at a time: only the trees on the new paths are read
        ents = {}
        if tree:
            for line in git('ls-tree', '-z', tree).split('\0'):
                if line:
                    meta, name = line.split('\t', 1)
                    ents[name] = meta
        groups = {}
        for path, data in items.items():
            head_, _, rest = path.partition('/')
            groups.setdefault(head_, {})[rest] = data
        for name, sub in groups.items():
            if '' in sub:
                ents[name] = f'100644 blob {git("hash-object", "-w", "--stdin", inp=sub[""])}'
            else:
                old = ents.get(name, '').split()
                ents[name] = f'040000 tree {build(old[2] if old else None, sub)}'
        spec = ''.join(f'{m}\t{n}\0' for n, m in sorted(ents.items()))
        return git('mktree', '-z', '--missing', inp=spec.encode('utf-8'))  # sibling trees need not be local

    tree = build(git('rev-parse', 'HEAD^{tree}'), adds)
    head = git('rev-parse', 'HEAD')
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    when = max(now, dt.datetime.fromisoformat(git('log', '-1', '--format=%cI', head)) + dt.timedelta(seconds=1))
    cenv = dict(os.environ, GIT_AUTHOR_NAME=T['decree'], GIT_AUTHOR_EMAIL=f'{T["email"]}@planalto.invalid',
                GIT_AUTHOR_DATE=f'{T["published"]}T12:00:00-03:00', GIT_COMMITTER_NAME='Lexifina',
                GIT_COMMITTER_EMAIL='brazil-law@lexifina.com', GIT_COMMITTER_DATE=when.isoformat())
    msg = (f'{T["title"]}: reference text with constitutional rank (Art. 5 § 3)\n\n'
           f'Approved by the {T["approval"]}; promulgated by the {T["decree"]}, in force on its publication\n'
           f'({T["dou"]}). The decree and the instruments ({counts}) under {T["folder"]}/, from the\n'
           'original publication in the Câmara dos Deputados\' legislation database.\n\n'
           'tools/constitution/treaty.py recreates this commit.\n\n'
           f'Kind: reference\nIn-force: {T["published"]}\nPublished: {T["published"]}\nSource: {T["url"]}\n'
           f'Source-sha256: {sha}\n')
    c = git('commit-tree', tree, '-p', head, '-m', msg, env=cenv)
    ref = git('symbolic-ref', 'HEAD')
    git('update-ref', ref, c, head)
    print(c)


if __name__ == '__main__':
    main()
