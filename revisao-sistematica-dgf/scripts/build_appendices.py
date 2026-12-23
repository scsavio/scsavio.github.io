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
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

BASE = {"fulltext": "texto integral", "abstract_only": "somente resumo",
        "abstract_plus_secondary_review": "resumo ou título + revisão de origem"}
# base da decisao de elegibilidade (campo "basis" de eligibility.json)
BASIS = {"fulltext": "texto integral", "abstract": "somente resumo", "title_only": "apenas título",
         "title_only+secondary_review": "apenas título + revisão de origem",
         "abstract+secondary_review": "somente resumo + revisão de origem"}
ELIG = {"X2_intervention": "intervenção fora do escopo", "X5_publication_type": "tipo de publicação",
        "X3_no_comparison": "sem grupo de comparação", "X4_outcome": "sem desfecho de interesse",
        "X1_population": "população", "X7_donor": "intervenção no doador", "X8_duplicate": "duplicata",
        "X6_timing": "momento fora do perioperatório", "X9_other": "excluído na extração"}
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


# Legenda das perguntas da revisao, na redacao do protocolo (data/protocolo.md, secoes
# "Perguntas" e "Criterios de elegibilidade (PICOS)"). As letras sao os codigos usados
# no campo "questions" de data/included_studies.json.
QLEG = [
    ("Q1", "estado volêmico pré-operatório, incluindo diálise ou ultrafiltração imediatamente antes do transplante, "
           "peso em relação ao peso seco, bioimpedância e pressão venosa central na chegada"),
    ("Q2a", "tipo de solução (salina 0,9%, cristaloides balanceados, Ringer, Plasma-Lyte, soluções com bicarbonato)"),
    ("Q2b", "volume, taxa e alvos hemodinâmicos usados para guiar fluidos, incluindo terapia guiada por metas"),
    ("Q2c", "hidratação pós-operatória e protocolos de reposição de diurese"),
    ("Q2d", "albumina e outros coloides"),
    ("Q2e", "equilíbrio acidobásico e soluções com bicarbonato"),
    ("Q3a", "furosemida e outros diuréticos de alça"),
    ("Q3b", "manitol"),
    ("Q3c", "teste de estresse com furosemida e outros diuréticos"),
]
# frase padrao para o par relato-desfecho sem dado utilizavel, com a procedencia da extracao
SEM_DADO = "Resultado não extraível: o relato não publica contagens nem estimativa para {} desfecho{} ({})."
PROC = {"fulltext": "extração a partir do texto integral",
        "abstract_only": "extração baseada apenas no resumo",
        "abstract_plus_secondary_review": "extração baseada no resumo ou título e na descrição em revisão de origem"}


def pais(s) -> str:
    """Pais do estudo (campo country de included_studies.json), sem as qualificacoes de centro."""
    t = re.sub(r"\([^()]*\)", " ", str(s or ""))
    t = re.split(r"[;:]| - | — |\.\s", t)[0]
    t = re.sub(r"\s+", " ", t).strip(" ,.-")
    if not t:
        return "—"
    if re.match(r"^not\b.*\b(reported|applicable|stated|given|named)", t, re.I):
        return "não relatado"
    return esc(t)


def doador(s, e) -> str:
    """Tipo de doador em texto integral: a extracao traz a frase inteira; included_studies.json a encurta."""
    return esc((e.get("population") or {}).get("donor_type") or s.get("donor_type"))


def bracos(e) -> str:
    """Intervencao versus comparador, como a extracao registrou os bracos."""
    arms = e.get("arms") or []
    if not arms:
        return "—"

    def sel(pref):
        return [esc(a.get("name")) for a in arms if (a.get("role") or "").lower().startswith(pref)]

    def lista(xs, n=4):
        return " vs ".join(xs[:n]) + (f" (e mais {len(xs) - n})" if len(xs) > n else "")

    iv, cp, exp, od = sel("intervention"), sel("comparator"), sel("exposure"), sel("outcome-defined")
    if iv and cp:
        return " + ".join(iv) + " **vs** " + " + ".join(cp)
    if exp:
        return "exposição (sem braço designado): " + lista(exp) + (" **vs** referência: " + " + ".join(cp) if cp else "")
    if od:
        return "sem braços de intervenção; grupos definidos pelo desfecho: " + lista(od)
    if cp:
        return "sem braço de intervenção designado; comparador: " + " + ".join(cp)
    return lista([esc(a.get("name")) for a in arms])


def ocls(name) -> str | None:
    """Classifica o desfecho extraido em DGF, SGF ou PNF (desfecho primario e secundarios de enxerto)."""
    n = (name or "").strip().lower()
    if n.startswith("dgf"):
        return "DGF"
    if n.startswith("slow graft function"):
        return "SGF"
    if n.startswith("primary non-function"):
        return "PNF"
    return None


STOP = {"the", "and", "for", "with", "not", "arm", "arms", "versus", "group", "groups"}


def _tok(s) -> set:
    s = re.sub(r"\bn\s*=\s*[\d,.]+", " ", str(s or "").lower())
    return {w for w in re.split(r"[^a-z0-9%]+", s) if w and w not in STOP and (len(w) >= 3 or w.isdigit())}


def pareia(o, arms) -> list:
    """Liga cada linha de results_by_arm ao braco correspondente (os rotulos variam entre os dois campos)."""
    toks = [(a, _tok(a.get("name"))) for a in arms]
    pares = []
    for r in o.get("results_by_arm") or []:
        t = _tok(r.get("arm"))
        if not t or not toks:
            continue
        pont = sorted(((len(t & tb) / max(1, len(t | tb)), -i) for i, (_, tb) in enumerate(toks)), reverse=True)
        if pont[0][0] > 0 and (len(pont) == 1 or pont[0][0] > pont[1][0]):
            pares.append((toks[-pont[0][1]][0], r.get("value")))
    return pares


def rotulo_desfecho(c, nome) -> str:
    """DGF, SGF ou PNF, mais a qualificacao que a extracao registrou (varios relatos trazem mais de um recorte)."""
    pref = {"DGF": "dgf", "SGF": "slow graft function", "PNF": "primary non-function"}[c]
    resto = str(nome or "").strip()[len(pref):].strip().lstrip("-–—:; ").strip()
    return c + (f" — {esc(resto)}" if resto else "")


def valor(pares, papel) -> str:
    """Valor do desfecho nos bracos de um papel (intervencao, comparador, exposicao), como esta na extracao."""
    saida = []
    for a, v in pares:
        if not (a.get("role") or "").lower().startswith(papel) or not v:
            continue
        if re.fullmatch(r"not (reported|stated|printed|given|applicable)\.?", str(v).strip(), re.I):
            continue  # "not reported" nao e valor: a linha cai na frase padrao de resultado nao extraivel
        v = esc(v)
        if a.get("n") and not re.search(r"\d\s*(/|of|out of)\s*\d", v) and not re.search(r"\bn\s*=", v, re.I):
            v += f" (n = {a['n']})"
        saida.append(v)
    return "; ".join(saida) if saida else "—"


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
    extr = {s["rid"]: s for s in json.loads((data / "extraction.json").read_text())}
    # contagens exatas ja verificadas para as metanalises, por chave de citacao
    mcount: dict[str, dict] = {}
    for cid, spec in mi.items():
        if cid.startswith("_"):
            continue
        for st in spec["studies"]:
            mcount[st["key"]] = dict(st, comparison=spec["title"], arm1=spec["arm1"], arm2=spec["arm2"])

    order = {"SR": 0, "RCT": 1, "NRSI": 2, "ACC": 3}
    inc.sort(key=lambda s: (order.get(s["design_class"], 9), -(s.get("year") or 0), s.get("key") or ""))

    # ---- 10a caracteristicas (A.1) e resultados por relato e desfecho (A.2)
    L = ["## Apêndice A. Características dos relatos incluídos", "",
         "### Apêndice A.1. Características, braços comparados e perguntas", "",
         f"Os {len(inc)} relatos incluídos, agrupados por desenho, cada um com a chave de citação que o liga à lista "
         "de referências. A coluna *Base* indica de onde os dados foram extraídos; *Viés* traz o julgamento global da "
         "ferramenta correspondente. A coluna *Intervenção vs comparador* traz os braços como a extração os "
         "registrou: nos estudos de associação não existe braço designado e a coluna nomeia os níveis de exposição; "
         "nos estudos que classificaram os receptores pelo desfecho e compararam as exposições entre os grupos, a "
         "coluna declara que não há braço de intervenção. O *País* é o do centro recrutador, sem as qualificações de "
         "centro que constam da extração; nas revisões sistemáticas é o dos autores da revisão, não o dos ensaios "
         "agregados. Nenhuma célula desta tabela é truncada.", "",
         "Os códigos da coluna *Perguntas* são os do protocolo da revisão (`data/protocolo.md`): "
         + "; ".join(f"**{c}** {d}" for c, d in QLEG) + ".", "",
         "| Relato | Ano | País | Desenho | n | População | Doador | Intervenção vs comparador | Base | Viés | Perguntas |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in inc:
        L.append("| {} [@{}] | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            esc(s.get("first_author")), s["key"], esc(s.get("year")), pais(s.get("country")),
            esc(s.get("design")), esc(s.get("n_analysed") or s.get("n_enrolled")),
            esc(s.get("population")), doador(s, extr.get(s["rid"], {})), bracos(extr.get(s["rid"], {})),
            BASE.get(s.get("text_basis"), "—"), esc(s.get("rob_overall")),
            ", ".join(q.split("_")[0] for q in s.get("questions") or []) or "—"))

    # ---- A.2 resultados por relato e desfecho, com cobertura dos 173 relatos
    linhas, com_numero, sem_numero = [], 0, 0
    for s in inc:
        e = extr.get(s["rid"], {})
        arms = e.get("arms") or []
        proc = PROC.get(s.get("text_basis"), "procedência da extração não registrada")
        rot = f"{esc(s.get('first_author'))} {esc(s.get('year'))} [@{s['key']}]"
        achou, dgf_feito = False, False
        for o in e.get("outcomes") or []:
            c = ocls(o.get("outcome"))
            if not c:
                continue
            achou = True
            m = mcount.get(s["key"]) if c == "DGF" else None
            if c == "DGF":
                dgf_feito = True
            if m:
                v1, v2 = f"{m['e1']}/{m['n1']}", f"{m['e2']}/{m['n2']}"
                obs = (("Fonte secundária: " + m["source"] + ". ") if m.get("source") else "") + (m.get("note") or "")
                obs += f" Contagens agrupadas na metanálise *{m['comparison']}* ({m['arm1']}), Apêndice E."
            else:
                pr = pareia(o, arms)
                v1, v2 = valor(pr, "intervention"), valor(pr, "comparator")
                if v1 == "—":
                    v1 = valor(pr, "exposure")
                partes = []
                if v1 == "—" and v2 == "—" and valor(pr, "outcome-defined") != "—":
                    partes.append("Estudo de direção inversa: os receptores foram classificados pelo desfecho e o "
                                  "relato compara as exposições perioperatórias entre os grupos, sem contagem do "
                                  "desfecho por braço de tratamento")
                if o.get("timepoint") and esc(o.get("timepoint")) != "—":
                    partes.append("Janela: " + esc(o.get("timepoint")).rstrip("."))
                if o.get("location"):
                    partes.append("Local: " + esc(o.get("location")).rstrip("."))
                obs = ". ".join(partes) + ("." if partes else "")
            est, pv = esc(o.get("effect_estimate")), esc(o.get("p_value"))
            if v1 == "—" and v2 == "—" and est == "—" and pv == "—":
                obs = SEM_DADO.format("este", "", proc) + ((" " + obs) if obs else "")
                sem_numero += 1
            else:
                com_numero += 1
            linhas.append(f"| {rot} | {rotulo_desfecho(c, o.get('outcome'))} | {v1} | {v2} | {est} | {pv} | "
                          f"{esc(obs) if obs else '—'} |")
        if not dgf_feito and s["key"] in mcount:
            # o relato nao publica DGF, mas a revisao de origem publica as contagens que entraram na metanalise
            m = mcount[s["key"]]
            obs = (("Fonte secundária: " + m["source"] + ". ") if m.get("source") else "") + (m.get("note") or "")
            obs += f" Contagens agrupadas na metanálise *{m['comparison']}* ({m['arm1']}), Apêndice E."
            linhas.append(f"| {rot} | DGF | {m['e1']}/{m['n1']} | {m['e2']}/{m['n2']} | — | — | {esc(obs)} |")
            com_numero += 1
            achou = True
        if not achou:
            sem_numero += 1
            linhas.append(f"| {rot} | DGF, SGF e PNF | — | — | — | — | "
                          + SEM_DADO.format("estes", "s", proc)
                          + " O relato não traz nenhum dos três entre os desfechos extraídos. |")
    L += ["", "### Apêndice A.2. Resultados por relato e desfecho (DGF, SGF e PNF)", "",
          f"Uma linha por par relato-desfecho, com cobertura dos {len(inc)} relatos incluídos: {com_numero} pares "
          f"trazem contagem, estimativa ou valor de p e {sem_numero} não trazem dado utilizável e dizem por quê. "
          "A tabela existe porque o Apêndice A.1 não tem coluna de desfecho, o Apêndice E cobre apenas os braços que "
          "entraram nas três metanálises e o restante dos resultados está disperso no texto corrido — de modo que os "
          "relatos não discutidos no corpo do texto ficavam sem nenhum desfecho publicado. Os valores são os da "
          "extração verificada (`data/extraction.json`), na forma em que o relato os imprimiu: onde o relato publicou "
          "percentual e não contagem, é o percentual que aparece, com o n do braço entre parênteses. Nos pares que "
          "entraram em metanálise, as contagens são as do Apêndice E, já conferidas, com a origem de cada número. "
          "Estas são as três entidades de função do enxerto, que não são intercambiáveis: DGF (função tardia), SGF "
          "(função lenta) e PNF (não função primária).", "",
          "| Relato (citação) | Desfecho | Intervenção: eventos/n | Comparador: eventos/n | Estimativa (IC 95%) | p | Observação |",
          "|---|---|---|---|---|---|---|"] + linhas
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
    pc = json.loads((data / "prisma_counts.json").read_text())
    dup_of = {d["rid"]: d.get("duplicate_of")
              for d in (json.loads((data / "study_groups.json").read_text()).get("duplicate_records") or [])}
    byrid = {e["rid"]: e for e in elig}

    def cite(rid: str) -> str:
        """Chave de citacao do relato, quando ele esta no .bib (so os incluidos estao)."""
        return f" [@{keys[rid]}]" if keys.get(rid) else ""

    def pid(r: dict, e: dict) -> str:
        """Identificador persistente do relato, para que a exclusao possa ser conferida."""
        if r.get("doi") or e.get("doi"):
            return "DOI " + str(r.get("doi") or e.get("doi"))
        if r.get("pmid") or e.get("pmid"):
            return "PMID " + str(r.get("pmid") or e.get("pmid"))
        if r.get("openalex_id"):
            return "OpenAlex " + str(r["openalex_id"]).rstrip("/").rsplit("/", 1)[-1]
        if r.get("epmc_id"):
            return "Europe PMC " + str(r["epmc_id"])
        vp = ", ".join(str(x) for x in (r.get("volume"), r.get("pages")) if x)
        return "sem DOI/PMID; vol./p. " + vp if vp else "sem identificador persistente"

    def author_of(r: dict, e: dict) -> str:
        """Primeiro autor. Relato sem autor na fonte (errata nao assinada) e identificado
        pelo relato que corrige, apontado no parecer dos revisores."""
        a = (r.get("authors") or [None])[0] or e.get("first_author")
        if a:
            return str(a)
        m = re.search(r"R\d{4}", ((e.get("adjudication") or e.get("A") or {}).get("note") or ""))
        p = recs.get(m.group(0), {}) if m else {}
        if not p:
            return "—"
        who = esc((p.get("authors") or ["—"])[0].split(",")[0]) + " " + esc(p.get("year")) + cite(m.group(0))
        return ("Errata não assinada, corrige " if "Erratum" in " ".join(r.get("pub_types") or [])
                else "Sem autor na fonte; mesmo relato de ") + who

    exc = [e for e in elig if e["final_decision"] == "exclude"]
    # exclusoes tardias: o fluxograma as conta em late_excluded/late_detail, mas em eligibility.json
    # o relato segue como "include" porque a duplicacao so apareceu na extracao
    for rid in pc.get("late_detail") or []:
        e = dict(byrid.get(rid) or {"rid": rid})
        if e.get("final_decision") == "exclude":
            continue
        e.update(final_decision="exclude", final_reason="X8_duplicate" if rid in dup_of else "X9_other",
                 late_of=dup_of.get(rid))
        exc.append(e)
    unc = [e for e in elig if e["final_decision"] == "unclear"]
    nft = sum(1 for e in exc if (e.get("basis") or "").split("+")[0] == "fulltext")
    L = ["## Apêndice D. Relatos excluídos na elegibilidade e aguardando classificação", "",
         f"**Excluídos ({len(exc)}).** Motivo e relato, pela ordem do motivo. Cada relato traz o identificador "
         "persistente (DOI ou PMID; na falta deles, o identificador da base que forneceu o registro), de modo que "
         "qualquer uma destas exclusões possa ser conferida no original.", "",
         f"Destes {len(exc)} relatos, {nft} foram excluídos com texto integral em mãos e {len(exc) - nft} foram "
         "excluídos apenas com resumo ou título, porque o texto completo não pôde ser obtido no ambiente de execução; "
         "essas exclusões são menos seguras e poderiam mudar se os artigos fossem recuperados.", "",
         "| Relato | Ano | Periódico | Base da decisão | Motivo |", "|---|---|---|---|---|"]
    for e in sorted(exc, key=lambda e: (e["final_reason"], str(e.get("year")))):
        r = recs.get(e["rid"], {})
        motivo = ELIG.get(e["final_reason"], e["final_reason"])
        if e.get("late_of"):
            p = recs.get(e["late_of"], {})
            motivo += " — identificada na extração; duplica {} {}{}".format(
                esc((p.get("authors") or ["—"])[0].split(",")[0]), esc(p.get("year")), cite(e["late_of"]))
        L.append("| {} ({}) | {} | {} | {} | {} |".format(
            esc(author_of(r, e)), esc(pid(r, e)), esc(r.get("year") or e.get("year")),
            cut(r.get("journal") or e.get("journal"), 48), BASIS.get(e.get("basis"), "—"), motivo))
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
