"""Consolida as extracoes verificadas em arquivos de evidencia.

Entrada
  <extract_dir>/out/<rid>.json      extracao estruturada (apos verificacao independente, corrigida no lugar)
  <extract_dir>/verify/<rid>.json   registro da verificacao
  <data>/eligibility.json (+ eligibility_citation_search.json), <data>/citation_keys.json
  <data>/study_groups.json          relatos multiplos do mesmo estudo (opcional)
Saida
  <data>/extraction.json            todas as extracoes, sem os campos de citacao literal ("quote", "authors_conclusion")
  <data>/included_studies.json      uma linha por estudo incluido (caracteristicas + risco de vies normalizado)
  <data>/verification_stats.json    resumo da verificacao independente
  <data>/evidence/<pergunta>.json   evidencia compacta por pergunta (contexto dos redatores)
  <data>/rob_domains.json           julgamentos por dominio, normalizados

Uso: python build_evidence.py <extract_dir> <data_dir>
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

QUESTIONS = {
    "Q1_preop_volume_dialysis": "Volemia pré-operatória e diálise/ultrafiltração pré-transplante",
    "Q2a_fluid_type": "Tipo de cristaloide",
    "Q2b_volume_hemodynamic_targets": "Volume, balanço e metas hemodinâmicas (inclui terapia guiada por metas)",
    "Q2c_postop_hydration": "Hidratação pós-operatória e reposição de diurese",
    "Q2d_albumin_colloid": "Albumina e coloides",
    "Q2e_acid_base_bicarbonate": "Equilíbrio ácido-base e bicarbonato",
    "Q3a_loop_diuretic": "Diuréticos de alça",
    "Q3b_mannitol": "Manitol",
    "Q3c_fst_or_other_diuretic": "Teste de estresse com furosemida e outros diuréticos",
}


def design_class(design: str) -> tuple[str, str]:
    d = (design or "").lower()
    if "systematic review" in d:
        return "SR", "revisão sistemática" + (" com metanálise" if "with meta" in d else "")
    if "prognostic" in d or "diagnostic" in d:
        return "ACC", "acurácia prognóstica"
    if d.startswith("quasi"):
        return "RCT", "quase-randomizado"
    if d.startswith("rct") or "randomi" in d.split("(")[0]:
        return "RCT", "ECR cruzado" if "crossover" in d else "ECR"
    if "before-after" in d or "before and after" in d:
        return "NRSI", "antes-depois"
    if "case-control" in d:
        return "NRSI", "caso-controle"
    if "prospective" in d:
        return "NRSI", "coorte prospectiva"
    if "retrospective" in d:
        return "NRSI", "coorte retrospectiva"
    return "NRSI", "observacional"


def norm_rob(tool: str, j: str) -> str:
    """Normaliza a redacao do julgamento (os agentes escreveram 'Low' e 'Low risk of bias', etc.)."""
    s = (j or "").strip().lower()
    t = (tool or "").lower()
    if not s:
        return "Sem informação"
    if "amstar" in t:
        for k, v in (("critically low", "Criticamente baixa"), ("partial yes", "Parcial"), ("high", "Alta"), ("moderate", "Moderada"),
                     ("low", "Baixa"), ("yes", "Sim"), ("no information", "Sem informação"), ("no", "Não")):
            if s.startswith(k):
                return v
        return j
    if "quadas" in t:
        for k, v in (("low", "Baixo"), ("high", "Alto"), ("unclear", "Incerto"), ("no information", "Incerto")):
            if s.startswith(k):
                return v
        return j
    if "robins" in t:
        if s.startswith("low risk of bias except") or s.startswith("low (except") or "except for concerns" in s:
            return "Baixo, exceto por confundimento"
        for k, v in (("critical", "Crítico"), ("serious", "Grave"), ("moderate", "Moderado"), ("low", "Baixo"),
                     ("no information", "Sem informação")):
            if s.startswith(k):
                return v
        return "nd"
    for k, v in (("low", "Baixo"), ("some concerns", "Algumas preocupações"), ("high", "Alto"), ("no information", "Algumas preocupações")):
        if s.startswith(k):
            return v
    return j


def norm_tool(tool: str, cls: str) -> str:
    t = (tool or "").lower()
    if "amstar" in t:
        return "AMSTAR-2"
    if "quadas" in t:
        return "QUADAS-2"
    if "robins" in t:
        return "ROBINS-I V2"
    if "rob 2" in t or "rob2" in t:
        return "RoB 2"
    return {"RCT": "RoB 2", "SR": "AMSTAR-2", "ACC": "QUADAS-2"}.get(cls, "ROBINS-I V2")


def domain_id(tool: str, name: str) -> str | None:
    n = name or ""
    if tool == "AMSTAR-2":
        m = re.search(r"item\s*(\d+)", n, re.I)
        return f"I{m.group(1)}" if m else None
    if tool == "QUADAS-2":
        low = n.lower()
        for k, v in (("patient selection", "D1"), ("index test", "D2"), ("reference standard", "D3"), ("flow", "D4")):
            if k in low:
                return v
        return None
    m = re.match(r"\s*(?:domain|d)\s*(\d)", n, re.I)
    return f"D{m.group(1)}" if m else None


def strip_quotes(d: dict) -> dict:
    d = json.loads(json.dumps(d))
    d.pop("authors_conclusion", None)
    for o in d.get("outcomes") or []:
        o.pop("quote", None)
    return d


def short(s, n=420):
    if s is None:
        return None
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def num(x) -> float:
    if isinstance(x, (int, float)):
        return float(x)
    m = re.search(r"\d[\d,.]*", str(x or ""))
    return float(m.group(0).replace(",", "").rstrip(".")) if m else 0.0


CORE = ["dgf", "slow graft", "primary non", "dialysis", "hyperkal", "fluid overload", "pulmonary", "mortality", "graft survival",
        "cardiovascular", "serum creatinine", "egfr", "urine output", "length of stay"]
ACID = ["ph", "bicarbonate", "chloride", "serum potassium", "acidosis", "base excess"]


def outcome_rank(o: dict, q: str) -> int:
    name = (o.get("outcome") or "").lower()
    if name.startswith("dgf"):
        return 0
    if o.get("primary"):
        return 1
    pri = (ACID + CORE) if q in ("Q2a_fluid_type", "Q2e_acid_base_bicarbonate") else (CORE + ACID)
    for i, k in enumerate(pri):
        if name.startswith(k) or f"({k}" in name or f" {k}" in name[:60]:
            return 2 + i
    return 60


def compact_item(it: dict, q: str, max_outcomes: int = 12) -> dict:
    """Versao enxuta para os redatores: desfechos priorizados e textos truncados; o arquivo completo fica ao lado."""
    outs = sorted(enumerate(it["outcomes"]), key=lambda t: (outcome_rank(t[1], q), t[0]))[:max_outcomes]
    c = {
        "key": it["key"], "rid": it["rid"], "label": it["label"], "country": short(it["country"], 40), "design": it["design"],
        "text_basis": it["text_basis"], "n": it["n_analysed"] or it["n_enrolled"], "population": it["population"],
        "donor_type": short(it["donor_type"], 150),
        "arms": [{"name": short(a["name"], 90), "n": a["n"], "role": a["role"], "details": short(a["details"], 320)} for a in it["arms"][:5]],
        "co_interventions": short(next((a["co_interventions"] for a in it["arms"] if a.get("co_interventions")), None), 220),
        "dgf_definition": short(it["dgf_definition"], 170),
        "outcomes": [{"outcome": short(o["outcome"], 110), "timepoint": short(o["timepoint"], 70),
                      "by_arm": "; ".join(f"{short(a['arm'], 45)}: {short(a['value'], 90)}" for a in o["by_arm"][:5]),
                      "effect": short(o["effect"], 130), "p": short(o["p"], 50),
                      "adjusted": short(o["adjusted_for"], 90), "direction": o["direction"]} for _, o in outs],
        "n_outcomes_total": len(it["outcomes"]),
        "key_finding": short(it["key_finding"], 520),
        "rob": f"{it['rob_tool']}: {it['rob_overall']}", "rob_direction": short(it["rob_direction"], 170),
        **({"secondary_source": it["secondary_source"]} if it.get("secondary_source") else {}),
        **({"verification_note": it["verification_note"]} if it.get("verification_note") else {}),
        "notes": short(it["extractor_notes"], 260),
    }
    if it.get("multiple_reports"):
        c["multiple_reports"] = it["multiple_reports"]
    for k in ("fluid_and_haemodynamic_data", "diuretic_data", "preoperative_volume_data"):
        v = {kk: short(vv, 260) for kk, vv in (it.get(k) or {}).items() if vv and not str(vv).lower().startswith(("not reported", "not applicable", "n/a", "none"))}
        if v:
            c[k] = v
    if it.get("review_level"):
        rl = it["review_level"]
        c["review_level"] = {"n_studies": rl["n_studies"], "n_participants": rl["n_participants"], "rob_tool": rl["rob_tool"],
                             "included": [short(x, 50) for x in rl["included_primary_studies"]][:30],
                             "pooled_results": rl["pooled_results"]}
    return c


# cada citacao e delimitada individualmente; apostrofo seguido de letra (patient's) nao fecha a citacao
QUOTED = re.compile(r"""(?<![A-Za-z0-9])'((?:[^']|'(?=[A-Za-z0-9]))+)'|"([^"]+)"|\u201c([^\u201d]+)\u201d""")


def _cut(m: re.Match) -> str:
    inner = next(g for g in m.groups() if g is not None)
    return "[trecho citado omitido]" if len(inner) > 160 else m.group(0)


def sanitize(o):
    """Remove de todas as strings os trechos citados entre aspas com mais de ~160 caracteres (texto de terceiros)."""
    if isinstance(o, dict):
        return {k: sanitize(v) for k, v in o.items()}
    if isinstance(o, list):
        return [sanitize(x) for x in o]
    if isinstance(o, str):
        return QUOTED.sub(_cut, o)
    return o


def main() -> None:
    ext, data = Path(sys.argv[1]), Path(sys.argv[2])
    elig = {r["rid"]: r for r in json.loads((data / "eligibility.json").read_text())}
    cs = data / "eligibility_citation_search.json"
    if cs.exists():
        elig.update({r["rid"]: r for r in json.loads(cs.read_text())})
    keys = json.loads((data / "citation_keys.json").read_text())
    included = [rid for rid, r in elig.items() if r["final_decision"] == "include"]
    gf = data / "study_groups.json"
    groups = json.loads(gf.read_text())["groups"] if gf.exists() else []
    study_of = {r: g["study_id"] for g in groups for r in g["reports"]}
    glabel = {g["study_id"]: g["label"] for g in groups}
    greports = {g["study_id"]: g["reports"] for g in groups}
    dup_records = {x["rid"]: x["duplicate_of"] for x in (json.loads(gf.read_text()).get("duplicate_records") or [])} if gf.exists() else {}
    vx = data / "verification_exceptions.json"
    vexc = {x["rid"]: x for x in json.loads(vx.read_text())} if vx.exists() else {}
    studies, full, robdom, missing, not_eligible, vstats = [], [], [], [], [], []
    for rid in sorted(included):
        if rid in dup_records:
            continue
        f = ext / "out" / f"{rid}.json"
        if not f.exists():
            missing.append(rid)
            continue
        d = sanitize(json.loads(f.read_text()))  # trechos citados longos de artigos nao sao versionados
        v = json.loads((ext / "verify" / f"{rid}.json").read_text()) if (ext / "verify" / f"{rid}.json").exists() else None
        e = elig[rid]
        cls, des = design_class((d.get("study") or {}).get("design"))
        rb = d.get("risk_of_bias") or {}
        tool = norm_tool(rb.get("tool"), cls)
        overall = norm_rob(tool, rb.get("overall"))
        doms = {}
        for x in rb.get("domains") or []:
            did = domain_id(tool, x.get("domain"))
            if did:
                doms[did] = norm_rob(tool, x.get("judgement"))
        dgf = [o for o in (d.get("outcomes") or []) if (o.get("outcome") or "").strip().lower().startswith("dgf")]
        st = d.get("study") or {}
        pop = d.get("population") or {}
        row = {
            "rid": rid, "key": keys.get(rid), "first_author": st.get("first_author") or e.get("first_author"),
            "year": st.get("year") or e.get("year"), "journal": e.get("journal"), "quartile": e.get("quartile"),
            "quartile_source": e.get("quartile_source"), "quality_gate_pass": e.get("quality_gate_pass"),
            "doi": e.get("doi"), "pmid": e.get("pmid"),
            "country": st.get("country"), "design_raw": st.get("design"), "design_class": cls, "design": des,
            "text_basis": d.get("text_basis"), "text_source": e.get("text_source"),
            "n_enrolled": pop.get("n_enrolled"), "n_analysed": pop.get("n_analysed"),
            "population": pop.get("adult_or_paediatric"), "donor_type": short(pop.get("donor_type"), 200),
            "questions": [q for q in (d.get("questions") or []) if q in QUESTIONS],
            "reports_dgf": bool(dgf), "dgf_definition": short(d.get("dgf_definition"), 300),
            "rob_tool": tool, "rob_overall": overall, "rob_domains": doms,
            "rob_result_assessed": short(rb.get("result_assessed"), 200),
            "still_eligible": d.get("still_eligible"), "eligibility_comment": short(d.get("eligibility_comment"), 400),
            "verified": bool(v), "verify_verdict": (v or {}).get("verdict"),
            "verification_note": None if v else (vexc.get(rid, {}).get("note") or "sem verificacao independente"),
            "secondary_source": ((e.get("secondary_review") or {}).get("source_review")
                                 if (d.get("text_basis") or "").endswith("secondary_review") or e.get("secondary_review") else None),
            "study_id": study_of.get(rid, rid),
            "report_role": "principal" if study_of.get(rid, rid) == rid else "adicional",
            "linked_reports": [x for x in greports.get(study_of.get(rid, rid), []) if x != rid],
        }
        if d.get("still_eligible") is False:
            not_eligible.append(rid)
        studies.append(row)
        full.append({**strip_quotes(d), "key": keys.get(rid)})
        robdom.append({"rid": rid, "key": keys.get(rid), "label": f"{row['first_author']} {row['year']}", "tool": tool,
                       "overall": overall, "domains": doms, "design": des, "text_basis": d.get("text_basis")})
        if v:
            vstats.append({"rid": rid, "numeric_items_checked": v.get("numeric_items_checked") or 0,
                           "corrections": len(v.get("corrections") or []), "additions": len(v.get("additions") or []),
                           "rob_changes": len(v.get("rob_changes") or []), "unverifiable": len(v.get("unverifiable") or []),
                           "verdict": v.get("verdict")})

    (data / "extraction.json").write_text(json.dumps(full, ensure_ascii=False, indent=1))
    (data / "included_studies.json").write_text(json.dumps(studies, ensure_ascii=False, indent=1))
    (data / "rob_domains.json").write_text(json.dumps(robdom, ensure_ascii=False, indent=1))
    vs = {"n_studies_extracted": len(studies), "n_verified": len(vstats),
          "numeric_items_checked": sum(x["numeric_items_checked"] for x in vstats),
          "corrections": sum(x["corrections"] for x in vstats), "additions": sum(x["additions"] for x in vstats),
          "rob_changes": sum(x["rob_changes"] for x in vstats),
          "studies_with_corrections": sum(1 for x in vstats if x["corrections"]),
          "studies_with_rob_changes": sum(1 for x in vstats if x["rob_changes"]),
          "verdicts": dict(Counter(x["verdict"] for x in vstats)), "per_study": vstats}
    (data / "verification_stats.json").write_text(json.dumps(vs, ensure_ascii=False, indent=1))

    # evidencia compacta por pergunta
    evdir = data / "evidence"
    evdir.mkdir(exist_ok=True)
    byrid = {s["rid"]: s for s in studies}
    for q, qname in QUESTIONS.items():
        items = []
        for d in full:
            s = byrid[d["rid"]]
            if q not in s["questions"] or s["still_eligible"] is False:
                continue
            outs = []
            for o in d.get("outcomes") or []:
                outs.append({"outcome": short(o.get("outcome"), 160), "timepoint": short(o.get("timepoint"), 120),
                             "primary": o.get("primary_outcome_of_study"),
                             "by_arm": [{"arm": short(a.get("arm"), 90), "value": short(a.get("value"), 140)} for a in (o.get("results_by_arm") or [])],
                             "effect": short(o.get("effect_estimate"), 200), "p": short(o.get("p_value"), 80),
                             "adjusted_for": short(o.get("adjusted_for"), 160), "direction": o.get("direction")})
            rl = d.get("review_level") or {}
            item = {
                "key": s["key"], "rid": s["rid"], "label": f"{s['first_author']} {s['year']}", "journal": s["journal"],
                "quartile": s["quartile"], "country": s["country"], "design": s["design"], "design_raw": short(s["design_raw"], 160),
                "text_basis": s["text_basis"], "n_enrolled": s["n_enrolled"], "n_analysed": s["n_analysed"],
                "population": s["population"], "donor_type": s["donor_type"],
                "cold_ischaemia_time": short((d.get("population") or {}).get("cold_ischaemia_time"), 200),
                "dialysis_before_tx": short((d.get("population") or {}).get("dialysis_before_tx"), 260),
                "arms": [{"name": short(a.get("name"), 120), "n": a.get("n"), "role": a.get("role"),
                          "details": short(a.get("details"), 700), "co_interventions": short(a.get("co_interventions"), 300)}
                         for a in (d.get("arms") or [])],
                "dgf_definition": s["dgf_definition"], "outcomes": outs,
                "fluid_and_haemodynamic_data": {k: short(v, 500) for k, v in (d.get("fluid_and_haemodynamic_data") or {}).items() if v},
                "diuretic_data": {k: short(v, 500) for k, v in (d.get("diuretic_data") or {}).items() if v},
                "preoperative_volume_data": {k: short(v, 500) for k, v in (d.get("preoperative_volume_data") or {}).items() if v},
                "key_finding": short(d.get("key_finding"), 700),
                "limitations_stated_by_authors": [short(x, 200) for x in (d.get("limitations_stated_by_authors") or [])[:5]],
                "rob_tool": s["rob_tool"], "rob_overall": s["rob_overall"], "rob_domains": s["rob_domains"],
                "rob_rationale": short((d.get("risk_of_bias") or {}).get("overall_rationale"), 500),
                "rob_direction": short((d.get("risk_of_bias") or {}).get("predicted_direction_of_bias"), 240),
                "extractor_notes": short(d.get("extractor_notes"), 500), "all_questions": s["questions"],
            }
            if s.get("secondary_source"):
                item["secondary_source"] = (f"dados de fonte secundaria: {s['secondary_source']} (sem texto integral nem resumo "
                                            "do proprio relato, ou resumo insuficiente); citar como tal")
            if not s["verified"]:
                item["verification_note"] = s["verification_note"]
            if s["study_id"] != s["rid"] or s["linked_reports"]:
                item["multiple_reports"] = {"study": glabel.get(s["study_id"]), "role": s["report_role"],
                                            "other_reports": [keys.get(x) for x in s["linked_reports"]],
                                            "instruction": "mesmo estudo: contar uma vez; nao somar participantes entre relatos"}
            if s["design_class"] == "SR":
                item["review_level"] = {"databases_and_dates": short(rl.get("databases_and_dates"), 260), "n_studies": rl.get("n_studies"),
                                        "n_participants": rl.get("n_participants"), "rob_tool": short(rl.get("rob_tool"), 80),
                                        "included_primary_studies": [short(x, 110) for x in (rl.get("included_primary_studies") or [])],
                                        "pooled_results": rl.get("pooled_results")}
            items.append(item)
        compact = [compact_item(it, q) for it in items]
        order = {"SR": 0, "RCT": 1, "NRSI": 2, "ACC": 3}
        compact.sort(key=lambda it: (order[byrid[it["rid"]]["design_class"]], -num(it["n"])))
        (evdir / f"{q}.compact.json").write_text(json.dumps(
            {"question": q, "title": qname, "n_studies": len(compact), "studies": compact}, ensure_ascii=False, indent=1))
        items.sort(key=lambda it: (order[byrid[it["rid"]]["design_class"]], -num(it["n_analysed"] or it["n_enrolled"])))
        (evdir / f"{q}.json").write_text(json.dumps({"question": q, "title": qname, "n_studies": len(items), "studies": items}, ensure_ascii=False, indent=1))
        c = Counter(byrid[it["rid"]]["design_class"] for it in items)
        print(f"{q:34s} {len(items):3d} estudos {dict(c)}  completo {(evdir / (q + '.json')).stat().st_size // 1024} KB | compacto {(evdir / (q + '.compact.json')).stat().st_size // 1024} KB")

    n_st = len({s["study_id"] for s in studies if s["still_eligible"] is not False})
    print(f"relatos extraidos {len(studies)} -> estudos unicos (elegiveis) {n_st} | registros duplicados excluidos: {sorted(dup_records)}")
    print(f"extraidos {len(studies)} / incluidos {len(included)} | faltam {len(missing)} | verificados {len(vstats)} | nao elegiveis na leitura: {not_eligible}")
    print("classe:", dict(Counter(s["design_class"] for s in studies)), "| base:", dict(Counter(s["text_basis"] for s in studies)))
    print("RoB:", dict(Counter((s["rob_tool"], s["rob_overall"]) for s in studies)))
    print("verificacao:", {k: v for k, v in vs.items() if k != "per_study"})
    if missing:
        print("faltam:", missing[:60])


if __name__ == "__main__":
    main()
