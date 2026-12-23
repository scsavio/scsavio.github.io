"""Consolida a etapa de elegibilidade (dois revisores independentes + terceiro revisor nas discordancias).

Uso: python aggregate_eligibility.py <dir_elig> <dir_data>
  <dir_elig>/out/batch_<id>_{A,B}.json   decisoes dos revisores
  <dir_elig>/adj/<rid>.json              (opcional) decisao do terceiro revisor
  <dir_elig>/sources.json                fonte de texto por registro

Regra de consenso
  incluir + incluir        -> incluido
  excluir + excluir        -> excluido (motivo: o primeiro na hierarquia entre os dois apontados)
  incerto + incerto        -> aguardando classificacao (sem texto integral; resumo insuficiente)
  qualquer discordancia    -> terceiro revisor
Saida: <dir_data>/eligibility.json, <dir_data>/eligibility_stats.json, <dir_elig>/discordant.json
"""

from __future__ import annotations

import glob
import json
import sys
from collections import Counter
from pathlib import Path

HIER = ["X1_population", "X7_donor", "X2_intervention", "X6_timing", "X5_publication_type",
        "X3_no_comparison", "X4_outcome", "X8_duplicate", "X9_other", "insufficient_information"]


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    n = len(pairs)
    if not n:
        return None
    cats = sorted({c for p in pairs for c in p})
    po = sum(a == b for a, b in pairs) / n
    pa, pb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum((pa[c] / n) * (pb[c] / n) for c in cats)
    return None if pe == 1 else round((po - pe) / (1 - pe), 4)


def main() -> None:
    elig, data = Path(sys.argv[1]), Path(sys.argv[2])
    sources = json.loads((elig / "sources.json").read_text())
    recs = {r["rid"]: r for r in json.loads((data / "records_assessed.json").read_text())}
    dec: dict[str, dict[str, dict]] = {}
    for f in sorted(glob.glob(str(elig / "out" / "batch_*_*.json"))):
        rev = Path(f).stem.rsplit("_", 1)[1]
        try:
            arr = json.loads(Path(f).read_text())
        except json.JSONDecodeError as e:
            print("JSON invalido:", f, e)
            continue
        if isinstance(arr, dict):
            arr = arr.get("records") or arr.get("decisions") or []
        for d in arr:
            dec.setdefault(d["rid"], {})[rev] = d

    out, discordant, pairs = [], [], []
    missing = [rid for rid in sources if len(dec.get(rid, {})) < 2]
    for rid, src in sources.items():
        d = dec.get(rid, {})
        if len(d) < 2:
            continue
        a, b = d["A"], d["B"]
        pairs.append((a["decision"], b["decision"]))
        adj_f = elig / "adj" / f"{rid}.json"
        adj = json.loads(adj_f.read_text()) if adj_f.exists() else None
        how = "consenso"
        if a["decision"] == b["decision"]:
            final = a["decision"]
            if final == "exclude":
                rs = [x for x in (a.get("reason"), b.get("reason")) if x in HIER]
                reason = min(rs, key=HIER.index) if rs else "X9_other"
            elif final == "include":
                reason = "eligible"
            else:
                reason = "insufficient_information"
        elif adj:
            final, reason, how = adj["decision"], adj["reason"], "terceiro_revisor"
        else:
            final, reason, how = "pendente", None, "discordante"
            discordant.append(rid)
        basis_now = "fulltext" if any(x.get("basis") == "fulltext" for x in (a, b)) else \
            ("abstract" if any(x.get("basis") == "abstract" for x in (a, b)) else "title_only")
        if final == "include" and basis_now == "title_only":
            # elegivel pelo titulo, mas sem resumo nem texto integral: nao ha dado para extrair
            final, reason, how = "unclear", "insufficient_information", how + "+sem_resumo_nem_texto"
        chosen = adj if (adj and how.startswith("terceiro_revisor")) else a
        types = [x.get("study_type") for x in (a, b) if x.get("study_type")]
        study_type = (adj or {}).get("study_type") if how.startswith("terceiro_revisor") and (adj or {}).get("study_type") \
            else (types[0] if len(set(types)) == 1 else (a.get("study_type") if final != "exclude" else types[0] if types else None))
        qs = sorted({q for x in (a, b, adj or {}) for q in (x.get("questions") or [])}) if final in ("include", "unclear", "pendente") else []
        basis = "fulltext" if any(x.get("basis") == "fulltext" for x in (a, b)) else \
            ("abstract" if any(x.get("basis") == "abstract" for x in (a, b)) else "title_only")
        r = recs[rid]
        au = r.get("authors") or []
        out.append({
            "rid": rid, "pmid": r.get("pmid"), "doi": r.get("doi"), "year": r.get("year"), "journal": r.get("journal"),
            "first_author": (au[0].split(",")[0] if au else None), "title": r["title"],
            "quartile": r.get("journal_quartile"), "quartile_source": r.get("quartile_source"), "quality_gate_pass": r.get("quality_gate_pass"),
            "text_source": (src or {}).get("origin", "apenas_resumo"), "basis": basis,
            "A": {k: a.get(k) for k in ("decision", "reason", "study_type", "questions", "basis", "note")},
            "B": {k: b.get(k) for k in ("decision", "reason", "study_type", "questions", "basis", "note")},
            "adjudication": adj, "final_decision": final, "final_reason": reason, "decided_by": how,
            "study_type": study_type, "study_type_concordant": len(set(types)) == 1,
            "questions": qs,
            "n_participants": chosen.get("n_participants") or b.get("n_participants"),
            "reports_dgf": chosen.get("reports_dgf") if chosen.get("reports_dgf") is not None else b.get("reports_dgf"),
            "comparison": chosen.get("comparison"),
        })
    # reavaliacao por terceiro revisor com a descricao do estudo em revisao sistematica incluida (registros sem texto
    # integral cuja decisao anterior foi tomada so pelo resumo ou titulo): data/eligibility_secondary_review.json
    sec_f = data / "eligibility_secondary_review.json"
    if sec_f.exists():
        sec = {s["rid"]: s for s in json.loads(sec_f.read_text())}
        for o in out:
            s = sec.get(o["rid"])
            if not s:
                continue
            o["previous_final"] = {"decision": o["final_decision"], "reason": o["final_reason"], "decided_by": o["decided_by"]}
            o["secondary_review"] = {k: s.get(k) for k in ("source_review", "point_of_disagreement", "rationale", "stage")}
            o.update({"final_decision": s["decision"], "final_reason": s["reason"], "decided_by": s["decided_by"],
                      "basis": s["basis"], "study_type": s.get("study_type") or o["study_type"],
                      "questions": s.get("questions") if s["decision"] != "exclude" else [],
                      "n_participants": s.get("n_participants") or o["n_participants"],
                      "comparison": s.get("comparison") or o["comparison"],
                      "reports_dgf": s.get("reports_dgf") if s.get("reports_dgf") is not None else o["reports_dgf"]})
    (data / "eligibility.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    (elig / "discordant.json").write_text(json.dumps(discordant))
    binary = [("inc" if a == "include" else "nao", "inc" if b == "include" else "nao") for a, b in pairs]
    stats = {
        "n_candidates": len(sources), "n_assessed_by_both": len(pairs), "missing": missing,
        "agreement_raw_3cat": round(sum(a == b for a, b in pairs) / len(pairs), 4) if pairs else None,
        "kappa_3cat": kappa(pairs), "kappa_include_vs_not": kappa(binary),
        "pairs": {f"{a}|{b}": n for (a, b), n in Counter(pairs).most_common()},
        "final": dict(Counter(o["final_decision"] for o in out)),
        "decided_by": dict(Counter(o["decided_by"] for o in out)),
        "exclusion_reasons": dict(Counter(o["final_reason"] for o in out if o["final_decision"] == "exclude")),
        "included_by_basis": dict(Counter(o["basis"] for o in out if o["final_decision"] == "include")),
        "included_by_text_source": dict(Counter(o["text_source"] for o in out if o["final_decision"] == "include")),
        "included_by_type": dict(Counter(o["study_type"] for o in out if o["final_decision"] == "include")),
        "included_by_quartile": dict(Counter(o["quartile"] for o in out if o["final_decision"] == "include")),
        "n_discordant_pending": len(discordant),
    }
    (data / "eligibility_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1))
    print(json.dumps(stats, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
