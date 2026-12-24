from chaos.agents.realnames import names_one, neutral
from chaos.agents.service import check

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
