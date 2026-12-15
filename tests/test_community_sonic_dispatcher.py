import json
from unittest import mock

import pytest
from nornir.core.task import Result
from nornir_nautobot.exceptions import NornirNautobotException
from nornir_nautobot.plugins.tasks.dispatcher.default import DispatcherMixin

from gc_extensions.community_sonic.dispatcher import RestconfSonic

TEMPLATE_OUTPUT = """
sonic-port:sonic-port:
  PORT:
    PORT_LIST:
      - name: Ethernet0
        mtu: 9100
sonic-vlan:sonic-vlan:
"""


def render(task, logger, device, tmp_path, rendered):
    output_file = tmp_path / "intended" / "dev1.cfg"
    with mock.patch.object(
        DispatcherMixin, "generate_config", return_value=Result(host=task.host, result={"config": rendered})
    ):
        result = RestconfSonic.generate_config(
            task, logger, device, "sonic.j2", str(tmp_path), str(output_file), jinja_filters={}, jinja_env=None
        )
    return result, output_file


def test_rendered_yaml_is_stored_as_canonical_json(task, logger, make_device, tmp_path):
    result, output_file = render(task, logger, make_device(), tmp_path, TEMPLATE_OUTPUT)
    expected = {
        "sonic-port:sonic-port": {"PORT": {"PORT_LIST": [{"mtu": 9100, "name": "Ethernet0"}]}},
        "sonic-vlan:sonic-vlan": None,
    }
    assert json.loads(output_file.read_text()) == expected
    assert result.result["config"] == output_file.read_text()
    assert output_file.read_text() == json.dumps(expected, indent=4, sort_keys=True) + "\n"


def test_empty_output_is_stored_as_an_empty_mapping(task, logger, make_device, tmp_path):
    _, output_file = render(task, logger, make_device(), tmp_path, "\n")
    assert output_file.read_text() == "{}\n"


@pytest.mark.parametrize("rendered", ["- a\n- b\n", "key: [unclosed\n"], ids=["list", "invalid-yaml"])
def test_output_that_is_not_a_mapping_fails(task, logger, make_device, tmp_path, rendered):
    with pytest.raises(NornirNautobotException, match="E1014"):
        render(task, logger, make_device(), tmp_path, rendered)


def test_config_context_paths_override_the_rule_paths(make_device):
    device = make_device({"restconf": {"paths": ["/restconf/data/m:a"]}})
    with mock.patch("gc_extensions.community_sonic.dispatcher.apps.get_model") as get_model:
        assert RestconfSonic._get_paths(device, {"paths": ["/restconf/data/m:a"]}) == ["/restconf/data/m:a"]
    get_model.assert_not_called()


def test_paths_come_from_the_platforms_json_rules(make_device):
    rules = mock.Mock()
    rules.objects.filter.return_value.values_list.return_value = [
        "sonic-vlan:sonic-vlan\n",
        "sonic-port:sonic-port\nsonic-vlan:sonic-vlan",
    ]
    with mock.patch("gc_extensions.community_sonic.dispatcher.apps.get_model", return_value=rules):
        paths = RestconfSonic._get_paths(make_device(), {"root": "/restconf/data/", "paths": []})
    assert paths == ["/restconf/data/sonic-port:sonic-port", "/restconf/data/sonic-vlan:sonic-vlan"]
    rules.objects.filter.assert_called_once_with(platform="platform", config_type="json")
