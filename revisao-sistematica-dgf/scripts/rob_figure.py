"""Figura de risco de vies: barras empilhadas por dominio, uma faixa por ferramenta.

Uso: python rob_figure.py <data> <figdir>
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

DOM = {
  "RoB 2": [("D1", "Processo de randomização"), ("D2", "Desvios da intervenção"), ("D3", "Dados de desfecho faltantes"),
            ("D4", "Mensuração do desfecho"), ("D5", "Relato seletivo"), ("overall", "Global")],
  "ROBINS-I V2": [("D1", "Confusão"), ("D2", "Seleção de participantes"), ("D3", "Classificação da intervenção"),
                  ("D4", "Desvios da intervenção"), ("D5", "Dados faltantes"), ("D6", "Mensuração do desfecho"),
                  ("overall", "Global")],
  "QUADAS-2": [("D1", "Seleção de pacientes"), ("D2", "Teste índice"), ("D3", "Padrão de referência"),
               ("D4", "Fluxo e tempo"), ("overall", "Global")],
  "AMSTAR-2": [("I2", "Protocolo a priori (2)"), ("I4", "Busca abrangente (4)"), ("I7", "Lista de excluídos (7)"),
               ("I9", "Risco de viés dos estudos (9)"), ("I11", "Métodos de agrupamento (11)"),
               ("I13", "Viés nos resultados (13)"), ("I15", "Viés de publicação (15)"), ("overall", "Global")],
}
# cada julgamento -> categoria de cor (normalizado em minusculas, sem acento)
CAT = {
  "baixo": 0, "low": 0, "sim": 0, "yes": 0, "alta": 0, "nao grave": 0, "no information": 4, "sem informacao": 4, "nao informado": 4,
  "algumas preocupacoes": 1, "some concerns": 1, "moderado": 1, "sim parcial": 1, "parcial": 1, "moderada": 1,
  "grave": 2, "alto": 2, "high": 2, "serious": 2, "nao": 2, "no": 2, "baixa": 2, "incerto": 2, "unclear": 2,
  "critico": 3, "critical": 3, "muito grave": 3, "criticamente baixa": 3, "very serious": 3,
}
ROT = ["Baixo risco / adequado", "Algumas preocupações / parcial", "Alto risco ou grave / inadequado",
       "Crítico / criticamente baixa", "Sem informação"]
COR = ["#1b7f4f", "#d9a62e", "#c0562c", "#7d2230", "#b9b9b9"]


def norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().strip()
    return s.rstrip(".")


def cat(j, strict: bool = False):
    """Categoria de cor de um julgamento. strict=True devolve None quando nao reconhece."""
    n = norm(j)
    if not n:
        return 4
    if n in CAT:
        return CAT[n]
    for k, v in CAT.items():          # julgamentos com qualificador, p.ex. "grave (confusao)"
        if n.startswith(k):
            return v
    return None if strict else 4


def main() -> None:
    data, figdir = Path(sys.argv[1]), Path(sys.argv[2])
    figdir.mkdir(parents=True, exist_ok=True)
    rob = json.loads((data / "rob_domains.json").read_text())
    inc = {s["rid"]: s for s in json.loads((data / "included_studies.json").read_text())}
    rob = [r for r in rob if r["rid"] in inc]

    rows = []   # (titulo da faixa, rotulo, contagens por categoria)
    for tool, doms in DOM.items():
        rs = [r for r in rob if r["tool"] == tool]
        if not rs:
            continue
        rows.append((f"{tool} — {len(rs)} relatos", None, None))
        for key, nome in doms:
            c = Counter()
            for r in rs:
                v = r.get("overall") if key == "overall" else (r.get("domains") or {}).get(key)
                c[cat(v)] += 1
            rows.append((None, nome, [c.get(i, 0) for i in range(5)]))

    h = 0.42 * sum(1 for t, _, _ in rows if True) + 1.9
    fig = plt.figure(figsize=(9.6, h), dpi=200)
    ax = fig.add_axes([0.30, 1.25 / h, 0.675, 1 - 2.05 / h])
    y = len(rows)
    yt, yl = [], []
    for titulo, nome, cts in rows:
        y -= 1
        if titulo:
            ax.text(-0.015, y, titulo, ha="right", va="center", fontsize=9.5, fontweight="bold",
                    transform=ax.get_yaxis_transform(), clip_on=False)
            continue
        tot = sum(cts) or 1
        x = 0.0
        for i, n in enumerate(cts):
            if not n:
                continue
            frac = n / tot
            ax.barh(y, frac, left=x, height=0.62, color=COR[i], edgecolor="white", linewidth=0.7)
            if frac > 0.07:
                ax.text(x + frac / 2, y, str(n), ha="center", va="center", fontsize=7.6,
                        color="white" if i != 1 and i != 4 else "#2b2b2b")
            x += frac
        yt.append(y)
        yl.append(nome)
    ax.set_yticks(yt)
    ax.set_yticklabels(yl, fontsize=8.6)
    ax.set_ylim(-0.6, len(rows) - 0.4)
    ax.set_xlim(0, 1)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
    ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=8.4)
    ax.tick_params(axis="y", length=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#999")
    ax.set_axisbelow(True)
    fig.legend(handles=[Patch(facecolor=COR[i], label=ROT[i]) for i in range(5)],
               loc="lower center", ncol=3, frameon=False, fontsize=8.2, bbox_to_anchor=(0.5, 0.012))
    fig.text(0.30, 1 - 0.42 / h, "Risco de viés por domínio, nos 173 relatos incluídos",
             fontsize=11.5, fontweight="bold", va="top")
    fig.text(0.30, 1 - 0.80 / h,
             "Julgado com a ferramenta própria de cada desenho. O número dentro da barra é a contagem de relatos.",
             fontsize=8.3, color="#555", va="top")
    for ext in ("png", "pdf"):
        fig.savefig(figdir / f"risco_de_vies.{ext}", bbox_inches=None, facecolor="white")
    print("risco_de_vies.png/pdf |", sum(1 for _, n, _ in rows if n), "linhas")
    desconhecidos = Counter()
    for r in rob:
        for v in list((r.get("domains") or {}).values()) + [r.get("overall")]:
            if norm(v) and cat(v, strict=True) is None:
                desconhecidos[norm(v)] += 1
    if desconhecidos:
        print("AVISO, julgamentos nao mapeados:", dict(desconhecidos))


if __name__ == "__main__":
    main()
