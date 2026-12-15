# nautobot-app-gc-extensions

Extensions for the [Nautobot Golden Config](https://docs.nautobot.com/projects/golden-config/en/latest/) app that
use only its existing extension points, `custom_dispatcher` and `get_custom_compliance`. Golden Config itself is
not changed or forked.

| Extension | What it adds |
| --- | --- |
| [`community_sonic`](docs/community_sonic.md) | Backup, intended and compliance for community SONiC over RESTCONF, with YANG JSON. |

## Install

Install the package into the same Python environment as Nautobot, on the web servers and the workers:

```shell
pip install git+https://github.com/jeffkala/nautobot-app-gc-extensions.git
```

Then reference the extension's classes and functions in `PLUGINS_CONFIG["nautobot_golden_config"]`, as each
extension's page under `docs/` shows.

## Development

```shell
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

The tests cover the parts that run without Nautobot. The dispatchers need a Nautobot environment with Golden
Config installed.
