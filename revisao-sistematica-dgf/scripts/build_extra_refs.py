"""Monta data/extra_refs.json: referencias de metodo e de contexto (nao sao estudos incluidos).

Tres origens, declaradas em "verified_by" em cada entrada:
  crossref  -> metadados lidos da API do CrossRef para o DOI (data/crossref_method_refs.json)
  documento -> dados bibliograficos impressos no proprio documento-fonte (corpus de referencia do solicitante)
  registro  -> registro recuperado pela busca desta revisao (data/records_assessed.json), DOI validado

Uso: python build_extra_refs.py <dir_data>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from build_bib import make_key, surname_first  # noqa: E402

# DOIs conferidos no CrossRef (titulo retornado confere com o trabalho pretendido)
CROSSREF = ["PRISMA2020", "PRISMA_S", "RoB2", "ROBINS_I", "QUADAS2", "AMSTAR2", "GRADE", "SWiM", "LandisKoch",
            "Mallon2013", "Yarlagadda2008", "Yarlagadda2009", "Siedlecki2011", "Chawla2013",
            "DerSimonian1986", "IntHout2014", "HigginsI2", "GRADEimprecision"]

# Registros da propria busca usados como contexto (diretrizes, consensos, inqueritos de pratica, protocolos)
CONTEXT_RIDS = {
    "R0414": "Consenso do Committee on Transplant Anesthesia da ASA sobre manejo de fluidos no transplante renal",
    "R0122": "Versao publicada da diretriz CARI sobre solucoes balanceadas no transplante renal",
    "R1104": "Revisao narrativa classica sobre fluidos perioperatorios no transplante renal",
    "R0604": "Revisao narrativa: manejo perioperatorio de fluidos no transplante renal ('black box')",
    "R1166": "Revisao (Lancet) sobre funcao tardia do enxerto",
    "R0549": "Inquerito de pratica perioperatoria no Reino Unido",
    "R0154": "Inquerito nacional de pratica perioperatoria nos Estados Unidos",
    "R0065": "Inquerito multidisciplinar canadense de cuidado perioperatorio",
    "R0466": "Inquerito canadense sobre uso de diureticos intraoperatorios",
    "R0234": "Inquerito nacional de pratica perioperatoria na China",
    "R0072": "Variacao de pratica na administracao intraoperatoria de cristaloides",
    "R0076": "Revisao: prevencao de DGF e papel do periodo perioperatorio",
    "R0066": "Revisao: manejo perioperatorio de fluidos no transplante renal",
    "R0081": "Protocolo de ensaio multicentrico: estrategia conservadora vs liberal de fluidos em criancas",
    "R0097": "Protocolo de ensaio: noradrenalina associada a terapia guiada por metas",
    "R0506": "Protocolo do BEST-Fluids",
    "R0349": "Protocolo do PLUTO (Plasma-Lyte em transplante renal pediatrico)",
    "R0581": "Protocolo do EPURE Transplant (eplerenona)",
    "R0428": "Editorial: salina no transplante renal",
    "R0186": "Inquerito internacional: anestesia e UTI no transplante renal pediatrico",
}

MANUAL = {
    "CARI2024Intravenous": {
        "entry_type": "misc", "authors": ["{CARI IV Fluids Working Group}"],
        "title": "Intravenous Fluids in Kidney Transplantation", "year": 2024,
        "howpublished": "CARI Guidelines (MAGICapp)", "note": "Date written: December 2024",
        "url": "https://app.magicapp.org/#/guideline/Lpmozn/section/nyxQmV",
        "desc": "Diretriz CARI 2024 (documento do corpus de referencia)", "verified_by": "documento"},
    "Breda2026EAU": {
        "entry_type": "book",
        "authors": ["Breda, A.", "Budde, K.", "Figueiredo, A.", "Lled{\\'o} Garc{\\'i}a, E.", "Olsburgh, J.", "Regele, H.",
                    "Boissier, R.", "Hevia, V.", "Rodr{\\'i}guez Faba, O.", "Zakri, R. H."],
        "title": "EAU Guidelines on Renal Transplantation", "year": 2026,
        "note": "Limited update March 2026. Edn. presented at the EAU Annual Congress London 2026",
        "isbn": "978-94-92671-32-5", "publisher": "EAU Guidelines Office", "address": "Arnhem, The Netherlands",
        "url": "http://uroweb.org/guidelines/compilations-of-all-guidelines/",
        "desc": "Diretriz EAU de transplante renal, atualizacao limitada de marco de 2026", "verified_by": "documento"},
    "KDIGO2012KDIGO": {
        "entry_type": "article",
        "authors": ["{Kidney Disease: Improving Global Outcomes (KDIGO) Acute Kidney Injury Work Group}"],
        "title": "KDIGO Clinical Practice Guideline for Acute Kidney Injury", "journal": "Kidney International Supplements",
        "year": 2012, "volume": "2", "pages": "1-138",
        "desc": "Diretriz KDIGO de lesao renal aguda (evidencia indireta; nao trata de transplante)", "verified_by": "documento"},
    "Tonshoff2026Perioperative": {
        "entry_type": "incollection", "authors": ["T{\\\"o}nshoff, Burkhard", "Westhoff, Jens H."],
        "title": "Perioperative volume and blood pressure management and concomitant medications",
        "booktitle": "Management of the paediatric kidney transplant recipient",
        "editor": "T{\\\"o}nshoff, Burkhard and Pape, Lars", "publisher": "heiBOOKS", "address": "Heidelberg", "year": 2026,
        "pages": "75-79", "doi": "10.11588/heibooks.1732.c25443",
        "desc": "Capitulo 3.1 do manual pediatrico GPN/ESPN/CERTAIN: volume e pressao arterial perioperatorios", "verified_by": "documento"},
    "Voet2026Anaesthesiological": {
        "entry_type": "incollection", "authors": ["Voet, Marieke", "Cornelissen, Marlies"],
        "title": "Anaesthesiological and perioperative management",
        "booktitle": "Management of the paediatric kidney transplant recipient",
        "editor": "T{\\\"o}nshoff, Burkhard and Pape, Lars", "publisher": "heiBOOKS", "address": "Heidelberg", "year": 2026,
        "pages": "51-59", "doi": "10.11588/heibooks.1732.c25439",
        "desc": "Capitulo 2.1 do manual pediatrico GPN/ESPN/CERTAIN: manejo anestesico e perioperatorio", "verified_by": "documento"},
    "ROBINSIV22025": {
        "entry_type": "misc", "authors": ["{ROBINS-I V2 development group}"],
        "title": "The Risk Of Bias In Non-randomized Studies -- of Interventions, Version 2 (ROBINS-I V2) assessment tool (for follow-up studies)",
        "year": 2025, "note": "Version of 20 November 2025", "url": "https://www.riskofbias.info",
        "desc": "Ferramenta ROBINS-I V2 (versao de 20 nov 2025)", "verified_by": "documento"},
    "Mohebbi2023Sodium": {
        "entry_type": "article",
        "authors": ["Mohebbi, Nilufar", "Ritter, Alexander", "Wiegand, Anna", "Graf, Nicole", "Dahdal, Suzan", "Sidler, Daniel",
                    "Arampatzis, Spyridon", "Hadaya, Karine", "Mueller, Thomas F.", "Wagner, Carsten A.", "W{\\\"u}thrich, Rudolf P."],
        "title": "Sodium bicarbonate for kidney transplant recipients with metabolic acidosis in Switzerland: a multicentre, randomised, single-blind, placebo-controlled, phase 3 trial",
        "journal": "Lancet", "year": 2023, "volume": "401", "pages": "557-567", "doi": "10.1016/S0140-6736(22)02606-X",
        "desc": "Preserve-Transplant: bicarbonato de sodio no receptor cronico com acidose (contexto; fora da janela perioperatoria)", "verified_by": "documento"},
    "Bouchard2009Fluid": {
        "entry_type": "article",
        "authors": ["Bouchard, Jos{\\'e}e", "Soroko, Sharon B.", "Chertow, Glenn M.", "Himmelfarb, Jonathan", "Ikizler, T. Alp",
                    "Paganini, Emil P.", "Mehta, Ravindra L."],
        "title": "Fluid accumulation, survival and recovery of kidney function in critically ill patients with acute kidney injury",
        "journal": "Kidney International", "year": 2009, "volume": "76", "pages": "422-427", "doi": "10.1038/ki.2009.159",
        "desc": "PICARD: acumulo de fluidos e desfechos na lesao renal aguda (evidencia indireta, fora do transplante)", "verified_by": "documento"},
}


def main() -> None:
    data = Path(sys.argv[1])
    out: dict[str, dict] = {}
    cr = json.loads((data / "crossref_method_refs.json").read_text())
    for label in CROSSREF:
        m = cr[label]
        authors = [f"{a['family']}, {a.get('given', '')}".strip(", ") if a.get("family") else "{" + a.get("name", "") + "}"
                   for a in (m.get("author") or [])]
        year = m["year"]
        e = {"entry_type": "article", "authors": authors, "title": m["title"], "journal": m["journal"], "year": year,
             "volume": m.get("volume"), "issue": m.get("issue"), "pages": m.get("page"), "doi": m["doi"],
             "desc": m["desc"], "verified_by": "crossref"}
        out[make_key(authors, year, m["title"])] = e
    recs = {r["rid"]: r for r in json.loads((data / "records_assessed.json").read_text())}
    for rid, desc in CONTEXT_RIDS.items():
        r = recs[rid]
        authors = [surname_first(a) for a in (r.get("authors") or [])]
        key = make_key(authors, r.get("year"), r["title"])
        if key in out:
            key += "b"
        out[key] = {"entry_type": "article", "authors": authors, "title": r["title"], "journal": r.get("journal"),
                    "year": r.get("year"), "volume": r.get("volume"), "issue": r.get("issue"), "pages": r.get("pages"),
                    "doi": r.get("doi"), "pmid": r.get("pmid"), "desc": desc, "verified_by": "registro", "rid": rid}
    for k, e in MANUAL.items():
        assert k not in out, k
        out[k] = e
    (data / "extra_refs.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for k, e in out.items():
        print(f"{k:34s} {e['verified_by']:9s} {e['desc'][:90]}")


if __name__ == "__main__":
    main()
