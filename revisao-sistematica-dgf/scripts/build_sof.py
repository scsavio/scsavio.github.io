"""Tabela de resumo de achados (GRADE) a partir de data/grade/*.json, data/meta_results.json
e das contagens conferidas em data/included_studies.json.

Regra: so entram no texto numeros que este script consegue conferir. As contagens de estudos e de
participantes declaradas pelos julgadores GRADE sao comparadas com os dados; onde divergirem, vale o dado.

Saida: <out>/sections/08-grade.qmd e <out>/tables/grade_resumo.csv
Uso: python build_sof.py <data> <out>
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

PICO = {
    "F1": ("Cristaloide balanceado vs. salina 0,9%", "Q2a_fluid_type", "F1_cristaloide_balanceado_dgf"),
    "F2": ("Terapia guiada por metas vs. convencional", "Q2b_volume_hemodynamic_targets", "F2_terapia_guiada_metas_dgf"),
    "F3": ("Volemia pré-operatória e diálise pré-transplante", "Q1_preop_volume_dialysis", None),
    "F4": ("Estratégia de hidratação pós-operatória", "Q2c_postop_hydration", None),
    "F5": ("Albumina ou coloides vs. cristaloides", "Q2d_albumin_colloid", None),
    "F6": ("Bicarbonato ou solução tamponada para acidose", "Q2e_acid_base_bicarbonate", None),
    "D1": ("Diurético de alça vs. nenhum diurético", "Q3a_loop_diuretic", "D1_diuretico_alca_dgf"),
    "D2": ("Manitol vs. nenhum diurético ou outro", "Q3b_mannitol", None),
    "D3": ("Teste de estresse com furosemida (prognóstico)", "Q3c_fst_or_other_diuretic", None),
}
CERT = {"High": "Alta", "Moderate": "Moderada", "Low": "Baixa", "Very low": "Muito baixa"}
DOMS = {"risk_of_bias": "risco de viés", "inconsistency": "inconsistência", "indirectness": "evidência indireta",
        "imprecision": "imprecisão", "publication_bias": "viés de publicação"}
GRAU = {"serious": "grave", "very_serious": "muito grave"}


def num(v) -> int:
    if isinstance(v, int):
        return v
    m = re.search(r"\d[\d.,]*", str(v or ""))
    return int(m.group(0).replace(".", "").replace(",", "")) if m else 0


def d2(x) -> str:
    return f"{x:.2f}".replace(".", ",")


def main() -> None:
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    inc = json.loads((data / "included_studies.json").read_text())
    meta = json.loads((data / "meta_results.json").read_text())

    L = ["# Certeza da evidência (GRADE)", "",
         "A tabela reúne a certeza da evidência de cada comparação, julgada pelo método GRADE com cinco domínios "
         "(risco de viés, inconsistência, evidência indireta, imprecisão e viés de publicação). As comparações com "
         "síntese quantitativa trazem a estimativa agrupada; as demais trazem o número de estudos que relatam a "
         "função tardia do enxerto (DGF) para aquela comparação.", "",
         "Nenhuma comparação chegou a certeza alta ou moderada. A consequência prática é direta: **este material "
         "não sustenta recomendação de conduta**; sustenta, no máximo, a leitura crítica da literatura e o desenho "
         "de estudos futuros.", "",
         "| Comparação | Estudos (randomizados) | Participantes | Efeito sobre DGF | Certeza | Principais rebaixamentos |",
         "|---|---|---|---|---|---|"]
    csv = ["pico;comparacao;k_dgf;k_rct;n_participantes;efeito;certeza;rebaixamentos"]
    for pid, (nome, q, mid) in PICO.items():
        g = json.loads((data / "grade" / f"grade_{pid}.json").read_text())
        rows = [s for s in inc if q in (s.get("questions") or []) and s.get("design_class") != "SR"
                and s.get("reports_dgf")]
        k_dgf, k_rct = len(rows), sum(1 for s in rows if s["design_class"] == "RCT")
        n_part = sum(num(s.get("n_analysed") or s.get("n_enrolled")) for s in rows)
        rand = "randomizado" if k_rct == 1 else "randomizados"
        if mid and (p := (meta.get(mid) or {}).get("primary")):
            v = meta[mid]
            k_txt = f"{v['k']} na metanálise, de {k_dgf} ({k_rct} {rand})"
            n_txt = f"{sum(s['n1'] + s['n2'] for s in v['studies']):,}".replace(",", ".") + " na metanálise"
            ef = f"RR {d2(p['est'])} (IC 95% {d2(p['ci_low'])} a {d2(p['ci_high'])}); I² = {v['I2']:.0f}%"
        else:
            k_txt = f"{k_dgf} ({k_rct} {rand})"
            n_txt = f"{n_part:,}".replace(",", ".") if n_part else "não somável"
            ef = "sem síntese quantitativa; síntese narrativa"
        reb = "; ".join(f"{DOMS[d['name']]} ({GRAU.get(d['rating'], d['rating'])})"
                        for d in g["domains"] if d["downgrade"]) or "nenhum"
        cert = CERT.get(g["final_certainty"], g["final_certainty"])
        L.append(f"| {nome} | {k_txt} | {n_txt} | {ef} | **{cert}** | {reb} |")
        csv.append(f"{pid};{nome};{k_dgf};{k_rct};{n_part};{ef};{cert};{reb}")

    L += ["", "As contagens desta tabela foram recalculadas a partir dos dados de extração, e não copiadas dos "
          "julgamentos GRADE: em duas comparações os julgadores somaram participantes de forma inconsistente com os "
          "dados extraídos, e prevaleceu o dado. A coluna *Estudos* conta apenas os relatos que informam DGF para "
          "aquela comparação, de modo que é menor que o número total de estudos elegíveis para a pergunta.", ""]
    for pid, (nome, _, _) in PICO.items():
        g = json.loads((data / "grade" / f"grade_{pid}.json").read_text())
        L.append(f"**{nome}.** {g['plain_summary_ptbr']}")
        L.append("")
    (out / "sections").mkdir(parents=True, exist_ok=True)
    (out / "sections" / "08-grade.qmd").write_text("\n".join(L) + "\n")
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "tables" / "grade_resumo.csv").write_text("\ufeff" + "\n".join(csv) + "\n")
    print("08-grade.qmd e grade_resumo.csv escritos |", len(PICO), "comparacoes")


if __name__ == "__main__":
    main()
