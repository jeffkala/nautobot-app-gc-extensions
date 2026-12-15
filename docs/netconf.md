# NETCONF dispatcher

`gc_extensions.netconf.dispatcher.NetconfDefault` backs up a device over NETCONF. It runs `<get-config>` on the
running datastore and writes the reply's `<data>` as indented XML. Use XML compliance rules against the backup,
with one XPath per rule.

## Settings

The connection uses the Nornir inventory's `netconf` connection options. Every key under `extras` is passed to
ncclient's `manager.connect`; `port` defaults to 830:

```python
PLUGINS_CONFIG = {
    "nautobot_plugin_nornir": {
        "connection_options": {
            "netconf": {
                "extras": {
                    "hostkey_verify": False,
                    "timeout": 300,
                    "allow_agent": False,
                    "look_for_keys": False,
                    "port": 830,
                    "device_params": {"name": "default"},
                },
            },
        },
        "use_config_context": {"secrets": False, "connection_options": True},
    },
    "nautobot_golden_config": {
        "custom_dispatcher": {"netconf": "gc_extensions.netconf.dispatcher.NetconfDefault"},
    },
}
```

With `use_config_context.connection_options` on, set per-platform options in config context, for example the
ncclient device handler:

```json
{
    "nautobot_plugin_nornir": {
        "connection_options": {
            "netconf": {"extras": {"port": 830, "hostkey_verify": false, "device_params": {"name": "iosxe"}}}
        }
    }
}
```

`check_connectivity` tests port 830, or the device's `tcp_port` custom field or config context key when set.

## Changes from the Golden Config discussion version

This dispatcher started as the example in
[nautobot-app-golden-config discussion #830](https://github.com/nautobot/nautobot-app-golden-config/discussions/830):

- It calls ncclient directly instead of `nornir-netconf`. `nornir-netconf` 2.1.0, the latest release, pins
  `ncclient<0.7`, while NAPALM 5, which Nautobot's Nornir stack installs, needs `ncclient>=0.7` through
  `junos-eznc`, so `pip install nornir-netconf` no longer resolves. The same `netconf` connection options work.
- The XML is indented with lxml, without the blank lines `minidom.toprettyxml` added around existing whitespace.
- `check_connectivity` tests port 830 instead of SSH.
