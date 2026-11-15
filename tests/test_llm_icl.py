import math

import numpy as np

import pandas as pd

from src.llm.icl import _cell, nested_balanced, parse_probability, system_prompt, user_prompt


def test_cell_keeps_two_decimals():
    assert [_cell(v) for v in (0.13, 0.08, 0.001, 6.4, 6.0, 12000.0, -3.1, -0.5, -0.001, 0.0)] == \
        ["0.13", "0.08", "0", "6.4", "6", "12000", "-3.1", "-0.5", "0", "0"]
    assert _cell(float("nan")) == "NA" and _cell(pd.NA) == "NA" and _cell("AA") == "AA"


def test_parse_probability():
    assert parse_probability("0.35") == 0.35
    assert parse_probability(" 0.8\n") == 0.8
    assert parse_probability("35%") == 0.35
    assert parse_probability("Probability: 70") == 0.7
    assert parse_probability("1") == 1.0
    assert math.isnan(parse_probability("unsure"))
    assert math.isnan(parse_probability("250"))


def test_examples_nested_and_balanced():
    late, on_time = np.arange(100), np.arange(100, 400)
    order = nested_balanced(late, on_time, 64, np.random.default_rng(0))
    assert len(set(order)) == 64
    for k in (2, 4, 16, 64):
        assert np.isin(order[:k], late).sum() == k // 2


def test_prompt_prefix_shared_across_flights_and_shots():
    ex = [("a,1", 1), ("b,2", 0), ("c,3", 1), ("d,4", 0)]
    p1, p2 = user_prompt(ex, "x,9"), user_prompt(ex, "y,8")
    shared = p1[: p1.index("x,9")]
    assert p2.startswith(shared)
    assert user_prompt(ex[:2], "x,9").startswith(user_prompt(ex, "x,9")[:p1.index("c,3")])
    assert "18%" in system_prompt(0.18)


def test_parse_probabilities():
    from src.llm.icl import parse_probabilities
    good = '{"under_15": 0.7, "from_15_to_59": 0.2, "60_plus": 0.1}'
    assert np.allclose(parse_probabilities(good), [0.7, 0.2, 0.1])
    assert np.allclose(parse_probabilities("Sure:\n" + good + "\n"), [0.7, 0.2, 0.1])
    # off by rounding: accepted and renormalized
    assert np.allclose(parse_probabilities('{"under_15": 0.33, "from_15_to_59": 0.33, "60_plus": 0.33}'),
                       [1 / 3] * 3)
    # echoed class labels, values out of range, wrong sums, missing keys: rejected
    assert parse_probabilities("0,1,2") is None
    assert parse_probabilities("0.7, 0.2, 0.1") is None
    assert parse_probabilities('{"under_15": 0, "from_15_to_59": 1, "60_plus": 2}') is None
    assert parse_probabilities('{"under_15": 0.5, "from_15_to_59": 0.3, "60_plus": 0.4}') is None
    assert parse_probabilities('{"under_15": 70, "from_15_to_59": 20, "60_plus": 10}') is None
    assert parse_probabilities('{"under_15": 0.9, "60_plus": 0.1}') is None
    assert parse_probabilities('{"under_15": "high", "from_15_to_59": 0.2, "60_plus": 0.1}') is None
    assert parse_probabilities("unsure") is None and parse_probabilities("") is None


def test_stratified_examples_nested_and_balanced():
    from src.llm.icl import nested_stratified
    groups = [np.arange(100), np.arange(100, 400), np.arange(400, 450)]
    order = nested_stratified(groups, 63, np.random.default_rng(0))
    assert len(set(order)) == 63
    for k in (3, 15, 63):
        assert [np.isin(order[:k], g).sum() for g in groups] == [k // 3] * 3


def test_multiclass_prompt_prefix_shared():
    from src.llm.icl import system_prompt_multiclass, user_prompt_multiclass
    ex = [("a,1", 0), ("b,2", 1), ("c,3", 2)]
    p1, p2 = user_prompt_multiclass(ex, "x,9"), user_prompt_multiclass(ex, "y,8")
    assert p2.startswith(p1[: p1.index("x,9")])
    assert "delay_class" in p1 and "a,1,under_15" in p1 and "c,3,60_plus" in p1
    assert "70% under_15" in system_prompt_multiclass(np.array([0.7, 0.2, 0.1]))
