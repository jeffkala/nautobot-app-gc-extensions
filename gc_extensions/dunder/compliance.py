"""A Golden Config custom compliance function for nested CLI sections, written with a `__` ("dunder").

A CLI rule's **Config to Match** normally names whole top-level sections. With **Custom Compliance** checked, each
line can instead be `<parent>__<child>`: compliance then covers only the child lines that contain `<child>`, under
every parent line that starts with `<parent>`. Every line of one rule must share the same parent:

```text
interface__service-policy
interface__lldp
```

compares, for every `interface ...` section, only its lines containing `service-policy` or `lldp`:

```text
interface GigabitEthernet1/0/2
 service-policy input INPUTVALUE
 service-policy output OUTPUTVALUE
```

A parent line is kept even when none of its child lines match, so an interface missing on one side still counts.
"""

from __future__ import annotations

from netutils.config.compliance import parser_map
from nornir_nautobot.exceptions import NornirNautobotException

SEPARATOR = "__"


def parse_dunder_sections(match_config: str) -> tuple[str, list[str]]:
    """Split a rule's **Config to Match** into its one parent and its child match strings.

    Raises:
        NornirNautobotException: When a line has no `__`, or the lines name more than one parent.
    """
    parents, children = [], []
    for line in match_config.splitlines():
        if not line.strip():
            continue
        if SEPARATOR not in line:
            raise NornirNautobotException(
                f"Nested compliance rules need `<parent>{SEPARATOR}<child>` on every line, got `{line}`."
            )
        parent, child = line.split(SEPARATOR, 1)
        if parent not in parents:
            parents.append(parent)
        if child not in children:
            children.append(child)
    if len(parents) != 1:
        raise NornirNautobotException(
            f"Nested compliance rules need exactly one parent section, got {parents or 'none'}."
        )
    return parents[0], children


def nested_config(config: str, parent: str, children: list[str], network_os: str) -> str:
    """Return every top-level line starting with `parent`, each followed by its child lines containing a child."""
    selected = []
    in_section = False
    for line in parser_map[network_os](config).config_lines:
        if not line.parents:
            in_section = line.config_line.startswith(parent)
            if in_section:
                selected.append(line.config_line)
        elif in_section and any(child in line.config_line for child in children):
            selected.append(line.config_line)
    return "\n".join(selected)


def nested_compliance(obj):
    """Run CLI compliance on the nested lines a dunder rule selects from the device's backup and intended configs.

    Args:
        obj (ConfigCompliance): The compliance record being saved.

    Returns:
        dict: The `compliance`, `compliance_int`, `ordered`, `missing` and `extra` keys Golden Config expects.
    """
    # Golden Config's `models` imports the configured `get_custom_compliance` function while it loads, so
    # importing `models` at the top of this module would be circular.
    from nautobot_golden_config.models import _get_cli_compliance  # pylint: disable=import-outside-toplevel

    network_os = obj.device.platform.network_driver_mappings["netutils_parser"]
    parent, children = parse_dunder_sections(obj.rule.match_config)
    obj.actual = nested_config(obj.device.goldenconfig.backup_config, parent, children, network_os)
    obj.intended = nested_config(obj.device.goldenconfig.intended_config, parent, children, network_os)
    return _get_cli_compliance(obj)
