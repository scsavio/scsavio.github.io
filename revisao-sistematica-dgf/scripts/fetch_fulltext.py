"""Texto integral em acesso aberto (Europe PMC) para os registros que passaram na triagem.

Para cada registro: consulta o Europe PMC (por PMID ou DOI), verifica se ha texto
integral aberto no PMC e baixa o JATS XML, convertido para texto simples com tabelas.
Cada download fica em diretorio proprio (dado nao confiavel); nada e executado.

Uso:  python -I fetch_fulltext.py <candidatos.json> <dir_saida>
  candidatos.json: lista de {rid, pmid, doi, title}
Saida: <dir_saida>/<rid>/fulltext.txt  e  <dir_saida>/_index.json
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

API = "https://www.ebi.ac.uk/europepmc/webservices/rest"


def get(url: str, timeout: int = 150) -> bytes:
    last: Exception | None = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + attempt * 3)
    raise RuntimeError(f"falha em {url[:90]}: {last}")


def lookup(pmid: str | None, doi: str | None) -> dict | None:
    queries = []
    if pmid:
        queries.append(f"EXT_ID:{pmid} AND SRC:MED")
    if doi:
        queries.append(f'DOI:"{doi}"')
    for q in queries:
        url = f"{API}/search?" + urllib.parse.urlencode(
            {"query": q, "format": "json", "resultType": "core", "pageSize": 3})
        res = json.loads(get(url, 60)).get("resultList", {}).get("result", [])
        if res:
            return res[0]
        time.sleep(0.25)
    return None


def text_of(el: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def table_to_text(tw: ET.Element) -> str:
    out = []
    label = tw.find("label")
    cap = tw.find("caption")
    head = " ".join(x for x in (text_of(label) if label is not None else "", text_of(cap) if cap is not None else "") if x)
    out.append(f"[TABLE] {head}")
    for tr in tw.iter("tr"):
        cells = [text_of(c) for c in tr if c.tag in ("td", "th")]
        if any(cells):
            out.append(" | ".join(cells))
    for fn in tw.iter("table-wrap-foot"):
        out.append("[TABLE FOOTNOTE] " + text_of(fn))
    out.append("[/TABLE]")
    return "\n".join(out)


def walk(el: ET.Element, out: list[str], depth: int = 0) -> None:
    for ch in el:
        tag = ch.tag
        if tag == "title":
            out.append("\n" + "#" * min(depth + 1, 4) + " " + text_of(ch))
        elif tag == "p":
            # tabelas e figuras embutidas em paragrafos
            inner = [x for x in ch if x.tag in ("table-wrap", "fig")]
            if inner:
                for x in inner:
                    walk_one(x, out, depth)
            t = text_of(ch)
            if t:
                out.append(t)
        elif tag in ("sec", "abstract", "body", "boxed-text", "app", "app-group", "trans-abstract"):
            walk(ch, out, depth + 1)
        else:
            walk_one(ch, out, depth)


def walk_one(ch: ET.Element, out: list[str], depth: int) -> None:
    if ch.tag == "table-wrap":
        out.append(table_to_text(ch))
    elif ch.tag == "fig":
        out.append("[FIGURE] " + text_of(ch))
    elif ch.tag in ("list", "disp-quote", "def-list", "supplementary-material", "statement"):
        t = text_of(ch)
        if t:
            out.append(t)
    elif ch.tag == "table-wrap-group":
        for tw in ch.iter("table-wrap"):
            out.append(table_to_text(tw))


def jats_to_text(xml_bytes: bytes) -> str:
    xml_bytes = xml_bytes.replace(b"<break/>", b" ")
    root = ET.fromstring(xml_bytes)  # noqa: S314
    out: list[str] = []
    title = root.find(".//front//article-title")
    if title is not None:
        out.append("TITLE: " + text_of(title))
    jt = root.find(".//front//journal-title")
    if jt is not None:
        out.append("JOURNAL: " + text_of(jt))
    for ab in root.findall(".//front//abstract"):
        out.append("\n# ABSTRACT")
        walk(ab, out, 1)
    body = root.find("body")
    if body is not None:
        out.append("\n# FULL TEXT")
        walk(body, out, 0)
    # tabelas e figuras fora do corpo (floats-group) ou nao alcancadas pela caminhada
    seen_tables = sum(1 for line in out if line.startswith("[TABLE]"))
    all_tables = list(root.iter("table-wrap"))
    if len(all_tables) > seen_tables:
        out = [line for line in out if not line.startswith("[TABLE]")]
        out.append("\n# TABLES")
        for tw in all_tables:
            out.append(table_to_text(tw))
    fg = root.find("floats-group")
    if fg is not None:
        for fig in fg.iter("fig"):
            out.append("[FIGURE] " + text_of(fig))
    back = root.find("back")
    if back is not None:
        for tag in ("app-group", "notes", "fn-group"):
            for x in back.findall(tag):
                t = text_of(x)
                if t:
                    out.append("\n# BACK MATTER\n" + t[:6000])
    return "\n".join(out)


def process(c: dict, out_dir: Path) -> dict:
    rid = c["rid"]
    entry: dict = {"rid": rid, "pmid": c.get("pmid"), "doi": c.get("doi")}
    try:
        hit = lookup(c.get("pmid"), c.get("doi"))
        if hit is None:
            entry["status"] = "nao_encontrado"
            return entry
        entry.update(pmcid=hit.get("pmcid"), is_oa=hit.get("isOpenAccess"),
                     in_epmc=hit.get("inEPMC"), license=hit.get("license"))
        if hit.get("pmcid") and hit.get("inEPMC") == "Y":
            xml = get(f"{API}/{hit['pmcid']}/fullTextXML")
            txt = jats_to_text(xml)
            body_len = len(txt.split("# FULL TEXT", 1)[1]) if "# FULL TEXT" in txt else 0
            if body_len > 3000:
                d = out_dir / rid
                d.mkdir(exist_ok=True)
                (d / "fulltext.txt").write_text(txt)
                entry.update(status="fulltext", chars=len(txt), path=str(d / "fulltext.txt"))
            else:
                entry.update(status="sem_oa", note="XML sem corpo de texto")
        else:
            entry["status"] = "sem_oa"
    except Exception as e:  # noqa: BLE001
        entry.update(status="erro", error=str(e)[:200])
    return entry


def main(cands_path: Path, out_dir: Path) -> None:
    from collections import Counter
    from concurrent.futures import ThreadPoolExecutor, as_completed

    cands = json.loads(cands_path.read_text())
    out_dir.mkdir(parents=True, exist_ok=True)
    idx_path = out_dir / "_index.json"
    index = json.loads(idx_path.read_text()) if idx_path.exists() else {}
    todo = [c for c in cands
            if index.get(c["rid"], {}).get("status") not in ("fulltext", "sem_oa", "nao_encontrado")]
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(process, c, out_dir): c for c in todo}
        for n, fut in enumerate(as_completed(futs), 1):
            e = fut.result()
            index[e["rid"]] = e
            if n % 10 == 0 or n == len(todo):
                idx_path.write_text(json.dumps(index, ensure_ascii=False, indent=1))
                print(n, "/", len(todo), dict(Counter(v["status"] for v in index.values())), flush=True)
    idx_path.write_text(json.dumps(index, ensure_ascii=False, indent=1))
    print(Counter(v["status"] for v in index.values()))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
