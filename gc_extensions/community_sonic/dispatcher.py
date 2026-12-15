"""A Golden Config `custom_dispatcher` that backs up community SONiC over RESTCONF.

Golden Config's stock jobs stay unchanged. This dispatcher only changes how the backup and intended files are made:

- `get_config` GETs one RESTCONF resource per JSON compliance rule of the device's platform and writes them as one
  JSON document, for example `{"sonic-port:sonic-port": {...}, "sonic-vlan:sonic-vlan": {...}}`.
- `generate_config` renders the Jinja template as usual, then turns its YAML (or JSON) output into the same
  canonical JSON, so the backup and intended files line up key for key and Git diffs stay small.
- `check_connectivity` tests the RESTCONF port instead of SSH.

Settings come from a `restconf` key in config context, normally set once on a context scoped to the platform:

```json
{"restconf": {"port": 443, "verify": false, "root": "/restconf/data"}}
```

The RESTCONF paths default to `<root>/<line>` for every line of **Config to Match** in the platform's JSON
compliance rules, for example `/restconf/data/sonic-vlan:sonic-vlan`. Set `restconf.paths` to a list of full paths
to override them.
"""

from __future__ import annotations

import json
import os

import requests
import urllib3
import yaml
from nautobot_golden_config.choices import ComplianceRuleConfigTypeChoice
from nautobot_golden_config.models import ComplianceRule
from nornir.core.exceptions import NornirSubTaskError
from nornir.core.task import Result, Task
from nornir_nautobot.exceptions import NornirNautobotException
from nornir_nautobot.plugins.tasks.dispatcher.default import DispatcherMixin
from nornir_nautobot.utils.helpers import make_folder
from requests.auth import HTTPBasicAuth
from urllib3.exceptions import InsecureRequestWarning

RESTCONF_HEADERS = {"Accept": "application/yang-data+json"}
RESTCONF_TIMEOUT = 30
DEFAULT_ROOT = "/restconf/data"
DEFAULT_PORT = 443
# RESTCONF servers answer an empty container with 404 or 204 rather than `{}`.
EMPTY_STATUS_CODES = {204, 404}


def canonical_json(document: dict) -> str:
    """Serialize a document the same way every time, so equal documents give byte-identical files."""
    return json.dumps(document, indent=4, sort_keys=True) + "\n"


def restconf_settings(obj) -> dict:
    """Return the `restconf` config context of a device, with defaults filled in."""
    settings = {"port": DEFAULT_PORT, "verify": True, "root": DEFAULT_ROOT, "paths": None}
    settings.update(obj.get_config_context().get("restconf", {}))
    return settings


def restconf_paths(obj, settings: dict) -> list[str]:
    """Return the full RESTCONF paths to back up for a device.

    `restconf.paths` wins when set. Otherwise every line of the platform's JSON compliance rules is one top-level
    `module:container` key, which is also the RESTCONF resource that holds it.
    """
    if settings.get("paths"):
        return list(settings["paths"])
    root = settings["root"].rstrip("/")
    rules = ComplianceRule.objects.filter(platform=obj.platform, config_type=ComplianceRuleConfigTypeChoice.TYPE_JSON)
    paths = []
    for match_config in rules.values_list("match_config", flat=True):
        for key in match_config.splitlines():
            if key.strip():
                paths.append(f"{root}/{key.strip()}")
    return sorted(set(paths))


def restconf_get(task: Task, paths: list[str], port: int, verify: bool) -> Result:
    """GET each RESTCONF path and merge the responses into one document.

    Each response is a mapping with a single `module:container` key. An empty container comes back as `{}` for
    the path's last segment, so the backup always holds every key the rules ask for.
    """
    if not verify:
        urllib3.disable_warnings(InsecureRequestWarning)
    document = {}
    with requests.Session() as session:
        session.auth = HTTPBasicAuth(task.host.username, task.host.password)
        session.headers.update(RESTCONF_HEADERS)
        session.verify = verify
        for path in paths:
            response = session.get(f"https://{task.host.hostname}:{port}{path}", timeout=RESTCONF_TIMEOUT)
            if response.status_code not in EMPTY_STATUS_CODES:
                response.raise_for_status()
            body = response.json() if response.ok and response.content else {}
            document.update(body or {path.rsplit("/", 1)[-1]: {}})
    return Result(host=task.host, result=document)


class RestconfSonic(DispatcherMixin):
    """Golden Config dispatcher for community SONiC over RESTCONF."""

    @classmethod
    def _get_tcp_port(cls, obj) -> int:
        """Test the RESTCONF port in `check_connectivity`, not SSH."""
        return restconf_settings(obj)["port"]

    @classmethod
    def get_config(  # pylint: disable=too-many-positional-arguments,too-many-arguments
        cls, task: Task, logger, obj, backup_file: str, remove_lines: list, substitute_lines: list
    ) -> Result:
        """Back up the device's RESTCONF resources as one canonical JSON document.

        Config Remove and Config Replace still apply, to the JSON text: use them to redact values, not to
        remove lines, which would break the JSON.

        Returns:
            Result: `{"config": <JSON text>}`, as Golden Config expects from every dispatcher.
        """
        settings = restconf_settings(obj)
        paths = restconf_paths(obj, settings)
        if not paths:
            error_msg = f"No RESTCONF paths for {obj.name}: add JSON compliance rules or set `restconf.paths`."
            logger.error(error_msg, extra={"object": obj})
            raise NornirNautobotException(error_msg)

        logger.debug(f"GET {len(paths)} RESTCONF path(s) from {task.host.name}: {paths}", extra={"object": obj})
        try:
            result = task.run(task=restconf_get, paths=paths, port=settings["port"], verify=settings["verify"])
        except NornirSubTaskError as exc:
            error_msg = f"`E1015:` `get_config` method failed with an unexpected issue: `{exc.result.exception}`"
            logger.error(error_msg, extra={"object": obj})
            raise NornirNautobotException(error_msg) from exc

        running_config = cls._process_config(
            logger, canonical_json(result[0].result), remove_lines, substitute_lines, backup_file
        )
        return Result(host=task.host, result={"config": running_config})

    @classmethod
    def generate_config(  # pylint: disable=too-many-positional-arguments,too-many-arguments
        cls,
        task: Task,
        logger,
        obj,
        jinja_template: str,
        jinja_root_path: str,
        output_file_location: str,
        jinja_filters: dict | None = None,
        jinja_env=None,
    ) -> Result:
        """Render the template as usual, then store its YAML or JSON output as canonical JSON.

        Empty output means nothing is configured and is stored as `{}`.
        """
        rendered = (
            super()
            .generate_config(
                task,
                logger,
                obj,
                jinja_template=jinja_template,
                jinja_root_path=jinja_root_path,
                output_file_location=output_file_location,
                jinja_filters=jinja_filters,
                jinja_env=jinja_env,
            )
            .result["config"]
        )

        try:
            document = yaml.safe_load(rendered) or {}
        except yaml.YAMLError as exc:
            error_msg = f"`E1014:` The rendered template is not YAML or JSON: `{exc}`"
            logger.error(error_msg, extra={"object": obj})
            raise NornirNautobotException(error_msg) from exc
        if not isinstance(document, dict):
            error_msg = f"`E1014:` The rendered template is a {type(document).__name__}, not a mapping."
            logger.error(error_msg, extra={"object": obj})
            raise NornirNautobotException(error_msg)

        intended_config = canonical_json(document)
        make_folder(os.path.dirname(output_file_location))
        with open(output_file_location, "w", encoding="utf8") as filehandler:
            filehandler.write(intended_config)
        return Result(host=task.host, result={"config": intended_config})
