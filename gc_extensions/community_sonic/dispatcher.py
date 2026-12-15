"""A Golden Config `custom_dispatcher` for community SONiC over RESTCONF.

It extends `RestconfDefault` in two ways:

- The RESTCONF paths come from the platform's JSON compliance rules: each line of **Config to Match** is one
  top-level `module:container` key, and `<restconf.root>/<key>` is the resource that holds it. Adding a rule adds
  its resource to the backup. Set `restconf.paths` in config context to override them.
- `generate_config` renders the Jinja template as usual, then stores its YAML (or JSON) output as the same
  canonical JSON as the backup, so the two files line up key for key.
"""

from __future__ import annotations

import os

import yaml
from django.apps import apps
from nornir.core.task import Result, Task
from nornir_nautobot.exceptions import NornirNautobotException
from nornir_nautobot.utils.helpers import make_folder

from gc_extensions.restconf.dispatcher import RestconfDefault, canonical_json

JSON_CONFIG_TYPE = "json"


class RestconfSonic(RestconfDefault):
    """Golden Config dispatcher for community SONiC over RESTCONF."""

    @classmethod
    def _get_paths(cls, obj, settings: dict) -> list[str]:
        """Return `restconf.paths` when set in config context, otherwise one path per JSON rule key."""
        if "paths" in obj.get_config_context().get("restconf", {}):
            return list(settings["paths"])
        compliance_rule = apps.get_model("nautobot_golden_config", "ComplianceRule")
        rules = compliance_rule.objects.filter(platform=obj.platform, config_type=JSON_CONFIG_TYPE)
        root = settings["root"].rstrip("/")
        keys = {
            key.strip()
            for match_config in rules.values_list("match_config", flat=True)
            for key in match_config.splitlines()
            if key.strip()
        }
        return [f"{root}/{key}" for key in sorted(keys)]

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
        result = super().generate_config(
            task,
            logger,
            obj,
            jinja_template=jinja_template,
            jinja_root_path=jinja_root_path,
            output_file_location=output_file_location,
            jinja_filters=jinja_filters,
            jinja_env=jinja_env,
        )
        rendered = result.result["config"]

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
