"""Regression gates for the pilot's conversation-level failures."""

from agent import SYSTEM_PROMPT


def test_agent_matches_user_language_and_reuses_already_given_answers():
    prompt = " ".join(SYSTEM_PROMPT.split())
    assert "Reply in the user's language, including Hebrew or English" in prompt
    assert "do not ask it again" in prompt
    assert "as few turns as practical" in prompt


def test_agent_keeps_priorities_current_and_reports_correction_results():
    prompt = " ".join(SYSTEM_PROMPT.split())
    assert "Keep the user's stated priorities active" in prompt
    assert "A user can change them mid-session" in prompt
    assert "show the revised meal before claiming the correction was applied" in prompt
    assert "explain the conflict and offer alternatives" in prompt


def test_agent_collects_user_defined_variety_without_a_fixed_rotation_rule():
    prompt = " ".join(SYSTEM_PROMPT.split())
    assert "max_occurrences_per_dish" in prompt
    assert "No prescribed calories" in prompt
    assert "automatic variety/protein rotation rule" in prompt
