from core.criteria import evaluate, normalize_town
from core.models import CriteriaState, Listing

CRITERIA = CriteriaState(
    price_min=4800, price_max=7200, rooms_min=4.0, rooms_max=5.0,
    delay_min_s=8, delay_max_s=30,
)


def make_listing(**overrides) -> Listing:
    base = dict(
        source_id=1, url="https://example.com/1", title="", description="",
        price_ils=6000, rooms=4.5, town="פרדס חנה", is_penthouse=True,
        is_ground_floor=False, has_garden=False, condition="renovated",
    )
    base.update(overrides)
    return Listing(**base)


def test_normalize_town_hebrew_variants():
    assert normalize_town("פרדס חנה") == "Pardes Hanna"
    assert normalize_town("פרדס חנה-כרכור") == "Pardes Hanna"
    assert normalize_town("כרכור") == "Pardes Hanna"
    assert normalize_town("חריש") == "Harish"
    assert normalize_town("Tel Aviv") is None
    assert normalize_town(None) is None


def test_penthouse_matches():
    listing = make_listing(is_penthouse=True, is_ground_floor=False, has_garden=False)
    is_match, score = evaluate(listing, CRITERIA)
    assert is_match
    assert score > 0


def test_ground_floor_without_garden_does_not_match():
    listing = make_listing(is_penthouse=False, is_ground_floor=True, has_garden=False)
    is_match, _ = evaluate(listing, CRITERIA)
    assert not is_match


def test_ground_floor_with_garden_matches():
    listing = make_listing(is_penthouse=False, is_ground_floor=True, has_garden=True)
    is_match, score = evaluate(listing, CRITERIA)
    assert is_match
    assert score > 0


def test_middle_floor_no_garden_rejected():
    listing = make_listing(
        is_penthouse=False, is_ground_floor=False, has_garden=False, floor="3",
    )
    is_match, _ = evaluate(listing, CRITERIA)
    assert not is_match


def test_price_out_of_band_rejected():
    listing = make_listing(price_ils=10000)
    is_match, _ = evaluate(listing, CRITERIA)
    assert not is_match


def test_rooms_out_of_band_rejected():
    listing = make_listing(rooms=2.0)
    is_match, _ = evaluate(listing, CRITERIA)
    assert not is_match


def test_unknown_town_rejected():
    listing = make_listing(town="Tel Aviv")
    is_match, _ = evaluate(listing, CRITERIA)
    assert not is_match


def test_unrenovated_old_condition_rejected():
    listing = make_listing(condition="unknown", title="דירה ישנה", description="")
    is_match, _ = evaluate(listing, CRITERIA)
    assert not is_match


def test_pardes_hanna_scores_higher_than_harish():
    ph = make_listing(town="פרדס חנה")
    harish = make_listing(town="חריש")
    _, ph_score = evaluate(ph, CRITERIA)
    _, harish_score = evaluate(harish, CRITERIA)
    assert ph_score > harish_score


def test_keyword_fallback_detects_penthouse_from_title():
    listing = make_listing(is_penthouse=False, title="פנטהאוז מדהים למכירה", description="")
    is_match, _ = evaluate(listing, CRITERIA)
    assert is_match
    assert listing.is_penthouse is True


def test_keyword_fallback_detects_garden_and_ground_floor():
    listing = make_listing(
        is_penthouse=False, is_ground_floor=False, has_garden=False,
        floor="קרקע", description="דירת גן מקסימה עם גינה גדולה",
    )
    is_match, _ = evaluate(listing, CRITERIA)
    assert is_match
    assert listing.is_ground_floor is True
    assert listing.has_garden is True
