"""Monta o documento principal (Quarto) e a lista de verificacao PRISMA 2020.

Saida: <out>/revisao-dgf.qmd e <out>/sections/09-prisma-checklist.qmd
Uso: python build_manuscript.py <data> <out>
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# PRISMA 2020: item -> (secao do manuscrito onde o item e atendido, titulo do item)
PRISMA = [
    ("1", "Título", "Identificar o relato como revisão sistemática."),
    ("2", "Resumo", "Resumo estruturado (PRISMA 2020 para resumos)."),
    ("3", "Introdução", "Justificativa: o que já se sabe."),
    ("4", "Introdução", "Objetivos: pergunta(s) explícita(s)."),
    ("5", "Métodos — Critérios de elegibilidade", "Critérios de inclusão e exclusão e agrupamento para a síntese."),
    ("6", "Métodos — Fontes de informação", "Todas as fontes, com a data da última busca."),
    ("7", "Métodos — Busca", "Estratégia de busca completa de cada base, com filtros."),
    ("8", "Métodos — Seleção", "Processo de triagem, número de revisores e se trabalharam de forma independente."),
    ("9", "Métodos — Extração", "Processo de coleta de dados, número de revisores e automação."),
    ("10a", "Métodos — Extração", "Desfechos buscados e como foram selecionados os resultados de cada estudo."),
    ("10b", "Métodos — Extração", "Demais variáveis coletadas e suposições feitas."),
    ("11", "Métodos — Risco de viés", "Métodos de avaliação do risco de viés, ferramentas e número de revisores."),
    ("12", "Métodos — Medidas de efeito", "Medida de efeito de cada desfecho."),
    ("13a", "Métodos — Síntese", "Processo de decisão sobre quais estudos entram em cada síntese."),
    ("13b", "Métodos — Síntese", "Preparo dos dados para apresentação ou síntese."),
    ("13c", "Resultados; Apêndice E", "Métodos de apresentação tabular ou gráfica."),
    ("13d", "Métodos — Síntese", "Métodos de síntese, modelo, heterogeneidade e pacote usado."),
    ("13e", "Métodos — Síntese", "Investigação de heterogeneidade (subgrupos, metarregressão)."),
    ("13f", "Métodos — Síntese", "Análises de sensibilidade."),
    ("14", "Métodos — Síntese; Discussão", "Avaliação do risco de viés por omissão de resultados."),
    ("15", "Métodos — Certeza da evidência", "Avaliação da certeza da evidência (GRADE)."),
    ("16a", "Resultados — Seleção; Figura 1", "Números de registros triados, avaliados e incluídos, com fluxograma."),
    ("16b", "Apêndice D", "Estudos excluídos na elegibilidade, com o motivo."),
    ("17", "Resultados — Características; Apêndice A", "Características de cada estudo incluído."),
    ("18", "Resultados — Risco de viés; Apêndice B", "Risco de viés de cada estudo incluído."),
    ("19", "Resultados; Apêndices A e E", "Resultados de cada estudo para cada desfecho."),
    ("20a", "Resultados — Fluidoterapia e Diureticoterapia", "Resumo das características e do risco de viés de cada síntese."),
    ("20b", "Resultados; Figuras 2–4", "Resultados de cada síntese, com medida de efeito, intervalo e heterogeneidade."),
    ("20c", "Resultados — subgrupos e sensibilidade", "Investigações de heterogeneidade."),
    ("20d", "Resultados — sensibilidade", "Análises de sensibilidade e robustez."),
    ("21", "Discussão — Limitações da evidência", "Risco de viés por omissão de resultados em cada síntese."),
    ("22", "Discussão — Certeza da evidência", "Certeza da evidência de cada desfecho."),
    ("23a", "Discussão — Resumo dos achados", "Interpretação geral no contexto de outras evidências."),
    ("23b", "Discussão — Limitações da evidência", "Limitações da evidência incluída."),
    ("23c", "Discussão — Limitações desta revisão", "Limitações do processo da revisão."),
    ("23d", "Discussão — Implicações", "Implicações para prática, política e pesquisa."),
    ("24a", "Métodos — Protocolo e registro", "Registro e número; ou declaração de ausência de registro."),
    ("24b", "Métodos — Protocolo e registro", "Onde o protocolo pode ser acessado; ou declaração de ausência."),
    ("24c", "Métodos — Desvios do protocolo", "Alterações em relação ao que foi planejado."),
    ("25", "Financiamento e conflitos", "Fontes de financiamento e papel dos financiadores."),
    ("26", "Financiamento e conflitos", "Conflitos de interesse."),
    ("27", "Disponibilidade dos dados", "Disponibilidade de dados, código e outros materiais."),
]

SECOES = [
    ("# Resumo {.unnumbered}", None),
    (None, "00-resumo.qmd"),
    (None, "01-introducao.qmd"),
    (None, "02-metodos.qmd"),
    (None, "03-resultados-gerais.qmd"),
    ("## Fluidoterapia", None),
    (None, "04a-volemia-pre-operatoria.qmd"),
    (None, "04b-tipo-de-cristaloide.qmd"),
    (None, "04c-volume-metas-hemodinamicas.qmd"),
    (None, "04d-pos-operatorio-coloides-acidobase.qmd"),
    ("## Diureticoterapia", None),
    (None, "05a-diureticos-de-alca.qmd"),
    (None, "05b-manitol-fst-outros.qmd"),
    (None, "06-integracao.qmd"),
    (None, "08-grade.qmd"),
    (None, "07-discussao.qmd"),
    ("# Apêndices {.unnumbered}", None),
    (None, "09-prisma-checklist.qmd"),
    (None, "10a-apendice-caracteristicas.qmd"),
    (None, "10b-apendice-risco-de-vies.qmd"),
    (None, "10c-apendice-proveniencia.qmd"),
    (None, "10d-apendice-excluidos.qmd"),
    (None, "10e-apendice-metanalise.qmd"),
]


def main() -> None:
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    sec = out / "sections"
    sec.mkdir(parents=True, exist_ok=True)
    c = json.loads((data / "prisma_counts.json").read_text())
    meta = json.loads((data / "meta_results.json").read_text())

    # ---- lista de verificacao PRISMA
    L = ["## Apêndice F. Lista de verificação PRISMA 2020", "",
         "Cada item do PRISMA 2020 e onde ele é atendido. Um item marcado como **não atendido** indica uma lacuna "
         "real desta revisão, e não uma formalidade.", "",
         "| Item | Descrição | Onde | Situação |", "|---|---|---|---|"]
    nao = {
        "7": ("Métodos — Busca", "Parcial: a estratégia completa de cada base está em `data/search_strategy.md`, "
              "no repositório, e não impressa no manuscrito."),
        "14": ("Métodos — Síntese", "Não atendido: não houve avaliação formal de viés de publicação (funnel plot, "
               "teste de Egger), por número insuficiente de estudos em cada síntese."),
        "24a": ("Métodos — Protocolo", "Parcial: a revisão não foi registrada em PROSPERO; o protocolo está no "
                "repositório e foi redigido durante a execução."),
    }
    for item, onde, desc in PRISMA:
        if item in nao:
            onde2, sit = nao[item]
            L.append(f"| {item} | {desc} | {onde2} | {sit} |")
        else:
            L.append(f"| {item} | {desc} | {onde} | Atendido |")
    L += ["", "Modelo: Page MJ, McKenzie JE, Bossuyt PM, et al. The PRISMA 2020 statement: an updated guideline for "
          "reporting systematic reviews. *BMJ*. 2021;372:n71.", ""]
    (sec / "09-prisma-checklist.qmd").write_text("\n".join(L) + "\n")

    # ---- documento principal
    TIT_FIG = {
        "F1_cristaloide_balanceado_dgf":
            "Cristaloide balanceado versus soro fisiológico 0,9%, para função tardia do enxerto",
        "F2_terapia_guiada_metas_dgf":
            "Terapia hemodinâmica guiada por metas versus conduta convencional, para função tardia do enxerto",
        "D1_diuretico_alca_dgf":
            "Diurético de alça perioperatório versus ausência de diurético, para função tardia do enxerto",
    }

    def d2(x):
        return f"{x:.2f}".replace(".", ",")

    def cap_meta(cid):
        v = meta[cid]
        p = v["primary"]
        return (f"{TIT_FIG[cid]}. Metanálise exploratória de efeitos aleatórios: {v['k']} estudos, "
                f"RR {d2(p['est'])} (IC 95% {d2(p['ci_low'])} a {d2(p['ci_high'])}), I² = {v['I2']:.0f}%.")

    # A ORDEM IMPORTA: o texto das secoes ja cita "Figura 1" a "Figura 5" nesta sequencia.
    FIG = {
      "prisma": ("figures/prisma_2020.pdf",
                 "Fluxograma PRISMA 2020. De {} registros identificados nas bases e {} relatos da busca por "
                 "citações, {} estudos ({} relatos) foram incluídos.".format(
                     f"{c['identified_db']:,}".replace(",", "."), c["cs_identified"],
                     c["studies_included"], c["reports_included"])),
      "f1": ("figures/forest_F1_cristaloide_balanceado_dgf.pdf", cap_meta("F1_cristaloide_balanceado_dgf")),
      "f2": ("figures/forest_F2_terapia_guiada_metas_dgf.pdf", cap_meta("F2_terapia_guiada_metas_dgf")),
      "d1": ("figures/forest_D1_diuretico_alca_dgf.pdf", cap_meta("D1_diuretico_alca_dgf")),
      "rob": ("figures/risco_de_vies.pdf",
              "Risco de viés por domínio nos relatos incluídos, com a ferramenta própria de cada desenho: RoB 2 "
              "para ensaios randomizados, ROBINS-I V2 para estudos não randomizados, QUADAS-2 para acurácia "
              "prognóstica e AMSTAR-2 para revisões sistemáticas."),
    }

    # cada figura vem logo depois da secao que a cita, na ordem em que o texto a numera
    APOS = {
        "03-resultados-gerais.qmd": ["prisma"],
        "04b-tipo-de-cristaloide.qmd": ["f1"],
        "04c-volume-metas-hemodinamicas.qmd": ["f2"],
        "05a-diureticos-de-alca.qmd": ["d1"],
        "10b-apendice-risco-de-vies.qmd": ["rob"],
    }
    body = []
    for head, f in SECOES:
        if head:
            body.append(head + "\n")
            continue
        if (sec / f).exists():
            body.append("{{< include sections/" + f + " >}}\n")
        else:
            body.append(f"<!-- secao ausente: {f} -->\n")
        for lab in APOS.get(f, []):
            caminho, cap = FIG[lab]
            body.append(f"![{cap}]({caminho}){{#fig-{lab} width=100%}}\n")

    qmd = f"""---
title: "Fluidoterapia e diureticoterapia perioperatórias no transplante renal para prevenção da função tardia do enxerto"
subtitle: "Revisão sistemática — material de uso exclusivamente educacional"
lang: pt-BR
date: 2026-12-23
date-format: "D [de] MMMM [de] YYYY"
abstract-title: "Resumo"
bibliography: references.bib
csl: american-medical-association.csl
link-citations: true
format:
  pdf:
    documentclass: scrartcl
    papersize: a4
    geometry: [top=2.5cm, bottom=2.5cm, left=2.5cm, right=2.5cm]
    toc: true
    toc-title: "Sumário"
    number-sections: true
    fontsize: 11pt
    linestretch: 1.35
    colorlinks: true
    fig-pos: "H"
    keep-tex: false
  docx:
    toc: true
    toc-title: "Sumário"
    number-sections: true
  html:
    theme: cosmo
    toc: true
    toc-title: "Sumário"
    number-sections: true
    embed-resources: true
---

::: {{.callout-important title="Finalidade e limites deste documento"}}
Este material foi produzido para **estudo e discussão acadêmica**. Não é protocolo assistencial, diretriz nem
recomendação de conduta, e não substitui o protocolo da equipe de transplante.

A revisão foi executada por agentes de inteligência artificial do mesmo modelo, **sem conferência humana** das
decisões de triagem, elegibilidade, extração e risco de viés. Parte substancial dos dados foi extraída apenas de
resumos, e alguns vieram da descrição do estudo em outra revisão sistemática. O Apêndice C registra a procedência de
cada dado e a seção *Limitações desta revisão* detalha o que isso compromete. **Confira na fonte original qualquer
número que pretenda citar.**
:::

{''.join(body)}

# Financiamento e conflitos de interesse {{.unnumbered}}

Esta revisão não recebeu financiamento. Não há conflitos de interesse a declarar.

# Disponibilidade dos dados e do código {{.unnumbered}}

Todos os dados estruturados (registros avaliados, decisões de triagem e elegibilidade, extrações, julgamentos de risco
de viés, GRADE e entradas das metanálises) e todo o código que produziu as figuras, as tabelas e este documento estão
no repositório da revisão, no diretório `revisao-sistematica-dgf/`. Textos integrais, resumos de editoras e citações
literais longas dos artigos não são distribuídos, por direitos autorais.

# Referências {{.unnumbered}}

::: {{#refs}}
:::
"""
    (out / "revisao-dgf.qmd").write_text(qmd)
    print("revisao-dgf.qmd |", len(qmd) // 1024, "KB | secoes referidas:",
          sum(1 for _, f in SECOES if f and (sec / f).exists()), "de", sum(1 for _, f in SECOES if f))
    falta = [f for _, f in SECOES if f and not (sec / f).exists()]
    if falta:
        print("ainda ausentes:", falta)


if __name__ == "__main__":
    main()
