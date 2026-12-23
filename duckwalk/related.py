"""Pick similar in-stock models so every model page is well linked."""
from collections import Counter

from .catalog import silhouette_key

SIMILAR_LIMIT = 8
MIN_INBOUND = 4
TEXT_LINK_LIMIT = 12


def _sil(m):
    return m.get("silhouette") or silhouette_key(m.get("model") or m.get("name") or "")


def rank_related(model, in_stock):
    """Same silhouette first, then same brand, then anything else in stock."""
    sil = _sil(model)
    others = [s for s in in_stock if s["key"] != model["key"]]

    def sort_key(s):
        same_sil = 0 if sil and _sil(s) == sil else 1
        same_brand = 0 if s.get("brand") == model.get("brand") else 1
        return (same_sil, same_brand, -len(s.get("listings") or []), s.get("name") or "", s.get("slug") or "")

    others.sort(key=sort_key)
    return others


def pick_similar(model, in_stock, limit=SIMILAR_LIMIT):
    return rank_related(model, in_stock)[:limit]


def build_related_map(models, in_stock, limit=SIMILAR_LIMIT, min_inbound=MIN_INBOUND):
    """Return {slug: [similar models]} and make sure each in-stock page gets inbound links."""
    related = {}
    for m in models:
        related[m["slug"]] = pick_similar(m, in_stock, limit=limit)

    inbound = Counter()
    for picks in related.values():
        for s in picks:
            inbound[s["slug"]] += 1

    by_slug = {m["slug"]: m for m in in_stock}
    needy = [m for m in in_stock if inbound[m["slug"]] < min_inbound]
    needy.sort(key=lambda m: (inbound[m["slug"]], m["slug"]))

    for target in needy:
        donors = rank_related(target, [m for m in models if m["slug"] != target["slug"]])
        for donor in donors:
            if inbound[target["slug"]] >= min_inbound:
                break
            picks = related[donor["slug"]]
            if any(p["slug"] == target["slug"] for p in picks):
                continue
            if len(picks) < limit + 2:
                picks.append(by_slug[target["slug"]])
                inbound[target["slug"]] += 1
            else:
                # Replace the last pick if that page already has plenty of inbound links.
                last = picks[-1]
                if inbound[last["slug"]] > min_inbound:
                    inbound[last["slug"]] -= 1
                    picks[-1] = by_slug[target["slug"]]
                    inbound[target["slug"]] += 1
    return related


def sibling_links(model, in_stock, already, limit=TEXT_LINK_LIMIT):
    """Extra text links to other in-stock shoes in the same silhouette or brand."""
    taken = {model["slug"]} | {s["slug"] for s in already}
    extras = [s for s in rank_related(model, in_stock) if s["slug"] not in taken]
    return extras[:limit]
