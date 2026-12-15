"""A Golden Config `get_custom_compliance` function for YANG-modeled JSON, such as community SONiC over RESTCONF.

Use it with JSON compliance rules that have **Custom Compliance** checked. Each line of **Config to Match** is one
top-level `module:container` key, for example `sonic-vlan:sonic-vlan`. Golden Config's stock JSON compliance would
flag differences that are only encoding, so this function normalizes both sides before it compares them:

- A key missing on one side equals an empty container, `{}`. A RESTCONF server returns nothing for an empty
  container, and a template that configures nothing renders nothing.
- Scalars are compared as text. RFC 7951 encodes 64-bit integers and decimals as strings and smaller integers as
  numbers, while a YAML template renders whatever type its data has; `9100` and `"9100"` are the same MTU.
- List order is ignored unless the rule has **Config Ordered** checked. SONiC lists are keyed and unordered.

Rules without **Custom Compliance** keep Golden Config's stock behavior, so other platforms are not affected.
"""

from deepdiff import DeepDiff


def normalize(value):
    """Return `value` with every scalar as text, so number and string encodings of one value compare equal."""
    if isinstance(value, dict):
        return {key: normalize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item) for item in value]
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def _changed_paths(diff: DeepDiff, direction: str) -> list[str]:
    """Return the DeepDiff paths that are `added` to or `removed` from the backup, plus every changed value."""
    return sorted(
        [
            *diff.get(f"dictionary_item_{direction}", []),
            *diff.get(f"iterable_item_{direction}", {}).keys(),
            *diff.get("values_changed", {}).keys(),
        ]
    )


def custom_compliance(obj):
    """Compare a JSON rule's backup and intended data after normalizing their encoding.

    Args:
        obj (ConfigCompliance): The compliance record being saved. `obj.actual` and `obj.intended` hold the
            rule's keys from the backup and intended files.

    Returns:
        dict: The `compliance`, `compliance_int`, `ordered`, `missing` and `extra` keys Golden Config expects.
            `missing` lists what the device lacks and `extra` what it has beyond the intended data, as DeepDiff
            paths such as `root['sonic-port:sonic-port']['PORT']['PORT_LIST'][1]['mtu']`.
    """
    keys = [key.strip() for key in obj.rule.match_config.splitlines() if key.strip()]
    actual = {key: normalize((obj.actual or {}).get(key) or {}) for key in keys}
    intended = {key: normalize((obj.intended or {}).get(key) or {}) for key in keys}

    diff = DeepDiff(
        actual,
        intended,
        ignore_order=not obj.rule.config_ordered,
        report_repetition=True,
        threshold_to_diff_deeper=0,
    )
    compliance = not diff
    return {
        "compliance": compliance,
        "compliance_int": int(compliance),
        "ordered": obj.rule.config_ordered,
        "missing": _changed_paths(diff, "added") if diff else "",
        "extra": _changed_paths(diff, "removed") if diff else "",
    }
