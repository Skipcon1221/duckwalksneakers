"""SEO and listing-cleanup checks for the static site generator."""
import json
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from build import sitemap_model_entries
from duckwalk.catalog import apply_catalog, content_for_model, load_catalog
from duckwalk.models import clean_size, colorway_from_title, display_name, parse_size
from duckwalk.related import build_related_map
from duckwalk.render import model_page, model_title, size_label, size_phrase


class SizeCleanupTests(unittest.TestCase):
    def test_shoebox_damage_size(self):
        self.assertEqual(clean_size("10(SHOEBOXDAMAGE)"), ("10", "Shoebox damage"))
        self.assertEqual(clean_size("10 (SHOEBOXDAMAGE)"), ("10", "Shoebox damage"))
        self.assertEqual(clean_size("9.5(MINORBOXDAMAGE)"), ("9.5", "Minor box damage"))

    def test_varies_is_dropped(self):
        self.assertEqual(clean_size("VARIES"), ("", "Size varies"))
        self.assertEqual(clean_size("Size VARIES"), ("", "Size varies"))

    def test_parse_size_from_aspect(self):
        item = {"title": "Nike Air Force 1", "itemId": "v1|1|0"}
        asp = {"us shoe size": "10(SHOEBOXDAMAGE)"}
        self.assertEqual(parse_size(item, asp), "10")

    def test_size_labels_and_phrases(self):
        self.assertEqual(size_label("10"), "US 10")
        self.assertEqual(size_label(""), "See listing")
        self.assertEqual(size_phrase(["10(SHOEBOXDAMAGE)", "12", "VARIES"]), "Sizes 10 to 12")
        self.assertEqual(size_phrase(["VARIES", ""]), "")


class ColorwayTitleTests(unittest.TestCase):
    def test_title_and_display_name_include_colorway(self):
        m = {"name": display_name("Nike", "Air Force 1 '07", "Black/University Red"),
             "style_code": "FJ4146-002"}
        title = model_title(m, ["8", "10"], True, "Duck Walk Sneakers")
        self.assertIn("Black/University Red", title)
        self.assertIn("FJ4146-002", title)
        self.assertNotIn("VARIES", title)
        self.assertNotIn("SHOEBOXDAMAGE", title)

    def test_title_from_catalog(self):
        catalog = load_catalog()
        model = {"brand": "Nike", "model": "Nike Air Force 1", "name": "Nike Air Force 1",
                 "style_code": "FJ4146-002", "colorway": ""}
        apply_catalog(model, catalog)
        self.assertEqual(model["colorway"], "Black/University Red")
        self.assertIn("Black/University Red", model["name"])
        title = model_title(model, ["7", "15"], True, "Duck Walk Sneakers")
        self.assertIn("Black/University Red", title)

    def test_catalog_overrides_generic_ebay_color(self):
        catalog = load_catalog()
        cases = [
            ("FJ4146-002", "Black", "Black/University Red", "Nike", "Nike Air Force 1"),
            ("553558-045", "White", "Neutral Grey/Infrared 23", "Jordan", "Air Jordan 1 Low"),
            ("IQ0289-010", "Gray", "Neon", "Nike", "Nike Air Max 90"),
        ]
        for code, generic, catalog_cw, brand, model_name in cases:
            model = {"brand": brand, "model": model_name, "name": f"{model_name} \u201c{generic}\u201d",
                     "style_code": code, "colorway": generic}
            apply_catalog(model, catalog)
            self.assertEqual(model["colorway"], catalog_cw, code)
            title = model_title(model, ["8", "10"], True, "Duck Walk Sneakers")
            self.assertIn(catalog_cw, title)
            self.assertNotIn(f"\u201c{generic}\u201d", title)
            html = model_page(
                {**model, "slug": "x", "in_stock": True, "brand_slug": brand.lower(),
                 "search_query": model_name, "listings": [
                     {"size": "10", "price": 100, "currency": "USD", "condition": "New with box",
                      "image": "", "item_id": "v1|1|0", "url": "https://www.ebay.com/itm/1"}
                 ], "image": ""},
                {"cfg": {"base_url": "https://duckwalksneakers.com", "site_name": "Duck Walk Sneakers",
                         "epn_campaign_id": ""},
                 "seller": "ukcats239", "sample": False, "preview": False,
                 "built_iso": "2026-12-23T11:38:23-05:00", "built_human": "Dec 23, 2026, 11:38 AM ET",
                 "build_id": "1", "max_age": 6, "model_guides": {}},
                [], {"about": "", "fit_notes": "", "release_info": ""})
            h1 = html.split("<h1>", 1)[1].split("</h1>", 1)[0]
            self.assertIn(catalog_cw, h1, code)
            self.assertNotIn(f"\u201c{generic}\u201d", h1)

    def test_colorway_from_clean_title(self):
        cw = colorway_from_title(
            "Nike Dunk Low Retro Panda DD1391-100 Size 9 Mens New",
            "Nike", "Dunk Low Retro", "DD1391-100")
        self.assertEqual(cw, "Panda")


class RelatedLinkTests(unittest.TestCase):
    def test_similar_prefers_same_silhouette_and_covers_pages(self):
        models = []
        for i, (slug, model, brand) in enumerate([
            ("a", "Nike Air Max 90", "Nike"),
            ("b", "Nike Air Max 90", "Nike"),
            ("c", "Nike Air Max 90", "Nike"),
            ("d", "Nike Air Force 1", "Nike"),
            ("e", "Nike Air Force 1", "Nike"),
            ("f", "Air Jordan 1 Low", "Jordan"),
            ("g", "Air Jordan 1 Low", "Jordan"),
            ("h", "Nike Dunk Low", "Nike"),
        ]):
            models.append({
                "key": slug, "slug": slug, "name": model, "model": model, "brand": brand,
                "in_stock": True, "listings": [{}] * (8 - i), "silhouette": "",
            })
        related = build_related_map(models, models, limit=3, min_inbound=2)
        self.assertTrue(all(related[m["slug"]] for m in models))
        am90 = related["a"]
        self.assertTrue(any(s["model"] == "Nike Air Max 90" for s in am90))
        inbound = {m["slug"]: 0 for m in models}
        for picks in related.values():
            for s in picks:
                inbound[s["slug"]] += 1
        self.assertTrue(all(n >= 2 for n in inbound.values()), inbound)


class CatalogCopyTests(unittest.TestCase):
    def test_best_sellers_get_copy(self):
        catalog = load_catalog()
        model = {"brand": "Nike", "model": "Nike Air Force 1", "style_code": "FJ4146-002",
                 "colorway": "", "name": "Nike Air Force 1"}
        apply_catalog(model, catalog)
        content = content_for_model(model, catalog, {"about": "", "fit_notes": "", "release_info": ""})
        self.assertTrue(content["about"])
        self.assertTrue(content["fit_notes"])
        self.assertNotIn("\u2014", content["about"] + content["fit_notes"])
        self.assertNotIn("Naples", content["about"] + content["fit_notes"])
        self.assertNotIn("Vinted", content["about"] + content["fit_notes"])

    def test_jordan_6_rings_gets_about_and_fit_copy(self):
        catalog = load_catalog()
        model = {"brand": "Jordan", "model": "Jordan 6 Rings", "style_code": "323419-147",
                 "colorway": "", "name": "Jordan 6 Rings"}
        apply_catalog(model, catalog)
        content = content_for_model(model, catalog, {"about": "", "fit_notes": "", "release_info": ""})
        self.assertTrue(content["about"])
        self.assertTrue(content["fit_notes"])
        self.assertIn("6 Rings", content["about"])
        self.assertNotIn("\u2014", content["about"] + content["fit_notes"])
        self.assertNotIn("Naples", content["about"] + content["fit_notes"])
        self.assertNotIn("Vinted", content["about"] + content["fit_notes"])


class SitemapFilterTests(unittest.TestCase):
    def test_sold_out_and_noindex_models_stay_out_of_sitemap(self):
        sold_out = [
            "hurley", "hurley-h20-dri-max", "hurley-mbs0001860-44b",
            "jordan-1-low-se-ib7109-004", "nike-air-force-1-07-lv8-hm9483-100",
            "nike-air-force-1-07-lv8-ir0951-003", "nike-air-max-90-dm0029-013",
            "nike-air-max-90-dm0029-116", "nike-shox-nz-iq8263-002",
            "nike-shox-nz-ir5805-001", "nike-shox-r4-hq1988-600",
            "nike-zoom-pegasus-dz5985-001",
        ]
        models = [{"slug": slug, "in_stock": False, "last_changed": "2026-12-23T11:38:23-05:00"}
                  for slug in sold_out]
        models.append({"slug": "jordan-6-rings", "in_stock": True,
                       "last_changed": "2026-12-23T11:38:23-05:00"})
        entries = sitemap_model_entries(models, "https://duckwalksneakers.com",
                                        "2026-12-23T11:38:23-05:00", sample=True)
        urls = [u for u, _ in entries]
        self.assertEqual(urls, ["https://duckwalksneakers.com/jordan-6-rings/"])
        for slug in sold_out:
            self.assertNotIn(f"/{slug}/", "".join(urls))


class SampleBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.check_call([sys.executable, "build.py", "--sample"], cwd=ROOT)

    def _read(self, rel):
        with open(os.path.join(ROOT, "site", rel), encoding="utf-8") as f:
            return f.read()

    def test_colorway_in_title_and_heading(self):
        html = self._read("nike-dunk-low-panda/index.html")
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        h1 = re.search(r"<h1>(.*?)</h1>", html).group(1)
        desc = re.search(r'<meta name="description" content="(.*?)"', html).group(1)
        self.assertIn("Panda", title)
        self.assertIn("Panda", h1)
        self.assertIn("Panda", desc)

    def test_messy_sizes_cleaned_but_listings_kept(self):
        html = self._read("nike-dunk-low-panda/index.html")
        self.assertNotIn("10(SHOEBOXDAMAGE)", html)
        self.assertNotIn("Size VARIES", html)
        self.assertNotIn(">US VARIES<", html)
        self.assertIn("US 10", html)
        self.assertIn("Shoebox damage", html)
        self.assertIn("https://www.ebay.com/itm/SAMPLE0000000019", html)
        self.assertIn("https://www.ebay.com/itm/SAMPLE0000000020", html)
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        self.assertNotIn("VARIES", title)
        self.assertNotIn("SHOEBOXDAMAGE", title)

    def test_similar_shoes_section(self):
        html = self._read("nike-dunk-low-panda/index.html")
        self.assertIn("Similar shoes", html)
        self.assertRegex(html, r'href="/jordan-[^"]+/"')

    def test_sold_out_page_and_sitemap(self):
        html = self._read("jordan-3-white-cement-reimagined/index.html")
        self.assertIn("Sold out for now", html)
        self.assertIn('content="noindex"', html)
        self.assertIn("/assets/sold-out.svg", html)
        self.assertNotIn("sample-img/dn3707-100.svg", html)
        self.assertNotIn("From our eBay listing item specifics", html)
        sitemap = self._read("sitemap.xml")
        self.assertNotIn("jordan-3-white-cement-reimagined", sitemap)
        self.assertIn("nike-dunk-low-panda", sitemap)
        site = os.path.join(ROOT, "site")
        for dirpath, _dirs, files in os.walk(site):
            if "index.html" not in files:
                continue
            rel = os.path.relpath(dirpath, site)
            if rel == "." or rel.startswith("brand" + os.sep) or rel.startswith("guides" + os.sep) or rel == "privacy":
                continue
            html = self._read(os.path.join(rel, "index.html"))
            if "Sold out for now" in html or 'class="model is-out"' in html:
                self.assertIn('content="noindex"', html)
                self.assertNotIn("/" + rel.replace(os.sep, "/") + "/", sitemap)
        home = self._read("index.html")
        self.assertNotIn("jordan-3-white-cement-reimagined", home)
        brand = self._read("brand/jordan/index.html")
        self.assertIn("jordan-3-white-cement-reimagined", brand)
        self.assertNotIn("sample-img/dn3707-100.svg", brand)

    def test_catalog_colorway_overrides_generic_sample_color(self):
        html = None
        site = os.path.join(ROOT, "site")
        for dirpath, _dirs, files in os.walk(site):
            if "index.html" not in files:
                continue
            page = self._read(os.path.join(os.path.relpath(dirpath, site), "index.html"))
            if "FJ4146-002" in page and "Sold out for now" not in page:
                html = page
                break
        self.assertIsNotNone(html)
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        h1 = re.search(r"<h1>(.*?)</h1>", html).group(1)
        self.assertIn("Black/University Red", title)
        self.assertIn("Black/University Red", h1)
        self.assertNotIn("\u201cBlack\u201d", title)
        self.assertNotIn("\u201cBlack\u201d", h1)

    def test_jordan_6_rings_sample_page_has_about_and_fit(self):
        html = None
        site = os.path.join(ROOT, "site")
        for dirpath, _dirs, files in os.walk(site):
            if "index.html" not in files:
                continue
            page = self._read(os.path.join(os.path.relpath(dirpath, site), "index.html"))
            if "323419-147" in page and "Jordan 6 Rings" in page:
                html = page
                break
        self.assertIsNotNone(html)
        self.assertIn("About the", html)
        self.assertIn("Fit &amp; sizing", html)
        self.assertIn("6 Rings", html)

    def test_sample_content_has_no_banned_phrases(self):
        html = self._read("nike-dunk-low-panda/index.html")
        self.assertNotIn("Naples", html)
        self.assertNotIn("Vinted", html)
        self.assertIn("Southwest Florida", html)


if __name__ == "__main__":
    unittest.main()
