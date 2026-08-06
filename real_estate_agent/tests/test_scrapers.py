"""Parsing tests against recorded HTML fixtures — no network, no Playwright.
Exercises the pure `parse_listings()` path documented in scrapers/base.py.
"""
from pathlib import Path

from core.criteria import evaluate
from core.models import CriteriaState, Source
from scrapers.generic_html import GenericTrialScraper
from scrapers.madlan import MadlanScraper
from scrapers.yad2 import Yad2Scraper

FIXTURES = Path(__file__).parent / "fixtures"
CRITERIA = CriteriaState(
    price_min=4800, price_max=7200, rooms_min=4.0, rooms_max=5.0,
    delay_min_s=8, delay_max_s=30,
)


def test_yad2_next_data_parsing_extracts_all_items():
    html = (FIXTURES / "yad2_sample.html").read_text(encoding="utf-8")
    source = Source(id=1, name="Yad2", kind="site", url_or_handle="https://www.yad2.co.il/realestate/rent")
    scraper = Yad2Scraper(source, {})
    listings = scraper.parse_listings(html, "https://www.yad2.co.il/realestate/rent")
    assert len(listings) == 4
    urls = {l.url for l in listings}
    assert "https://www.yad2.co.il/realestate/item/abcd1" in urls


def test_yad2_listings_filtered_by_criteria_produce_expected_matches():
    html = (FIXTURES / "yad2_sample.html").read_text(encoding="utf-8")
    source = Source(id=1, name="Yad2", kind="site", url_or_handle="https://www.yad2.co.il/realestate/rent")
    scraper = Yad2Scraper(source, {})
    listings = scraper.parse_listings(html, "https://www.yad2.co.il/realestate/rent")

    matches = []
    for listing in listings:
        is_match, score = evaluate(listing, CRITERIA)
        listing.is_match = is_match
        listing.match_score = score
        if is_match:
            matches.append(listing)

    # abcd1 (PH penthouse), abcd2 (PH ground+garden) match; abcd3 (Tel Aviv) and
    # abcd4 (Harish ground+garden, price 6200, still in-band) — Harish has a
    # nonzero weight too, so it should match with a lower score than PH listings.
    matched_ids = {l.external_id for l in matches}
    assert "1001" in matched_ids
    assert "1002" in matched_ids
    assert "1003" not in matched_ids  # Tel Aviv — unknown town, dropped

    ph_scores = [l.match_score for l in matches if l.town == "Pardes Hanna"]
    harish_scores = [l.match_score for l in matches if l.town == "Harish"]
    if harish_scores:
        assert max(ph_scores) > max(harish_scores)


def test_madlan_json_ld_parsing_and_filtering():
    html = (FIXTURES / "madlan_sample.html").read_text(encoding="utf-8")
    source = Source(id=2, name="Madlan", kind="site", url_or_handle="https://www.madlan.co.il/for-rent")
    scraper = MadlanScraper(source, {})
    listings = scraper.parse_listings(html, "https://www.madlan.co.il/for-rent")
    assert len(listings) == 3

    matches = []
    for listing in listings:
        is_match, score = evaluate(listing, CRITERIA)
        if is_match:
            matches.append(listing)
    matched_ids = {l.external_id for l in matches}
    assert matched_ids == {"m1", "m2"}  # m3 is Haifa, 2 rooms — filtered out


def test_generic_html_heuristic_fallback():
    html = (FIXTURES / "generic_listing_page.html").read_text(encoding="utf-8")
    source = Source(id=3, name="candidate", kind="site", url_or_handle="https://example-listings.co.il/")
    scraper = GenericTrialScraper(source, {})
    listings = scraper.parse_listings(html, source.url_or_handle)
    assert len(listings) == 3
    prices = sorted(l.price_ils for l in listings)
    assert prices == [5000, 5900, 6200]


def test_yad2_html_fallback_used_when_next_data_absent():
    html = (FIXTURES / "generic_listing_page.html").read_text(encoding="utf-8")
    source = Source(id=1, name="Yad2", kind="site", url_or_handle="https://www.yad2.co.il/realestate/rent")
    scraper = Yad2Scraper(source, {})
    listings = scraper.parse_listings(html, "https://www.yad2.co.il/realestate/rent")
    assert len(listings) == 3  # falls back to the price/rooms HTML heuristic
