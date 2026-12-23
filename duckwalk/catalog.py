"""Our own model catalog: colorway names, about copy and fit notes.

Keyed by style code and by silhouette. This file holds editorial facts only.
It never stores eBay listing titles, prices, photos, item IDs or buyer data.
Empty model_content.json fields fall back to this catalog at build time.
"""
import json
import os
import re

from .models import display_name

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_PATH = os.path.join(ROOT, "data", "model_catalog.json")

# More specific silhouettes first so "Air Max 90 Premium" wins over "Air Max 90".
SILHOUETTE_PATTERNS = [
    ("air force 1 07 lv8", re.compile(r"air force 1.*(?:'|\u2019)?07.*lv8|air force 1.*lv8", re.I)),
    ("air force 1 07", re.compile(r"air force 1.*(?:'|\u2019)?07", re.I)),
    ("air force 1", re.compile(r"air force 1", re.I)),
    ("air max 90 premium", re.compile(r"air max 90 premium", re.I)),
    ("air max 90 se", re.compile(r"air max 90 se", re.I)),
    ("air max 90", re.compile(r"air max 90", re.I)),
    ("air max 2017", re.compile(r"air max 2017", re.I)),
    ("air max 2013", re.compile(r"air max 2013", re.I)),
    ("air max 270", re.compile(r"air max 270", re.I)),
    ("air max plus", re.compile(r"air max plus", re.I)),
    ("air max excee", re.compile(r"air max excee", re.I)),
    ("air max ltd 3", re.compile(r"air max ltd", re.I)),
    ("air vapormax 2023", re.compile(r"vapormax", re.I)),
    ("jordan 1 low se", re.compile(r"jordan 1 low se", re.I)),
    ("jordan 1 mid se", re.compile(r"jordan 1 mid se", re.I)),
    ("jordan 1 low", re.compile(r"jordan 1 low", re.I)),
    ("jordan 1 mid", re.compile(r"jordan 1 mid", re.I)),
    ("jordan 1 high", re.compile(r"jordan 1 high|jordan 1 zoom", re.I)),
    ("jordan 1", re.compile(r"jordan 1\b", re.I)),
    ("shox r4", re.compile(r"shox r4", re.I)),
    ("shox tl", re.compile(r"shox tl", re.I)),
    ("shox nz", re.compile(r"shox nz", re.I)),
    ("dunk low", re.compile(r"dunk (?:retro )?low|dunk low", re.I)),
    ("dunk high", re.compile(r"dunk high", re.I)),
    ("cortez", re.compile(r"cortez", re.I)),
    ("foamposite pro", re.compile(r"foamposite", re.I)),
    ("court vision mid", re.compile(r"court vision", re.I)),
    ("manoa", re.compile(r"manoa", re.I)),
    ("pegasus", re.compile(r"pegasus", re.I)),
    ("lunar roam", re.compile(r"lunar roam", re.I)),
    ("jumpman two trey", re.compile(r"two trey", re.I)),
    ("jordan 6 rings", re.compile(r"jordan 6 rings", re.I)),
    ("jordan 11 cmft", re.compile(r"jordan 11 cmft", re.I)),
    ("jordan stay loyal 3", re.compile(r"stay loyal 3", re.I)),
    ("jordan stay loyal", re.compile(r"stay loyal", re.I)),
    ("jordan max aura 2", re.compile(r"max aura 2", re.I)),
    ("jordan max aura", re.compile(r"max aura", re.I)),
    ("jordan mvp", re.compile(r"jordan mvp", re.I)),
    ("jordan sixty plus", re.compile(r"sixty plus", re.I)),
    ("jordan city boot", re.compile(r"city boot", re.I)),
    ("jordan court", re.compile(r"jordan court", re.I)),
    ("jordan nfh", re.compile(r"jordan nfh|\bnfh\b", re.I)),
    ("acg air exploraid", re.compile(r"air exploraid|exploraid", re.I)),
    ("chuck 70", re.compile(r"chuck taylor|chuck 70", re.I)),
    ("990v6", re.compile(r"990\s*v?6", re.I)),
    ("5740", re.compile(r"57/?40|5740", re.I)),
]


def load_catalog(path=CATALOG_PATH):
    if not os.path.exists(path):
        return {"silhouettes": {}, "styles": {}}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("silhouettes", {})
    data.setdefault("styles", {})
    return data


def silhouette_key(model_or_name):
    text = model_or_name or ""
    for key, rx in SILHOUETTE_PATTERNS:
        if rx.search(text):
            return key
    return ""


def style_entry(catalog, style_code):
    if not style_code:
        return {}
    styles = catalog.get("styles") or {}
    return styles.get(style_code.upper()) or styles.get(style_code.lower()) or {}


def silhouette_entry(catalog, model):
    key = silhouette_key(model)
    if not key:
        return {}
    return (catalog.get("silhouettes") or {}).get(key) or {}


def apply_catalog(model, catalog):
    """Fill colorway and display name from the catalog when we know the style code.

    A verified catalog colorway always wins over a generic listing color such as
    "Black" or "White". Partial style codes are left unmatched.
    """
    entry = style_entry(catalog, model.get("style_code") or "")
    if entry.get("colorway"):
        model["colorway"] = entry["colorway"]
    if model.get("colorway"):
        model["name"] = display_name(model.get("brand") or "", model.get("model") or model.get("name") or "", model["colorway"])
        query_bits = [model.get("model") or "", model.get("colorway") or ""]
        brand = model.get("brand") or ""
        if brand and brand.lower() not in (model.get("model") or "").lower() and brand.lower() != "jordan":
            query_bits[0] = f"{brand} {query_bits[0]}".strip()
        model["search_query"] = " ".join(x for x in query_bits if x).strip()
    model["silhouette"] = silhouette_key(model.get("model") or model.get("name") or "")
    return model


def content_for_model(model, catalog, stored):
    """Prefer hand-edited slug copy, then style copy, then silhouette copy."""
    stored = stored or {}
    style = style_entry(catalog, model.get("style_code") or "")
    sil = silhouette_entry(catalog, model.get("model") or model.get("name") or "")
    out = {}
    for key in ("about", "fit_notes", "release_info"):
        text = (stored.get(key) or "").strip() or (style.get(key) or "").strip() or (sil.get(key) or "").strip()
        out[key] = text
    if not out["about"] and model.get("colorway"):
        name = model.get("model") or model.get("name") or "This shoe"
        out["about"] = (
            f"This page is the {name} in {model['colorway']}. "
            f"Use the style code to match the colorway you want."
        )
    return out
