"""Fluxograma PRISMA 2020 (revisoes novas com bases de dados, registros e outros metodos), em PT-BR.

Todos os numeros sao lidos dos arquivos de dados; nada e digitado a mao.
Entrada (<data>): search_strategy.json, screening_title_abstract_stats.json, eligibility.json,
                  eligibility_citation_search.json, citation_search_log.json, included_studies.json, study_groups.json
Saida  (<figdir>): prisma_2020.png (300 dpi) e prisma_2020.pdf; <data>/prisma_counts.json
Uso: python prisma_flow.py <data> <figdir>
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

FONT = "Inter"
INK = "#1d2733"
MUTED = "#55606e"
HEAD = "#1f4e5f"
STAGE = "#dfe8ec"
EXCL = "#f4f6f8"
EDGE = "#8a96a3"

SCREEN_REASONS = {"E2_intervention": "intervenção fora do escopo", "E4_design": "desenho ou tipo de publicação",
                  "E1_population": "população", "E6_donor": "intervenção no doador", "E5_timing": "momento fora do perioperatório",
                  "E3_outcome": "desfecho"}
ELIG_REASONS = {"X2_intervention": "intervenção fora do escopo", "X5_publication_type": "tipo de publicação",
                "X3_no_comparison": "sem grupo de comparação", "X4_outcome": "sem desfecho de interesse",
                "X1_population": "população", "X7_donor": "intervenção no doador", "X8_duplicate": "duplicata",
                "X6_timing": "momento fora do perioperatório", "X9_other": "outros motivos"}


def br(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def counts(data: Path) -> dict:
    ss = json.loads((data / "search_strategy.json").read_text())
    sc = json.loads((data / "screening_title_abstract_stats.json").read_text())
    el = json.loads((data / "eligibility.json").read_text())
    cs_log = json.loads((data / "citation_search_log.json").read_text())
    groups = json.loads((data / "study_groups.json").read_text())
    inc = json.loads((data / "included_studies.json").read_text())
    dbs = {k.split(" (")[0]: v["hits"] for k, v in ss["databases"].items()}
    basis0 = Counter(e["basis"] for e in el)
    # relatos reavaliados com a descricao do estudo em revisao sistematica incluida contam pela base original
    basis = Counter()
    for k, v in basis0.items():
        basis[k.split("+")[0]] += v
    n_sec_db = sum(v for k, v in basis0.items() if "+secondary_review" in k)
    fin = Counter(e["final_decision"] for e in el)
    xr = Counter(e["final_reason"] for e in el if e["final_decision"] == "exclude")
    dup = [d["rid"] for d in groups.get("duplicate_records") or []]
    db_inc_rids = {e["rid"] for e in el if e["final_decision"] == "include"}
    late_excl = [s for s in inc if s["still_eligible"] is False]
    late = Counter()
    for s in late_excl:
        late["X9_other"] += 1
    for _ in dup:
        late["X8_duplicate"] += 1
    kept = [s for s in inc if s["still_eligible"] is not False]
    kept_db = [s for s in kept if s["rid"] in db_inc_rids]
    kept_cs = [s for s in kept if s["rid"] not in db_inc_rids]
    studies = {s["study_id"] for s in kept}
    by_design = Counter()
    for sid in studies:
        prim = next(s for s in kept if s["study_id"] == sid and s["report_role"] == "principal") if any(
            s["study_id"] == sid and s["report_role"] == "principal" for s in kept) else next(s for s in kept if s["study_id"] == sid)
        by_design[prim["design_class"]] += 1
    c = {
        "databases": dbs, "identified_db": ss["identified_total"], "registers": 0,
        "duplicates": ss["duplicates_removed"], "screened": sc["n_screened"], "screen_excluded": sc["status"]["excluido"],
        "screen_reasons": sc["exclusion_reasons_consensus_or_adjudicated"],
        "sought": len(el), "not_retrieved_fulltext": basis["abstract"] + basis["title_only"],
        "assessed_abstract": basis["abstract"], "assessed_title_only": basis["title_only"], "assessed_fulltext": basis["fulltext"],
        "assessed_with_secondary_description_db": n_sec_db,
        "elig_excluded": fin["exclude"], "elig_reasons": dict(xr), "awaiting": fin["unclear"],
        "late_excluded": sum(late.values()), "late_reasons": dict(late), "late_detail": [s["rid"] for s in late_excl] + dup,
        "cs_identified": cs_log["identified"], "cs_sought": cs_log["sought"], "cs_not_retrieved": len(cs_log["not_retrieved"]),
        "cs_assessed": cs_log["assessed"], "cs_excluded": len(cs_log["excluded"]),
        "cs_assessed_own_text": cs_log.get("assessed_with_own_text", cs_log["assessed"]),
        "cs_assessed_secondary": cs_log.get("assessed_by_secondary_description", 0),
        "n_sr_included": sum(1 for s in inc if s["still_eligible"] is not False and s.get("design_class") == "SR"),
        "cs_reasons": dict(Counter(x["reason"] for x in cs_log["excluded"])),
        "reports_included": len(kept), "reports_db": len(kept_db), "reports_cs": len(kept_cs),
        "unverified": sum(1 for s in kept if not s.get("verified")),
        "studies_included": len(studies), "studies_by_design": dict(by_design),
    }
    assert c["identified_db"] == sum(dbs.values()), "soma das bases difere do total identificado"
    assert c["screened"] == c["identified_db"] - c["duplicates"], "triados != identificados - duplicatas"
    assert c["sought"] == c["screened"] - c["screen_excluded"], "buscados != triados - excluidos"
    assert c["sought"] == c["assessed_fulltext"] + c["assessed_abstract"] + c["assessed_title_only"]
    assert fin["include"] - c["late_excluded"] == c["reports_db"], (fin["include"], c["late_excluded"], c["reports_db"])
    assert c["cs_sought"] - c["cs_not_retrieved"] + c["cs_assessed_secondary"] == c["cs_assessed"]
    assert c["cs_assessed_own_text"] + c["cs_assessed_secondary"] == c["cs_assessed"]
    assert c["cs_assessed"] - c["cs_excluded"] == c["reports_cs"], (c["cs_assessed"], c["cs_excluded"], c["reports_cs"])
    return c


class Canvas:
    def __init__(self, w: float, h: float):
        self.fig = plt.figure(figsize=(w, h))
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, w)
        self.ax.set_ylim(0, h)
        self.ax.axis("off")
        self.h = h
        self.texts = []

    def check_overflow(self) -> list[str]:
        self.fig.canvas.draw()
        r = self.fig.canvas.get_renderer()
        bad = []
        for t, xmax in self.texts:
            bb = t.get_window_extent(r)
            x1 = self.ax.transData.inverted().transform((bb.x1, bb.y1))[0]
            if x1 > xmax:
                bad.append(f"{t.get_text()!r} excede em {x1 - xmax:.2f} in")
        return bad

    def box(self, x, ytop, w, lines, fill="white", edge=EDGE, size=7.2, pad=0.07, bold_first=True, color=INK, lw=0.8, minh=0.0):
        lh = size * 1.32 / 72
        hgt = max(minh, len(lines) * lh + 2 * pad)
        self.ax.add_patch(FancyBboxPatch((x, ytop - hgt), w, hgt, boxstyle="round,pad=0,rounding_size=0.04",
                                         fc=fill, ec=edge, lw=lw))
        for i, ln in enumerate(lines):
            weight = "semibold" if (i == 0 and bold_first) else "normal"
            indent = 0.12 if ln.startswith("  ") else 0.0
            t = self.ax.text(x + pad + 0.02 + indent, ytop - pad - (i + 0.78) * lh, ln.strip(), fontsize=size, family=FONT,
                             weight=weight, color=color if (i == 0 or not ln.startswith("  ")) else MUTED, va="baseline")
            self.texts.append((t, x + w - 0.04))
        return (x, ytop - hgt, w, hgt)

    def header(self, x, ytop, w, text, hgt=0.34):
        self.ax.add_patch(FancyBboxPatch((x, ytop - hgt), w, hgt, boxstyle="round,pad=0,rounding_size=0.05", fc=HEAD, ec=HEAD))
        self.ax.text(x + w / 2, ytop - hgt / 2, text, fontsize=8.2, family=FONT, weight="semibold", color="white", ha="center", va="center")

    def stage(self, x, ytop, ybot, text, w=0.3):
        self.ax.add_patch(FancyBboxPatch((x, ybot), w, ytop - ybot, boxstyle="round,pad=0,rounding_size=0.08", fc=STAGE, ec="none"))
        self.ax.text(x + w / 2, (ytop + ybot) / 2, text, rotation=90, fontsize=8.2, family=FONT, weight="semibold", color=HEAD,
                     ha="center", va="center")

    def arrow(self, p0, p1):
        self.ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-|>", mutation_scale=9, lw=0.9, color=MUTED, shrinkA=0, shrinkB=0.5))

    def note(self, x, y, text, size=6.3):
        self.ax.text(x, y, text, fontsize=size, family=FONT, color=MUTED, va="top", linespacing=1.35)


def reasons_lines(d: dict, names: dict) -> list[str]:
    return [f"  {names.get(k, k)} (n = {br(v)})" for k, v in sorted(d.items(), key=lambda t: -t[1])]


def draw(c: dict, out: Path, meta_n: int | None = None) -> None:
    W, H = 8.7, 11.0
    cv = Canvas(W, H)
    xs, xL, wL, xLe, wLe = 0.08, 0.5, 2.3, 2.98, 2.5
    xR, wR, xRe, wRe = 5.7, 1.45, 7.3, 1.32
    top = H - 0.12
    cv.header(xL, top, xLe + wLe - xL, "Identificação de estudos via bases de dados e registros")
    cv.header(xR, top, xRe + wRe - xR, "Identificação via outros métodos")
    y = top - 0.5
    d = c["databases"]
    b1 = cv.box(xL, y, wL, [f"Registros identificados (n = {br(c['identified_db'])})", f"  PubMed (n = {br(d['PubMed'])})",
                            f"  Europe PMC (n = {br(d['Europe PMC'])})", f"  OpenAlex (n = {br(d['OpenAlex'])})",
                            f"  Registros de ensaios (n = {c['registers']})ᵃ"])
    e1 = cv.box(xLe, y, wLe, ["Removidos antes da triagem", f"  Duplicatas (n = {br(c['duplicates'])})",
                              "  Marcados por automação (n = 0)", "  Outros motivos (n = 0)"], fill=EXCL)
    r1 = cv.box(xR, y, wR, ["Busca por citações", f"  (n = {c['cs_identified']})", "  estudos incluídos em", f"  {c['n_sr_included']} revisões sistemáticas"])
    y_id_bot = min(b1[1], e1[1], r1[1])
    cv.arrow((xL + wL, b1[1] + b1[3] / 2), (xLe, b1[1] + b1[3] / 2))
    y2 = y_id_bot - 0.42
    b2 = cv.box(xL, y2, wL, ["Registros triados", "  título e resumo, em duplicata", f"  (n = {br(c['screened'])})"])
    e2 = cv.box(xLe, y2 + 0.05, wLe, [f"Registros excluídos (n = {br(c['screen_excluded'])})"] + reasons_lines(c["screen_reasons"], SCREEN_REASONS),
                fill=EXCL)
    cv.arrow((xL + wL / 2, b1[1]), (xL + wL / 2, b2[1] + b2[3]))
    cv.arrow((xL + wL, b2[1] + b2[3] / 2), (xLe, b2[1] + b2[3] / 2))
    y3 = min(b2[1], e2[1]) - 0.32
    b3 = cv.box(xL, y3, wL, ["Relatos buscados para recuperação", f"  (n = {br(c['sought'])})"])
    e3 = cv.box(xLe, y3 + 0.06, wLe, [f"Sem texto integral (n = {br(c['not_retrieved_fulltext'])})ᵇ",
                                      f"  avaliados pelo resumo (n = {br(c['assessed_abstract'])})",
                                      f"  apenas título disponível (n = {br(c['assessed_title_only'])})"], fill=EXCL)
    cv.arrow((xL + wL / 2, b2[1]), (xL + wL / 2, b3[1] + b3[3]))
    cv.arrow((xL + wL, b3[1] + b3[3] / 2), (xLe, b3[1] + b3[3] / 2))
    r2 = cv.box(xR, y3, wR, ["Relatos buscados", f"  (n = {c['cs_sought']})"])
    re2 = cv.box(xRe, y3, wRe, ["Não recuperados", f"  (n = {c['cs_not_retrieved']})ᶜ", "  avaliados pela", "  revisão de origem", f"  (n = {c['cs_assessed_secondary']})"], fill=EXCL)
    cv.arrow((xR + wR / 2, r1[1]), (xR + wR / 2, r2[1] + r2[3]))
    cv.arrow((xR + wR, r2[1] + r2[3] / 2), (xRe, r2[1] + r2[3] / 2))
    y4 = min(b3[1], e3[1], r2[1], re2[1]) - 0.32
    b4 = cv.box(xL, y4, wL, ["Relatos avaliados para elegibilidade", f"  (n = {br(c['sought'])}), em duplicata",
                             f"  texto integral (n = {br(c['assessed_fulltext'])})", f"  resumo (n = {br(c['assessed_abstract'])})",
                             f"  apenas título (n = {br(c['assessed_title_only'])})"])
    late = c["late_excluded"]
    merged = Counter(c["elig_reasons"]) + Counter(c["late_reasons"])
    xl_lines = [f"Relatos excluídos (n = {br(c['elig_excluded'] + late)})ᵈ"] + reasons_lines(dict(merged), ELIG_REASONS)
    e4 = cv.box(xLe, y4 + 0.1, wLe, xl_lines, fill=EXCL)
    e4b = cv.box(xLe, e4[1] - 0.12, wLe, [f"Aguardando classificação (n = {br(c['awaiting'])})", "  informação insuficiente para decidir"],
                 fill=EXCL)
    cv.arrow((xL + wL / 2, b3[1]), (xL + wL / 2, b4[1] + b4[3]))
    cv.arrow((xL + wL, b4[1] + b4[3] / 2), (xLe, b4[1] + b4[3] / 2))
    r3 = cv.box(xR, y4, wR, ["Relatos avaliados", f"  (n = {c['cs_assessed']}), em duplicata", f"  com texto (n = {c['cs_assessed_own_text']})",
                             f"  pela revisão (n = {c['cs_assessed_secondary']})"])
    short_r = {"X7_donor": "doador", "X2_intervention": "fora do escopo", "X5_publication_type": "série de casos"}
    re3 = cv.box(xRe, y4, wRe, [f"Excluídos (n = {c['cs_excluded']})"] + [f"  {short_r.get(k, k)} (n = {v})" for k, v in c["cs_reasons"].items()],
                 fill=EXCL)
    cv.arrow((xR + wR / 2, r2[1]), (xR + wR / 2, r3[1] + r3[3]))
    cv.arrow((xR + wR, r3[1] + r3[3] / 2), (xRe, r3[1] + r3[3] / 2))
    y_scr_bot = min(b4[1], e4b[1], r3[1], re3[1])
    y5 = y_scr_bot - 0.42
    sd = c["studies_by_design"]
    lines5 = [f"Estudos incluídos na revisão (n = {br(c['studies_included'])})",
              f"Relatos de estudos incluídos (n = {br(c['reports_included'])})",
              f"  ensaios randomizados ou quase-randomizados (n = {sd.get('RCT', 0)})",
              f"  estudos não randomizados (n = {sd.get('NRSI', 0)})",
              f"  revisões sistemáticas (n = {sd.get('SR', 0)})",
              f"  estudos de acurácia prognóstica (n = {sd.get('ACC', 0)})"]
    if meta_n is not None:
        lines5.append(f"Estudos em ao menos uma metanálise exploratória (n = {meta_n})")
    wI = xLe + wLe - xL
    b5 = cv.box(xL, y5, wI, lines5, fill="#eaf2f4", edge=HEAD, lw=1.0)
    cv.arrow((xL + wL / 2, b4[1]), (xL + wL / 2, b5[1] + b5[3]))
    ym = b5[1] + b5[3] * 0.5
    cv.ax.plot([xR + wR / 2, xR + wR / 2], [r3[1], ym], color=MUTED, lw=0.9)
    cv.arrow((xR + wR / 2, ym), (xL + wI, ym))
    cv.stage(xs, top - 0.5, y_id_bot, "Identificação")
    cv.stage(xs, y_id_bot - 0.2, y_scr_bot, "Triagem")
    cv.stage(xs, y_scr_bot - 0.2, b5[1], "Incluídos")
    notes = ("ᵃ ClinicalTrials.gov e ICTRP não puderam ser consultados (acesso bloqueado no ambiente de execução); Scopus e Embase não foram\n"
             "   consultados (sem chave de API).\n"
             "ᵇ Desvio do PRISMA: relatos sem texto integral acessível foram avaliados pelo título e resumo, em vez de excluídos; os incluídos\n"
             "   nessa condição foram extraídos do resumo, sem acesso ao artigo completo.\n"
             f"   Em {c['assessed_with_secondary_description_db']} deles, um terceiro revisor usou também a descrição do estudo em revisão sistemática, que complementou a extração.\n"
             "ᶜ Sem resumo nem texto integral localizáveis; a elegibilidade foi avaliada em duplicata pelo título e pela descrição do estudo na\n"
             "   revisão de origem (Sandal 2018, Tabela 2; Jahangir 2021 e Imran 2024), e os dados desses relatos são de fonte secundária.\n"
             f"ᵈ Inclui {late} registro duplicado identificado na extração.\n"
             "Triagem e elegibilidade em duplicata, com terceiro revisor nas discordâncias; extração por um revisor e verificação por outro.\n"
             f"Os revisores foram agentes de IA do mesmo modelo, sem conferência humana; relatos sem verificação independente: {c['unverified']}.\n"
             "Modelo do diagrama: Page MJ et al. BMJ 2021;372:n71.")
    cv.note(xL - 0.42, b5[1] - 0.16, notes)
    bad = cv.check_overflow()
    if bad:
        print("AVISO, texto excede a caixa:", *bad, sep="\n  ")
    out.mkdir(parents=True, exist_ok=True)
    r = cv.fig.canvas.get_renderer()
    ymin = min(cv.ax.transData.inverted().transform((0, t.get_window_extent(r).y0))[1] for t in cv.ax.texts)
    from matplotlib.transforms import Bbox
    crop = Bbox.from_extents(0, max(0.0, ymin - 0.08), W, H)
    cv.fig.savefig(out / "prisma_2020.png", dpi=300, bbox_inches=crop)
    cv.fig.savefig(out / "prisma_2020.pdf", bbox_inches=crop)
    plt.close(cv.fig)


def main() -> None:
    data, figdir = Path(sys.argv[1]), Path(sys.argv[2])
    c = counts(data)
    (data / "prisma_counts.json").write_text(json.dumps(c, ensure_ascii=False, indent=1))
    mr = data / "meta_results.json"
    meta_n = None
    if mr.exists():
        m = json.loads(mr.read_text())
        meta_n = len({st["key"] for v in m.values() for st in v.get("studies_used", [])})
        c["studies_in_meta_analysis"] = meta_n
        (data / "prisma_counts.json").write_text(json.dumps(c, ensure_ascii=False, indent=1))
    draw(c, figdir, meta_n)
    print(json.dumps({k: v for k, v in c.items() if k not in ("screen_reasons",)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
