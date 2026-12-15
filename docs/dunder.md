# Dunder nested CLI compliance

`gc_extensions.dunder.compliance.nested_compliance` checks compliance of chosen child lines within CLI sections.
It runs for CLI rules with **Custom Compliance** checked, through `gc_extensions.compliance.custom_compliance`.

Each line of **Config to Match** is `<parent>__<child>`. Compliance then covers, under every top-level line that
starts with `<parent>`, only the child lines that contain `<child>`. All lines of one rule share one parent:

```text
interface__service-policy
interface__lldp
```

For this configuration, the rule compares the lines marked `>`:

```text
> interface GigabitEthernet1/0/2
   description uplink
>  service-policy input INPUTVALUE
>  lldp transmit
> interface GigabitEthernet1/0/3
   description access
```

A parent line is kept even when none of its child lines match, so an interface missing on one side still shows as
missing or extra. Missing and Extra are computed by Golden Config's stock CLI compliance on the selected lines.

The function reads the backup and intended configurations stored on the device's Golden Config record, so the
rule needs a platform whose network driver has a netutils parser.

A line without `__`, or lines with different parents, fail the device's compliance with an error naming the rule
line.

## Changes from the original version

- `print()` calls are removed, and the errors no longer use `E3009` and `E3010`, which Golden Config reserves.
- The nested lines are selected in one pass over the configuration instead of one pass per parent line.
