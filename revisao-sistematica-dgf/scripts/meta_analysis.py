"""Metanalise exploratoria (efeitos aleatorios) de desfechos binarios (razao de riscos) e continuos (diferenca de medias).

Entrada: data/meta_input.json
  {"<id>": {"title": "...", "outcome": "...", "measure": "RR" | "MD", "unit": "mmol/L" (MD),
            "arm1": "rotulo intervencao", "arm2": "rotulo comparador",
            "studies": [  RR: {"key", "label", "e1", "n1", "e2", "n2", "subgroup", "rob", "source", "note"}
                          MD: {"key", "label", "m1", "sd1", "n1", "m2", "sd2", "n2", "subgroup", "rob", "source", "note"} ],
            "sensitivity": [{"id": "...", "label": "...", "exclude": ["key", ...], "add": [estudo, ...]}]}}
  Chaves iniciadas por "_" sao ignoradas (metadados).
Metodo
  - RR: log RR por estudo; correcao de continuidade 0,5 quando ha celula zero em um braco; estudos com zero evento nos
    dois bracos nao entram no agrupamento do RR (ficam listados) e entram na analise de diferenca de risco.
  - MD: diferenca de medias; variancia sd1^2/n1 + sd2^2/n2.
  - efeitos aleatorios com tau2 por REML; IC 95% principal de Hartung-Knapp-Sidik-Jonkman (HKSJ, variante que nunca e
    mais estreita que o IC de Wald) quando k >= 3; IC de Wald, DerSimonian-Laird e efeito fixo (variancia inversa)
    como sensibilidade; intervalo de predicao de 95% quando k >= 3.
  - heterogeneidade: Q, I2, tau2. Subgrupos: estimativa por subgrupo e teste de diferenca entre subgrupos (Q entre
    subgrupos sobre as estimativas de efeitos aleatorios de cada subgrupo).
Saida: data/meta_results.json e <figuras>/forest_<id>.{png,pdf}

Uso: python meta_analysis.py <dir_data> <dir_figuras> [--selftest]
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import optimize, stats

FONT = "Inter"


# ---------------------------------------------------------------- efeitos por estudo
def log_rr(e1: float, n1: float, e2: float, n2: float) -> tuple[float, float, bool]:
    cc = False
    if e1 == 0 or e2 == 0:
        e1, e2, n1, n2, cc = e1 + 0.5, e2 + 0.5, n1 + 0.5, n2 + 0.5, True
    y = math.log((e1 / n1) / (e2 / n2))
    se = math.sqrt(1 / e1 - 1 / n1 + 1 / e2 - 1 / n2)
    return y, se, cc


def risk_diff(e1: float, n1: float, e2: float, n2: float) -> tuple[float, float]:
    p1, p2 = e1 / n1, e2 / n2
    if e1 in (0, n1) or e2 in (0, n2):  # correcao so na variancia, para nao zerar o peso
        q1, q2 = (e1 + 0.5) / (n1 + 1), (e2 + 0.5) / (n2 + 1)
        v = q1 * (1 - q1) / n1 + q2 * (1 - q2) / n2
    else:
        v = p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2
    return p1 - p2, math.sqrt(v)


def mean_diff(m1, sd1, n1, m2, sd2, n2) -> tuple[float, float]:
    return m1 - m2, math.sqrt(sd1 ** 2 / n1 + sd2 ** 2 / n2)


# ---------------------------------------------------------------- tau2 e agrupamento
def tau2_dl(y: np.ndarray, v: np.ndarray) -> float:
    w = 1 / v
    mu = np.sum(w * y) / np.sum(w)
    q = float(np.sum(w * (y - mu) ** 2))
    c = float(np.sum(w) - np.sum(w ** 2) / np.sum(w))
    return max(0.0, (q - (len(y) - 1)) / c) if c > 0 else 0.0


def tau2_reml(y: np.ndarray, v: np.ndarray) -> float:
    if len(y) < 2:
        return 0.0

    def nll(t2: float) -> float:
        w = 1 / (v + t2)
        mu = np.sum(w * y) / np.sum(w)
        return 0.5 * float(np.sum(np.log(v + t2)) + np.log(np.sum(w)) + np.sum(w * (y - mu) ** 2))
    upper = max(10 * float(np.var(y)) + 1e-6, 5.0 * float(np.max(v)) + 1e-6, 5.0)
    res = optimize.minimize_scalar(nll, bounds=(0.0, upper), method="bounded", options={"xatol": 1e-12})
    return float(res.x) if nll(res.x) < nll(0.0) - 1e-12 else 0.0


def ident(x: float) -> float:
    return x


def pool(y: np.ndarray, v: np.ndarray, t2: float, back=math.exp) -> dict:
    """Agrupa na escala de analise (log RR ou MD) e devolve na escala de apresentacao (back)."""
    k = len(y)
    w = 1 / (v + t2)
    mu = float(np.sum(w * y) / np.sum(w))
    se = float(math.sqrt(1 / np.sum(w)))
    z = stats.norm.ppf(0.975)
    out = {"est": back(mu), "ci_low": back(mu - z * se), "ci_high": back(mu + z * se),
           "p": float(2 * (1 - stats.norm.cdf(abs(mu / se)))), "mu": mu, "se": se}
    if k >= 2:
        qw = float(np.sum(w * (y - mu) ** 2) / (k - 1))
        se_hk = max(math.sqrt(max(qw, 1e-12)) * se, se)  # variante que nao permite IC mais estreito que o de Wald
        t = stats.t.ppf(0.975, k - 1)
        out["hksj"] = {"ci_low": back(mu - t * se_hk), "ci_high": back(mu + t * se_hk),
                       "p": float(2 * (1 - stats.t.cdf(abs(mu / se_hk), k - 1)))}
    if k >= 3:
        t = stats.t.ppf(0.975, k - 2)
        half = t * math.sqrt(t2 + se ** 2)
        out["prediction_interval"] = [back(mu - half), back(mu + half)]
    return out


def study_rows(studies: list[dict], measure: str) -> tuple[list[dict], list[str]]:
    rows, skipped = [], []
    for s in studies:
        if measure == "MD":
            y, se = mean_diff(s["m1"], s["sd1"], s["n1"], s["m2"], s["sd2"], s["n2"])
            rows.append({**s, "y": y, "se": se, "est": y, "ci_low": y - 1.96 * se, "ci_high": y + 1.96 * se})
            continue
        if s["e1"] == 0 and s["e2"] == 0:
            skipped.append(s["label"])
            continue
        y, se, cc = log_rr(s["e1"], s["n1"], s["e2"], s["n2"])
        rows.append({**s, "y": y, "se": se, "cc": cc, "est": math.exp(y),
                     "ci_low": math.exp(y - 1.96 * se), "ci_high": math.exp(y + 1.96 * se)})
    return rows, skipped


def analyse(studies: list[dict], measure: str = "RR") -> dict:
    back = math.exp if measure == "RR" else ident
    rows, skipped = study_rows(studies, measure)
    y = np.array([r["y"] for r in rows])
    v = np.array([r["se"] ** 2 for r in rows])
    k = len(rows)
    res: dict = {"measure": measure, "k": k, "skipped_double_zero": skipped, "studies": rows}
    if measure == "RR":
        res.update({"events1": int(sum(r["e1"] for r in rows)), "n1": int(sum(r["n1"] for r in rows)),
                    "events2": int(sum(r["e2"] for r in rows)), "n2": int(sum(r["n2"] for r in rows))})
        crs = [r["e2"] / r["n2"] for r in rows]
        res["control_risk_median"] = float(np.median(crs)) if crs else None
        res["control_risk_pooled"] = res["events2"] / res["n2"] if res["n2"] else None
        rd = [risk_diff(s["e1"], s["n1"], s["e2"], s["n2"]) for s in studies]
        if len(rd) >= 2:  # diferenca de risco com todos os estudos, inclusive zero duplo (DL)
            yr, vr = np.array([a for a, _ in rd]), np.array([b ** 2 for _, b in rd])
            res["risk_difference_dl_all_studies"] = {**pool(yr, vr, tau2_dl(yr, vr), back=ident), "k": len(rd)}
    else:
        res.update({"n1": int(sum(r["n1"] for r in rows)), "n2": int(sum(r["n2"] for r in rows))})
    if k < 2:
        if k == 1:
            res["single_study"] = {"est": rows[0]["est"], "ci_low": rows[0]["ci_low"], "ci_high": rows[0]["ci_high"]}
        return res
    w = 1 / v
    mu_f = float(np.sum(w * y) / np.sum(w))
    q = float(np.sum(w * (y - mu_f) ** 2))
    res["Q"], res["Q_df"] = q, k - 1
    res["Q_p"] = float(1 - stats.chi2.cdf(q, k - 1))
    res["I2"] = max(0.0, (q - (k - 1)) / q * 100) if q > 0 else 0.0
    t2r, t2d = tau2_reml(y, v), tau2_dl(y, v)
    res["tau2_reml"], res["tau2_dl"] = t2r, t2d
    res["random_reml"] = pool(y, v, t2r, back)
    res["random_dl"] = pool(y, v, t2d, back)
    res["fixed_iv"] = pool(y, v, 0.0, back)
    wr = 1 / (v + t2r)
    for r, wi in zip(rows, wr / np.sum(wr) * 100):
        r["weight_pct"] = float(wi)
    x = res["random_reml"]
    hk = x.get("hksj")
    prim = hk if (k >= 3 and hk) else x
    res["primary"] = {"est": x["est"], "ci_low": prim["ci_low"], "ci_high": prim["ci_high"], "p": prim["p"],
                      "method": "REML + HKSJ" if prim is hk else "REML + Wald",
                      "prediction_interval": x.get("prediction_interval")}
    return res


def subgroup_analysis(studies: list[dict], measure: str) -> dict | None:
    groups: dict[str, list[dict]] = {}
    for s in studies:
        groups.setdefault(s.get("subgroup") or "", []).append(s)
    if len(groups) < 2 or "" in groups:
        return None
    out, mus, ses = {}, [], []
    for g, ss in groups.items():
        r = analyse(ss, measure)
        if r["k"] >= 2:
            x = r["random_reml"]
            out[g] = {"k": r["k"], "est": x["est"], "ci_low": r["primary"]["ci_low"], "ci_high": r["primary"]["ci_high"],
                      "method": r["primary"]["method"], "I2": r["I2"]}
            mus.append(x["mu"]); ses.append(x["se"])
        elif r["k"] == 1:
            st = r["studies"][0]
            out[g] = {"k": 1, "est": st["est"], "ci_low": st["ci_low"], "ci_high": st["ci_high"], "method": "estudo único"}
            mus.append(st["y"]); ses.append(st["se"])
    if len(mus) >= 2:
        m, s = np.array(mus), np.array(ses)
        w = 1 / s ** 2
        mu = np.sum(w * m) / np.sum(w)
        qb = float(np.sum(w * (m - mu) ** 2))
        out["_test"] = {"Q_between": qb, "df": len(mus) - 1, "p": float(1 - stats.chi2.cdf(qb, len(mus) - 1))}
    return out


# ---------------------------------------------------------------- grafico de floresta
def fmt(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",").replace("-", "−")


def forest(res: dict, spec: dict, path: Path) -> None:
    """Grafico de floresta. As colunas de texto sao dimensionadas pelo conteudo, em polegadas, para nao se sobrepor."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker
    plt.rcParams["font.family"] = FONT

    md = res["measure"] == "MD"
    rows = res["studies"]
    nd = 3 if (md and max(abs(r["est"]) for r in rows) < 0.5) else 2
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r.get("subgroup") or "", []).append(r)
    lines: list[tuple] = []
    for g, rs in groups.items():
        if g and len(groups) > 1:
            lines.append(("head", g))
        lines += [("study", r) for r in rs]
        if g and len(rs) >= 2 and len(groups) > 1:
            keep = ("label", "e1", "n1", "e2", "n2") if not md else ("label", "m1", "sd1", "n1", "m2", "sd2", "n2")
            lines.append(("sub", g, analyse([{k: r[k] for k in keep} for r in rs], res["measure"])))
    lines.append(("total", res))
    if res.get("skipped_double_zero"):
        lines.append(("note", "Sem eventos nos dois braços (fora do RR): " + "; ".join(res["skipped_double_zero"])))
    if any(r.get("source") for r in rows):
        lines.append(("note", "* dados de fonte secundária (revisão sistemática incluída); ver tabela de proveniência"))
    n = len(lines)

    def arm_txt(r, i):
        if md:
            return f"{fmt(r[f'm{i}'], nd)} ({fmt(r[f'sd{i}'], nd)}); {int(r[f'n{i}'])}"
        return f"{int(r[f'e{i}'])}/{int(r[f'n{i}'])}"

    def pool_txt(d, i):
        return f"{d['events' + str(i)]}/{d['n' + str(i)]}" if not md else f"{d['n' + str(i)]}"

    def ef_txt(est, lo_, hi_):
        return f"{fmt(est, nd)} ({fmt(lo_, nd)} a {fmt(hi_, nd)})"

    pools = [ln[2] if ln[0] == "sub" else ln[1] for ln in lines if ln[0] in ("sub", "total")]
    CH, PAD = 0.072, 0.26  # largura media por caractere a 9 pt, e folga entre colunas
    tot_lab = f"Total, efeitos aleatórios (I² = {fmt(res['I2'], 0)}%)"
    eff_h = f"DM, {spec.get('unit', '')} (IC 95%)" if md else "RR (IC 95%)"
    w = lambda ss: max(len(x) for x in ss) * CH + PAD
    w_lab = w([r["label"] + (" *" if r.get("source") else "") for r in rows] + [tot_lab] + [g for g in groups if g])
    w_a1 = w([arm_txt(r, 1) for r in rows] + [pool_txt(d, 1) for d in pools] + [spec["arm1"], "eventos/total"])
    w_a2 = w([arm_txt(r, 2) for r in rows] + [pool_txt(d, 2) for d in pools] + [spec["arm2"], "eventos/total"])
    w_eff = w([ef_txt(r["est"], r["ci_low"], r["ci_high"]) for r in rows] + [eff_h])
    w_w, w_plot, M = 0.80, 3.7, 0.28
    W = M + w_lab + w_a1 + w_a2 + 0.25 + w_plot + 0.25 + w_eff + w_w + M
    n_note = sum(1 for ln in lines if ln[0] == "note")
    H = 0.40 * n + 1.9 + 0.18 * n_note
    bot = (0.16 if n < 14 else 0.11) * (10.0 / H) * (H / 10.0)
    bot = 1.6 / H
    fig = plt.figure(figsize=(W, H))
    ax_l, ax_w = (M + w_lab + w_a1 + w_a2 + 0.25) / W, w_plot / W
    ax = fig.add_axes([ax_l, bot, ax_w, 0.95 - bot])
    ink, blue, accent = "#1f2933", "#2f6f8f", "#b5532a"
    xs = [r["ci_low"] for r in rows] + [r["ci_high"] for r in rows]
    if md:
        span = max(abs(min(xs)), abs(max(xs))) * 1.1
        lo, hi, ref = -span, span, 0.0
    else:
        ax.set_xscale("log")
        lo, hi = max(min(xs) * 0.8, 0.01), min(max(xs) * 1.25, 100)
        lo, hi, ref = min(lo, 0.5), max(hi, 2), 1.0
    ax.set_xlim(lo, hi)
    ax.axvline(ref, color="#555", lw=0.8)
    T = ax.get_yaxis_transform()
    to_ax = lambda x_in: (x_in / W - ax_l) / ax_w   # polegadas desde a borda esquerda -> coordenada do eixo
    c_lab = to_ax(M)
    c_a1 = to_ax(M + w_lab + w_a1 - PAD)
    c_a2 = to_ax(M + w_lab + w_a1 + w_a2 - PAD)
    c_eff = to_ax(M + w_lab + w_a1 + w_a2 + 0.25 + w_plot + 0.25)
    c_w = to_ax(W - M)

    for i, ln in enumerate(lines):
        yy = n - i
        if ln[0] == "head":
            ax.text(c_lab, yy, ln[1], transform=T, fontsize=9, fontweight="bold", va="center", color=ink)
        elif ln[0] == "note":
            ax.text(c_lab, yy, ln[1], transform=T, fontsize=8, style="italic", va="center", color="#55606e")
        elif ln[0] == "study":
            r = ln[1]
            ax.plot([max(r["ci_low"], lo), min(r["ci_high"], hi)], [yy, yy], color=ink, lw=1.1)
            ax.plot(r["est"], yy, "s", color=blue, ms=3.5 + 0.15 * r.get("weight_pct", 5))
            ax.text(c_lab, yy, r["label"] + (" *" if r.get("source") else ""), transform=T, fontsize=9, va="center", color=ink)
            ax.text(c_a1, yy, arm_txt(r, 1), transform=T, fontsize=8.6, va="center", ha="right", color=ink)
            ax.text(c_a2, yy, arm_txt(r, 2), transform=T, fontsize=8.6, va="center", ha="right", color=ink)
            ax.text(c_eff, yy, ef_txt(r["est"], r["ci_low"], r["ci_high"]), transform=T, fontsize=9, va="center", color=ink)
            ax.text(c_w, yy, fmt(r.get("weight_pct", 0), 1), transform=T, fontsize=9, va="center", ha="right", color=ink)
        else:
            d = ln[2] if ln[0] == "sub" else ln[1]
            x = d.get("random_reml")
            if not x:
                continue
            lo_, hi_ = (x["hksj"]["ci_low"], x["hksj"]["ci_high"]) if (d["k"] >= 3 and x.get("hksj")) else (x["ci_low"], x["ci_high"])
            ax.fill([lo_, x["est"], hi_, x["est"]], [yy, yy + 0.28, yy, yy - 0.28],
                    color=accent if ln[0] == "total" else "#8a8f98")
            if ln[0] == "total" and x.get("prediction_interval") and d["k"] >= 3:
                pi = x["prediction_interval"]
                ax.plot([max(pi[0], lo), min(pi[1], hi)], [yy - 0.42, yy - 0.42], color=accent, lw=0.9)
            ax.text(c_lab, yy, (f"Subtotal (I² = {fmt(d['I2'], 0)}%)" if ln[0] == "sub" else tot_lab), transform=T,
                    fontsize=9, fontweight="bold", va="center", color=ink)
            ax.text(c_a1, yy, pool_txt(d, 1), transform=T, fontsize=8.6, va="center", ha="right", fontweight="bold", color=ink)
            ax.text(c_a2, yy, pool_txt(d, 2), transform=T, fontsize=8.6, va="center", ha="right", fontweight="bold", color=ink)
            ax.text(c_eff, yy, ef_txt(x["est"], lo_, hi_), transform=T, fontsize=9, va="center", fontweight="bold", color=ink)
    top = n + 1
    h1 = spec["arm1"] + ("\nmédia (DP); n" if md else "\neventos/total")
    h2 = spec["arm2"] + ("\nmédia (DP); n" if md else "\neventos/total")
    for xx, t, ha in ((c_lab, "Estudo", "left"), (c_a1, h1, "right"), (c_a2, h2, "right"), (c_eff, eff_h, "left"),
                      (c_w, "Peso %", "right")):
        ax.text(xx, top, t, transform=T, fontsize=8.6, fontweight="bold", va="center", ha=ha, color=ink, linespacing=1.1)
    ax.set_ylim(0.3, top + 0.8)
    ax.set_yticks([])
    for sp in ("left", "right", "top"):
        ax.spines[sp].set_visible(False)
    if not md:
        ticks = [t for t in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100) if lo <= t <= hi]
        ax.set_xticks(ticks)
        ax.set_xticklabels([(f"{t:g}").replace(".", ",") for t in ticks], fontsize=8.5)
        ax.minorticks_off()
        fav1 = spec.get("favours1", f"favorece {spec['arm1'].lower()}")
        fav2 = spec.get("favours2", f"favorece {spec['arm2'].lower()}")
    else:
        ax.tick_params(axis="x", labelsize=8.5)
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda val, _: fmt(val, 2 if span < 1 else 1)))
        fav1 = spec.get("favours1", f"menor com {spec['arm1'].lower()}")
        fav2 = spec.get("favours2", f"maior com {spec['arm1'].lower()}")
    ax.set_xlabel("Razão de riscos" if not md else f"Diferença de médias ({spec.get('unit', '')})", fontsize=9, color=ink)
    ax.text(0.0, -0.9 / (H * (0.95 - bot)), f"← {fav1}", transform=ax.transAxes, fontsize=8, color="#55606e", ha="left")
    ax.text(1.0, -0.9 / (H * (0.95 - bot)), f"{fav2} →", transform=ax.transAxes, fontsize=8, color="#55606e", ha="right")
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    over = [t.get_text()[:38] for t in ax.texts
            if t.get_window_extent(rend).x0 / fig.dpi < 0.03 or t.get_window_extent(rend).x1 / fig.dpi > W - 0.03]
    if over:
        print("AVISO, texto fora da figura:", over[:5])
    for ext in ("png", "pdf"):
        fig.savefig(path.with_suffix(f".{ext}"), dpi=220 if ext == "png" else None)
    plt.close(fig)


# ---------------------------------------------------------------- autoteste
def selftest() -> None:
    # Chang 2024 (Br J Anaesth), Fig 3: 7 ensaios; publicado RR 0,82 (0,69 a 0,98), I2 = 0%
    st = [("O'Malley 2005", 1, 25, 2, 26), ("Hadimioglu 2008", 3, 60, 3, 30), ("Kim 2013", 3, 30, 1, 30),
          ("Pfortmueller 2017", 19, 72, 19, 76), ("Weinberg 2017", 17, 24, 17, 25),
          ("do Nascimento 2022", 30, 50, 38, 51), ("Collins 2023", 121, 404, 160, 403)]
    r = analyse([{"label": a, "e1": b, "n1": c, "e2": d, "n2": e} for a, b, c, d, e in st])
    x = r["random_reml"]
    print(f"selftest: RR {x['est']:.2f} ({x['ci_low']:.2f}-{x['ci_high']:.2f}), I2 {r['I2']:.1f}%, tau2 {r['tau2_reml']:.4f}"
          " | publicado: 0.82 (0.69-0.98), I2 0%")
    d = r["random_dl"]
    print(f"selftest: DL + HKSJ {d['est']:.2f} ({d['hksj']['ci_low']:.2f}-{d['hksj']['ci_high']:.2f})")
    # o resultado publicado e reproduzido por DerSimonian-Laird com IC de Hartung-Knapp
    assert abs(d["est"] - 0.82) < 0.006 and abs(d["hksj"]["ci_low"] - 0.69) < 0.006 and abs(d["hksj"]["ci_high"] - 0.98) < 0.006
    assert abs(r["studies"][2]["est"] - 3.00) < 0.005 and abs(r["studies"][6]["ci_low"] - 0.62) < 0.005
    from statsmodels.stats.meta_analysis import combine_effects
    y = np.array([s["y"] for s in r["studies"]]); v = np.array([s["se"] ** 2 for s in r["studies"]])
    sm = combine_effects(y, v, method_re="dl")
    # efeito fixo confere com statsmodels; nesse conjunto o tau2 de DL e negativo: aqui e truncado em zero
    assert abs(sm.summary_frame().loc["fixed effect", "eff"] - r["fixed_iv"]["mu"]) < 1e-9 and sm.tau2 < 0 and r["tau2_dl"] == 0
    # REML conferido por busca em grade da verossimilhanca restrita
    grid = np.linspace(0, 0.5, 500001)

    def nll(t2):
        w = 1 / (v + t2); mu = np.sum(w * y) / np.sum(w)
        return 0.5 * (np.sum(np.log(v + t2)) + np.log(np.sum(w)) + np.sum(w * (y - mu) ** 2))
    best = grid[int(np.argmin([nll(t) for t in grid[::50]])) * 50]
    assert abs(best - r["tau2_reml"]) < 2e-4, (best, r["tau2_reml"])
    # conjunto heterogeneo (tau2 > 0): DL aleatorio confere com statsmodels
    het = analyse([{"label": str(i), "e1": a, "n1": 100, "e2": b, "n2": 100}
                   for i, (a, b) in enumerate([(10, 30), (25, 24), (40, 20), (12, 35), (30, 31)])])
    yh = np.array([s["y"] for s in het["studies"]]); vh = np.array([s["se"] ** 2 for s in het["studies"]])
    smh = combine_effects(yh, vh, method_re="dl")
    assert smh.tau2 > 0 and abs(smh.tau2 - het["tau2_dl"]) < 1e-9
    assert abs(smh.summary_frame().loc["random effect", "eff"] - het["random_dl"]["mu"]) < 1e-9
    # REML do caso heterogeneo conferido por busca em grade
    grid2 = np.linspace(0, 3, 300001)

    def nll2(t2):
        w = 1 / (vh + t2); mu = np.sum(w * yh) / np.sum(w)
        return 0.5 * (np.sum(np.log(vh + t2)) + np.log(np.sum(w)) + np.sum(w * (yh - mu) ** 2))
    best2 = grid2[int(np.argmin([nll2(t) for t in grid2[::30]])) * 30]
    assert abs(best2 - het["tau2_reml"]) < 1e-3, (best2, het["tau2_reml"])
    # diferenca de medias: confere com statsmodels (efeito fixo) e com calculo direto
    mds = [("a", 7.30, 0.05, 30, 7.25, 0.06, 30), ("b", 7.33, 0.04, 25, 7.27, 0.05, 26), ("c", 7.31, 0.07, 40, 7.30, 0.06, 41)]
    rm = analyse([{"label": a, "m1": b, "sd1": c, "n1": d, "m2": e, "sd2": f, "n2": g} for a, b, c, d, e, f, g in mds], "MD")
    ym = np.array([s["y"] for s in rm["studies"]]); vm = np.array([s["se"] ** 2 for s in rm["studies"]])
    smm = combine_effects(ym, vm, method_re="dl")
    assert abs(smm.summary_frame().loc["fixed effect", "eff"] - rm["fixed_iv"]["est"]) < 1e-12
    if smm.tau2 >= 0:
        assert abs(smm.summary_frame().loc["random effect", "eff"] - rm["random_dl"]["est"]) < 1e-12
    assert abs(rm["studies"][0]["est"] - 0.05) < 1e-12
    # diferenca de risco com zero duplo: estudo entra com peso finito
    rdz = analyse([{"label": "z", "e1": 0, "n1": 60, "e2": 0, "n2": 60}, {"label": "w", "e1": 5, "n1": 50, "e2": 10, "n2": 50},
                   {"label": "q", "e1": 3, "n1": 40, "e2": 6, "n2": 40}])
    assert rdz["k"] == 2 and rdz["risk_difference_dl_all_studies"]["k"] == 3
    # subgrupos: teste de interacao calculado
    sg = subgroup_analysis([{"label": a, "e1": b, "n1": c, "e2": d, "n2": e, "subgroup": "x" if i < 4 else "y"}
                            for i, (a, b, c, d, e) in enumerate(st)], "RR")
    assert "_test" in sg and sg["_test"]["df"] == 1
    print(f"selftest: efeito fixo e DL conferem com statsmodels; REML confere com busca em grade "
          f"(tau2 = {r['tau2_reml']:.4f}; heterogeneo {het['tau2_reml']:.3f}); DM, DR e subgrupos ok")


# ---------------------------------------------------------------- principal
def summary(res: dict) -> dict:
    keep = ("measure", "k", "Q", "Q_df", "Q_p", "I2", "tau2_reml", "tau2_dl", "primary", "random_reml", "random_dl",
            "fixed_iv", "events1", "n1", "events2", "n2", "skipped_double_zero", "risk_difference_dl_all_studies",
            "single_study", "control_risk_median", "control_risk_pooled")
    out = {k: res[k] for k in keep if k in res}
    out["studies_used"] = [r.get("key") or r["label"] for r in res["studies"]]
    return out


def main() -> None:
    if "--selftest" in sys.argv:
        selftest()
        return
    data, figs = Path(sys.argv[1]), Path(sys.argv[2])
    figs.mkdir(parents=True, exist_ok=True)
    spec = json.loads((data / "meta_input.json").read_text())
    out = {}
    for cid, s in spec.items():
        if cid.startswith("_"):
            continue
        m = s.get("measure", "RR")
        res = analyse(s["studies"], m)
        out[cid] = {k: s.get(k) for k in ("title", "outcome", "measure", "unit", "arm1", "arm2", "question", "role", "note")}
        out[cid].update(res)
        out[cid]["studies_used"] = [{"key": r.get("key"), "label": r["label"]} for r in res["studies"]]
        out[cid]["studies_double_zero"] = [st.get("key") for st in s["studies"]
                                           if m == "RR" and st["e1"] == 0 and st["e2"] == 0]
        sg = subgroup_analysis(s["studies"], m)
        if sg:
            out[cid]["subgroups"] = sg
        sens = {}
        for sv in s.get("sensitivity") or []:
            excl = set(sv.get("exclude") or [])
            ss = [st for st in s["studies"] if st.get("key") not in excl] + list(sv.get("add") or [])
            sens[sv["id"]] = {"label": sv["label"], **summary(analyse(ss, m))}
        if sens:
            out[cid]["sensitivity"] = sens
        if res["k"] >= 2:
            forest(res, s, figs / f"forest_{cid}")
            p = res["primary"]
            pi = p.get("prediction_interval")
            print(f"{cid}: k={res['k']} {m} {fmt(p['est'])} ({fmt(p['ci_low'])} a {fmt(p['ci_high'])}) {p['method']} "
                  f"p={p['p']:.3f} | I2 {res['I2']:.0f}% tau2 {res['tau2_reml']:.3f}"
                  + (f" | PI {fmt(pi[0])} a {fmt(pi[1])}" if pi else "")
                  + (f" | {res['events1']}/{res['n1']} vs {res['events2']}/{res['n2']} | zero duplo: {res['skipped_double_zero']}"
                     if m == "RR" else ""))
        elif res["k"] == 1:
            ss1 = res["single_study"]
            print(f"{cid}: k=1 {m} {fmt(ss1['est'])} ({fmt(ss1['ci_low'])} a {fmt(ss1['ci_high'])}) estudo unico")
        for sid, sv in sens.items():
            pp = sv.get("primary") or sv.get("single_study")
            if pp:
                print(f"    [{sid}] {sv['label']}: k={sv['k']} {fmt(pp['est'])} ({fmt(pp['ci_low'])} a {fmt(pp['ci_high'])}) "
                      f"{pp.get('method', 'estudo unico')}")
        if sg:
            print("    subgrupos: " + "; ".join(f"{g}: k={v['k']} {fmt(v['est'])} ({fmt(v['ci_low'])} a {fmt(v['ci_high'])})"
                                             for g, v in sg.items() if not g.startswith("_"))
                  + (f" | interacao p={sg['_test']['p']:.2f}" if "_test" in sg else ""))
    (data / "meta_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
