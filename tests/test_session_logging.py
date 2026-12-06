"""Pilot evidence must match accepted state, remain private, and survive reset."""

import json
import threading

import pytest
from conftest import SuppliedTools, decision, evidence, propose, ready
from test_agent_integration import ScriptedModel, action, contextual_decision

from agent import Agent
from providers import ProviderError
from session_logging import RecordingError, SessionLog


def events(log):
    return [json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()]


def recorder(tmp_path, participant="P01", **kwargs):
    return SessionLog(
        tmp_path, participant, "L01", "test", "test model", purpose="validation", **kwargs
    )


def test_every_event_is_flushed_valid_json_with_a_unique_ordered_sequence(tmp_path):
    log = recorder(tmp_path)
    threads = [
        threading.Thread(target=lambda: [log.record("test", {"n": n}) for n in range(10)])
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    records = events(log)
    assert len(records) == 41  # visible before closing the recording
    assert [e["sequence"] for e in records] == list(range(1, 42))
    assert all(e["timestamp"].endswith("Z") and e["session_id"] == log.session_id for e in records)
    log.close("reset")
    assert events(log)[-1]["data"]["reason"] == "reset"
    log.close()  # idempotent


def test_records_redact_known_keys_and_token_strings_at_every_depth(tmp_path):
    secret = "SHORTSECRET"
    log = recorder(tmp_path, secrets=(secret,))
    log.record(
        "message",
        {
            "content": secret,
            "nested": [{"v": "Bearer another-secret"}],
            "token": "sk-no-digits-either",
        },
    )
    log.close()
    text = log.path.read_text(encoding="utf-8")
    for value in (secret, "another-secret", "sk-no-digits-either"):
        assert value not in text
    assert "[redacted]" in text


def test_new_sessions_never_overwrite_or_reload_previous_participant_state(tmp_path):
    first, second = recorder(tmp_path), recorder(tmp_path)
    first.record("message", {"content": "Only the first participant"})
    first.close()
    second.close()
    assert first.path != second.path
    assert "Only the first participant" not in second.path.read_text(encoding="utf-8")
    assert len(list(tmp_path.glob("*.jsonl"))) == 2


@pytest.mark.parametrize("participant", ["Alice", "../P01", "P1", "P01/name", ""])
def test_anonymous_participant_codes_are_validated_before_creating_files(tmp_path, participant):
    with pytest.raises(ValueError):
        recorder(tmp_path, participant)
    assert not list(tmp_path.iterdir())


def test_logging_captures_real_messages_tools_menu_versions_and_accepted_approvals(tmp_path):
    tools = SuppliedTools()
    model = ScriptedModel(
        [
            action("propose", dishes=[{"slot_id": "d1-dinner", "name": "Soup"}]),
            contextual_decision(),
        ]
    )
    agent = Agent(model, tools)
    log = recorder(tmp_path)
    agent.start_recording(log)
    # Establish a validated fixture; recording still observes the real proposal and approval.
    manager = ready(1, tools=agent.manager.tools)
    manager.recorder = log
    agent.manager = manager
    agent.reply("Suggest dinner")
    agent.reply("Yes, I approve")
    agent.close_recording("test_complete")
    records = events(log)
    messages = [e["data"] for e in records if e["event"] == "message"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
    calls = [e["data"]["tool"] for e in records if e["event"] == "tool_call"]
    assert calls == ["search_recipes", "get_nutrition", "get_prices"]
    approvals = [e["data"] for e in records if e["event"] == "approval"]
    assert len(approvals) == 1 and approvals[0]["quote"] == "Yes, I approve"
    menus = [e["data"] for e in records if e["event"] == "menu_version"]
    assert not menus[0]["meals"]["d1-dinner"]["approved"]
    assert menus[-1]["meals"]["d1-dinner"]["approved"]
    assert len([e for e in records if e["event"] == "turn_finished"]) == 2


def test_rejected_decision_is_not_recorded_as_an_accepted_action(tmp_path):
    manager = ready(1)
    log = recorder(tmp_path)
    manager.recorder = log
    propose(manager)
    before = len(events(log))
    with pytest.raises(ValueError):
        manager.apply(
            "decision",
            {**evidence(manager, "yes"), "target": "stale", "revision": 1, "decision": "approve"},
        )
    assert len(events(log)) == before
    assert not any(e["event"] == "approval" for e in events(log))
    log.close()


def test_logging_failure_is_latched_and_prevents_another_turn(tmp_path):
    class BrokenFile:
        def write(self, data):
            raise OSError("disk full")

        def close(self):
            pass

    agent = Agent(ScriptedModel([]), SuppliedTools())
    log = recorder(tmp_path)
    agent.start_recording(log)
    log.file.close()
    log.file = BrokenFile()
    with pytest.raises(RecordingError, match="recording failed"):
        agent.reply("A message")
    assert log.failed and not agent.manager.state.turns
    with pytest.raises(RecordingError):
        agent.reply("Another message")
    with pytest.raises(RecordingError):
        log.close()


def test_provider_errors_are_recorded_without_fabricating_an_assistant_reply(tmp_path):
    def fail(messages):
        raise ProviderError("Connection failed")

    agent = Agent(ScriptedModel([fail]), SuppliedTools())
    log = recorder(tmp_path)
    agent.start_recording(log)
    with pytest.raises(ProviderError):
        agent.reply("Hello")
    log.close()
    records = events(log)
    assert len([e for e in records if e["event"] == "message"]) == 1
    assert any(e["event"] == "turn_finished" and e["data"]["status"] == "error" for e in records)


def test_recording_cannot_be_attached_to_an_existing_conversation(tmp_path):
    agent = Agent(ScriptedModel([action("respond")]), SuppliedTools())
    agent.reply("Existing conversation")
    log = recorder(tmp_path)
    with pytest.raises(ValueError, match="fresh session"):
        agent.start_recording(log)
    log.close()


def test_cli_records_by_default_with_no_study_controls(tmp_path):
    from main import main
    from providers import Response

    inputs = iter(["Hello", "exit"])
    output = []
    model = ScriptedModel([Response(message="Which day?", action="respond", arguments_json="{}")])
    assert (
        main(
            ["--log-dir", str(tmp_path)],
            input_fn=lambda _: next(inputs),
            output_fn=output.append,
            provider_factory=lambda _: model,
        )
        == 0
    )
    records = [
        json.loads(line)
        for line in next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
    ]
    metadata = records[0]["data"]
    assert metadata["purpose"] == "session" and metadata["interface"] == "cli"
    assert metadata["participant_id"] is None and metadata["order"] is None
    assert [e["data"]["content"] for e in records if e["event"] == "message"][-2:] == [
        "Hello",
        "Which day?",
    ]
    assert records[-1]["event"] == "session_ended" and "/finish" not in "\n".join(output)


def test_cli_can_still_log_legacy_study_metadata(tmp_path, monkeypatch):
    from main import main
    from providers import Response

    inputs = iter(["Hello", "exit"])
    output = []
    model = ScriptedModel([Response(message="Which day?", action="respond", arguments_json="{}")])
    monkeypatch.setenv("PILOT_LAPTOP_ID", "L02")
    assert (
        main(
            [
                "--record",
                "--participant",
                "P01",
                "--order",
                "B-A",
                "--log-dir",
                str(tmp_path),
                "--recording-purpose",
                "validation",
            ],
            input_fn=lambda prompt: next(inputs),
            output_fn=output.append,
            provider_factory=lambda provider: model,
        )
        == 0
    )
    records = [
        json.loads(line)
        for line in next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
    ]
    assert any(e["event"] == "message" and e["data"]["content"] == "Hello" for e in records)
    assert any(e["event"] == "message" and e["data"]["content"] == "Which day?" for e in records)
    assert records[0]["data"]["laptop_id"] == "L02"
    assert records[0]["data"]["order"] == "B-A"
    assert records[0]["data"]["condition"] == "A"
    assert records[-1]["event"] == "session_ended"


def test_cli_does_not_accept_an_incomplete_pilot_task(tmp_path):
    from main import main

    inputs = iter(["/finish", "exit"])
    output = []
    assert (
        main(
            ["--record", "--participant", "P01", "--log-dir", str(tmp_path)],
            input_fn=lambda prompt: next(inputs),
            output_fn=output.append,
            provider_factory=lambda provider: ScriptedModel([]),
        )
        == 0
    )
    records = [
        json.loads(line)
        for line in next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
    ]
    assert not any(e["event"] == "task_accepted" for e in records)
    assert any(e["event"] == "control_rejected" for e in records)


def test_cli_finish_uses_the_shopping_list_of_the_current_revision(tmp_path):
    import time

    from main import conversation
    from rendering import shopping_list, shopping_text

    def fail_after_change(_messages):
        manager.state.revision += 1
        raise ProviderError("Reply failed after the menu changed")

    model = ScriptedModel([action("respond"), fail_after_change, action("respond")])
    agent = Agent(model, SuppliedTools())
    log = recorder(tmp_path)
    agent.start_recording(log)
    manager = ready(2, ("lunch", "dinner"), agent.manager.tools)
    propose(manager)
    decision(manager)
    manager.apply("mode", {**evidence(manager, "Show together"), "mode": "together"})
    propose(manager)
    decision(manager)
    agent.manager = manager
    first_revision = manager.state.revision
    inputs = iter(["Show my plan", "Change dinner", "/finish", "Show the new plan", "/finish"])
    output = []
    assert conversation(agent, lambda _: next(inputs), output.append, time.monotonic()) == 0
    records = events(log)
    views = [e["data"]["revision"] for e in records if e["event"] == "view_opened"]
    assert views == [first_revision, first_revision + 1]
    assert output.count(shopping_text(shopping_list(manager.state))) == 2
    assert len([e for e in records if e["event"] == "control_rejected"]) == 1
    assert [e["data"]["revision"] for e in records if e["event"] == "task_accepted"] == views[-1:]


@pytest.mark.parametrize("value", [float("nan"), object()])
def test_invalid_event_data_stops_recording_instead_of_silently_omitting_it(tmp_path, value):
    log = recorder(tmp_path)
    with pytest.raises(RecordingError):
        log.record("invalid_event", {"value": value})
    assert log.failed
    with pytest.raises(RecordingError):
        log.record("message", {"role": "user", "content": "Do not silently resume"})
    with pytest.raises(RecordingError):
        log.close()
    assert log.closed
