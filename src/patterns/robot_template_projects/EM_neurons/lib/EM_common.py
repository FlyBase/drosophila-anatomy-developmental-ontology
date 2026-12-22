"""Shared helpers for EM connectome neuron-term generation.

Logic shared by the per-connectome generators (flywire, hemibrain, manc,
optic_lobe, male_cns). It is deliberately dependency-light: only the OAK
part-of pruner needs an ontology adapter, which the caller supplies.

Scope: EM-connectome neuron terms only. VNC_neurons (Feng/Ehrhardt) is NOT
EM-derived and is out of scope for this pipeline.

Usage from a build script in the parent folder::

    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))
    import EM_common as em
"""

import os
import re
from collections import OrderedDict

import pandas as pd


# ---------------------------------------------------------------------------
# Consolidated curation repo (../connectome-curation)
# ---------------------------------------------------------------------------
# The six per-connectome curation repos have been merged into a single sibling
# repo, ``connectome-curation`` (i.e. <fbbt-repo>/../connectome-curation). Its
# per-connectome FBbt bridge TSVs live under datasets/<connectome>/resources/.
# All curation-repo reads go through curation_path() so the location is defined
# in exactly one place.
_LIB_DIR = os.path.dirname(os.path.abspath(__file__))
# lib -> EM_neurons -> robot_template_projects -> patterns -> src -> <fbbt repo>
_FBBT_REPO = os.path.normpath(os.path.join(_LIB_DIR, "..", "..", "..", "..", ".."))
CONNECTOME_CURATION = os.path.normpath(os.path.join(_FBBT_REPO, "..", "connectome-curation"))


def curation_path(connectome, *parts):
    """Path to a file under the consolidated ``../connectome-curation`` repo.

    Resolves ``<connectome-curation>/datasets/<connectome>/resources/<parts...>``.
    ``connectome`` is the dataset folder name (e.g. 'optic_lobe', 'manc',
    'flywire', 'hemibrain', 'male_cns', 'banc').
    """
    return os.path.join(CONNECTOME_CURATION, "datasets", connectome, "resources", *parts)


# ---------------------------------------------------------------------------
# Neurotransmitters
# ---------------------------------------------------------------------------
# Canonical neurotransmitter name -> GO "neurotransmitter secretion" CV,
# read from sources/shared/nt_GO_map.tsv so every builder uses one list.
# Lookup is case-insensitive so both 'gaba' (flywire) and 'GABA'
# (optic_lobe, male_cns) resolve.
NT_GO_MAP = os.path.normpath(os.path.join(_LIB_DIR, "..", "sources", "shared", "nt_GO_map.tsv"))
_nt = pd.read_csv(NT_GO_MAP, sep="\t").set_index("term")
NT_TO_GO = _nt["FBbt_id"].to_dict()
NT_TO_DISPLAY = _nt["display"].to_dict()


def neurotransmitter_go(name):
    """Return the GO CV for a neurotransmitter name, or '' if unknown/blank.

    Case-insensitive; tolerates None/NaN.
    """
    if name is None:
        return ""
    try:
        if pd.isna(name):
            return ""
    except (TypeError, ValueError):
        pass
    return NT_TO_GO.get(str(name).strip().lower(), "")


def neurotransmitter_display(name):
    """Return the house spelling of a neurotransmitter name (e.g. 'gaba' ->
    'GABA'), or the name as given when it is not in the map."""
    if name is None:
        return ""
    try:
        if pd.isna(name):
            return ""
    except (TypeError, ValueError):
        pass
    return NT_TO_DISPLAY.get(str(name).strip().lower(), str(name))


# ---------------------------------------------------------------------------
# Cell body rind (soma location) defaults
# ---------------------------------------------------------------------------
# The full neuropil -> cell-body-rind resolution is connectome-specific and
# stays in the individual build scripts; these are the shared fall-back IDs
# they all reference.
CBR_ADULT_BRAIN = "FBbt:00003625"  # adult brain cell body rind (default)
CBR_PERIPHERY = "FBbt:00005892"    # peripheral nervous system (sensory somata)


# ---------------------------------------------------------------------------
# Laterality (PATO)
# ---------------------------------------------------------------------------
PATO_BILATERAL = "PATO:0000618"    # bilateral (used when any contralateral arbor)
PATO_UNILATERAL = "PATO:0000634"   # unilateral


def laterality_pato(has_contralateral):
    """Return PATO_BILATERAL if the type has any contralateral projection.

    Mirrors the shared `'contralateral' in definition -> PATO:0000618` rule.
    Returns '' otherwise so it can drop straight into a template cell.
    """
    return PATO_BILATERAL if has_contralateral else ""


# ---------------------------------------------------------------------------
# name_lister: "a", "a and b", "a, b and c"
# ---------------------------------------------------------------------------
def hemilineage_text(name):
    """Hemilineage name for definition text: underscores to spaces, with runs
    of spaces collapsed (male-CNS primary hemilineages are e.g. 'MX0__prim')."""
    return " ".join(str(name).replace("_", " ").split())


def name_lister(names, sort=False):
    """Join a list of names into an English list ("a, b and c").

    Returns False for an empty list (preserving the behaviour the callers rely
    on). ``sort=True`` sorts the names first (used by manc/optic-lobe);
    ``sort=False`` (default) keeps the given order.
    """
    names = list(names)
    if sort:
        names = sorted(names)
    if len(names) < 1:
        return False
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


# ---------------------------------------------------------------------------
# ROBOT issue #1105 workaround: declare TYPE for every referenced CURIE
# ---------------------------------------------------------------------------
# See https://github.com/ontodev/robot/issues/1105 . Every FBbt/GO/PATO/RO
# CURIE used in a class-expression column must appear as its own row with an
# explicit TYPE, or robot template drops axioms.
CURIE_RE = re.compile(r"\b(?:FBbt|GO|PATO|RO):\d+\b")


def extract_uris(text):
    """Return all FBbt/GO/PATO/RO CURIEs found in a cell value."""
    return CURIE_RE.findall(str(text))


def referenced_curies(template, id_col="ID"):
    """Collect the distinct FBbt/GO/PATO/RO CURIEs referenced anywhere in a
    template DataFrame (excluding the ID column itself)."""
    curies = set()
    for column in template.columns:
        if column == id_col:
            continue
        for value in template[column].dropna():
            curies.update(extract_uris(value))
    return sorted(curies)


def type_rows_for_referenced_curies(template, id_col="ID", type_col="TYPE"):
    """Build the extra ID/TYPE rows needed for the #1105 workaround.

    RO:* CURIEs are declared owl:ObjectProperty; everything else owl:Class.
    Returned rows have the same columns as ``template`` (others blank). Callers
    append these to their template before writing it out.
    """
    rows = []
    for curie in referenced_curies(template, id_col=id_col):
        row = OrderedDict((c, "") for c in template.columns)
        row[id_col] = curie
        row[type_col] = "owl:ObjectProperty" if curie.startswith("RO:") else "owl:Class"
        rows.append(row)
    return pd.DataFrame.from_records(rows, columns=list(template.columns))


# ---------------------------------------------------------------------------
# ROBOT template header construction
# ---------------------------------------------------------------------------
def build_template_header(column_spec):
    """Turn an ordered {column: robot-template-string} mapping into the ROBOT
    header DataFrame (a single row whose values are the template strings).

    Example::

        spec = OrderedDict([("ID", "ID"), ("TYPE", "TYPE"),
                            ("label", "A rdfs:label"),
                            ("parents", "SC % SPLIT=|")])
        template = build_template_header(spec)
    """
    spec = OrderedDict(column_spec)
    return pd.DataFrame.from_records([spec], columns=list(spec.keys()))


# ---------------------------------------------------------------------------
# Side / laterality helpers (shared by optic_lobe and male_cns generators)
# ---------------------------------------------------------------------------
_R_SIDE = re.compile(r"[_(]R[_)]?")
_L_SIDE = re.compile(r"[_(]L[_)]?")


def find_side(label):
    """right/left/no_side from a neuprint instance or ROI name (e.g. 'ME(R)')."""
    if label is None:
        return "no_side"
    if _R_SIDE.search(str(label)):
        return "right"
    if _L_SIDE.search(str(label)):
        return "left"
    return "no_side"


def laterality(cell_side, np_side):
    """ipsilateral / contralateral / no_laterality from a soma side and ROI side."""
    if "no_side" not in (cell_side, np_side):
        return "ipsilateral" if cell_side == np_side else "contralateral"
    return "no_laterality"


def laterality_connectivity(cache, raw_roi_map):
    """Build the per-type, per-side connectivity table with the class-level
    consistency filter, for the laterality-aware generators.

    A (laterality, region) is kept for a type only if it is present in EVERY
    body of that type (the per-type minimum over bodies must be non-zero). The
    cache stores only present pairs, so the full (body x region) grid is rebuilt
    per type (0-filled) before deriving laterality.

    ``cache`` columns: type, bodyId, instance, roi, pre, post (roi = neuprint
    ROI name, e.g. 'ME(R)'). ``raw_roi_map`` maps roi -> FBbt id. Returns a
    DataFrame indexed by (type, laterality, ROI) with pre/post (min across all
    bodies), both-zero rows dropped.
    """
    df = cache.copy()
    df["cell_side"] = df["instance"].map(find_side)
    # Roi universe: every body is 0-filled for EVERY mapped roi -- including
    # BOTH side-variants of a region -- so the laterality-aware min drops a
    # (laterality, region) unless every body carries its own-side variant of
    # it. Taking the universe from the map rather than from the rois seen in
    # the cache keeps the result independent of which other types are cached:
    # a side-variant no cached body touches would otherwise never be 0-filled,
    # and a type with only one side's cells in that region would pass.
    global_rois = pd.DataFrame({"roi": sorted(raw_roi_map.keys())})
    bodies = df[["type", "bodyId", "cell_side"]].drop_duplicates()
    grid = bodies.merge(global_rois, how="cross")  # (type, body) x every mapped roi
    grid = grid.merge(df[["type", "bodyId", "roi", "pre", "post"]],
                      on=["type", "bodyId", "roi"], how="left")
    grid["pre"] = grid["pre"].fillna(0)
    grid["post"] = grid["post"].fillna(0)
    grid["ROI"] = grid["roi"].map(raw_roi_map)
    grid["np_side"] = grid["roi"].map(find_side)
    grid["laterality"] = [laterality(c, n) for c, n in zip(grid["cell_side"], grid["np_side"])]
    body_ct = grid.groupby(["type", "bodyId", "laterality", "ROI"], as_index=False).agg(
        post=("post", "max"), pre=("pre", "max"))
    type_ct = body_ct.groupby(["type", "laterality", "ROI"]).agg(
        post=("post", "min"), pre=("pre", "min"))
    type_ct = type_ct[~(type_ct["post"].eq(0) & type_ct["pre"].eq(0))]
    return type_ct


# ---------------------------------------------------------------------------
# OAK part-of redundancy pruning (generalised from male_cns / optic_lobe)
# ---------------------------------------------------------------------------
def drop_redundant_part_of(term_list, descendants_map):
    """Drop terms that are part-of ancestors of another term in the list.

    ``descendants_map`` maps an FBbt id to the set/list of its part-of
    descendants (BFO:0000050, entailed). A term is kept unless another term in
    the list is one of its descendants (i.e. keep the most specific regions).
    """
    terms = list(dict.fromkeys(term_list))  # de-dup, preserve order
    kept = []
    for t in terms:
        descendants = set(descendants_map.get(t, ()))
        if not (set(terms) - {t}) & descendants:
            kept.append(t)
    return kept



def roi_hierarchy_parts(tree, roi_map):
    """{FBbt id of a neuPrint ROI: FBbt ids of the mapped ROIs below it} from a
    neuPrint ROI hierarchy ({'name', 'children'} nodes) and an ROI -> FBbt map,
    for part-of pruning alongside the ontology's own part-of links."""
    parts = {}

    def walk(node):
        below = set()
        for child in node.get("children", []):
            below |= walk(child)
        own = roi_map.get(node["name"])
        if own:
            parts.setdefault(own, set()).update(below - {own})
            below = below | {own}
        return below
    walk(tree)
    return {k: v for k, v in parts.items() if v}

if __name__ == "__main__":
    # Lightweight self-checks (the "unit checks" referenced in the plan).
    assert name_lister([]) is False
    assert name_lister(["a"]) == "a"
    assert name_lister(["a", "b"]) == "a and b"
    assert name_lister(["b", "a", "c"]) == "b, a and c"
    assert name_lister(["b", "a", "c"], sort=True) == "a, b and c"
    assert neurotransmitter_go("GABA") == "GO:0061534"
    assert neurotransmitter_go("gaba") == "GO:0061534"
    assert neurotransmitter_go("tyramine") == "GO:0061546"
    assert neurotransmitter_display("gaba") == "GABA"
    assert neurotransmitter_display("GABA") == "GABA"
    assert neurotransmitter_display("unknown nt") == "unknown nt"
    assert neurotransmitter_go("") == ""
    assert neurotransmitter_go(None) == ""
    assert extract_uris("SC RO:0002100 some FBbt:00003625") == ["RO:0002100", "FBbt:00003625"]
    assert laterality_pato(True) == PATO_BILATERAL
    assert laterality_pato(False) == ""
    # part-of pruning: if 00003748 is part of 00003701, keep the specific one.
    dmap = {"FBbt:00003701": ["FBbt:00003748"]}
    assert drop_redundant_part_of(["FBbt:00003701", "FBbt:00003748"], dmap) == ["FBbt:00003748"]
    print("EM_common self-checks passed")
