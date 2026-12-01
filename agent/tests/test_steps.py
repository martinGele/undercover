from agent.steps import STEP_LENGTH, StepRecorder, describe
from agent.tests.stubs import steps


def test_long_steps_are_shortened():
    StepRecorder("CLM-1001").record("x" * 1000)
    assert len(steps("CLM-1001")[0]) == STEP_LENGTH + 3


def test_a_tool_with_no_wording_records_no_step():
    assert describe("write_todos", {}) is None
