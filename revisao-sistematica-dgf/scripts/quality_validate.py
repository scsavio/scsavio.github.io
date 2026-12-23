"""Estagios 3-4 da skill lit-review: qualidade de periodico e validacao de DOI.

- Quartil SJR pela planilha Scimago 2024 que acompanha a skill
  (assess_journal_quality); ISSN ausente da planilha -> estimativa via OpenAlex.
- Portao de qualidade da skill: Q1/Q2 (periodicos sem metrica sao mantidos).
- DOI validado pela handle API do doi.org (formato + resolucao).

Uso:  python quality_validate.py <diretorio_data> <repo_da_skill>
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from run_search import Record  # noqa: E402

from litreview.pipeline.journal_quality import ScimagoLookup, assess_journal_quality  # noqa: E402
from litreview.utils.doi_validator import is_valid_doi_format  # noqa: E402


async def handle_ok(client: httpx.AsyncClient, doi: str) -> tuple[bool, str]:
    """Primeiro passo de resolve_doi() da skill: handle API do doi.org.

    O segundo passo da skill (negociacao de conteudo em https://doi.org/<doi>)
    redireciona para hosts de editoras, bloqueados nesta rede; por isso a
    validacao aqui e formato + handle registrado, como descrito no SKILL.md.
    """
    if not await is_valid_doi_format(doi):
        return False, "formato"
    for attempt in range(4):
        try:
            r = await client.get(f"https://doi.org/api/handles/{doi}")
        except Exception:  # noqa: BLE001
            await asyncio.sleep(1 + attempt)
            continue
        if r.status_code == 200 and r.json().get("responseCode") == 1:
            return True, "ok"
        if r.status_code == 404:
            return False, "handle inexistente"
        await asyncio.sleep(1 + attempt)
    return False, "sem resposta"


async def validate_all(records: list[Record]) -> dict[str, str]:
    sem = asyncio.Semaphore(10)
    reasons: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=20) as client:
        async def one(r: Record) -> None:
            async with sem:
                ok, why = await handle_ok(client, r.doi)  # type: ignore[arg-type]
            r.doi_validated = ok
            reasons[r.doi] = why  # type: ignore[index]
        await asyncio.gather(*(one(r) for r in records if r.doi))
    return reasons


def main(data_dir: Path, skill_repo: Path) -> None:
    records = [Record(**d) for d in json.loads((data_dir / "records_dedup.json").read_text())]
    csv = next((skill_repo / "data").glob("scimago*.csv"))

    # origem do quartil (scimago vs estimativa OpenAlex)
    lookup = ScimagoLookup()
    lookup.load(csv)
    in_scimago = {id(r) for r in records if r.issn and lookup.lookup(r.issn)}

    passed = asyncio.run(assess_journal_quality(records, email="", scimago_csv=csv,
                                                min_quartile="Q2", strict=False))
    passed_ids = {id(r) for r in passed}
    for r in records:
        r.__dict__["_gate"] = id(r) in passed_ids

    qsrc = {}
    for r in records:
        if id(r) in in_scimago:
            qsrc[id(r)] = "scimago2024"
        elif r.journal_quartile and r.journal_quartile != "Unknown":
            qsrc[id(r)] = "openalex_estimado"
        else:
            qsrc[id(r)] = "sem_metrica"

    reasons = asyncio.run(validate_all(records))

    out = []
    for r in records:
        d = r.model_dump(mode="json")
        d["quartile_source"] = qsrc[id(r)]
        d["quality_gate_pass"] = id(r) in passed_ids
        d["doi_reason"] = reasons.get(r.doi, "sem DOI") if r.doi else "sem DOI"
        out.append(d)
    (data_dir / "records_assessed.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))

    n = len(out)
    gate_fail = [d for d in out if not d["quality_gate_pass"]]
    gate_pass = [d for d in out if d["quality_gate_pass"]]
    doi_bad = [d for d in gate_pass if d["doi"] and not d["doi_validated"]]
    summary = {
        "after_dedup": n,
        "quartile_distribution": dict(Counter(d["journal_quartile"] or "Unknown" for d in out)),
        "quartile_source": dict(Counter(d["quartile_source"] for d in out)),
        "quality_gate_pass": len(gate_pass),
        "quality_gate_fail_Q3_Q4": len(gate_fail),
        "doi_present": sum(1 for d in out if d["doi"]),
        "doi_valid": sum(1 for d in out if d["doi_validated"]),
        "doi_invalid_reasons": dict(Counter(d["doi_reason"] for d in out if d["doi"] and not d["doi_validated"])),
        "no_doi": sum(1 for d in out if not d["doi"]),
        "gate_pass_with_invalid_doi": len(doi_bad),
    }
    (data_dir / "quality_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Exemplos de DOI invalido:", [(d["doi"], d["doi_reason"]) for d in out if d["doi"] and not d["doi_validated"]][:8])


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
