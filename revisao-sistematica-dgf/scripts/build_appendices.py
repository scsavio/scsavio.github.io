"""Gera os apendices do manuscrito a partir dos dados (nada e digitado a mao).

Saida (<out>/sections/):
  10a-apendice-caracteristicas.qmd   tabela longa de caracteristicas dos relatos incluidos
  10b-apendice-risco-de-vies.qmd     julgamentos por dominio
  10c-apendice-proveniencia.qmd      relatos sem texto integral, de fonte secundaria e sem verificacao
  10d-apendice-excluidos.qmd         relatos excluidos na elegibilidade e aguardando classificacao
  10e-apendice-metanalise.qmd        dados que entraram em cada metanalise, com a origem de cada contagem

Uso: python build_appendices.py <data> <out>
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

BASE = {"fulltext": "texto integral", "abstract_only": "somente resumo",
        "abstract_plus_secondary_review": "resumo ou título + revisão de origem"}
ELIG = {"X2_intervention": "intervenção fora do escopo", "X5_publication_type": "tipo de publicação",
        "X3_no_comparison": "sem grupo de comparação", "X4_outcome": "sem desfecho de interesse",
        "X1_population": "população", "X7_donor": "intervenção no doador", "X8_duplicate": "duplicata",
        "X6_timing": "momento fora do perioperatório"}
DOM = {
  "RoB 2": [("D1", "Randomização"), ("D2", "Desvios da intervenção"), ("D3", "Dados faltantes"),
            ("D4", "Mensuração do desfecho"), ("D5", "Relato seletivo")],
  "ROBINS-I V2": [("D1", "Confusão"), ("D2", "Seleção"), ("D3", "Classificação da intervenção"),
                  ("D4", "Desvios da intervenção"), ("D5", "Dados faltantes"), ("D6", "Mensuração do desfecho")],
  "QUADAS-2": [("D1", "Seleção"), ("D2", "Teste índice"), ("D3", "Padrão de referência"), ("D4", "Fluxo e tempo")],
  "AMSTAR-2": [("I2", "Protocolo (2)"), ("I4", "Busca (4)"), ("I7", "Lista de excluídos (7)"),
               ("I9", "Risco de viés (9)"), ("I11", "Agrupamento (11)"), ("I13", "Viés nos resultados (13)"),
               ("I15", "Viés de publicação (15)")],
}


def esc(s) -> str:
    return str(s if s is not None else "—").replace("|", "\\|").replace("\n", " ").strip() or "—"


def cut(s, n: int) -> str:
    s = esc(s)
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def main() -> None:
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    sec = out / "sections"
    sec.mkdir(parents=True, exist_ok=True)
    inc = [s for s in json.loads((data / "included_studies.json").read_text()) if s.get("still_eligible") is not False]
    keys = json.loads((data / "citation_keys.json").read_text())
    elig = json.loads((data / "eligibility.json").read_text())
    csf = data / "eligibility_citation_search.json"
    elig += json.loads(csf.read_text()) if csf.exists() else []
    recs = {r["rid"]: r for r in json.loads((data / "records_assessed.json").read_text())}
    for r in json.loads((data / "records_citation_search.json").read_text()):
        recs[r["rid"]] = r
    meta = json.loads((data / "meta_results.json").read_text())
    mi = json.loads((data / "meta_input.json").read_text())

    order = {"SR": 0, "RCT": 1, "NRSI": 2, "ACC": 3}
    inc.sort(key=lambda s: (order.get(s["design_class"], 9), -(s.get("year") or 0), s.get("key") or ""))

    # ---- 10a caracteristicas
    L = ["## Apêndice A. Características dos relatos incluídos", "",
         f"Os {len(inc)} relatos incluídos, agrupados por desenho. A coluna *Base* indica de onde os dados foram "
         "extraídos; *Viés* traz o julgamento global da ferramenta correspondente.", "",
         "| Relato | Ano | Desenho | n | População | Doador | Base | Viés | Perguntas |", "|---|---|---|---|---|---|---|---|---|"]
    for s in inc:
        L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            esc(s.get("first_author")), esc(s.get("year")), cut(s.get("design"), 28),
            esc(s.get("n_analysed") or s.get("n_enrolled")), cut(s.get("population"), 14), cut(s.get("donor_type"), 30),
            BASE.get(s.get("text_basis"), "—"), cut(s.get("rob_overall"), 22),
            ", ".join(q.split("_")[0] for q in s.get("questions") or []) or "—"))
    (sec / "10a-apendice-caracteristicas.qmd").write_text("\n".join(L) + "\n")

    # ---- 10b risco de vies
    L = ["## Apêndice B. Risco de viés por domínio", ""]
    bytool = defaultdict(list)
    for s in inc:
        bytool[s["rob_tool"]].append(s)
    for tool, doms in DOM.items():
        rows = bytool.get(tool) or []
        if not rows:
            continue
        L += [f"### {tool} ({len(rows)} relatos)", "",
              "| Relato | " + " | ".join(n for _, n in doms) + " | Global |",
              "|---" * (len(doms) + 2) + "|"]
        for s in rows:
            d = s.get("rob_domains") or {}
            L.append("| " + esc(s.get("first_author")) + " " + esc(s.get("year")) + " | "
                     + " | ".join(cut(d.get(k), 18) for k, _ in doms) + " | " + cut(s.get("rob_overall"), 20) + " |")
        L.append("")
        c = Counter(s["rob_overall"] for s in rows)
        L += ["Distribuição global: " + "; ".join(f"{k} — {v}" for k, v in c.most_common()) + ".", ""]
    (sec / "10b-apendice-risco-de-vies.qmd").write_text("\n".join(L) + "\n")

    # ---- 10c proveniencia
    nosec = [s for s in inc if s.get("secondary_source")]
    noabs = [s for s in inc if s.get("text_basis") == "abstract_only"]
    nover = [s for s in inc if not s.get("verified")]
    L = ["## Apêndice C. Proveniência dos dados", "",
         "Esta revisão usou dados de três procedências diferentes, e a distinção importa para julgar cada resultado.", "",
         f"**Texto integral** — {sum(1 for s in inc if s['text_basis'] == 'fulltext')} relatos.", "",
         f"**Somente o resumo** — {len(noabs)} relatos. O artigo completo não pôde ser obtido no ambiente de execução; "
         "a extração e o risco de viés vieram do resumo, o que subestima detalhes de método e tende a piorar o "
         "julgamento de viés por falta de informação.", "",
         f"**Fonte secundária** — {len(nosec)} relatos, listados abaixo. Nem o artigo nem o resumo foram localizados; "
         "a elegibilidade e os dados vieram da descrição do estudo em uma revisão sistemática incluída. Esses dados "
         "não foram conferidos contra o relato original e saem nas análises de sensibilidade.", ""]
    if nosec:
        L += ["| Relato | Ano | Revisão de origem | Perguntas |", "|---|---|---|---|"]
        for s in nosec:
            L.append(f"| {esc(s.get('first_author'))} | {esc(s.get('year'))} | {cut(s.get('secondary_source'), 60)} | "
                     + (", ".join(q.split("_")[0] for q in s.get("questions") or []) or "—") + " |")
        L.append("")
    if nover:
        L += [f"**Sem verificação independente da extração** — {len(nover)} relato(s).", ""]
        for s in nover:
            L.append(f"- {esc(s.get('first_author'))} {esc(s.get('year'))}: {cut(s.get('verification_note'), 400)}")
        L.append("")
    (sec / "10c-apendice-proveniencia.qmd").write_text("\n".join(L) + "\n")

    # ---- 10d excluidos e aguardando
    exc = [e for e in elig if e["final_decision"] == "exclude"]
    unc = [e for e in elig if e["final_decision"] == "unclear"]
    L = ["## Apêndice D. Relatos excluídos na elegibilidade e aguardando classificação", "",
         f"**Excluídos ({len(exc)}).** Motivo e relato, pela ordem do motivo.", "",
         "| Relato | Ano | Motivo |", "|---|---|---|"]
    for e in sorted(exc, key=lambda e: (e["final_reason"], str(e.get("year")))):
        r = recs.get(e["rid"], {})
        a = (r.get("authors") or ["—"])[0].split(",")[0]
        L.append(f"| {esc(a)} | {esc(r.get('year'))} | {ELIG.get(e['final_reason'], e['final_reason'])} |")
    L += ["", f"**Aguardando classificação ({len(unc)}).** Nestes relatos não foi possível decidir com o material "
          "disponível, quase sempre por ausência de texto integral e de detalhe suficiente no resumo. Eles não entram "
          "em nenhuma síntese; se fossem recuperados, poderiam alterar os resultados.", "",
          "| Relato | Ano | Periódico |", "|---|---|---|"]
    for e in sorted(unc, key=lambda e: str(e.get("year"))):
        r = recs.get(e["rid"], {})
        a = (r.get("authors") or ["—"])[0].split(",")[0]
        L.append(f"| {esc(a)} | {esc(r.get('year'))} | {cut(r.get('journal'), 48)} |")
    (sec / "10d-apendice-excluidos.qmd").write_text("\n".join(L) + "\n")

    # ---- 10e dados das metanalises
    L = ["## Apêndice E. Dados que entraram nas metanálises", "",
         "Cada contagem abaixo traz a origem exata. A coluna *Observação* registra reconstruções de contagem a partir "
         "de percentuais, somas de braços e dados de fonte secundária.", ""]
    for cid, spec in mi.items():
        if cid.startswith("_"):
            continue
        res = meta.get(cid, {})
        p = res.get("primary") or {}
        L += [f"### {spec['title']}", "",
              f"Desfecho: {spec['outcome']}. {spec.get('note', '')}", "",
              "| Estudo | {} | {} | Viés | Observação |".format(spec["arm1"], spec["arm2"]), "|---|---|---|---|---|"]
        for s in spec["studies"]:
            L.append("| {} | {}/{} | {}/{} | {} | {} |".format(
                esc(s["label"]), s["e1"], s["n1"], s["e2"], s["n2"], esc(s.get("rob")),
                cut((("Fonte secundária: " + s["source"] + ". ") if s.get("source") else "") + (s.get("note") or ""), 180)))
        if p:
            L += ["", "Estimativa agrupada: RR {:.2f} (IC 95% {:.2f} a {:.2f}), {}, I² = {:.0f}%, τ² = {:.3f}.".format(
                p["est"], p["ci_low"], p["ci_high"], p["method"], res["I2"], res["tau2_reml"])]
        for sid, sv in (res.get("sensitivity") or {}).items():
            pp = sv.get("primary") or sv.get("single_study") or {}
            if pp:
                L.append("- Sensibilidade — {}: k = {}, RR {:.2f} (IC 95% {:.2f} a {:.2f}).".format(
                    sv["label"], sv["k"], pp["est"], pp["ci_low"], pp["ci_high"]))
        L.append("")
    (sec / "10e-apendice-metanalise.qmd").write_text("\n".join(L) + "\n")

    for f in sorted(sec.glob("10*.qmd")):
        print(f.name, f.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
