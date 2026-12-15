import pytest
from nornir_nautobot.exceptions import NornirNautobotException

from gc_extensions.dunder.compliance import nested_config, parse_dunder_sections

CONFIG = """interface GigabitEthernet1/0/2
 description uplink
 service-policy input INPUTVALUE
 lldp transmit
!
interface GigabitEthernet1/0/3
 description access
!
interface-range Gi1
 service-policy input X
!
ntp server 192.0.2.1
"""


def test_lines_share_one_parent_and_give_their_children():
    assert parse_dunder_sections("interface__service-policy\ninterface__lldp\n") == (
        "interface",
        ["service-policy", "lldp"],
    )


@pytest.mark.parametrize(
    "match_config, message",
    [
        pytest.param("interface", "on every line", id="no-dunder"),
        pytest.param("interface__lldp\nntp__server", "exactly one parent", id="two-parents"),
        pytest.param("", "exactly one parent", id="empty"),
    ],
)
def test_invalid_rules_are_rejected(match_config, message):
    with pytest.raises(NornirNautobotException, match=message):
        parse_dunder_sections(match_config)


def test_only_matching_child_lines_are_kept_under_every_parent():
    assert nested_config(CONFIG, "interface", ["service-policy", "lldp"], "cisco_ios") == "\n".join(
        [
            "interface GigabitEthernet1/0/2",
            " service-policy input INPUTVALUE",
            " lldp transmit",
            "interface GigabitEthernet1/0/3",
            "interface-range Gi1",
            " service-policy input X",
        ]
    )


def test_a_parent_with_no_matching_children_is_kept():
    assert (
        nested_config(CONFIG, "interface GigabitEthernet1/0/3", ["lldp"], "cisco_ios")
        == "interface GigabitEthernet1/0/3"
    )
