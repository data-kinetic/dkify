"""classify.py — therapeutic area + indication per molecule (T080).

Live openFDA drug label → pharmacologic class + indication text → a therapeutic area and a
CT.gov-queryable condition. Unblocks successor/competitor detection (needs the indication) and
kills the "Unclassified" TA. Cited: the openFDA label is the source. GAP if no label.

[SECRT]: OPENFDA_API_KEY from Doppler.
"""
from __future__ import annotations
import json
import os
import re
import urllib.parse
import urllib.request

KEY = os.environ.get("OPENFDA_API_KEY", "")
UA = os.environ.get("SEC_USER_AGENT", "dk admin@datakinetic.com")

# pharm-class / indication keyword → therapeutic area (ordered; first hit wins). SPECIFIC areas first so
# a broad keyword can't steal them — e.g. "Tumor Necrosis Factor" (immunology) must NOT match Oncology's
# "tumor", and "diabetic macular edema" (ophthalmology) must NOT match Cardiometabolic's "diabet".
TA_RULES = [
    # eye-SPECIFIC only — bare "VEGF" also describes oncology anti-angiogenics (bevacizumab), so don't use it here
    ("Ophthalmology", r"macular degeneration|diabetic macular|macular edema|retinal|retinopathy|intravitreal|ophthalm|wet amd|\bamd\b|neovascular|uveitis|glaucoma"),
    ("Immunology", r"tumor necrosis factor|\btnf\b|janus kinase|\bjak\b|interleukin|\bil-?\d|immunomodul|psoria|rheumatoid|arthritis|crohn|colitis|atopic dermatitis|ankylosing|plaque"),
    ("Oncology", r"antineoplastic|antitumor|pd-1|pd-l1|programmed death|proteasome inhibitor|kinase inhibitor.*cancer|carcinoma|lymphoma|melanoma|myeloma|leukemia|oncolog|\bcancer\b|solid tumou?r|metastatic"),
    ("Gastro", r"irritable bowel|constipation|gastro|secretagogue"),
    ("Cardiometabolic", r"factor xa|anticoagul|sglt2|glp-1|dpp-4|arni|antihypertens|heart failure|type 2 diabet|cholesterol|statin|pcsk9|\blipid\b"),
    ("Neuro", r"anticonvuls|antiepilep|parkinson|alzheimer|multiple sclerosis|migraine|antidepress|antipsychotic|muscarinic"),
    ("Respiratory", r"corticosteroid.*inhal|bronchodil|asthma|copd|leukotriene"),
    ("Rare", r"orphan|enzyme replacement|\brare\b|cystic fibrosis|hemophilia|amyloidosis|transthyretin"),
    ("Vaccines", r"vaccine|immuniz"),
    ("Infectious", r"antiviral|antibacterial|antibiotic|antiretroviral|hepatitis|\bhiv\b|integrase"),
]


_SALT = re.compile(
    r"\b(sodium|potassium|hydrochlorides?|hcl|hydrobromide|maleate|mesylate|besylate|tosylate|"
    r"ditosylate|sulfate|hemisulfate|bisulfate|acetate|diacetate|citrate|tartrate|bitartrate|"
    r"fumarate|hemifumarate|succinate|phosphate|diphosphate|calcium|magnesium|sodium|zinc|"
    r"dihydrochloride|trihydrochloride|hydrate|monohydrate|dihydrate|trihydrate|hemihydrate|"
    r"anhydrous|bromide|chloride|dichloride|nitrate|nitrite|pamoate|valerate|propionate|"
    r"dipropionate|furoate|xinafoate|meglumine|trometamol|tromethamine|disoproxil|etexilate|"
    r"axetil|hippurate|embonate|decanoate|enanthate|palmitate|lactate|gluconate|glucuronate|"
    r"stearate|laurate|oleate|aspartate|diaspartate|arginine|lysine|olamine|"
    r"trifenatate|xifenatate|isethionate|edisylate|napadisylate|camsylate|camsilate|"
    r"etzadroxil|medoxomil|cilexetil|fosamil|alapivat|hexal|hyclate)\b", re.I)


def _norm_candidates(molecule, brand=None):
    """Lookup candidates for a molecule name (full-string FIRST, components LAST): salt-stripped INN →
    raw INN → then each combination component (split on '/', ';', ' and ', '+', salt-stripped). Full
    string first so a combination resolves to its OWN product label, not a same-component combo with a
    DIFFERENT class (e.g. 'canagliflozin; metformin' must not borrow a saxagliptin+metformin DPP-4
    label). Lifts openFDA recall on the ~45% of names with a salt/ester suffix or a combination."""
    seen, full, parts = set(), [], []

    def add(bucket, s):
        s = re.sub(r"\s+", " ", (s or "").strip(" -·,;/")).strip()
        if s and len(s) > 2 and s.lower() not in seen:
            seen.add(s.lower())
            bucket.append(s)

    raw = (molecule or "").strip()
    add(full, _SALT.sub("", raw))                            # clean INN FIRST (so 'tafamidis meglumine'
    add(full, raw)                                           # matches tafamidis, not the meglumine salt)
    comps = re.split(r"[;/+]| and ", raw)                    # combination → components (incl. '+')
    if len(comps) > 1:                                       # only treat as combination if it splits
        for part in comps:
            add(parts, _SALT.sub("", part))
            add(parts, part)
    return full + parts                                      # full string tried before single members


def _brand_candidates(brand):
    """Brand-name lookup candidates: full brand → brand minus a trailing dosage-form / device word
    (e.g. 'Anoro Ellipta' → 'Anoro', 'Striverdi Respimat' → 'Striverdi', 'Opana Er' → 'Opana')."""
    seen, out = set(), []

    def add(s):
        s = re.sub(r"\s+", " ", (s or "").strip(" -·,;/")).strip()
        if s and len(s) > 2 and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)

    b = (brand or "").strip()
    if not b:
        return out
    add(b)
    # strip a trailing device / dosage-form / suffix token so 'Brand Ellipta' also matches 'Brand'
    add(re.sub(r"\s+(Ellipta|Respimat|Inhaler|Xr|Er|Sr|Cr|Ls|Co-?Pack(?:aged)?|"
               r"\(?Copackaged\)?|Hfa|Aerosphere|Digihaler|Neohaler|Flexpen|Solostar)\b.*$",
               "", b, flags=re.I))
    return out


def _query(field, value):
    """One openFDA label query → first result or None. Value is wrapped in DOUBLE QUOTES so openFDA does
    exact-PHRASE matching, not loose token-OR — without this 'enfortumab vedotin' fuzzily matched a PD-1
    KEYTRUDA label (the ADC mislabel root cause). Keyless works (rate-limited); key used if present."""
    expr = field + ':"' + value.replace('"', "") + '"'
    url = ("https://api.fda.gov/drug/label.json?search=" + urllib.parse.quote(expr) +
           "&limit=1" + ("&api_key=" + KEY if KEY else ""))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            res = json.loads(r.read()).get("results") or []
            return res[0] if res else None
    except Exception:
        return None


def _label(molecule, brand=None):
    """Resolve an openFDA drug label for a molecule (and optional brand). EXACT-phrase at every step so a
    partial token never grabs the wrong drug (the ADC mislabel cause). Ordered so the product's OWN label
    wins before any single-component fallback that could lend the wrong class:
      1. FULL molecule string  → generic_name / brand_name / substance_name
      2. the actual BRAND name  → brand_name / generic_name  (resolves biologics e.g. Padcev→enfortumab)
      3. individual combination COMPONENTS → generic_name / brand_name / substance_name  (last resort)
    First hit wins. None → GAP (honest)."""
    seen, full, parts = set(), [], []                        # rebuild buckets so step 1 vs 3 stay separate
    raw = (molecule or "").strip()

    def push(bucket, s):
        s = re.sub(r"\s+", " ", (s or "").strip(" -·,;/")).strip()
        if s and len(s) > 2 and s.lower() not in seen:
            seen.add(s.lower())
            bucket.append(s)

    push(full, _SALT.sub("", raw))
    push(full, raw)
    comps = re.split(r"[;/+]| and ", raw)
    if len(comps) > 1:
        for part in comps:
            push(parts, _SALT.sub("", part))
            push(parts, part)

    for cand in full:                                        # 1. full product string, all fields
        for field in ("openfda.generic_name", "openfda.brand_name", "openfda.substance_name"):
            lab = _query(field, cand)
            if lab:
                return lab
    for bc in _brand_candidates(brand):                      # 2. the real brand (exact product)
        for field in ("openfda.brand_name", "openfda.generic_name"):
            lab = _query(field, bc)
            if lab:
                return lab
    for cand in parts:                                       # 3. single components, last resort
        for field in ("openfda.generic_name", "openfda.brand_name", "openfda.substance_name"):
            lab = _query(field, cand)
            if lab:
                return lab
    return None


# MoA tokens that name a generic mechanistic-interaction bucket rather than a therapeutic class.
# These are noise for a "drug class" string (e.g. PD-1 antibodies carry "Cell Surface Receptor
# Interactions" / "Endoglycosidase" MoA tags that truncated badly into "...Interactio"). Generic —
# matches the interaction/receptor-bucket family, not any single drug.
_CLASS_NOISE = re.compile(r"\b(?:cell surface receptor interactions?|"
                          r"receptor interactions?|endoglycosidase|"
                          r"\w+ interactions?|\w+ interactio)\b", re.I)  # also a truncated '...Interactio' tail
_CLASS_MAXLEN = 200  # generous so a single de-duped class string is not cut mid-word


def _clean_class_list(of):
    """openFDA EPC+MoA pharm-class tokens → a clean, de-duped, noise-filtered '; '-joined class
    string. Prefer EPC (the established-pharmacologic-class label); keep a MoA token only if it
    isn't pure mechanistic-interaction noise and isn't already represented by an EPC token. Never
    truncates mid-word — cuts on a whole-token boundary if the join exceeds the field limit."""
    epc = [re.sub(r"\s*\[(EPC|MoA)\]", "", c).strip() for c in of.get("pharm_class_epc", [])]
    moa = [re.sub(r"\s*\[(EPC|MoA)\]", "", c).strip() for c in of.get("pharm_class_moa", [])]

    def _key(t):                                           # normalize for de-dup: lowercase + drop a
        return re.sub(r"s\b", "", t.lower()).strip()       # trailing plural 's' so 'Inhibitor' (EPC)
                                                           # == 'Inhibitors' (MoA) → keep EPC, drop dup
    seen, out = set(), []
    for tok in epc + moa:                                  # EPC first so it wins the de-dup
        if not tok:
            continue
        if _CLASS_NOISE.search(tok):                       # drop mechanism-interaction noise & a
            continue                                       # truncated '...Interactio' tail, EPC or MoA
        k = _key(tok)
        if k in seen:                                      # same class (or its plural) already kept
            continue
        seen.add(k)
        out.append(tok)
    s = "; ".join(out)
    if len(s) <= _CLASS_MAXLEN:
        return s
    kept = []                                              # truncate on a '; ' token boundary
    for tok in out:
        cand = "; ".join(kept + [tok])
        if len(cand) > _CLASS_MAXLEN:
            break
        kept.append(tok)
    return "; ".join(kept)


TA_SET = ["Oncology", "Cardiometabolic", "Immunology", "Neuro", "Respiratory", "Gastro", "Rare",
          "Vaccines", "Infectious", "Ophthalmology", "Dermatology", "Hematology", "Endocrine",
          "Women's Health", "Other"]


def classify_agentic(molecules, batch=40):
    """Classify molecules → {molecule: (therapeutic_area, drug_class)} via the Claude cowork harness,
    batched. For an FDA-approved drug the therapeutic area is established fact (ATTRIBUTED, not a primary
    citation); an unrecognized molecule is left Unclassified. Robust to salts / combinations / rare drugs
    that the openFDA keyword path misses. The batch-classify prompt lives in the agent contract
    `.ci/agents/classifier.md` (batch mode), loaded by cowork.run — no inline prompt here."""
    from . import cowork
    out = {}
    uniq = [m for m in dict.fromkeys(molecules) if m]
    for i in range(0, len(uniq), batch):
        chunk = uniq[i:i + batch]
        d = cowork.run("classifier", {"molecules": chunk},
                       schema="classify-batch.schema.json", timeout=180) or {}
        for mol in chunk:
            rec = d.get(mol) or {}
            ta, cls = rec.get("ta", "Unclassified"), (rec.get("class") or "")
            if ta in TA_SET and ta != "Other":
                out[mol] = (ta, cls)
    return out


def ta_and_condition(molecule, brand=None):
    """Return (therapeutic_area, condition, source, drug_class) — GAP-safe.
    drug_class is the openFDA EPC+MoA pharmacologic class (e.g. 'Factor Xa Inhibitor;
    Anticoagulant') — used to judge competitor mechanistic relevance. `brand` (optional) widens
    resolution for biologics / combinations that only file an openFDA label under the brand name."""
    lab = _label(molecule, brand)
    if not lab:
        return "Unclassified", None, "GAP — no openFDA label", ""
    of = lab.get("openfda", {})
    classes = of.get("pharm_class_epc", []) + of.get("pharm_class_moa", [])
    pc = " ".join(classes)
    ind = " ".join(lab.get("indications_and_usage", []))[:400]
    hay = (pc + " " + ind).lower()
    ta = next((name for name, pat in TA_RULES if re.search(pat, hay)), "Unclassified")
    # condition for CT.gov: first KNOWN disease keyword in the indication (reliable > phrase regex)
    cond = next((d for d in DISEASES if re.search(r"\b" + re.escape(d) + r"\b", hay)), None)
    if not cond:
        m = re.search(r"(?:treatment of|indicated (?:for|in|to treat))\s+([a-z][a-z0-9 \-]{4,40})", ind, re.I)
        cond = m.group(1).strip().rstrip(",.") if m else None
    drug_class = _clean_class_list(of)
    return ta, cond, ("openFDA label " + (of.get("spl_id", [""])[0][:12] if of.get("spl_id") else "")), drug_class


def pharm_class(molecule, brand=None):
    """Just the pharmacologic-class tokens for a molecule (cached by caller). GAP-safe (''). `brand`
    (optional) widens resolution for biologics / combinations that file only under a brand name."""
    lab = _label(molecule, brand)
    if not lab:
        return ""
    of = lab.get("openfda", {})
    return _clean_class_list(of)


DISEASES = [
    "atrial fibrillation", "venous thromboembolism", "deep vein thrombosis", "pulmonary embolism",
    "heart failure", "type 2 diabetes", "chronic kidney disease", "hypertension", "hypercholesterolemia",
    "rheumatoid arthritis", "atopic dermatitis", "ulcerative colitis", "crohn", "psoriatic arthritis",
    "psoriasis", "ankylosing spondylitis", "multiple myeloma", "leukemia", "lymphoma", "melanoma",
    "non-small cell lung cancer", "breast cancer", "bladder cancer", "prostate cancer", "colorectal cancer",
    "irritable bowel syndrome", "constipation", "multiple sclerosis", "epilepsy", "schizophrenia",
    "asthma", "copd", "hiv", "hepatitis", "cystic fibrosis", "amyloidosis", "cardiomyopathy",
]


if __name__ == "__main__":
    import sys
    for mol in sys.argv[1:]:
        print(mol, "→", ta_and_condition(mol))
