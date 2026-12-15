"""Tests for the community SONiC custom compliance function."""

from types import SimpleNamespace

import pytest

from gc_extensions.community_sonic.compliance import custom_compliance


def compliance(actual, intended, match_config="m:a", ordered=False):
    rule = SimpleNamespace(match_config=match_config, config_ordered=ordered)
    return custom_compliance(SimpleNamespace(rule=rule, actual=actual, intended=intended))


@pytest.mark.parametrize(
    "actual, intended",
    [
        pytest.param({"m:a": {"L": [{"mtu": "9100"}]}}, {"m:a": {"L": [{"mtu": 9100}]}}, id="number-vs-string"),
        pytest.param({"m:a": {"up": True}}, {"m:a": {"up": "true"}}, id="boolean-vs-string"),
        pytest.param({"m:a": {}}, {}, id="empty-container-vs-missing-key"),
        pytest.param({}, None, id="no-intended-data"),
        pytest.param({"m:a": {"L": [{"n": 1}, {"n": 2}]}}, {"m:a": {"L": [{"n": 2}, {"n": 1}]}}, id="unordered-list"),
    ],
)
def test_encoding_differences_are_compliant(actual, intended):
    result = compliance(actual, intended)
    assert result == {"compliance": True, "compliance_int": 1, "ordered": False, "missing": "", "extra": ""}


def test_list_order_matters_when_the_rule_is_ordered():
    result = compliance({"m:a": {"L": [1, 2]}}, {"m:a": {"L": [2, 1]}}, ordered=True)
    assert result["compliance"] is False
    assert result["ordered"] is True


def test_differences_are_reported_as_missing_and_extra_paths():
    result = compliance(
        {"m:a": {"mtu": 9100, "old": 1}},
        {"m:a": {"mtu": 9000, "new": 1}},
    )
    assert result["compliance"] is False
    assert result["compliance_int"] == 0
    assert result["missing"] == ["root['m:a']['mtu']", "root['m:a']['new']"]
    assert result["extra"] == ["root['m:a']['mtu']", "root['m:a']['old']"]


def test_keys_outside_match_config_are_ignored():
    result = compliance({"m:a": {}, "m:b": {"x": 1}}, {"m:a": {}})
    assert result["compliance"] is True
