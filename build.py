#!/usr/bin/env python3
"""Duck Walk Sneakers (duckwalksneakers.com) static site generator.

  python3 build.py              # live eBay data if EBAY_CLIENT_ID/EBAY_CLIENT_SECRET are set, else SAMPLE data
  python3 build.py --sample     # force the labeled sample fixture
  python3 build.py --preview    # also show content PLACEHOLDER boxes (never use for the public deploy)
  REQUIRE_LIVE=1 python3 build.py   # CI: fail instead of publishing sample data

Output goes to ./site/ . Pages are never deleted: every model ever seen is kept in a
registry (data/<mode>/registry.json); sold-out models keep their page with a notice.
"""
import hashlib
import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from duckwalk import ebay
from duckwalk.models import group, group_report, slugify
from duckwalk import render
from duckwalk import guides as guidelib
from duckwalk.catalog import load_catalog, apply_catalog, content_for_model
from duckwalk.related import build_related_map, sibling_links

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "site")


def load_json(path, default):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")


def write(rel, html):
    path = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)


NOINDEX_META = '<meta name="robots" content="noindex">'


def model_page_is_noindex(slug, out_dir=OUT):
    path = os.path.join(out_dir, slug, "index.html")
    if not os.path.exists(path):
        return True
    with open(path, encoding="utf-8") as f:
        return NOINDEX_META in f.read()


def sitemap_model_entries(models, base, now_iso, sample=False, out_dir=OUT):
    """In-stock, indexable model URLs only. Sold-out pages stay online but stay out of the sitemap.

    Live pages are also skipped when the written HTML is marked noindex, so a sold-out
    or otherwise noindex model URL cannot leak into sitemap.xml.
    """
    entries = []
    for m in sorted(models, key=lambda x: x["slug"]):
        if not m.get("in_stock"):
            continue
        if not sample and model_page_is_noindex(m["slug"], out_dir=out_dir):
            continue
        entries.append((f"{base}/{m['slug']}/", m.get("last_changed", now_iso)))
    return entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()

    cfg = load_json(os.path.join(ROOT, "config.json"), {})
    if os.environ.get("EPN_CAMPAIGN_ID"):
        cfg["epn_campaign_id"] = os.environ["EPN_CAMPAIGN_ID"]
    use_live = ebay.live_credentials_present() and not args.sample
    if os.environ.get("REQUIRE_LIVE") == "1" and not use_live:
        sys.exit("REQUIRE_LIVE=1 but EBAY_CLIENT_ID / EBAY_CLIENT_SECRET are missing; refusing to publish sample data.")

    mode = "live" if use_live else "sample"
    ddir = os.path.join(ROOT, "data", mode)
    if mode == "sample":
        ddir = os.path.join(ROOT, "data", "sample")
        items, seller = ebay.load_sample(os.path.join(ddir, "sample_listings.json"))
        reg_path = os.path.join(ddir, "registry.json")
        if not os.path.exists(reg_path):
            shutil.copy(os.path.join(ddir, "registry_seed.json"), reg_path)
    else:
        items, seller = ebay.load_live(cfg)
        reg_path = os.path.join(ddir, "registry.json")
    n_listings = len({(i.get("itemId", "").split("|") + ["", ""])[1] or i.get("itemId") for i in items})
    print(f"[{mode}] {len(items)} in-stock sizes across {n_listings} eBay listings for seller {seller}")

    tz = ZoneInfo(cfg.get("timezone", "America/New_York"))
    now = datetime.now(timezone.utc).astimezone(tz)
    now_iso = now.isoformat(timespec="seconds")

    registry = load_json(reg_path, {"models": {}})
    reg = registry.setdefault("models", {})
    content_path = os.path.join(ddir, "model_content.json")
    content = load_json(content_path, {})
    content.setdefault("_help", "Per-model page copy keyed by URL slug. Only verified facts. Empty fields are hidden on the public site.")

    current = group(items)
    print(group_report(items, current))
    used_slugs = {r["slug"]: k for k, r in reg.items()}

    # Merge live groups into the permanent registry (slugs never change once assigned).
    for key, g in current.items():
        r = reg.get(key)
        if r is None:
            slug = g["default_slug"] or slugify(key)
            if slug in used_slugs and used_slugs[slug] != key:
                slug = f"{slug}-{slugify(g['style_code'] or key)}"
            used_slugs[slug] = key
            r = reg[key] = {"slug": slug, "first_seen": now_iso, "last_changed": now_iso, "signature": ""}
        # Persist only what is needed to keep the page (name, slug, search words). Photos,
        # prices and other listing data are never written to the public repo.
        for f in ("name", "brand", "model", "colorway", "style_code", "search_query"):
            if g.get(f):
                r[f] = g[f]
        r["last_in_stock"] = now_iso
        # Only a hash is stored, so the public repo holds no listing prices or item IDs.
        sig = hashlib.sha1("|".join(f"{l['item_id']}:{l['price']}:{l['size']}" for l in g["listings"]).encode()).hexdigest()[:16]
        if sig != r.get("signature"):
            r["signature"], r["last_changed"] = sig, now_iso
    for key, r in reg.items():
        if key not in current:
            if r.get("signature"):
                r["signature"], r["last_changed"] = "", now_iso  # just sold out
    for r in reg.values():  # clean up fields older builds stored (API License 8.1(b)(1), 3.1(b))
        for f in ("image", "release_year"):
            r.pop(f, None)

    # Build model view objects for every model ever seen.
    models = []
    for key, r in reg.items():
        g = current.get(key)
        m = dict(r)
        m["key"] = key
        m["in_stock"] = bool(g)
        m["listings"] = g["listings"] if g else []
        m["brand"] = m.get("brand") or "Other"
        m["brand_slug"] = slugify(m["brand"])
        # Photo and release year come only from the live listing; sold-out pages show neither.
        m["image"] = g["image"] if g else ""
        m["release_year"] = g.get("release_year", "") if g else ""
        models.append(m)
        content.setdefault(m["slug"], {"about": "", "release_info": "", "fit_notes": ""})

    catalog = load_catalog()
    for m in models:
        apply_catalog(m, catalog)
        # Persist only catalog/aspect colorway identity, never listing titles, photos or prices.
        r = reg[m["key"]]
        if m.get("colorway"):
            r["colorway"] = m["colorway"]
            r["name"] = m["name"]
            r["search_query"] = m.get("search_query") or r.get("search_query")

    # Home/brand ordering: in-stock first (most pairs), sold-out after.
    def order(m):
        return (not m["in_stock"], -len(m["listings"]), m["name"])
    brands = {}
    for m in sorted(models, key=order):
        brands.setdefault(m["brand"], []).append(m)
    brand_index = sorted(((b, slugify(b)) for b in brands),
                         key=lambda x: (-sum(len(m["listings"]) for m in brands[x[0]]), x[0]))

    ctx = {
        "cfg": cfg, "seller": seller, "sample": mode == "sample", "preview": args.preview,
        "built_iso": now_iso, "built_human": now.strftime("%b %-d, %Y, %-I:%M %p ET"),
        "build_id": now.strftime("%Y%m%d%H%M"), "max_age": cfg.get("max_data_age_hours", 6),
        "brand_index": brand_index,
    }

    # Fresh output dir; static assets first.
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    shutil.copytree(os.path.join(ROOT, "static"), OUT,
                    ignore=None if mode == "sample" else shutil.ignore_patterns("sample-img"))

    in_stock = [m for m in models if m["in_stock"]]
    related = build_related_map(models, in_stock)
    # Buying guides (our own copy from content/guides/*.md). Built before the model pages so each model
    # page can link to its guides.
    guides = guidelib.load_guides(ROOT)
    ctx["guides"] = guides
    ctx["model_guides"] = {m["slug"]: guidelib.guides_for_model(m, guides) for m in models}
    valid_paths = {"/", "/privacy/", "/guides/"} | {f"/{m['slug']}/" for m in models}
    valid_paths |= {f"/brand/{bs}/" for _, bs in brand_index} | {g["path"] for g in guides}
    for m in models:
        similar = related.get(m["slug"]) or []
        extras = sibling_links(m, in_stock, similar)
        page_content = content_for_model(m, catalog, content.get(m["slug"]))
        write(f"{m['slug']}/index.html", render.model_page(m, ctx, similar, page_content, extras))
    for bname, b_slug in brand_index:
        write(f"brand/{b_slug}/index.html", render.brand_page(ctx, bname, b_slug, brands[bname]))
    write("index.html", render.home_page(ctx, brands))
    write("404.html", render.not_found_page(ctx))
    write("privacy/index.html", render.privacy_page(ctx))
    if guides:
        write("guides/index.html", render.guides_index_page(ctx))
    for g in guides:
        links = []
        guidelib.render_markdown(g["body_md"], links)
        dead = sorted({l for l in links if l not in valid_paths})
        if dead:
            print(f"WARNING guide {g['slug']}: links dropped because the page does not exist in this build: {dead}")
        body_html = guidelib.render_markdown(g["body_md"], [], strip=set(dead))
        write(f"guides/{g['slug']}/index.html",
              render.guide_page(ctx, g, body_html, guidelib.matching_models(g, models)))
        print(f"guide /guides/{g['slug']}/ ({guidelib.word_count(g['body_md'])} words, "
              f"{len(guidelib.matching_models(g, models))} in-stock models shown)")

    base = cfg["base_url"].rstrip("/")
    urls = [(base + "/", now_iso), (base + "/privacy/", now_iso)]
    if guides:
        urls.append((base + "/guides/", max(g["modified"] for g in guides)))
        urls += [(base + g["path"], g["modified"]) for g in guides]
    urls += [(f"{base}/brand/{bs}/", now_iso) for _, bs in brand_index]
    # Sold-out pages stay online for old links, but they are noindex and stay out of the sitemap.
    # Sample builds mark every page noindex, so they still list in-stock sample models only.
    urls += sitemap_model_entries(models, base, now_iso, sample=(mode == "sample"))
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sm += [f"  <url><loc>{u}</loc><lastmod>{lm[:10]}</lastmod></url>" for u, lm in urls]
    sm.append("</urlset>")
    write("sitemap.xml", "\n".join(sm) + "\n")
    if mode == "sample":
        write("robots.txt", "# SAMPLE build: keep out of search engines\nUser-agent: *\nDisallow: /\n")
    else:
        write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n")
    # Hosting is Cloudflare Pages: the custom domain is set in the Pages project, so no CNAME file is
    # written. .nojekyll is an empty leftover from GitHub Pages; Cloudflare just serves it as a 0-byte file.
    write(".nojekyll", "")
    write("build-info.json", json.dumps({"built": now_iso, "mode": mode, "models": len(models),
                                         "models_in_stock": len(in_stock), "listings": n_listings,
                                         "sizes_in_stock": len(items)}, indent=1))

    save_json(reg_path, registry)
    save_json(content_path, content)
    print(f"built {len(models)} model pages ({len(in_stock)} in stock, {len(models) - len(in_stock)} sold out), "
          f"{len(brand_index)} brand pages -> {OUT}")


if __name__ == "__main__":
    main()
