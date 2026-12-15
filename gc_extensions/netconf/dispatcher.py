"""A Golden Config `custom_dispatcher` that backs up devices over NETCONF.

`get_config` runs `<get-config>` on the running datastore and writes the reply's `<data>` as indented XML. Use XML
compliance rules against it, one XPath per rule.

The connection takes its settings from the Nornir inventory's `netconf` connection options, as `nornir-netconf`
did, so the same `nautobot_plugin_nornir` settings work. Every key under `extras` is passed to ncclient's
`manager.connect`:

```python
PLUGINS_CONFIG = {
    "nautobot_plugin_nornir": {
        "connection_options": {
            "netconf": {
                "extras": {
                    "port": 830,
                    "hostkey_verify": False,
                    "allow_agent": False,
                    "look_for_keys": False,
                    "timeout": 300,
                    "device_params": {"name": "default"},
                },
            },
        },
        # Optional: set the options per device or platform with the same keys in config context, under
        # `nautobot_plugin_nornir.connection_options`, for example `device_params.name` to `iosxe`.
        "use_config_context": {"secrets": False, "connection_options": True},
    },
}
```

It calls ncclient directly rather than through `nornir-netconf`: ncclient is already installed with Nautobot's
Nornir stack, and `nornir-netconf` pins `ncclient<0.7`, which conflicts with the `ncclient>=0.7` that NAPALM 5
requires through `junos-eznc`.
"""

from __future__ import annotations

from lxml import etree
from ncclient import manager
from nornir.core.exceptions import NornirSubTaskError
from nornir.core.task import Result, Task
from nornir_nautobot.exceptions import NornirNautobotException
from nornir_nautobot.plugins.tasks.dispatcher.default import DispatcherMixin

CONNECTION_NAME = "netconf"
DEFAULT_PORT = 830


def pretty_xml(xml: str) -> str:
    """Indent XML the same way every time, dropping the whitespace a device puts between elements."""
    parser = etree.XMLParser(remove_blank_text=True)
    return etree.tostring(etree.fromstring(xml.encode("utf-8"), parser), pretty_print=True, encoding="unicode")


def netconf_get_config(task: Task, source: str = "running") -> Result:
    """Run `<get-config>` on `source` and return the reply's `<data>` element as XML text."""
    params = task.host.get_connection_parameters(CONNECTION_NAME)
    extras = dict(params.extras or {})
    extras.setdefault("port", params.port or DEFAULT_PORT)
    with manager.connect(host=params.hostname, username=params.username, password=params.password, **extras) as session:
        reply = session.get_config(source=source)
    return Result(host=task.host, result=reply.data_xml)


class NetconfDefault(DispatcherMixin):
    """Golden Config dispatcher that backs up the running NETCONF datastore as XML."""

    tcp_port = DEFAULT_PORT

    @classmethod
    def get_config(  # pylint: disable=too-many-positional-arguments,too-many-arguments
        cls, task: Task, logger, obj, backup_file: str, remove_lines: list, substitute_lines: list
    ) -> Result:
        """Back up the device's running NETCONF datastore as indented XML.

        Config Remove and Config Replace apply to the XML text, line by line.

        Returns:
            Result: `{"config": <XML text>}`, as Golden Config expects from every dispatcher.
        """
        logger.debug(f"Executing get_config for {task.host.name} on {task.host.platform}", extra={"object": obj})
        try:
            result = task.run(task=netconf_get_config)
        except NornirSubTaskError as exc:
            error_msg = f"`E1015:` `get_config` method failed with an unexpected issue: `{exc.result.exception}`"
            logger.error(error_msg, extra={"object": obj})
            raise NornirNautobotException(error_msg) from exc

        running_config = cls._process_config(
            logger, pretty_xml(result[0].result), remove_lines, substitute_lines, backup_file
        )
        return Result(host=task.host, result={"config": running_config})
