"""Monta os lotes da etapa de elegibilidade.

Fonte de texto por registro, em ordem de preferencia:
  1. PDF no Google Drive (corpus de referencia ou pasta de envios do solicitante)
  2. texto integral em acesso aberto baixado do Europe PMC
  3. apenas resumo

Uso: python build_elig_batches.py <dir_data> <dir_trabalho> [--only rid1,rid2,...] [--prefix X]
  <dir_trabalho> contem: fulltext/_index.json, drive_map.json (pmid -> fileId),
                         user_drive.json (lista de {fileId, title} da pasta de envios)
Saida: <dir_trabalho>/elig/batch_<prefix><NNN>.json e <dir_trabalho>/elig/sources.json
"""

from __future__ import annotations

import json
import random
import re
import sys
import unicodedata
from pathlib import Path


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def match_user_files(user_files: list[dict], recs: dict[str, dict]) -> dict[str, dict]:
    """Casa nome de arquivo (ex.: 'michael-g-collins-balanced-crystalloid-solution-versus.pdf')
    com um registro: sobrenome do primeiro autor + inicio do titulo, ou DOI no nome."""
    out: dict[str, dict] = {}
    for f in user_files:
        fn = norm(re.sub(r"\.pdf$", "", f["title"], flags=re.I))
        fn_tokens = fn.split()
        best, best_score = None, 0.0
        for rid, r in recs.items():
            title_tokens = norm(r["title"]).split()
            if not title_tokens:
                continue
            surname = norm((r.get("authors") or [""])[0].split(",")[0]).split()
            doi = norm(r.get("doi") or "")
            score = 0.0
            if doi and doi.replace(" ", "") in fn.replace(" ", ""):
                score = 10.0
            else:
                # maior prefixo do titulo presente, em ordem, no nome do arquivo
                joined = " " + " ".join(fn_tokens) + " "
                k = 0
                for n in range(min(len(title_tokens), 12), 1, -1):
                    if " " + " ".join(title_tokens[:n]) + " " in joined:
                        k = n
                        break
                has_author = bool(surname) and all(s in fn_tokens for s in surname)
                year_ok = str(r.get("year") or "") in fn_tokens
                if k >= 3:
                    score = k + (2 if has_author else 0)
                elif has_author and (year_ok or k >= 2):
                    # 'Autor_ano.pdf': exige autor + ano e unicidade (resolvida abaixo)
                    score = 2.5 + (1 if year_ok else 0) + k
            if score > best_score:
                best, best_score = rid, score
            elif score == best_score and score > 0:
                best = None if score < 5 else best  # empate em casamento fraco -> ambiguo
        if best and best_score >= 3.5:
            out[best] = {"type": "drive", "fileId": f["fileId"], "origin": "envio_usuario", "file": f["title"],
                         "match_score": best_score}
    return out


def main() -> None:
    data_dir, work = Path(sys.argv[1]), Path(sys.argv[2])
    only, prefix = None, ""
    for i, a in enumerate(sys.argv):
        if a == "--only":
            only = set(sys.argv[i + 1].split(","))
        if a == "--prefix":
            prefix = sys.argv[i + 1]

    recs = {r["rid"]: r for r in json.loads((data_dir / "records_assessed.json").read_text())}
    screen = {r["rid"]: r for r in json.loads((data_dir / "screening_title_abstract.json").read_text())}
    cands = [rid for rid, s in screen.items() if s["ta_status"] == "avanca"]
    ft_index = json.loads((work / "fulltext" / "_index.json").read_text())
    drive_map = json.loads((work / "drive_map.json").read_text())
    uf = work / "user_drive.json"
    user_files = json.loads(uf.read_text()) if uf.exists() else []
    user_match = match_user_files(user_files, {rid: recs[rid] for rid in cands})

    sources: dict[str, dict | None] = {}
    for rid in cands:
        r = recs[rid]
        pm = str(r.get("pmid") or "")
        if rid in user_match:
            sources[rid] = user_match[rid]
        elif pm in drive_map:
            sources[rid] = {"type": "drive", "fileId": drive_map[pm], "origin": "corpus_referencia"}
        elif ft_index.get(rid, {}).get("status") == "fulltext":
            sources[rid] = {"type": "file", "path": ft_index[rid]["path"], "origin": "europepmc_oa",
                            "pmcid": ft_index[rid].get("pmcid")}
        else:
            sources[rid] = None
    elig = work / "elig"
    (elig / "out").mkdir(parents=True, exist_ok=True)
    (elig / "sources.json").write_text(json.dumps(sources, ensure_ascii=False, indent=1))

    todo = [rid for rid in cands if only is None or rid in only]
    rng = random.Random(20261223)
    with_ft = [rid for rid in todo if sources[rid]]
    without = [rid for rid in todo if not sources[rid]]
    rng.shuffle(with_ft)
    rng.shuffle(without)
    batches = [with_ft[i:i + 3] for i in range(0, len(with_ft), 3)] + \
              [without[i:i + 8] for i in range(0, len(without), 8)]
    ids = []
    for n, b in enumerate(batches, 1):
        bid = f"{prefix}{n:03d}"
        ids.append(bid)
        payload = []
        for rid in b:
            r = recs[rid]
            au = r.get("authors") or []
            src = sources[rid]
            payload.append({
                "rid": rid, "title": r["title"], "authors": "; ".join(au[:3]) + (" et al." if len(au) > 3 else ""),
                "year": r.get("year"), "journal": r.get("journal"), "pub_types": r.get("pub_types"),
                "language": r.get("language"),
                "abstract": (r.get("abstract") or "")[:4500] or "(SEM RESUMO DISPONIVEL)",
                "fulltext": ({k: v for k, v in src.items() if k in ("type", "fileId", "path")} if src else None),
            })
        (elig / f"batch_{bid}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1))
    from collections import Counter
    print("candidatos:", len(cands), "| neste lote:", len(todo))
    print("fonte:", Counter((s or {}).get("origin", "apenas_resumo") for rid, s in sources.items() if rid in set(todo)))
    print("envios do usuario casados:", {rid: (m["file"], m["match_score"]) for rid, m in user_match.items()})
    print("lotes:", len(batches), "| com texto integral:", (len(with_ft) + 2) // 3, "| so resumo:", (len(without) + 7) // 8)
    (elig / f"batch_ids_{prefix or 'main'}.json").write_text(json.dumps(ids))


if __name__ == "__main__":
    main()
