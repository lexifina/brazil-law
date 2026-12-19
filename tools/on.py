"""Prints the law as it stood on a day, read from this repository's history.

    python tools/on.py 2015-06-01                      # every act's commit in force that day
    python tools/on.py 2015-06-01 constituicao         # the whole act on that day
    python tools/on.py 2015-06-01 constituicao art-019 # one provision (a file name without .md)
    python tools/on.py 2015-06-01 constituicao 19      # the same, by article number
    python tools/on.py --law 2015-06-01 constituicao art-019  # also name the law behind the version shown
    python tools/on.py 2015-06-01 federal/codigos-e-estatutos/clt art-134   # an act, by its folder

Each commit carries the day its change took effect in an `In-force:` trailer. That trailer, not the commit date, is
the source of truth: git cannot store dates before 1970, and reading the trailer avoids time-zone edge cases. The text
in force on a day is the last commit on or before it that touches the act. Laws published but not yet in force live on
the future branch, which is read for days after the newest commit on main. Merge commits are ignored. Standard library
only.

Moved folders: data/paths.json lists folders that were moved (2026-11-24 layout commit: the federal acts moved from
the root to federal/<kind>/). An act is read under its current path and every earlier path of it, so its whole
history is found by either name (`clt` or `federal/codigos-e-estatutos/clt`).
"""
import datetime as dt
import re
import subprocess
import sys


def git(*args: str) -> str:
    return subprocess.run(['git', *args], capture_output=True, text=True, encoding='utf-8', check=True).stdout


def branches() -> tuple[str, str | None]:
    """main, and the future branch named in data/repo.json (local or origin/), if it exists."""
    import json
    try:
        name = json.loads(git('show', 'main:data/repo.json')).get('future_branch')
    except (subprocess.CalledProcessError, ValueError):
        name = None
    if not name:
        return 'main', None
    for ref in (name, f'origin/{name}'):
        if subprocess.run(['git', 'rev-parse', '-q', '--verify', ref], capture_output=True).returncode == 0:
            return 'main', ref
    return 'main', None


_MOVES: dict | None = None


def moves() -> dict[str, str]:
    """{old folder: new folder} from data/paths.json on main (empty if none)."""
    global _MOVES
    if _MOVES is None:
        import json
        try:
            _MOVES = json.loads(git('show', 'main:data/paths.json')).get('paths', {})
        except (subprocess.CalledProcessError, ValueError):
            _MOVES = {}
    return _MOVES


def aliases(path: str) -> list[str]:
    """path, and the same path under every other name its folder had (data/paths.json)."""
    path = path.rstrip('/')
    out = [path]
    for old, new in moves().items():
        for a, b in ((new, old), (old, new)):
            if path == a or path.startswith(a + '/'):
                p = b + path[len(a):]
                if p not in out:
                    out.append(p)
    return out


def _renamed(fp: str, path: str) -> str:
    """fp, a file under any name of path (data/paths.json), under path's name as given."""
    for a in aliases(path):
        if fp == a or fp.startswith(a + '/'):
            return path.rstrip('/') + fp[len(a):]
    return fp


def at(commit: str, path: str) -> str:
    """The name path had in commit (its current name if it is there)."""
    for p in aliases(path):
        if git('ls-tree', '--name-only', commit, '--', p).strip():
            return p
    return path


def history(branch: str, path: str, repo=None) -> list[tuple[str, str, str]]:
    """(commit, in-force day, author) for every commit touching path (under any of its names), newest first."""
    args = ('log', '--no-merges', '--format=%H%x09%(trailers:key=In-force,valueonly,separator=)%x09%an', branch, '--',
            *aliases(path))
    out = git(*args) if repo is None else _g(repo, *args)
    rows = []
    for line in out.splitlines():
        h, d, a = (line.split('\t') + ['', ''])[:3]
        if d.strip():
            rows.append((h, d.strip(), a))
    return rows


# Correction commits (Kind: correction). A published text found wrong later is not rewritten: a correction commit at
# the tip carries the corrected text, with the trailers In-force, Corrects (<act> <from>..<to>, open "<from>.." for
# the newest version), Supersedes, Reason, Act-path (the act's folder or file) and Files (one line per corrected
# path; a listed path the commit's tree lacks is removed). Reading rule: the act's text on a day is the commit the
# In-force trailer picks among the commits that touch its Act-path and are not corrections, then, file by file and in
# commit order, each correction whose Corrects range holds the day; an open range ends the day before the next such
# commit with a later In-force day. A history with no correction commit reads exactly as before.

def _g(repo, *args: str) -> str:
    return subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True, encoding='utf-8').stdout


def _day_before(day: str) -> str:
    return (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()


def _under(p: str, base: str) -> bool:
    return p == base or p.startswith(base + '/')


def _ls(repo, commit: str, path: str) -> dict[str, str]:
    """{path: blob id} of every file at or under `path` in `commit`."""
    out = {}
    for rec in _g(repo, '-c', 'core.quotePath=false', 'ls-tree', '-r', '-z', commit, '--', path).split('\0'):
        meta, _, p = rec.partition('\t')
        if p and meta.split()[1] == 'blob':
            out[p] = meta.split()[2]
    return out


SPAN = re.compile(r'(?:(.*\S)\s+)?(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})?')


def corrections(ref: str, repo=None) -> list[dict]:
    """The correction commits on ref, oldest first: {'commit', 'day', 'ranges': {act: (from, to or None)}, 'paths':
    {act: Act-path}, 'files': {act: {path: blob id, or None if removed}}}. An act's files are those its Files trailers
    name, read from the commit's tree; with no Files trailer, the .md files it changes under the act's path. With no
    Act-path, the folder its Files share, else the act's name."""
    out = _g(repo, 'log', '--no-merges', '--reverse', '--grep=^Kind: *correction', '--format=%H%x1e'
             '%(trailers:key=Kind,valueonly,separator=%x1f)%x1e%(trailers:key=Corrects,valueonly,separator=%x1f)%x1e'
             '%(trailers:key=Act-path,valueonly,separator=%x1f)%x1e%(trailers:key=Files,valueonly,separator=%x1f)%x1e'
             '%(trailers:key=In-force,valueonly,separator=)%x1d', ref)
    fixes = []
    for rec in out.split('\x1d'):
        h, kind, cor, apath, named, day = (rec.strip('\n').split('\x1e') + [''] * 5)[:6]
        if not h or 'correction' not in [k.strip() for k in kind.split('\x1f')]:
            continue
        ranges = {}
        given = [p.strip().rstrip('/') for p in apath.split('\x1f') if p.strip()]
        for i, line in enumerate(c for c in cor.split('\x1f') if c.strip()):
            # <act> <from>..<to>: the act's name may hold spaces ("Legal Notice 197 of 2006 2006-12-15.."); a bare
            # <from>..<to> names the act by its Act-path. Other Corrects values (a commit, prose) give no range.
            m = SPAN.fullmatch(line.strip())
            if m and (m.group(1) or i < len(given)):
                ranges[m.group(1) or given[i]] = (m.group(2), m.group(3) or None)
        acts = list(ranges)
        listed = [p.strip() for p in named.split('\x1f') if p.strip()]
        paths = {}
        for i, a in enumerate(acts):
            if i < len(given):
                paths[a] = given[i]
            else:
                dirs = {p.rsplit('/', 1)[0] for p in listed if '/' in p}
                paths[a] = dirs.pop() if len(dirs) == 1 and len(acts) == 1 else a
        files: dict[str, dict] = {}
        if listed:
            for a in acts:
                mine = [p for p in listed if _under(p, paths[a])]
                if mine:
                    have = _ls(repo, h, paths[a])
                    files[a] = {p: have.get(p) for p in mine}
        else:
            f = _g(repo, '-c', 'core.quotePath=false', 'diff-tree', '-r', '-z', '--no-renames', '--no-commit-id',
                   f'{h}^', h).split('\0')
            for meta, path in zip(f[0::2], f[1::2]):
                for a in acts:
                    if _under(path, paths[a]) and path.endswith('.md') and path != f'{paths[a]}/README.md':
                        m = meta.split()
                        files.setdefault(a, {})[path] = None if m[4] == 'D' else m[3]
        fixes.append({'commit': h, 'day': day.strip(), 'ranges': ranges, 'paths': paths, 'files': files})
    return fixes


class Reader:
    """An act's files on a day with correction commits applied (the reading rule above). `base(commit, path)` gives
    an act's files in an ordinary commit (default: the .md files under a folder, README.md excepted, or the one file
    a path names)."""

    def __init__(self, ref: str, repo=None, fixes: list[dict] | None = None, base=None):
        self.ref, self.repo = ref, repo
        self.fixes = corrections(ref, repo) if fixes is None else fixes
        # A correction that names no <from>..<to> range (Corrects: <commit>, as romania-law appends them) restates a
        # version with its own In-force day: it is read as an ordinary commit, as global-law's tools/law.py reads it.
        self.skip = {f['commit'] for f in self.fixes if f['ranges']}
        self.alias = {p: a for f in self.fixes for a, p in f['paths'].items()}  # Act-path -> act name
        self.base = base or self._base
        self._rows: dict[str, list] = {}

    def name(self, act: str) -> str:
        """The act's name in Corrects, for an act given by name or by path."""
        for x in aliases(act):
            if x in self.alias:
                return self.alias[x]
        return self.alias.get(act.rstrip('/'), act)

    def path(self, act: str) -> str:
        n = self.name(act)
        return next((f['paths'][n] for f in self.fixes if n in f['paths']), act)

    def rows(self, act: str) -> list[tuple[str, str, str]]:
        """(commit, in-force day, author), newest first, of the act's ordinary commits (corrections left out)."""
        p = self.path(act)
        if p not in self._rows:
            self._rows[p] = [r for r in history(self.ref, p, self.repo) if r[0] not in self.skip]
        return self._rows[p]

    def _base(self, commit: str, path: str) -> dict[str, str]:
        real = at(commit, path) if self.repo is None else path
        files = {_renamed(f, path): o for f, o in _ls(self.repo, commit, real).items()}
        if path.endswith('.md'):
            return files
        return {f: o for f, o in files.items() if f.endswith('.md') and not f.endswith('/README.md')}

    def files(self, act: str, day: str, rows: list | None = None) -> tuple[dict[str, str] | None, tuple | None, list]:
        """({path: blob id} on `day`, or None when nothing is in force; the ordinary commit's row; the corrections
        applied, in commit order). `rows`: the act's ordinary (commit, day, ...) rows, newest first, if known."""
        n, p = self.name(act), self.path(act)
        if not p.endswith('.md') and act.rstrip('/') in aliases(p):
            p = act.rstrip('/')      # files under the name the caller gave (data/paths.json moves)
        rows = self.rows(act) if rows is None else rows
        hit = next((r for r in rows if r[1] <= day), None)
        out = dict(self.base(hit[0], p)) if hit else None
        used = []
        for f in self.fixes:
            if n not in f['ranges']:
                continue
            a, b = f['ranges'][n]
            if b is None:
                b = _day_before(min((r[1] for r in rows if r[1] > a), default='9999-12-31'))
            if a <= day <= b:
                out = out if out is not None else {}
                for fp, o in f['files'].get(n, {}).items():
                    fp = _renamed(fp, p)
                    if o is None:
                        out.pop(fp, None)
                    else:
                        out[fp] = o
                used.append(f)
        return out, hit, used


def commit_on(day: str, path: str) -> tuple[str, str, str] | None:
    main, future = branches()
    rows = history(main, path)
    if future and (not rows or day > rows[0][1]):
        rows = history(future, path) or rows
    for h, d, a in rows:
        if d <= day:
            return h, d, a
    return None


ACT_TREES = ('federal/', 'constituicoes-anteriores/', 'reguladores/')
NOT_ACTS = ('data', 'tools', 'visualisations', 'vulnerabilities', 'tribunais', 'estados', 'municipios')


def act_folders() -> list[str]:
    """Every act folder on main: constituicao/, and the folders holding provision files under federal/ etc."""
    out = set()
    for p in git('ls-tree', '-r', '--name-only', 'main').split('\n'):
        if '/' not in p or p.split('/')[0] in NOT_ACTS or not p.endswith('.md') or p.endswith('/README.md'):
            continue
        d = p.rsplit('/', 1)[0]
        if any(d.startswith(t) for t in ACT_TREES) or '/' not in d:
            if not any(x in d.split('/') for x in ('textos-originais', 'medidas-provisorias', 'emendas-constitucionais',
                                                   'decretos-legislativos', 'solucoes-de-consulta')):
                out.add(d)
    return sorted(out)


def resolve(commit: str, act: str, unit: str, files: list[str] | None = None) -> str | None:
    if files is None:
        files = git('ls-tree', '-r', '--name-only', commit, f'{act}/').split('\n')
    exact = f'{act}/{unit}.md'
    if exact in files:
        return exact
    m = re.fullmatch(r'(\d+)(.*)', unit)
    if m:
        want = re.compile(rf'{re.escape(act)}/[a-z-]*0*{int(m.group(1))}{re.escape(m.group(2))}\.md$')
        hits = [f for f in files if want.match(f)]
        # A bare number means the article: "19" is art-019, not a transitional provision numbered 19.
        arts = [f for f in hits if f[len(act) + 1:].startswith(('art-', 'art'))]
        if len(arts) == 1:
            return arts[0]
        if len(hits) == 1:
            return hits[0]
        if hits:
            sys.exit(f'{unit} is ambiguous in {act}: {", ".join(h.split("/", 1)[1][:-3] for h in hits)}. Give the file name.')
    return None


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    args = sys.argv[1:]
    show_law = '--law' in args
    args = [a for a in args if a != '--law']
    if not args:
        sys.exit(__doc__)
    day = args[0]
    try:
        dt.date.fromisoformat(day)
    except ValueError:
        sys.exit(f'{day!r} is not a date (YYYY-MM-DD).')
    main_ref, future = branches()
    readers = {r: Reader(r) for r in (main_ref, future) if r}
    if any(rd.fixes for rd in readers.values()):
        return corrected(day, args, show_law, readers[main_ref], readers.get(future))
    if len(args) == 1:
        for act in act_folders():
            hit = commit_on(day, act)
            print(f'{act}\t' + (f'{hit[1]}\t{hit[0][:10]}\t{hit[2]}' if hit else 'not in force yet'))
        return
    act = args[1].rstrip('/')
    hit = commit_on(day, act)
    if not hit:
        sys.exit(f'{act} is not in the record on {day}: it took effect later, or the name is wrong (see `python tools/on.py {day}`).')
    commit = hit[0]
    act = at(commit, act)
    if len(args) > 2:
        path = resolve(commit, act, args[2])
        if not path:
            sys.exit(f'{act}/{args[2]} was not in the text on {day} (it may have been inserted later or removed earlier).')
        if show_law:
            last = commit_on(day, path)
            print(f'# in force from {last[1]}, last changed by {last[2]} ({last[0][:10]})\n')
        sys.stdout.write(git('show', f'{commit}:{path}'))
        return
    files = [f for f in git('ls-tree', '-r', '--name-only', commit, f'{act}/').split('\n')
             if f.endswith('.md') and not f.endswith('/README.md')]
    for f in sorted(files):
        sys.stdout.write(git('show', f'{commit}:{f}') + '\n')


def corrected(day: str, args: list[str], show_law: bool, rd_main: Reader, rd_future: Reader | None) -> None:
    """main() for a history with correction commits: the same output, read by the reading rule."""
    def reader(act: str) -> Reader:
        rows = rd_main.rows(act)
        if rd_future and (not rows or day > rows[0][1]) and rd_future.rows(act):
            return rd_future
        return rd_main

    def mark(used: list) -> str:
        return f'\tcorrected by {used[-1]["commit"][:10]}' if used else ''

    if len(args) == 1:
        acts = sorted({p.split('/')[0] for p in git('ls-tree', '-r', '--name-only', 'main').split('\n')
                       if '/' in p and p.split('/')[0] not in ('data', 'tools')})
        for act in acts:
            files, hit, used = reader(act).files(act, day)
            if files is None:
                print(f'{act}\tnot in force yet')
            elif hit:
                print(f'{act}\t{hit[1]}\t{hit[0][:10]}\t{hit[2]}{mark(used)}')
            else:
                print(f'{act}\t{used[-1]["ranges"][reader(act).name(act)][0]}\t{used[-1]["commit"][:10]}\tcorrection')
        return
    act = args[1].rstrip('/')
    rd = reader(act)
    files, hit, used = rd.files(act, day)
    if not files:
        sys.exit(f'{act} is not in the record on {day}: it took effect later, or the name is wrong (see `python tools/on.py {day}`).')
    if len(args) > 2 or rd.path(act).endswith('.md'):
        path = rd.path(act) if len(args) == 2 else resolve('', act, args[2], sorted(files))
        if not path or path not in files:
            sys.exit(f'{act}/{args[2]} was not in the text on {day} (it may have been inserted later or removed earlier).')
        if show_law:
            fix = next((f for f in reversed(used) if path in f['files'].get(rd.name(act), {})), None)
            if fix:
                print(f'# in force from {fix["ranges"][rd.name(act)][0]}, corrected by {fix["commit"][:10]}\n')
            else:
                last = next((r for r in history(rd.ref, path) if r[0] not in rd.skip and r[1] <= day), hit)
                print(f'# in force from {last[1]}, last changed by {last[2]} ({last[0][:10]})\n')
        sys.stdout.write(git('cat-file', 'blob', files[path]))
        return
    for f in sorted(files):
        sys.stdout.write(git('cat-file', 'blob', files[f]) + '\n')


if __name__ == '__main__':
    main()
