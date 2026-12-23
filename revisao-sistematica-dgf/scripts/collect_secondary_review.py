"""Reune as decisoes de elegibilidade tomadas com a descricao do estudo em revisao sistematica incluida.

Dois conjuntos:
  1. readjudicacao (<readj>/adj_in, <readj>/adj): registros ja avaliados por dois revisores sem texto integral e com
     decisao anterior pelo resumo ou titulo; um terceiro revisor reavalia com a descricao da revisao de origem.
  2. nova avaliacao em duplicata (<readj2>/in, A, B, adj): relatos identificados por busca de citacoes cujo texto
     integral e resumo nao puderam ser obtidos; dois revisores independentes decidem pelo titulo + descricao da revisao
     de origem; terceiro revisor nas discordancias.
A transcricao da revisao de origem (texto literal) NAO e gravada aqui: so a decisao, a justificativa curta e a
indicacao da tabela de origem.

Uso: python collect_secondary_review.py <readj> <readj2> <data>
Saida: <data>/eligibility_secondary_review.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SOURCE = {
    "C004": "Sandal 2018, Tabela 2", "R1550": "Sandal 2018, Tabela 2", "R0679": "Sandal 2018, Tabela 2",
    "R0636": "Chang 2024, tabela de caracteristicas dos estudos incluidos",
    "C006": "Jahangir 2021, Tabela 1; Imran 2024, Tabelas 1-3 e avaliacao RoB 2",
}
KEEP = ("decision", "reason", "study_type", "questions", "basis", "n_participants", "comparison", "reports_dgf")


def load(p: Path) -> dict | None:
    return json.loads(p.read_text()) if p.exists() else None


def main() -> None:
    readj, readj2, data = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out = []
    for f in sorted((readj / "adj").glob("*.json")):
        rid = f.stem
        adj = json.loads(f.read_text())
        inp = json.loads((readj / "adj_in" / f"{rid}.json").read_text())
        out.append({"rid": rid, "stage": "readjudicacao_terceiro_revisor",
                    **{k: adj.get(k) for k in KEEP},
                    "decided_by": "terceiro_revisor_fonte_secundaria",
                    "previous": inp.get("previous_final_decision"),
                    "point_of_disagreement": adj.get("point_of_disagreement"), "rationale": adj.get("rationale"),
                    "source_review": SOURCE.get(rid, "Sandal 2018, Tabela 2")})
    for f in sorted((readj2 / "in").glob("*.json")):
        rid = f.stem
        inp = json.loads(f.read_text())
        a, b, adj = load(readj2 / "A" / f"{rid}.json"), load(readj2 / "B" / f"{rid}.json"), load(readj2 / "adj" / f"{rid}.json")
        if not (a and b):
            print("faltam decisoes de", rid)
            continue
        agree = a["decision"] == b["decision"] and (a["decision"] != "exclude" or a["reason"] == b["reason"])
        fin = a if agree else adj
        if not fin:
            print("discordancia sem terceiro revisor:", rid)
            continue
        rec = inp["record"]
        out.append({"rid": rid, "stage": "avaliacao_dupla_fonte_secundaria",
                    **{k: fin.get(k) for k in KEEP},
                    "decided_by": "consenso_A_B_fonte_secundaria" if agree else "terceiro_revisor_fonte_secundaria",
                    "A": {k: a.get(k) for k in ("decision", "reason", "study_type", "questions", "note")},
                    "B": {k: b.get(k) for k in ("decision", "reason", "study_type", "questions", "note")},
                    "adjudication": None if agree else {k: adj.get(k) for k in ("decision", "reason", "point_of_disagreement", "note")},
                    "rationale": (fin.get("note") or "")[:400],
                    "metadata": {"title": rec["title"], "authors": rec["authors"], "year": rec["year"], "journal": rec["journal"],
                                 "retrieval_note": rec.get("retrieval_note")},
                    "source_review": SOURCE.get(rid, "Sandal 2018, Tabela 2")})
    (data / "eligibility_secondary_review.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for o in out:
        print(o["rid"], o["stage"], "|", o["decision"], o["reason"], "|", o.get("study_type"), "|", o["decided_by"])


if __name__ == "__main__":
    main()
