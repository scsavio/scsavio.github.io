"""Blocos de conceito da estratégia de busca (skill brainstorm-topic, passo 2).

Cada bloco e definido uma unica vez aqui e reutilizado por todas as bases,
para que as strings relatadas nos Metodos sejam exatamente as executadas.
"""

# --- A. Populacao: transplante renal -------------------------------------
A_MESH = ['"Kidney Transplantation"[Mesh]']
A_TIAB = ["kidney transplant*", "renal transplant*", "kidney graft*", "renal graft*",
          "kidney allograft*", "renal allograft*", "kidney recipient*", "renal recipient*"]

# --- B. Desfecho: funcao inicial do enxerto ------------------------------
B_MESH = ['"Delayed Graft Function"[Mesh]']
B_TIAB = ["delayed graft function", "DGF", "slow graft function", "early graft function",
          "immediate graft function", "initial graft function", "primary nonfunction",
          "primary non-function", "graft function", "allograft function",
          "early renal function", "early kidney function", "post-transplant dialysis",
          "posttransplant dialysis"]

# --- C1. Intervencao: fluidoterapia / estado volemico --------------------
C1_MESH = ['"Fluid Therapy"[Mesh]', '"Crystalloid Solutions"[Mesh]', '"Isotonic Solutions"[Mesh]',
           '"Saline Solution"[Mesh]', '"Ringer\'s Lactate"[Mesh]', '"Plasma Substitutes"[Mesh]',
           '"Hydroxyethyl Starch Derivatives"[Mesh]', '"Water-Electrolyte Balance"[Mesh]',
           '"Central Venous Pressure"[Mesh]', '"Hemodynamic Monitoring"[Mesh]']
C1_TIAB = ["fluid therap*", "fluid management", "fluid administration", "fluid balance",
           "fluid overload", "fluid resuscitation", "fluid regimen*", "fluid replacement",
           "fluid restriction", "fluid responsiveness", "intravenous fluid*", "iv fluid*",
           "hydration", "volume expansion", "volume status", "volume overload",
           "volume loading", "hypervolemi*", "hypervolaemi*", "hypovolemi*", "hypovolaemi*",
           "crystalloid*", "colloid*", "normal saline", "0.9% saline", "isotonic saline",
           "balanced solution*", "balanced crystalloid*", "plasma-lyte", "plasmalyte",
           "ringer*", "hydroxyethyl starch", "albumin infusion", "albumin administration",
           "human albumin", "goal-directed", "goal directed", "central venous pressure",
           "stroke volume variation", "pulse pressure variation", "bioimpedance",
           "dry weight"]

# --- C2. Intervencao: diureticoterapia -----------------------------------
C2_MESH = ['"Diuretics"[Mesh]', '"Furosemide"[Mesh]', '"Mannitol"[Mesh]',
           '"Sodium Potassium Chloride Symporter Inhibitors"[Mesh]']
C2_TIAB = ["diuretic*", "furosemide", "frusemide", "mannitol", "bumetanide", "torsemide",
           "torasemide", "furosemide stress test"]

# --- C3. Intervencao: preparo volemico pre-operatorio --------------------
C3_TIAB = ["pretransplant dialysis", "pre-transplant dialysis", "pretransplant hemodialysis",
           "pre-transplant hemodialysis", "pretransplant haemodialysis",
           "pre-transplant haemodialysis", "preoperative dialysis", "preoperative hemodialysis",
           "preoperative haemodialysis", "ultrafiltration"]

# --- D. Contexto perioperatorio (usado so na variante sensivel) ----------
D_MESH = ['"Perioperative Care"[Mesh]', '"Intraoperative Care"[Mesh]', '"Postoperative Care"[Mesh]',
          '"Perioperative Period"[Mesh]']
D_TIAB = ["perioperative", "peri-operative", "intraoperative", "intra-operative",
          "postoperative", "post-operative", "preoperative", "pre-operative",
          "early post-transplant", "early posttransplant"]


def _tiab(terms):
    return " OR ".join(f'"{t}"[tiab]' if " " in t or "-" in t or "%" in t else f"{t}[tiab]" for t in terms)


def pubmed_block(mesh, tiab):
    parts = list(mesh) + [_tiab(tiab)]
    return "(" + " OR ".join(parts) + ")"


def pubmed_queries():
    A = pubmed_block(A_MESH, A_TIAB)
    B = pubmed_block(B_MESH, B_TIAB)
    C1 = pubmed_block(C1_MESH, C1_TIAB)
    C2 = pubmed_block(C2_MESH, C2_TIAB)
    C3 = pubmed_block([], C3_TIAB)
    D = pubmed_block(D_MESH, D_TIAB)
    C = f"({C1} OR {C2} OR {C3})"
    animals = 'NOT ("Animals"[Mesh] NOT "Humans"[Mesh])'
    return {
        "A": A, "B": B, "C1": C1, "C2": C2, "C3": C3, "D": D,
        "S1_especifica (A AND C AND B)": f"{A} AND {C} AND {B} {animals}",
        "S2_sensivel (A AND C AND (B OR D))": f"{A} AND {C} AND ({B} OR {D}) {animals}",
        "S3_ampla (A AND C)": f"{A} AND {C} {animals}",
        "fluidos (A AND C1 AND B)": f"{A} AND {C1} AND {B} {animals}",
        "diureticos (A AND C2 AND B)": f"{A} AND {C2} AND {B} {animals}",
        "pre-op (A AND C3 AND B)": f"{A} AND {C3} AND {B} {animals}",
    }


# ---------------------------------------------------------------------------
# Traducao dos mesmos blocos para bases sem MeSH nem truncagem em frase
# (Europe PMC e OpenAlex): cada termo truncado vira suas variantes explicitas.
# ---------------------------------------------------------------------------
_EXPAND = {
    "transplant*": ["transplant", "transplants", "transplantation"],
    "graft*": ["graft", "grafts"], "allograft*": ["allograft", "allografts"],
    "recipient*": ["recipient", "recipients"], "therap*": ["therapy", "therapies"],
    "regimen*": ["regimen", "regimens"], "fluid*": ["fluid", "fluids"],
    "hypervolemi*": ["hypervolemia", "hypervolemic"], "hypervolaemi*": ["hypervolaemia", "hypervolaemic"],
    "hypovolemi*": ["hypovolemia", "hypovolemic"], "hypovolaemi*": ["hypovolaemia", "hypovolaemic"],
    "crystalloid*": ["crystalloid", "crystalloids"], "colloid*": ["colloid", "colloids"],
    "solution*": ["solution", "solutions"], "ringer*": ["ringer", "ringers", "ringer's"],
    "diuretic*": ["diuretic", "diuretics"],
}


def expand(term):
    words = term.split()
    last = words[-1]
    if last in _EXPAND:
        return [" ".join(words[:-1] + [v]) for v in _EXPAND[last]]
    assert "*" not in term, term
    return [term]


def text_block(tiab, field=None):
    terms = [v for t in tiab for v in expand(t)]
    q = " OR ".join(f'"{t}"' for t in terms)
    return f"{field}:({q})" if field else f"({q})"


def europepmc_query(variant="S2"):
    f = lambda terms: "(" + text_block(terms, "TITLE") + " OR " + text_block(terms, "ABSTRACT") + ")"
    A, B, D = f(A_TIAB), f(B_TIAB), f(D_TIAB)
    C = "(" + " OR ".join([f(C1_TIAB), f(C2_TIAB), f(C3_TIAB)]) + ")"
    tail = ' NOT SRC:PAT'
    if variant == "S1":
        return f"{A} AND {C} AND {B}{tail}"
    return f"{A} AND {C} AND ({B} OR {D}){tail}"


def openalex_query(variant="S2"):
    A, B, D = text_block(A_TIAB), text_block(B_TIAB), text_block(D_TIAB)
    C = "(" + " OR ".join([text_block(C1_TIAB), text_block(C2_TIAB), text_block(C3_TIAB)]) + ")"
    if variant == "S1":
        return f"{A} AND {C} AND {B}"
    return f"{A} AND {C} AND ({B} OR {D})"
