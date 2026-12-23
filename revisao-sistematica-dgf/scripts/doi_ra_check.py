"""Para os DOIs que o CrossRef nao confirmou: agencia de registro (doi.org/ra) e resolucao do handle (doi.org).

Uso: python doi_ra_check.py <data>   -> <data>/doi_registration_check.json
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

UA = {"User-Agent": "lit-review-edu/1.0 (mailto:anonymous)"}


def get(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read()


data = Path(sys.argv[1])
cache = json.loads((data / "crossref_cache.json").read_text())
out = []
for rid, x in sorted(cache.items()):
    if not x.get("doi") or x.get("verified"):
        continue
    doi = x["doi"]
    ra = json.loads(get(f"https://doi.org/ra/{doi}")[1])[0].get("RA")
    h = json.loads(get(f"https://doi.org/api/handles/{doi}")[1])
    cr = None
    try:
        cr = get(f"https://api.crossref.org/works/{doi}")[0]
    except Exception as e:  # noqa: BLE001
        cr = getattr(e, "code", str(e))
    out.append({"rid": rid, "doi": doi, "registration_agency": ra, "doi_org_resolves": h.get("responseCode") == 1, "crossref_http": cr})
    time.sleep(3)
(data / "doi_registration_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
for o in out:
    print(o)
