"""Confere as chaves de citacao das secoes contra references.bib.

Imprime chaves citadas que nao existem na bibliografia, chaves da bibliografia nunca citadas,
e a contagem de citacoes por secao. Sai com codigo 1 se houver chave invalida.

Uso: python check_citations.py <out>
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

CITE = re.compile(r"(?<![\w`])@([A-Za-z][A-Za-z0-9_:.#$%&+?<>~/-]*)")
BIBKEY = re.compile(r"^@\w+\{([^,]+),", re.M)
# trechos onde um @ nao e citacao
XREF = re.compile(r"(fig|tbl|sec|eq|lst|thm|exm)-")
CODE = re.compile(r"`[^`]*`|```.*?```|^\s{4,}\S.*$", re.M | re.S)


def main() -> None:
    out = Path(sys.argv[1])
    bib = set(BIBKEY.findall((out / "references.bib").read_text()))
    usadas, por_secao, invalidas = Counter(), {}, {}
    for f in sorted((out / "sections").glob("*.qmd")):
        txt = CODE.sub(" ", f.read_text())
        # pandoc nao inclui pontuacao final na chave: "[@Chave]." cita "Chave"
        ks = [k.rstrip(".:,;-") for k in CITE.findall(txt)]
        por_secao[f.name] = len(ks)
        usadas.update(k for k in ks if not XREF.match(k))
        # @fig-, @tbl-, @sec-, @eq- sao referencias cruzadas do Quarto, nao citacoes
        ruins = sorted({k for k in ks if k not in bib and not XREF.match(k)})
        if ruins:
            invalidas[f.name] = ruins
    print(f"bibliografia: {len(bib)} entradas | citadas: {len(usadas)} chaves distintas, {sum(usadas.values())} citacoes")
    for n, c in por_secao.items():
        print(f"  {n:46s} {c:4d}")
    if invalidas:
        print("\nCHAVES INVALIDAS:")
        for n, ks in invalidas.items():
            print(" ", n, "->", ", ".join(ks))
    nunca = sorted(bib - set(usadas))
    print(f"\nentradas da bibliografia nunca citadas: {len(nunca)}")
    sys.exit(1 if invalidas else 0)


if __name__ == "__main__":
    main()
