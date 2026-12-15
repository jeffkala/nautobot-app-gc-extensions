"""One `get_custom_compliance` entry point for every custom compliance function in this package.

Golden Config takes a single `get_custom_compliance` function. It runs it for every rule with **Custom
Compliance** checked, whatever the rule's config type, so this function picks the implementation by config type:

| Config type | Function |
| --- | --- |
| `cli` | `gc_extensions.dunder.compliance.nested_compliance` |
| `json` | `gc_extensions.community_sonic.compliance.custom_compliance` |
"""

from gc_extensions.community_sonic.compliance import custom_compliance as yang_json_compliance
from gc_extensions.dunder.compliance import nested_compliance

COMPLIANCE_BY_CONFIG_TYPE = {
    "cli": nested_compliance,
    "json": yang_json_compliance,
}


def custom_compliance(obj):
    """Run the custom compliance function for the rule's config type.

    Raises:
        ValueError: When no custom compliance function handles the rule's config type.
    """
    try:
        function = COMPLIANCE_BY_CONFIG_TYPE[obj.rule.config_type]
    except KeyError as err:
        raise ValueError(
            f"No custom compliance function for config type `{obj.rule.config_type}` of rule `{obj.rule}`."
        ) from err
    return function(obj)
