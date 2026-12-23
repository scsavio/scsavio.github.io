"""Exporta a lista de relatos incluidos (caracteristicas e risco de vies) para CSV.

Uso: python export_tables.py <data> <saida.csv>
Separador ';' e UTF-8 com BOM para abrir direto no Excel em portugues.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

BASE = {"fulltext": "texto integral", "abstract_only": "somente resumo",
        "abstract_plus_secondary_review": "resumo ou titulo + descricao em revisao sistematica"}


def main() -> None:
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    rows = [s for s in json.loads((data / "included_studies.json").read_text()) if s.get("still_eligible") is not False]
    out.parent.mkdir(parents=True, exist_ok=True)
    cols = ["chave", "id", "primeiro_autor", "ano", "periodico", "quartil", "pais", "desenho", "n_analisado",
            "base_de_extracao", "questoes", "relata_dgf", "ferramenta_vies", "risco_de_vies", "verificado",
            "papel_no_estudo", "doi", "pmid"]
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter=";")
        w.writeheader()
        for s in sorted(rows, key=lambda s: (s.get("design_class") or "", str(s.get("year") or ""), s.get("key") or "")):
            w.writerow({
                "chave": s.get("key"), "id": s["rid"], "primeiro_autor": s.get("first_author"), "ano": s.get("year"),
                "periodico": s.get("journal"), "quartil": s.get("quartile"), "pais": s.get("country"),
                "desenho": s.get("design"), "n_analisado": s.get("n_analysed") or s.get("n_enrolled"),
                "base_de_extracao": BASE.get(s.get("text_basis"), s.get("text_basis")),
                "questoes": ", ".join(q.split("_")[0] for q in s.get("questions") or []),
                "relata_dgf": "sim" if s.get("reports_dgf") else "nao", "ferramenta_vies": s.get("rob_tool"),
                "risco_de_vies": s.get("rob_overall"), "verificado": "sim" if s.get("verified") else "nao",
                "papel_no_estudo": s.get("report_role"), "doi": s.get("doi"), "pmid": s.get("pmid"),
            })
    print(f"{len(rows)} relatos -> {out}")


if __name__ == "__main__":
    main()
