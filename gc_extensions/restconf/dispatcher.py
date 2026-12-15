"""A Golden Config `custom_dispatcher` that backs up devices over RESTCONF.

`get_config` GETs one or more RESTCONF resources and writes them as one canonical JSON document, sorted by key, so
unchanged data gives an unchanged file and Git diffs stay small. Use JSON compliance rules against it, one
top-level key per rule.

Settings come from a `restconf` key in config context, normally set once on a context scoped to the platform:

```json
{
    "restconf": {
        "port": 443,
        "verify": false,
        "paths": ["/restconf/data/openconfig-system:system", "/restconf/data/openconfig-interfaces:interfaces"]
    }
}
```
"""

from __future__ import annotations

import json

import requests
import urllib3
from nornir.core.exceptions import NornirSubTaskError
from nornir.core.task import Result, Task
from nornir_nautobot.exceptions import NornirNautobotException
from nornir_nautobot.plugins.tasks.dispatcher.default import DispatcherMixin
from requests.auth import HTTPBasicAuth
from urllib3.exceptions import InsecureRequestWarning

RESTCONF_HEADERS = {"Accept": "application/yang-data+json"}
RESTCONF_TIMEOUT = 30
DEFAULT_SETTINGS = {
    "port": 443,
    "verify": True,
    "root": "/restconf/data",
    "paths": ["/restconf/data/ietf-system:system"],
}
# RESTCONF servers answer an empty container with 404 or 204 rather than `{}`.
EMPTY_STATUS_CODES = {204, 404}


def canonical_json(document: dict) -> str:
    """Serialize a document the same way every time, so equal documents give byte-identical files."""
    return json.dumps(document, indent=4, sort_keys=True) + "\n"


def restconf_settings(obj) -> dict:
    """Return the `restconf` config context of a device, with defaults filled in."""
    return {**DEFAULT_SETTINGS, **obj.get_config_context().get("restconf", {})}


def restconf_get(task: Task, paths: list[str], port: int, verify: bool) -> Result:
    """GET each RESTCONF path and merge the responses into one document.

    Each response is a mapping with a single `module:container` key. An empty container is stored as `{}` under
    the path's last segment, so the document always holds every requested resource.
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


class RestconfDefault(DispatcherMixin):
    """Golden Config dispatcher that backs up RESTCONF resources as one JSON document."""

    @classmethod
    def _get_tcp_port(cls, obj) -> int:
        """Test the RESTCONF port in `check_connectivity`, not SSH."""
        return restconf_settings(obj)["port"]

    @classmethod
    def _get_paths(cls, obj, settings: dict) -> list[str]:
        """Return the full RESTCONF paths to back up for a device."""
        return list(settings["paths"])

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
        paths = cls._get_paths(obj, settings)
        if not paths:
            error_msg = f"No RESTCONF paths to back up for {obj.name}."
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
