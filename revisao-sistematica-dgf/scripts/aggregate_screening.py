"""Estagio 4.5 (triagem titulo/resumo): consolida as decisoes dos dois revisores.

Regra: segue para a etapa de elegibilidade o registro que os DOIS revisores
marcaram como include/maybe; e excluido o que os DOIS excluiram; os discordantes
seguem para a etapa de elegibilidade (regra de sensibilidade), salvo adjudicacao.

Uso:  python aggregate_screening.py <dir_triagem> <dir_data> [<dir_adjudicacao>]
"""

from __future__ import annotations

import glob
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

VALID_DEC = {"include", "maybe", "exclude"}


def advance(x: dict) -> bool:
    return x["decision"] in ("include", "maybe")


def kappa(pairs: list[tuple[bool, bool]]) -> float:
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    pa = sum(a for a, _ in pairs) / n
    pb = sum(b for _, b in pairs) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def load(screen_dir: Path) -> tuple[dict, list[str]]:
    dec: dict[str, dict] = defaultdict(dict)
    problems: list[str] = []
    batches = sorted(glob.glob(str(screen_dir / "batch_*.json")))
    for bf in batches:
        b = re.search(r"batch_(\d+)\.json", bf).group(1)  # type: ignore[union-attr]
        src = {r["rid"] for r in json.loads(Path(bf).read_text())}
        for rev in ("A", "B"):
            f = screen_dir / "out" / f"batch_{b}_{rev}.json"
            if not f.exists():
                problems.append(f"{b}{rev}: arquivo ausente")
                continue
            try:
                arr = json.loads(f.read_text())
            except Exception as e:  # noqa: BLE001
                problems.append(f"{b}{rev}: JSON invalido ({str(e)[:50]})")
                continue
            got = {}
            for x in arr:
                if x.get("rid") in src and x.get("decision") in VALID_DEC:
                    got[x["rid"]] = x
            if set(got) != src:
                problems.append(f"{b}{rev}: {len(src - set(got))} registros sem decisao valida")
            for rid, x in got.items():
                dec[rid][rev] = x
    return dec, problems


def main(screen_dir: Path, data_dir: Path, adj_dir: Path | None) -> None:
    dec, problems = load(screen_dir)
    if problems:
        print("PROBLEMAS:", problems)
    records = {r["rid"]: r for r in json.loads((data_dir / "records_assessed.json").read_text())}
    missing = [rid for rid in records if len(dec.get(rid, {})) < 2]
    print(f"registros: {len(records)} | com dois revisores: {len(records) - len(missing)} | incompletos: {len(missing)}")

    adj = {}
    if adj_dir and adj_dir.exists():
        for f in glob.glob(str(adj_dir / "adj_*.json")):
            for x in json.loads(Path(f).read_text()):
                if x.get("decision") in VALID_DEC:
                    adj[x["rid"]] = x

    rows, pairs = [], []
    for rid, r in records.items():
        d = dec.get(rid, {})
        if len(d) < 2:
            continue
        a, b = d["A"], d["B"]
        pairs.append((advance(a), advance(b)))
        if advance(a) and advance(b):
            status, how = "avanca", "consenso"
        elif not advance(a) and not advance(b):
            status, how = "excluido", "consenso"
        elif rid in adj:
            status, how = ("avanca" if advance(adj[rid]) else "excluido"), "adjudicado"
        else:
            # regra de sensibilidade: discordancia na triagem de titulo/resumo -> segue para elegibilidade
            status, how = "avanca", "discordante_avanca"
        final_reason = None
        if status == "excluido":
            if how == "adjudicado":
                final_reason = adj[rid].get("reason")
            else:
                final_reason = a["reason"] if a["reason"] == b["reason"] else f"{a['reason']}/{b['reason']}"
        rows.append({
            "rid": rid, "pmid": r.get("pmid"), "doi": r.get("doi"), "title": r["title"], "year": r.get("year"),
            "journal": r.get("journal"), "quartile": r.get("journal_quartile"),
            "quality_gate_pass": r.get("quality_gate_pass"),
            "A": {k: a.get(k) for k in ("decision", "reason", "domain", "design", "context", "note")},
            "B": {k: b.get(k) for k in ("decision", "reason", "domain", "design", "context", "note")},
            "adjudication": ({k: adj[rid].get(k) for k in ("decision", "reason", "domain", "design", "context", "note")}
                             if rid in adj else None),
            "ta_status": status, "ta_how": how, "ta_exclusion_reason": final_reason,
            "context_flag": bool(a.get("context") or b.get("context") or (adj.get(rid, {}).get("context"))),
        })

    (data_dir / "screening_title_abstract.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    c = Counter(pairs)
    n = len(pairs)
    stats = {
        "n_screened": n,
        "both_advance": c[(True, True)], "both_exclude": c[(False, False)],
        "discordant": c[(True, False)] + c[(False, True)],
        "raw_agreement": round((c[(True, True)] + c[(False, False)]) / n, 4) if n else None,
        "cohen_kappa": round(kappa(pairs), 3) if n else None,
        "status": dict(Counter(r["ta_status"] for r in rows)),
        "how": dict(Counter(r["ta_how"] for r in rows)),
        "exclusion_reasons_consensus_or_adjudicated": dict(Counter(
            (r["ta_exclusion_reason"] or "").split("/")[0] for r in rows if r["ta_status"] == "excluido").most_common()),
        "context_flagged_excluded": sum(1 for r in rows if r["ta_status"] == "excluido" and r["context_flag"]),
        "advance_by_gate": dict(Counter(
            ("Q1/Q2 ou sem metrica" if r["quality_gate_pass"] else "Q3/Q4") for r in rows if r["ta_status"] == "avanca")),
    }
    (data_dir / "screening_title_abstract_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2))
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else None)
