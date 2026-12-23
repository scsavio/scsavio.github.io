# Estado da revisão sistemática (23/12/2026, UTC)

**A revisão ainda não está pronta: o texto, a metanálise e a certeza da evidência (GRADE) não foram feitos.**
A execução parou na preparação da metanálise, quando um filtro de segurança do provedor do modelo interrompeu duas respostas seguidas. O trecho não foi refeito.

## Concluído

- Protocolo e busca (PubMed, Europe PMC, OpenAlex): 2.929 registros, 1.357 duplicatas, 1.572 triados.
- Elegibilidade: 295 relatos das bases e 14 da busca por citações.
- Incluídos: 170 estudos (173 relatos); 34 relatos aguardando classificação.
- Extração e risco de viés: 173 relatos; verificação independente em 172 (correções em 157).
- Fluxograma PRISMA 2020, bibliografia e planilha de estudos.

## Não feito

- Metanálise: `scripts/meta_analysis.py` está pronto e passou no autoteste; falta `data/meta_input.json`.
- GRADE, redação do manuscrito (Fluidoterapia e Diureticoterapia), auditoria PRISMA 2020 e renderização em PDF/DOCX/HTML.

## Ressalvas antes de usar

- Base da extração: 60 com texto integral, 102 só com o resumo, 11 com resumo ou título mais a descrição em revisão sistemática.
- Risco de viés: 1 de 55 avaliados pelo RoB 2 com baixo risco; 103 de 103 avaliados pelo ROBINS-I com risco grave ou crítico. Julgar a partir do resumo tende a piorar a nota.
- Triagem, extração e verificação foram feitas por agentes de IA do mesmo modelo, sem conferência humana.
- Sem Scopus, Embase e registros de ensaios (ClinicalTrials.gov, ICTRP); sem registro em PROSPERO.

## Estudos por pergunta (um estudo pode entrar em várias)

| Código | Pergunta | Estudos |
|---|---|---|
| Q1 | Volemia pré-operatória e diálise/ultrafiltração pré-transplante | 11 |
| Q2a | Tipo de cristaloide | 48 |
| Q2b | Volume, balanço e metas hemodinâmicas | 87 |
| Q2c | Hidratação pós-operatória e reposição de diurese | 17 |
| Q2d | Albumina e coloides | 16 |
| Q2e | Equilíbrio ácido-base e bicarbonato | 27 |
| Q3a | Diuréticos de alça | 22 |
| Q3b | Manitol | 12 |
| Q3c | Teste de estresse com furosemida e outros diuréticos | 4 |

## Onde está cada coisa

- `output/tables/estudos_incluidos.csv`: um relato por linha (abre no Excel).
- `output/figures/prisma_2020.png` e `.pdf`: fluxograma.
- `output/references.bib`: referências.
- `data/extraction.json` e `data/evidence/`: dados extraídos, por estudo e por pergunta.
- `scripts/` e `scripts/workflows/`: código. Os workflows apontam para arquivos temporários do ambiente, que não são versionados.
- Textos integrais, resumos e citações literais longas não são versionados (direitos autorais).
