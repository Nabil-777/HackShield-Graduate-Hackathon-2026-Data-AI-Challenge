import pytest

from scripts.unavailability import SCENARIOS, run_unavailability_scenarios


@pytest.fixture(scope="module")
def scenarios():
    return run_unavailability_scenarios()


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_unavailability_preserves_citations(scenarios, scenario):
    result = scenarios[scenario]
    assert result["n_claims"] == len(result["cases"]) == 4
    assert all(case["citations_valid"] for case in result["cases"])


@pytest.mark.parametrize("scenario", ["no_image", "no_document", "image_agent_crash", "document_agent_crash"])
def test_missing_inputs_and_agent_crashes_prevent_automatic_payout(scenarios, scenario):
    for case in scenarios[scenario]["cases"]:
        assert (case["decision"], case["route"]) != ("covered", "automatic")
        if scenario.endswith("_crash"):
            assert case["failed_steps"] == [scenario.removesuffix("_crash")]
            assert "extraction_failed" in case["error_states"]


def test_missing_yolo_weights_exercise_raster_fallback(scenarios):
    cases = scenarios["yolo_weights_missing"]["cases"]
    baseline = scenarios["baseline"]["cases"]
    assert [(c["decision"], c["route"]) for c in cases] == [(c["decision"], c["route"]) for c in baseline]
    assert [case["vision_fallback_reasons"] for case in cases] == [
        ["weights_missing"], ["weights_missing"], ["weights_missing"], [],
    ]
