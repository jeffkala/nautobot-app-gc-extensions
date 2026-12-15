# nautobot-app-gc-extensions

Extensions for the [Nautobot Golden Config](https://docs.nautobot.com/projects/golden-config/en/latest/) app that
use only its existing extension points, `custom_dispatcher` and `get_custom_compliance`. Golden Config itself is
not changed or forked.

| Extension | Kind | Setting value |
| --- | --- | --- |
| [RESTCONF](docs/restconf.md) | Dispatcher | `gc_extensions.restconf.dispatcher.RestconfDefault` |
| [NETCONF](docs/netconf.md) | Dispatcher | `gc_extensions.netconf.dispatcher.NetconfDefault` |
| [Community SONiC](docs/community_sonic.md) | Dispatcher and compliance | `gc_extensions.community_sonic.dispatcher.RestconfSonic` |
| [Community SONiC over SSH](docs/community_sonic_ssh.md) | Dispatcher | `gc_extensions.community_sonic_ssh.dispatcher.NetmikoSonic` |
| [Dunder nested CLI](docs/dunder.md) | Compliance | through `gc_extensions.compliance.custom_compliance` |

## Install

Install the package into the same Python environment as Nautobot, on the web servers and the workers:

```shell
pip install git+https://github.com/jeffkala/nautobot-app-gc-extensions.git
```

Then map each platform's network driver to a dispatcher, and set the compliance entry point:

```python
PLUGINS_CONFIG = {
    "nautobot_golden_config": {
        "custom_dispatcher": {
            "community_sonic": "gc_extensions.community_sonic.dispatcher.RestconfSonic",
            "arista_eos": "gc_extensions.restconf.dispatcher.RestconfDefault",
            "netconf": "gc_extensions.netconf.dispatcher.NetconfDefault",
        },
        "get_custom_compliance": "gc_extensions.compliance.custom_compliance",
    },
}
```

Golden Config takes one `get_custom_compliance` function and runs it for every rule with **Custom Compliance**
checked. `gc_extensions.compliance.custom_compliance` picks the implementation by the rule's config type: `cli`
rules use the dunder nested CLI compliance, and `json` rules use the YANG JSON compliance from community SONiC.

## Development

The development environment is managed with [Poetry](https://python-poetry.org/). It installs the latest
Nautobot and Golden Config the version ranges allow, so the tests run against them without a Nautobot database:

```shell
poetry install
poetry run pytest
poetry run ruff check . && poetry run ruff format --check .
```

Each dispatcher's tests fake the Nornir task and the device; RESTCONF responses are mocked with `requests-mock`,
and the NETCONF and SSH sessions with `unittest.mock` and a recording fake.
