import json
import pathlib
from unittest import mock

import pytest

from decision_router import CHECKPOINTS, CLARIFICATION, DecisionError, DecisionRouter, route_plan, select_specialists

CASES = json.loads((pathlib.Path(__file__).parent / "data" / "router_cases.json").read_text())


@pytest.mark.parametrize("threshold", [0.3, 0.5, 0.7])
def test_mapping_matches_labels(threshold):
    """Recorded Decision-1.1 probabilities must map to the labelled specialists."""
    for case in CASES:
        picked = set(select_specialists(case["probabilities"], threshold))
        must, may = set(case["must"]), set(case["may"])
        assert must <= picked <= must | may, case["question"]


def test_customer_owns_segment_purchases():
    p = {"in_scope": 1, "asks_stock": 0, "asks_customer_segments": 0.9, "asks_product_details": 0.9, "asks_sales_org": 0.9}
    assert select_specialists(p) == ["customer"]


def test_route_plan_single_and_multi():
    single = route_plan("Q?", ["sales"])
    assert single["sales_question"] == "Q?" and single["product_question"] == "" and single["clarification"] == ""
    multi = route_plan("Q?", ["product", "inventory"])
    assert multi["product_question"].startswith("Q?") and "Answer only the part about" in multi["inventory_question"]
    assert route_plan("Q?", [])["clarification"] == CLARIFICATION


def _response(status, probs=None, headers=None):
    r = mock.Mock(status_code=status, headers=headers or {}, text="")
    r.json.return_value = {"answers": {k: {"type": "noul", "noul": probs.get(k, 0.0)} for k in CHECKPOINTS}} if probs else {}
    return r


def _router():
    cred = mock.Mock()
    cred.get_token.return_value = mock.Mock(token="t")
    return DecisionRouter(endpoint="https://acct.services.ai.azure.com/", deployment="decision-router", credential=cred)


async def test_run_returns_route_plan_json_and_retries_429():
    probs = {"in_scope": 0.99, "asks_stock": 0.98, "asks_product_details": 0.97}
    with mock.patch("decision_router.requests.post",
                    side_effect=[_response(429, headers={"Retry-After": "0"}), _response(200, probs)]) as post, \
            mock.patch("decision_router.time.sleep"):
        router = _router()
        result = await router.run("Top 3 bikes in 2013 and enough stock?")
    plan = json.loads(result.text)
    assert plan["product_question"] and plan["inventory_question"] and not plan["sales_question"]
    assert router.last_decision["specialists"] == ["product", "inventory"]
    assert post.call_args.args[0] == "https://acct.services.ai.azure.com/providers/microsoft/v1/systemone"
    assert post.call_args.kwargs["json"]["state"]["request"] == "Top 3 bikes in 2013 and enough stock?"


def test_last_user_text_unwraps_message_dict():
    from agent_framework import Message

    from decision_router import _last_user_text
    wrapped = str({"role": "user", "text": "Top bikes?"})
    assert _last_user_text([Message(role="user", contents=[wrapped])]) == "Top bikes?"
    assert _last_user_text("Top bikes?") == "Top bikes?"


async def test_run_raises_on_http_error():
    with mock.patch("decision_router.requests.post", return_value=_response(500)):
        with pytest.raises(DecisionError):
            await _router().run("Q?")
