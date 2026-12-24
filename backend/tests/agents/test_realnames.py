import re
from itertools import product

from chaos.agents.realnames import names_one, neutral
from chaos.agents.service import check
from chaos.agents.styles import NEW_MARKETS, PRODUCT_NAMES, STYLES, TIER_WORDS
from chaos.world import catalog

REPORT = {"public": {
    "markets": [{"key": "home", "brands": [{"name": "Møbelhus", "price": "20.00"}, {"name": "Shell"}, {"name": "Café Noir"}]}, {"key": "new"}],
    "suppliers": [{"name": "Timber & Sons"}],
}}


def test_names_are_found_as_whole_words_in_any_usual_spelling():
    brands = {"Shell", "Café Noir", "H&M"}
    for text in ("Shell is dear.", "SHELL's prices", "we beat cafe noir", "CAFÉ NOIR", "like H&M, but better"):
        assert names_one(text, brands)
    for text in ("an empty shell company", "Shelley", "Shellfish", ""):
        assert not names_one(text, brands)
    assert not names_one("anything", ())


def test_spellings_that_people_and_models_use_are_caught():
    brands = {"IKEA", "H&M", "Albert Heijn", "Apple"}
    for text in ("ikea", "IKEAs", "Ikéa", "I.K.E.A.", "Ikea24", "H and M", "h & m", "AlbertHeijn", "albert-heijn", "Apple's"):
        assert names_one(f"like {text} does", brands), text
    for text in ("an apple a day", "pineapples", "them and me", "Albert and Heidi"):
        assert not names_one(text, brands), text
    assert names_one("apple juice bar", brands, strict=True)
    assert neutral("Cafés like Ikéa, and H and M's.", {"public": {"suppliers": [{"name": "IKEA"}, {"name": "H&M"}]}}) == "Cafés like a supplier, and a supplier's."


def test_prose_loses_real_names_and_names_are_left_for_the_engine():
    answer = {
        "decision_type": "growth", "reasoning_summary": "Shell cheats, and Timber & Sons is slow.", "expected_outcome": "Møbelhus fails.",
        "risk_assessment": "low", "actions": [
            {"type": "set_strategy", "strategy": "Beat Shell", "goals": ["Outlive Café Noir"], "focus_market": "home"},
            {"type": "create_product", "name": "Shell Chair", "market": "home"},
        ],
    }
    clean = neutral(answer, REPORT)
    assert clean["reasoning_summary"] == "an established brand cheats, and a supplier is slow."
    assert clean["expected_outcome"] == "an established brand fails."
    assert clean["actions"][0]["strategy"] == "Beat an established brand"
    assert clean["actions"][0]["goals"] == ["Outlive an established brand"]
    assert clean["actions"][1]["name"] == "Shell Chair"
    decision, problem = check(answer, REPORT)
    assert decision and not problem and "Shell" not in decision.reasoning_summary


def test_reports_without_real_names_change_nothing():
    assert neutral({"a": ["Shell"]}, {}) == {"a": ["Shell"]}


def test_no_invented_name_matches_a_real_company():
    real = {name for brands in catalog.BRANDS.values() for name, *_ in brands} | {name for name, *_ in catalog.SUPPLIERS}
    words = [w for group in TIER_WORDS.values() for w in group]
    products = [p for group in PRODUCT_NAMES.values() for p in group]
    invented = [
        *(brand for style in STYLES.values() for brand in style.brands), *(c.name for c in catalog.CEOS), *products,
        *(f"{w} {p}" for w, p in product(words, products)), *(text for group in NEW_MARKETS.values() for pair in group for text in pair),
    ]
    assert len(real) > 30 and len(invented) > 500
    matcher = re.compile("|".join(rf"(?<!\w){re.escape(name)}(?!\w)" for name in real), re.IGNORECASE)
    assert [text for text in invented if matcher.search(text)] == []


def test_every_real_name_is_taken_out_of_prose():
    for name in [n for brands in catalog.BRANDS.values() for n, *_ in brands]:
        report = {"public": {"markets": [{"brands": [{"name": name}]}]}}
        assert neutral(f"We beat {name}'s price.", report) == "We beat an established brand's price."
