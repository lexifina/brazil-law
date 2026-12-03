"""Writes federal/emendas-constitucionais/: every Emenda Constitucional (and Emenda Constitucional de Revisão) as
originally published, one file per article of the amendment, so that the articles that were not inserted into the
Constitution's text (transition rules, entry into force, revocations) are held with constitutional rank.

    python -X utf8 tools/constitution/emendas.py --repo DIR [--cache DIR] [--from YEAR] [--to YEAR]

Source: the Senado Federal's legislation service (Legislação Federal / SIGEN): the list of norms of type EMC per year
(https://legis.senado.leg.br/dadosabertos/legislacao/lista?tipo=EMC&ano=YYYY, and tipo=EMR for the
revision amendments of 1994), each norm's detail
(.../dadosabertos/legislacao/<id>) for its original publication in the Diário Oficial, and the text of that
publication (https://legis.senado.leg.br/norma/<id>/publicacao/<publication id>). The text is split into paragraphs
(block tags and <br>), from the enacting formula ("promulgam a seguinte Emenda...") to the signatures. An article of
the amendment starts at a paragraph opening with "Art. N" ("Artigo único" counts as 1) where N is the next number expected and the paragraph does
not open with a quotation mark (quoted articles are the Constitution's, inserted by the amendment). Files:
art-NNN.md (paragraphs of the amendment's article N, quoted constitutional text included), preambulo.md (title,
ementa and enacting formula) and README.md. Every paragraph written is checked to occur in the page text
("N/N match"). Standard library only; one request at a time, one second apart.
"""
import argparse
import hashlib
import html
import json
import os
import re
import time
import urllib.request

API = "https://legis.senado.leg.br/dadosabertos/legislacao"
PUB = "https://legis.senado.leg.br/norma/%s/publicacao/%s"
OUT = "federal/emendas-constitucionais"


def get(url, cache):
    key = os.path.join(cache, hashlib.sha1(url.encode()).hexdigest())
    if os.path.exists(key):
        return open(key, "rb").read()
    for attempt in range(4):
        time.sleep(1 + 5 * attempt)
        try:
            b = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0",
                                                                            "Accept": "application/json"}),
                                       timeout=90).read()
            break
        except Exception:
            if attempt == 3:
                raise
    open(key, "wb").write(b)
    return b


def as_list(x):
    return x if isinstance(x, list) else ([] if x is None else [x])


def paragraphs(page):
    b = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", "", page, flags=re.S)
    b = re.sub(r"<br\s*/?>", "\n", b, flags=re.I)
    b = re.sub(r"</?(p|div|h\d|li|tr|table|blockquote)\b[^>]*>", "\n", b, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "", b)).replace("\xa0", " ")
    return [re.sub(r"[ \t]+", " ", l).strip() for l in t.split("\n") if l.strip()]


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--from", dest="y0", type=int, default=1992)
    ap.add_argument("--to", dest="y1", type=int, default=2026)
    a = ap.parse_args()
    os.makedirs(a.cache, exist_ok=True)
    total = ok = n_ec = 0
    report = []
    for year in range(a.y0, a.y1 + 1):
        docs = []
        for tipo in ("EMC", "EMR"):
            lst = json.loads(get("%s/lista?tipo=%s&ano=%d" % (API, tipo, year), a.cache))
            docs += as_list(((lst.get("ListaDocumento") or {}).get("documentos") or {}).get("documento"))
        for d in docs:
            det = json.loads(get("%s/%s" % (API, d["id"]), a.cache))["DetalheDocumento"]["documentos"]["documento"]
            det = as_list(det)[0]
            ident = det["identificacao"]
            pubs = [p for p in as_list((det.get("publicacoes") or {}).get("publicacao"))
                    if p.get("temTexto") == "S" and "Original" in p.get("dispositivo", "")]
            if not pubs:
                report.append("%s: no original publication text" % ident["normaNome"])
                continue
            p = pubs[0]
            url = PUB % (d["id"], p["idBinario"])
            page = get(url, a.cache).decode("utf-8", "replace")
            ps = paragraphs(page)
            try:
                s = next(i for i, l in enumerate(ps) if re.search(r"(?i)promulgam|promulga[- ]?se|promulga a seguinte", l))
            except StopIteration:
                report.append("%s: enacting formula not found" % ident["normaNome"])
                continue
            e = next((i for i in range(s + 1, len(ps)) if re.match(r"^(Brasília|Bras[ií]lia,)", ps[i])), len(ps))
            arts, cur = {}, None
            for l in ps[s + 1:e]:
                m = re.match(r"^Art(?:igo|\.)\s*(\d+|[ÚúUu]nico)\s*(º|°|o\b|\.)", l)
                k = (1 if m and not m.group(1).isdigit() else int(m.group(1))) if m else None
                if m and k == (cur or 0) + 1:
                    cur = k
                    arts[cur] = []
                if cur is None:
                    continue
                arts[cur].append(l)
            if not arts:
                report.append("%s: no articles found" % ident["normaNome"])
                continue
            num = ident.get("numero") or "0"
            rev = ident["tipo"].startswith("EMR") or "Revis" in ident["normaNome"]
            yr = ident["dataassinatura"][-4:]
            folder = "emenda-constitucional-%s%s-de-%s" % ("de-revisao-" if rev else "", num, yr)
            dd = os.path.join(a.repo, OUT, folder)
            os.makedirs(dd, exist_ok=True)
            full = norm(" ".join(ps))
            written = []
            for k, ls in arts.items():
                with open(os.path.join(dd, "art-%03d.md" % k), "w", encoding="utf-8", newline="\n") as f:
                    f.write("\n".join(ls) + "\n")
                written += ls
            with open(os.path.join(dd, "preambulo.md"), "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(ps[:s + 1][-3:]) + "\n")
            written += ps[:s + 1][-3:]
            sig = ps[e:e + 1]
            with open(os.path.join(dd, "README.md"), "w", encoding="utf-8", newline="\n") as f:
                f.write("# %s\n\n%s\n\nText as originally published (%s), from the Senado Federal's Legislação Federal: <%s>; "
                        "detail <%s/%s>; official publication <%s>. One file per article of the amendment (art-NNN.md), "
                        "quoted constitutional text included; preambulo.md holds the enacting formula. %s\n"
                        % (ident["normaNome"], det.get("ementa", "") or d.get("ementa", ""), p.get("fonte", "").strip(),
                           url, API, d["id"], p.get("urlPubOficial", ""), sig[0] if sig else ""))
            good = sum(1 for w in written if norm(w) in full)
            total += len(written)
            ok += good
            n_ec += 1
            report.append("%s: %d articles, %d/%d" % (folder, len(arts), good, len(written)))
    print("\n".join(report))
    print("%d amendments; %d/%d match" % (n_ec, ok, total))
    if ok != total:
        raise SystemExit("mismatch")


if __name__ == "__main__":
    main()
