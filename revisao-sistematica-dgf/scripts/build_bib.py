"""Gera output/references.bib e data/citation_keys.json.

- Estudos incluidos: metadados dos registros (PubMed / Europe PMC / OpenAlex), chave de citacao pela regra
  da skill (ArticleMetadata.citation_key), existencia conferida no CrossRef (portao anti-alucinacao da skill,
  litreview.utils.crossref) e, quando faltam volume/paginas, completados pelo CrossRef.
- Referencias de metodo e de contexto: data/extra_refs.json (entradas montadas a partir do CrossRef ou do que
  esta impresso no proprio documento-fonte; cada entrada declara a origem em "verified_by").

Uso (com o Python do ambiente da skill):
  python build_bib.py <dir_data> <dir_output> [--no-crossref]
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from run_search import Record  # noqa: E402

from litreview.utils.bibtex import sanitize_bibtex_value  # noqa: E402
from litreview.utils.crossref import batch_verify_crossref  # noqa: E402

FIELDS = set(Record.model_fields) if hasattr(Record, "model_fields") else set()


FOLD = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "Ae", "ß": "ss", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ð": "d", "þ": "th", "œ": "oe"})


def ascii_fold(s: str) -> str:
    """Remove diacriticos; letras sem decomposicao Unicode (o cortado, ae, eszett, l cortado) sao transliteradas antes."""
    return unicodedata.normalize("NFKD", s.translate(FOLD)).encode("ascii", "ignore").decode()


def surname_first(name: str) -> str:
    """'First Middle Last' (OpenAlex) -> 'Last, First Middle'; deixa 'Last, First' e 'Last FM' como estao."""
    name = re.sub(r"\s+", " ", name or "").strip()
    if not name or "," in name:
        return name
    parts = name.split(" ")
    if len(parts) == 1:
        return name
    # 'Modi MP' / 'Kim SY' (PubMed): ultimo token so de iniciais maiusculas
    if re.fullmatch(r"[A-Z]{1,3}", parts[-1]):
        return f"{' '.join(parts[:-1])}, {parts[-1]}"
    # particulas de sobrenome
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in {"de", "da", "do", "dos", "das", "van", "von", "der", "den", "del", "di", "la", "le", "el", "al", "bin", "ter"}:
        i -= 1
    return f"{' '.join(parts[i:])}, {' '.join(parts[:i])}"


def make_key(authors: list[str], year, title: str) -> str:
    first = ascii_fold(authors[0].split(",")[0]) if authors else "Unknown"
    first = re.sub(r"[^a-zA-Z]", "", first) or "Unknown"
    words = [re.sub(r"[^a-zA-Z]", "", ascii_fold(w)) for w in (title or "").split()]
    word = next((w for w in words if w), "untitled")
    return f"{first}{year or 'nd'}{word}"


def bib_entry(key: str, e: dict) -> str:
    kind = e.get("entry_type", "article")
    f = [f"  author = {{{sanitize_bibtex_value(' and '.join(e['authors']) if e.get('authors') else 'Unknown')}}}",
         f"  title = {{{{{sanitize_bibtex_value(e['title'].rstrip('.'))}}}}}"]
    if e.get("journal"):
        f.append(f"  journal = {{{sanitize_bibtex_value(e['journal'])}}}")
    for bibf, src in (("booktitle", "booktitle"), ("editor", "editor"), ("publisher", "publisher"), ("address", "address"),
                      ("year", "year"), ("volume", "volume"), ("number", "issue"), ("pages", "pages"),
                      ("doi", "doi"), ("pmid", "pmid"), ("isbn", "isbn"), ("url", "url"), ("note", "note"),
                      ("howpublished", "howpublished"), ("edition", "edition")):
        v = e.get(src)
        if v not in (None, ""):
            v = str(v).replace("--", "-")
            if bibf == "pages":
                v = v.replace("-", "--")
            f.append(f"  {bibf} = {{{v if bibf in ('doi', 'url') else sanitize_bibtex_value(v)}}}")
    return f"@{kind}{{{key},\n" + ",\n".join(f) + "\n}"


async def crossref_fill(recs: list[Record]) -> None:
    await batch_verify_crossref(recs, mailto="", concurrency=1)


def main() -> None:
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    use_cr = "--no-crossref" not in sys.argv
    recs_raw = {r["rid"]: r for r in json.loads((data / "records_assessed.json").read_text())}
    # relatos incluidos = inclusoes das bases + da busca por citacoes - registros duplicados (study_groups.json)
    rids = [o["rid"] for o in json.loads((data / "eligibility.json").read_text()) if o["final_decision"] == "include"]
    cs_f = data / "eligibility_citation_search.json"
    if cs_f.exists():
        rids += [o["rid"] for o in json.loads(cs_f.read_text()) if o["final_decision"] == "include"]
    sg_f = data / "study_groups.json"
    if sg_f.exists():
        dup = {d["rid"] for d in json.loads(sg_f.read_text()).get("duplicate_records") or []}
        rids = [r for r in rids if r not in dup]
    final_f = data / "included_studies.json"
    if final_f.exists():  # relatos considerados inelegiveis na leitura integral saem da bibliografia
        drop = {o["rid"] for o in json.loads(final_f.read_text()) if o.get("still_eligible") is False}
        rids = [r for r in rids if r not in drop]
    extra_recs_f = data / "records_citation_search.json"
    if extra_recs_f.exists():
        for r in json.loads(extra_recs_f.read_text()):
            recs_raw[r["rid"]] = r

    cache_f = data / "crossref_cache.json"
    cache = json.loads(cache_f.read_text()) if cache_f.exists() else {}
    objs: dict[str, Record] = {}
    ov_f = data / "bib_overrides.json"
    overrides = json.loads(ov_f.read_text()) if ov_f.exists() else {}
    primary_of = {}
    if sg_f.exists():
        for g in json.loads(sg_f.read_text()).get("groups") or []:
            for r in g["reports"]:
                primary_of[r] = g["primary"]
    for rid in rids:
        r = dict(recs_raw[rid])
        for fld in ("authors", "journal"):
            if overrides.get(rid, {}).get(fld):
                r[fld] = overrides[rid][fld]
        r["authors"] = [surname_first(a) for a in (r.get("authors") or [])]
        o = Record(**{k: v for k, v in r.items() if not FIELDS or k in FIELDS})
        if rid in cache:
            o.crossref_verified, o.crossref_title_match = cache[rid]["verified"], cache[rid]["title_match"]
        objs[rid] = o
    todo = [o for rid, o in objs.items() if o.doi and not cache.get(rid, {}).get("verified")]
    if use_cr and todo:
        asyncio.run(crossref_fill(todo))
    for rid, o in objs.items():
        cache[rid] = {"verified": bool(o.crossref_verified), "title_match": round(float(o.crossref_title_match), 3), "doi": o.doi}
    cache_f.write_text(json.dumps(cache, indent=1))

    keys: dict[str, str] = {}
    seen: dict[str, int] = {}
    entries: list[str] = []
    # em chaves repetidas, o relato principal de um estudo com relatos multiplos recebe a chave sem sufixo
    for rid in sorted(rids, key=lambda x: (make_key(objs[x].authors, objs[x].year, objs[x].title).lower(),
                                           0 if primary_of.get(x, x) == x else 1, x)):
        o = objs[rid]
        base = make_key(o.authors, o.year, o.title)
        n = seen.get(base, 0)
        seen[base] = n + 1
        key = base if n == 0 else f"{base}{chr(96 + n + 1)}"
        keys[rid] = key
        entries.append(bib_entry(key, {"authors": o.authors, "title": o.title, "journal": o.journal, "year": o.year,
                                       "volume": o.volume, "issue": o.issue, "pages": o.pages, "doi": o.doi, "pmid": o.pmid}))

    extra_f = data / "extra_refs.json"
    extra = json.loads(extra_f.read_text()) if extra_f.exists() else {}
    for key, e in sorted(extra.items()):
        if key in keys.values():
            raise SystemExit(f"chave duplicada: {key}")
        entries.append(bib_entry(key, e))

    out.mkdir(parents=True, exist_ok=True)
    header = ("% Gerado por scripts/build_bib.py (pipeline robust-lit-review)\n"
              f"% Estudos incluidos: {len(rids)} | referencias de metodo e contexto: {len(extra)}\n\n")
    (out / "references.bib").write_text(header + "\n\n".join(entries) + "\n")
    (data / "citation_keys.json").write_text(json.dumps(keys, indent=1, sort_keys=True))
    with_doi = [rid for rid in rids if objs[rid].doi]
    ver = [rid for rid in with_doi if objs[rid].crossref_verified]
    low = [(rid, keys[rid], round(objs[rid].crossref_title_match, 2)) for rid in ver if objs[rid].crossref_title_match < 0.6]
    print(json.dumps({"included": len(rids), "with_doi": len(with_doi), "crossref_verified": len(ver),
                      "not_in_crossref": [(rid, objs[rid].doi) for rid in with_doi if not objs[rid].crossref_verified],
                      "low_title_match": low, "without_doi": len(rids) - len(with_doi), "extra": len(extra)},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
