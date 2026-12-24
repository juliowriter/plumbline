from unittest.mock import MagicMock

import pytest

from plumbline.config import Settings
from plumbline.providers.base import Usage
from plumbline.tracing import LangfuseTrace, make_client, mask

KEY = "AKIA" + "Q7R2M9KD4WTB6ZPL"


def test_mask_reaches_nested_values():
    assert KEY not in repr(mask(data={"a": [KEY, {"b": f"x {KEY}"}], "n": 1}))


def test_records_nodes_and_model_calls():
    client = MagicMock()
    trace = LangfuseTrace(client, "review", {})
    with trace.node("index"):
        pass
    trace.generation(Usage("assess:tests", "m", 10, 5, 0.01), "system", "prompt", None)
    trace.end({"cost_usd": 0.01})
    root = client.start_observation.return_value
    names = [c.kwargs["name"] for c in root.start_observation.call_args_list]
    assert names == ["index", "assess:tests"]
    assert root.start_observation.call_args.kwargs["cost_details"] == {"total": 0.01}
    client.flush.assert_called_once()


def test_broken_tracing_never_stops_a_review():
    client = MagicMock()
    client.start_observation.side_effect = RuntimeError
    trace = LangfuseTrace(client, "review", {})
    with trace.node("index"):
        done = True
    trace.end({})
    assert done


def test_errors_in_a_node_are_recorded_without_their_text():
    client = MagicMock()
    trace = LangfuseTrace(client, "review", {})
    with pytest.raises(ValueError), trace.node("index"):
        raise ValueError("repository text")
    assert "repository text" not in repr(client.mock_calls)


def test_no_keys_means_no_tracing():
    assert make_client(Settings(_env_file=None, LANGFUSE_PUBLIC_KEY="")) is None


def test_only_our_own_records_can_reach_langfuse():
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider

    keys = {"LANGFUSE_PUBLIC_KEY": "pk-lf-x", "LANGFUSE_SECRET_KEY": "sk-lf-x"}
    client = make_client(Settings(_env_file=None, LANGFUSE_BASE_URL="http://127.0.0.1:9", **keys))
    try:
        # Libraries such as Anthropic's record into the shared provider
        assert not isinstance(trace.get_tracer_provider(), TracerProvider)
    finally:
        client.shutdown()
