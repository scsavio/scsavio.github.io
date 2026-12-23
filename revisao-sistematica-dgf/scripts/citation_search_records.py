"""Registros identificados por busca de citacoes (listas de estudos incluidos das revisoes sistematicas incluidas).

Entrada : <elig_cs>/records.json (metadados + resumo), <elig_cs>/out/batch_C001_{A,B}.json (decisoes em duplicata)
Saida   : <data>/records_citation_search.json  (metadados sem resumo, com quartil pela mesma rotina da skill)
          <data>/eligibility_citation_search.json (mesmo formato de eligibility.json)
          <data>/citation_search_log.json (todos os 14 candidatos: recuperados ou nao, com a revisao de origem)
Relatos nao recuperados (sem texto integral nem resumo): metadados em <data>/citation_search_nr_metadata.json (PubMed
ou lista de referencias da revisao de origem); elegibilidade avaliada em duplicata pela descricao na revisao de origem,
com terceiro revisor nas discordancias (<data>/eligibility_secondary_review.json, gerado por collect_secondary_review.py).
A mesma fonte guarda a readjudicacao de C004 (decisao anterior pelo resumo).
Uso: python citation_search_records.py <elig_cs> <data> <skill_repo>
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from run_search import Record  # noqa: E402

from litreview.pipeline.journal_quality import ScimagoLookup, assess_journal_quality  # noqa: E402

ISSN = {"C001": "2074-1804", "C002": "1683-1764", "C005": "0022-5347", "C003": "0002-9610", "C004": "0041-1345"}

NOT_RETRIEVED = [
    ("Modi 2012", "Saudi J Kidney Dis Transpl 2012;23(1):135-7 (PMID 22237237); carta sem resumo", "Imran 2024; Jahangir 2021; Wan 2025"),
    ("Anderson 1970", "Surgery 1970;67(2):249-54 (PMID 4903929); sem resumo", "Sandal 2018"),
    ("Diderich 1978", "Kidney Int 1978;13:336 (citacao de pagina unica, possivelmente resumo de congresso); nao localizado no PubMed, Europe PMC ou OpenAlex", "Sandal 2018"),
    ("Barry 1980", "Dialysis and Transplantation 1980;9:553; sem resumo", "Sandal 2018"),
    ("Kaplan 1986", "Transplant Proc 1986;18:504-5; nao localizado", "Sandal 2018"),
    ("Baquero 1987", "Dialysis and Transplantation 1987;16:327-31; nao localizado", "Sandal 2018"),
    ("Jorgensen 1992", "Transplant Proc 1992;24(1):358-9 (PMID 1539317); sem resumo", "Sandal 2018"),
    ("Bhandari 2004", "Journal of Applied Research 2004;4:173-9; nao localizado", "Sandal 2018"),
    ("Lahsaee 2012", "Anaesthesia, Pain and Intensive Care 2012;16:147-51; nao localizado", "Sandal 2018"),
]


def main() -> None:
    ecs, data, skill = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    recs = json.loads((ecs / "records.json").read_text())
    A = {r["rid"]: r for r in json.loads((ecs / "out" / "batch_C001_A.json").read_text())}
    B = {r["rid"]: r for r in json.loads((ecs / "out" / "batch_C001_B.json").read_text())}
    sec_f = data / "eligibility_secondary_review.json"
    sec = {x["rid"]: x for x in json.loads(sec_f.read_text())} if sec_f.exists() else {}
    nr_meta = json.loads((data / "citation_search_nr_metadata.json").read_text()) if (data / "citation_search_nr_metadata.json").exists() else []
    nr_by_study = {m["study"]: m for m in nr_meta}
    extra = []  # relatos nao recuperados avaliados pela descricao na revisao de origem
    for study, det, src in NOT_RETRIEVED:
        m = nr_by_study.get(study)
        if m and m["rid"] in sec:
            extra.append({"rid": m["rid"], "title": m["title"], "authors": "; ".join(m["authors"]), "year": m["year"],
                          "journal": m["journal"], "doi": m.get("doi"), "pmid": m.get("pmid"), "volume": m.get("volume"),
                          "issue": m.get("issue"), "pages": m.get("pages"), "found_via": src, "_issn": m.get("issn"),
                          "_metadata_source": m.get("metadata_source"), "_detail": det})
    recs = recs + extra
    for x in extra:
        ISSN[x["rid"]] = x["_issn"]
    objs = []
    for r in recs:
        au = [a.strip() for a in r["authors"].split(";") if a.strip()]
        objs.append(Record(title=r["title"], authors=au, year=r["year"], journal=r["journal"], doi=r.get("doi"),
                           pmid=r.get("pmid"), issn=ISSN.get(r["rid"]), volume=r.get("volume"), issue=r.get("issue"),
                           pages=r.get("pages"), source_database="citation_searching"))
    csv = next((skill / "data").glob("scimago*.csv"))
    lookup = ScimagoLookup()
    lookup.load(csv)
    insc = {id(o) for o in objs if o.issn and lookup.lookup(o.issn)}
    passed = asyncio.run(assess_journal_quality(objs, email="", scimago_csv=csv, min_quartile="Q2", strict=False))
    pid = {id(o) for o in passed}
    # A estimativa da skill via OpenAlex e um percentil da citacao media de 2 anos ENTRE os periodicos do mesmo lote.
    # Num lote pequeno (busca de citacoes) isso distorce o quartil; para manter a mesma regua do corpus principal, o
    # percentil e recalculado contra a distribuicao dos periodicos estimados na busca principal (records_assessed.json).
    ref = {}
    for x in json.loads((data / "records_assessed.json").read_text()):
        if x.get("quartile_source") == "openalex_estimado" and x.get("issn") and x.get("impact_factor") is not None:
            ref[x["issn"]] = x["impact_factor"]
    ref_if = sorted(ref.values())
    requart = {}
    for o in objs:
        if id(o) in insc or not o.journal_quartile or o.journal_quartile == "Unknown" or o.impact_factor is None:
            continue
        rank = sum(1 for v in ref_if if v <= o.impact_factor) / len(ref_if)
        q_new = "Q1" if rank >= 0.75 else "Q2" if rank >= 0.50 else "Q3" if rank >= 0.25 else "Q4"
        requart[id(o)] = {"batch_estimate": o.journal_quartile, "citedness_2y": o.impact_factor, "percentile_vs_main_corpus": round(rank, 3)}
        o.journal_quartile = q_new
        if q_new in ("Q1", "Q2"):
            pid.add(id(o))
        else:
            pid.discard(id(o))
    out_recs, out_elig = [], []
    for r, o in zip(recs, objs):
        rid = r["rid"]
        q = o.journal_quartile or "Unknown"
        qs = "scimago2024" if id(o) in insc else ("openalex_estimado_regua_corpus" if id(o) in requart else ("openalex_estimado" if q != "Unknown" else "sem_metrica"))
        d = {"rid": rid, "title": r["title"], "authors": [a.strip() for a in r["authors"].split(";")], "year": r["year"],
             "journal": r["journal"], "doi": r.get("doi"), "pmid": r.get("pmid"), "volume": r.get("volume"),
             "issue": r.get("issue"), "pages": r.get("pages"), "journal_quartile": q, "quartile_source": qs,
             "quality_gate_pass": id(o) in pid, "source_database": "citation_searching", "found_via": r["found_via"],
             "quartile_estimate_detail": requart.get(id(o))}
        if r.get("_metadata_source"):
            d["metadata_source"] = r["_metadata_source"]
            d["retrieval"] = "nao_recuperado: " + r["_detail"]
        out_recs.append(d)
        fa = d["authors"][0].split(",")[0].split(" ")[-1] if "," not in d["authors"][0] else d["authors"][0].split(",")[0]
        base = {"rid": rid, "pmid": r.get("pmid"), "doi": r.get("doi"), "year": r["year"], "journal": r["journal"],
                "first_author": fa, "title": r["title"], "quartile": q, "quartile_source": qs, "quality_gate_pass": id(o) in pid,
                "found_via": r["found_via"]}
        if rid in A:
            a, b = A[rid], B[rid]
            if a["decision"] == b["decision"]:
                final, reason, how = a["decision"], a["reason"], "consenso_A_B"
            else:
                final, reason, how = "unclear", "discordante", "discordancia_nao_adjudicada"
            e = {**base, "text_source": "apenas_resumo", "basis": "abstract", "A": a, "B": b, "adjudication": None,
                 "final_decision": final, "final_reason": reason, "decided_by": how,
                 "study_type": a.get("study_type") if a.get("study_type") == b.get("study_type") else f"{a.get('study_type')}|{b.get('study_type')}",
                 "questions": sorted(set((a.get("questions") or []) + (b.get("questions") or []))) if final == "include" else [],
                 "n_participants": a.get("n_participants"), "reports_dgf": a.get("reports_dgf"), "comparison": a.get("comparison")}
        else:
            x = sec[rid]
            e = {**base, "text_source": "sem_texto_nem_resumo", "basis": x["basis"], "A": x.get("A"), "B": x.get("B"),
                 "adjudication": x.get("adjudication"), "final_decision": x["decision"], "final_reason": x["reason"],
                 "decided_by": x["decided_by"], "study_type": x.get("study_type"),
                 "questions": (x.get("questions") or []) if x["decision"] != "exclude" else [],
                 "n_participants": x.get("n_participants"), "reports_dgf": x.get("reports_dgf"), "comparison": x.get("comparison"),
                 "secondary_review": {k: x.get(k) for k in ("source_review", "rationale", "stage")}}
        if rid in A and rid in sec:  # readjudicacao com a descricao da revisao de origem (ex.: C004)
            x = sec[rid]
            e["previous_final"] = {"decision": e["final_decision"], "reason": e["final_reason"], "decided_by": e["decided_by"]}
            e["secondary_review"] = {k: x.get(k) for k in ("source_review", "point_of_disagreement", "rationale", "stage")}
            e.update({"final_decision": x["decision"], "final_reason": x["reason"], "decided_by": x["decided_by"],
                      "basis": x["basis"], "study_type": x.get("study_type") or e["study_type"],
                      "questions": x.get("questions") if x["decision"] != "exclude" else [],
                      "n_participants": x.get("n_participants") or e["n_participants"],
                      "comparison": x.get("comparison") or e["comparison"], "reports_dgf": x.get("reports_dgf")})
        out_elig.append(e)
    (data / "records_citation_search.json").write_text(json.dumps(out_recs, ensure_ascii=False, indent=1))
    (data / "eligibility_citation_search.json").write_text(json.dumps(out_elig, ensure_ascii=False, indent=1))
    n_ret = len(recs) - len(extra)
    log = {"identified": n_ret + len(NOT_RETRIEVED), "sought": n_ret + len(NOT_RETRIEVED),
           "not_retrieved": [{"study": s, "detail": d, "source_review": src,
                              "rid": (nr_by_study.get(s) or {}).get("rid"),
                              "assessed_by_secondary_description": (nr_by_study.get(s) or {}).get("rid") in sec}
                             for s, d, src in NOT_RETRIEVED],
           "assessed_with_own_text": n_ret, "assessed_by_secondary_description": len(extra),
           "assessed": len(recs), "included": [e["rid"] for e in out_elig if e["final_decision"] == "include"],
           "unclear": [e["rid"] for e in out_elig if e["final_decision"] == "unclear"],
           "excluded": [{"rid": e["rid"], "reason": e["final_reason"]} for e in out_elig if e["final_decision"] == "exclude"],
           "method": "listas de estudos incluidos das revisoes sistematicas incluidas, comparadas aos 1.572 registros da busca"}
    (data / "citation_search_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1))
    for e in out_elig:
        print(e["rid"], e["first_author"], e["year"], e["journal"], "|", e["quartile"], e["quartile_source"], "| gate", e["quality_gate_pass"], "|", e["final_decision"], e["final_reason"], e["study_type"])
    print({k: (v if not isinstance(v, list) else len(v)) for k, v in log.items()})


if __name__ == "__main__":
    main()
