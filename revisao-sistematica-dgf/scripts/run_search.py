"""Estagio 2-3 da skill lit-review: busca em todas as bases e deduplicacao.

Scopus e Embase nao estavam disponiveis (sem chave Elsevier). Seguindo o
tratamento de erro da skill ("continue com as bases restantes"), a busca usa o
cliente PubMed da propria skill e dois adaptadores para bases abertas
(Europe PMC e OpenAlex) que produzem o mesmo modelo ArticleMetadata.

Uso:  python run_search.py <diretorio_data>
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date
from enum import Enum
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
import search_blocks as sb  # noqa: E402

from litreview.clients.pubmed import PubMedClient  # noqa: E402
from litreview.models import ArticleMetadata  # noqa: E402
from litreview.pipeline.orchestrator import LitReviewPipeline  # noqa: E402

VARIANT = "S2"
SEARCH_DATE = date.today().isoformat()


class Source(str, Enum):
    PUBMED = "pubmed"
    EUROPEPMC = "europepmc"
    OPENALEX = "openalex"
    DRIVE = "drive"
    CITATION = "citation"


class Record(ArticleMetadata):
    """ArticleMetadata da skill + proveniencia multi-base."""

    source_db: Source = Source.PUBMED  # type: ignore[assignment]
    origins: list[str] = []
    epmc_id: str | None = None
    openalex_id: str | None = None
    pub_types: list[str] = []
    language: str | None = None
    key_override: str | None = None

    @property
    def citation_key(self) -> str:  # type: ignore[override]
        return self.key_override or ArticleMetadata.citation_key.fget(self)  # type: ignore[attr-defined]


# --------------------------------------------------------------------------
# PubMed: cliente da skill, sem chave (E-utilities aceita ate 3 req/s sem chave)
# --------------------------------------------------------------------------
class KeylessPubMedClient(PubMedClient):
    def __init__(self) -> None:
        super().__init__(api_key="")

    async def search(self, query, max_results=10000, date_from=None, date_to=None):  # type: ignore[override]
        resp = await self._client.post(
            "/esearch.fcgi",
            data={"db": "pubmed", "retmode": "json", "retmax": max_results, "term": query},
        )
        resp.raise_for_status()
        res = resp.json()["esearchresult"]
        self.last_count = int(res["count"])
        return res.get("idlist", [])

    async def _fetch_batch(self, pmids):  # type: ignore[override]
        await asyncio.sleep(0.4)
        resp = await self._client.post(
            "/efetch.fcgi",
            data={"db": "pubmed", "retmode": "xml", "rettype": "abstract", "id": ",".join(pmids)},
        )
        resp.raise_for_status()
        return resp.text

    @staticmethod
    def _parse_articles_xml(xml_text: str) -> list[dict]:  # type: ignore[override]
        """Parser da skill + correcoes: texto com marcacao interna (itertext),
        ano em MedlineDate, tipos de publicacao e idioma."""
        out = []
        root = ET.fromstring(xml_text)  # noqa: S314
        for el in root.findall(".//PubmedArticle"):
            d = PubMedClient._parse_single_article(el)
            art = el.find("MedlineCitation/Article")
            if art is not None:
                t = art.find("ArticleTitle")
                if t is not None:
                    d["title"] = "".join(t.itertext()).strip()
                parts = []
                for a in art.findall("Abstract/AbstractText"):
                    txt = "".join(a.itertext()).strip()
                    lab = a.get("Label")
                    parts.append(f"{lab}: {txt}" if lab else txt)
                d["abstract"] = " ".join(parts)
                if d.get("year") is None:
                    md = art.findtext("Journal/JournalIssue/PubDate/MedlineDate") or ""
                    m = re.search(r"(19|20)\d{2}", md)
                    if m:
                        d["year"] = int(m.group(0))
                    else:
                        y = art.findtext("ArticleDate/Year")
                        d["year"] = int(y) if y and y.isdigit() else None
                d["pub_types"] = [p.text for p in art.findall("PublicationTypeList/PublicationType") if p.text]
                d["language"] = art.findtext("Language")
                if not d.get("doi"):
                    for aid in el.findall("PubmedData/ArticleIdList/ArticleId"):
                        if aid.get("IdType") == "doi" and aid.text:
                            d["doi"] = aid.text.strip()
            out.append(d)
        return out


async def search_pubmed(query: str) -> tuple[list[Record], int]:
    async with KeylessPubMedClient() as c:
        pmids = await c.search(query)
        raw = await c.fetch_articles(pmids)
        recs = [Record(source_db=Source.PUBMED, origins=["pubmed"], **r) for r in raw]
        return recs, c.last_count


# --------------------------------------------------------------------------
# Europe PMC
# --------------------------------------------------------------------------
def search_europepmc(query: str) -> tuple[list[Record], int]:
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/searchPOST"
    cursor, recs, total = "*", [], 0
    with httpx.Client(timeout=120) as c:
        while True:
            r = c.post(url, data={"query": query, "format": "json", "pageSize": 1000,
                                  "resultType": "core", "cursorMark": cursor})
            r.raise_for_status()
            j = r.json()
            total = j.get("hitCount", 0)
            results = j.get("resultList", {}).get("result", [])
            for x in results:
                ji = x.get("journalInfo") or {}
                jr = ji.get("journal") or {}
                authors = [f"{a.get('lastName', '')}, {a.get('firstName', '')}".strip(", ")
                           for a in (x.get("authorList") or {}).get("author", []) if a.get("lastName")]
                year = x.get("pubYear")
                recs.append(Record(
                    source_db=Source.EUROPEPMC, origins=["europepmc"],
                    title=(x.get("title") or "").strip().rstrip("."),
                    authors=authors, abstract=re.sub(r"<[^>]+>", "", x.get("abstractText") or ""),
                    doi=x.get("doi"), pmid=x.get("pmid"),
                    year=int(year) if year and str(year).isdigit() else None,
                    journal=jr.get("title") or (x.get("bookOrReportDetails") or {}).get("publisher", "") or "",
                    issn=jr.get("issn") or jr.get("essn"), volume=ji.get("volume"), issue=ji.get("issue"),
                    pages=x.get("pageInfo"), citation_count=x.get("citedByCount") or 0,
                    epmc_id=f"{x.get('source')}:{x.get('id')}",
                    pub_types=(x.get("pubTypeList") or {}).get("pubType", []),
                    language=x.get("language"),
                ))
            nxt = j.get("nextCursorMark")
            if not results or not nxt or nxt == cursor:
                break
            cursor = nxt
            time.sleep(0.3)
    return recs, total


# --------------------------------------------------------------------------
# OpenAlex
# --------------------------------------------------------------------------
def _abstract_from_index(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = [(p, w) for w, ps in inv.items() for p in ps]
    return " ".join(w for _, w in sorted(pos))


def search_openalex(query: str) -> tuple[list[Record], int]:
    flt = f"title_and_abstract.search:{query},type:article|review,primary_location.source.type:journal"
    # Paginacao por numero de pagina: a paginacao por cursor do OpenAlex exige chave de API.
    page, recs, total = 1, [], 0
    with httpx.Client(timeout=120) as c:
        while True:
            for attempt in range(6):
                r = c.get("https://api.openalex.org/works",
                          params={"filter": flt, "per-page": 200, "page": page})
                if r.status_code == 429:
                    time.sleep(2 + attempt * 2)
                    continue
                if r.status_code != 200:
                    raise RuntimeError(f"OpenAlex HTTP {r.status_code}: {r.text[:300]}")
                break
            j = r.json()
            total = j["meta"]["count"]
            for x in j["results"]:
                loc = x.get("primary_location") or {}
                src = loc.get("source") or {}
                b = x.get("biblio") or {}
                pages = "-".join(p for p in (b.get("first_page"), b.get("last_page")) if p) or None
                authors = []
                for a in x.get("authorships", []):
                    name = (a.get("author") or {}).get("display_name") or ""
                    if name:
                        parts = name.split()
                        authors.append(f"{parts[-1]}, {' '.join(parts[:-1])}" if len(parts) > 1 else name)
                pmid = ((x.get("ids") or {}).get("pmid") or "").rsplit("/", 1)[-1] or None
                doi = (x.get("doi") or "").replace("https://doi.org/", "") or None
                recs.append(Record(
                    source_db=Source.OPENALEX, origins=["openalex"],
                    title=(x.get("title") or "").strip(), authors=authors,
                    abstract=_abstract_from_index(x.get("abstract_inverted_index")),
                    doi=doi, pmid=pmid, year=x.get("publication_year"),
                    journal=src.get("display_name") or "", issn=src.get("issn_l"),
                    volume=b.get("volume"), issue=b.get("issue"), pages=pages,
                    citation_count=x.get("cited_by_count") or 0, openalex_id=x.get("id"),
                    pub_types=[x.get("type") or ""], language=x.get("language"),
                ))
            if not j["results"] or page * 200 >= total:
                break
            page += 1
            time.sleep(1.2)
    return recs, total


# --------------------------------------------------------------------------
# Deduplicacao: regra da skill (DOI; titulo exato) + passada extra (PMID; titulo normalizado+ano)
# --------------------------------------------------------------------------
def norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def norm_doi(d: str | None) -> str | None:
    if not d:
        return None
    return d.lower().strip().replace("https://doi.org/", "").replace("http://dx.doi.org/", "")


PRIORITY = {"pubmed": 0, "europepmc": 1, "openalex": 2}


def merge(a: Record, b: Record) -> Record:
    """Mantem o registro de maior prioridade de base e completa campos vazios."""
    keep, other = (a, b) if PRIORITY[a.source_db.value] <= PRIORITY[b.source_db.value] else (b, a)
    for f in ("abstract", "doi", "pmid", "issn", "volume", "issue", "pages", "journal", "year",
              "epmc_id", "openalex_id", "language"):
        if not getattr(keep, f) and getattr(other, f):
            setattr(keep, f, getattr(other, f))
    if len(other.abstract or "") > len(keep.abstract or "") * 1.5:
        keep.abstract = other.abstract
    keep.citation_count = max(keep.citation_count or 0, other.citation_count or 0)
    keep.origins = sorted(set(keep.origins) | set(other.origins), key=lambda s: PRIORITY[s])
    keep.pub_types = sorted(set(keep.pub_types) | set(other.pub_types))
    return keep


def deduplicate(records: list[Record]) -> tuple[list[Record], dict]:
    for r in records:
        r.doi = norm_doi(r.doi)
    # contagem pela regra original da skill (referencia)
    skill_n = len(LitReviewPipeline.deduplicate(None, records))  # type: ignore[arg-type]

    by_key: dict[str, Record] = {}
    out: list[Record] = []

    def find(r: Record) -> Record | None:
        for k in keys(r):
            if k in by_key:
                return by_key[k]
        return None

    def keys(r: Record) -> list[str]:
        ks = []
        if r.doi:
            ks.append("doi:" + r.doi)
        if r.pmid:
            ks.append("pmid:" + str(r.pmid))
        nt = norm_title(r.title)
        if len(nt) > 25:
            ks.append(f"t:{nt}|{r.year}")
        return ks

    for r in sorted(records, key=lambda x: PRIORITY[x.source_db.value]):
        hit = find(r)
        if hit is None:
            out.append(r)
            target = r
        else:
            target = merge(hit, r)
            if target is not hit:  # nunca ocorre (prioridade ordenada), mas mantem indice coerente
                out[out.index(hit)] = target
        for k in keys(target) + keys(r):
            by_key[k] = target
    return out, {"after_skill_rule_doi_title": skill_n, "after_full_dedup": len(out)}


def main(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    pq = sb.pubmed_queries()
    q_pubmed = next(v for k, v in pq.items() if k.startswith(VARIANT))
    q_epmc = sb.europepmc_query(VARIANT)
    q_oa = sb.openalex_query(VARIANT)

    pm, pm_total = asyncio.run(search_pubmed(q_pubmed))
    print(f"PubMed: {pm_total} hits, {len(pm)} registros baixados")
    ep, ep_total = search_europepmc(q_epmc)
    print(f"Europe PMC: {ep_total} hits, {len(ep)} registros baixados")
    oa, oa_total = search_openalex(q_oa)
    print(f"OpenAlex: {oa_total} hits, {len(oa)} registros baixados")

    allrecs = pm + ep + oa
    deduped, dd = deduplicate(allrecs)
    print(f"Total identificado: {len(allrecs)} -> apos deduplicacao: {dd}")

    strategy = {
        "search_date": SEARCH_DATE,
        "variant": VARIANT,
        "date_limits": "nenhum",
        "language_limits": "nenhum",
        "databases": {
            "PubMed (NCBI E-utilities)": {"query": q_pubmed, "hits": pm_total, "retrieved": len(pm)},
            "Europe PMC (REST, campos TITLE/ABSTRACT, exceto patentes)": {"query": q_epmc, "hits": ep_total, "retrieved": len(ep)},
            "OpenAlex (title_and_abstract.search; type article|review; fonte periodico)": {"query": q_oa, "hits": oa_total, "retrieved": len(oa)},
        },
        "not_searched": {"Scopus": "sem chave de API Elsevier", "Embase": "sem chave de API Elsevier"},
        "blocks": {k: v for k, v in pq.items() if k in ("A", "B", "C1", "C2", "C3", "D")},
        "identified_total": len(allrecs),
        "dedup": dd,
        "duplicates_removed": len(allrecs) - len(deduped),
    }
    (data_dir / "search_strategy.json").write_text(json.dumps(strategy, ensure_ascii=False, indent=2))
    (data_dir / "records_dedup.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in deduped], ensure_ascii=False, indent=1))
    from collections import Counter
    print("Origem (apos dedup):", Counter("+".join(r.origins) for r in deduped).most_common())
    print("Sem resumo:", sum(1 for r in deduped if len(r.abstract or "") < 50),
          "| sem DOI:", sum(1 for r in deduped if not r.doi),
          "| sem ano:", sum(1 for r in deduped if not r.year))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
