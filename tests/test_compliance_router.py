from types import SimpleNamespace
from unittest import mock

import pytest

from gc_extensions import compliance


@pytest.mark.parametrize("config_type", ["cli", "json"])
def test_the_rule_config_type_picks_the_function(config_type):
    obj = SimpleNamespace(rule=SimpleNamespace(config_type=config_type))
    with mock.patch.dict(compliance.COMPLIANCE_BY_CONFIG_TYPE, {config_type: mock.Mock(return_value="result")}):
        assert compliance.custom_compliance(obj) == "result"
        compliance.COMPLIANCE_BY_CONFIG_TYPE[config_type].assert_called_once_with(obj)


def test_an_unhandled_config_type_fails():
    with pytest.raises(ValueError, match="config type `xml`"):
        compliance.custom_compliance(SimpleNamespace(rule=SimpleNamespace(config_type="xml")))
