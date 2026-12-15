"""A Golden Config `custom_dispatcher` for community SONiC over SSH.

Community SONiC has no configuration CLI of its own to push text into: its configuration lives in the Redis
CONFIG_DB, and `config_db.json` only holds the startup copy. This dispatcher therefore works in JSON over an SSH
shell session:

- `get_config` returns the running configuration from `show runningconfiguration all`.
- `merge_config` applies a JSON Patch (RFC 6902) with `config apply-patch`.
- `replace_config` replaces the whole configuration with a full `config_db.json` document with `config replace`.

Both pushes take a checkpoint first, roll back to it when the change fails, and save the result to
`config_db.json` with `config save`.

Netmiko has no device type for the bash shell of community SONiC (`dell_sonic` and `edgecore_sonic` expect the
Klish CLI of Enterprise SONiC), so the Netmiko connection is opened with the `linux` device type. Every privileged
command runs through `sudo -n`, so the SSH user needs password-less sudo, or the session needs to enter a root shell
through Netmiko's enable mode (`sudo -s` with the enable secret) as set by `NORNIR_NAUTOBOT_NETMIKO_ENABLE_DEFAULT`.
"""

from __future__ import annotations

import base64
import json
import os
import re
from datetime import datetime, timezone

from nornir.core.exceptions import NornirSubTaskError
from nornir.core.inventory import ConnectionOptions
from nornir.core.task import Result, Task
from nornir_nautobot.constants import EXCEPTION_TO_ERROR_MAPPER
from nornir_nautobot.exceptions import NornirNautobotException
from nornir_nautobot.plugins.tasks.dispatcher.default import DispatcherMixin
from nornir_nautobot.utils.helpers import get_error_message, is_truthy
from nornir_netmiko.connections import CONNECTION_NAME

NETMIKO_PLATFORM = "linux"
CONFIG_COMMAND = "show runningconfiguration all"
REMOTE_FOLDER = "/tmp"  # noqa: S108 # nosec B108
UPLOAD_CHUNK_SIZE = 512
APPLY_READ_TIMEOUT = 300
RETURN_CODE_MARKER = "__NORNIR_NAUTOBOT_RC__"
RETURN_CODE_REGEX = re.compile(rf"{RETURN_CODE_MARKER}=(\d+)")


def _get_connection(task: Task):
    """Open the Netmiko connection of `task.host` as a `linux` device, entering enable mode when configured.

    Nautobot's `sonic` network driver has no Netmiko mapping by default, so the connection would otherwise be
    opened with the device type `sonic`, which Netmiko rejects.
    """
    if task.host.get_connection_parameters(CONNECTION_NAME).platform != NETMIKO_PLATFORM:
        connection_options = task.host.connection_options.get(CONNECTION_NAME)
        if connection_options is None:
            task.host.connection_options[CONNECTION_NAME] = ConnectionOptions(platform=NETMIKO_PLATFORM)
        else:
            connection_options.platform = NETMIKO_PLATFORM
    net_connect = task.host.get_connection(CONNECTION_NAME, task.nornir.config)
    if is_truthy(os.getenv("NORNIR_NAUTOBOT_NETMIKO_ENABLE_DEFAULT", default="True")):
        net_connect.enable()
    return net_connect


def _send(net_connect, command: str, read_timeout: int = 60) -> str:
    """Run a shell command, and raise `RuntimeError` when it exits with a non-zero return code."""
    output = net_connect.send_command(f'{command}; echo "{RETURN_CODE_MARKER}=$?"', read_timeout=read_timeout)
    return_codes = RETURN_CODE_REGEX.findall(output)
    output = RETURN_CODE_REGEX.sub("", output).strip()
    return_code = int(return_codes[-1]) if return_codes else None
    if return_code != 0:
        raise RuntimeError(f"`{command}` exited with return code {return_code}: {output}")
    return output


def _upload_file(net_connect, content: str, remote_path: str) -> None:
    """Write `content` to `remote_path` through the shell session, without SCP or SFTP.

    The content is base64 encoded and written in chunks, so no quoting can break it and no line exceeds the
    terminal's line length limit.
    """
    encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
    _send(net_connect, f"rm -f {remote_path}.b64 {remote_path}")
    for index in range(0, len(encoded), UPLOAD_CHUNK_SIZE):
        _send(net_connect, f"printf '%s' '{encoded[index : index + UPLOAD_CHUNK_SIZE]}' >> {remote_path}.b64")
    _send(net_connect, f"base64 -d {remote_path}.b64 > {remote_path} && rm -f {remote_path}.b64")


def sonic_get_config(task: Task) -> Result:
    """Get the running configuration of a community SONiC device as a dict."""
    net_connect = _get_connection(task)
    return Result(host=task.host, result=json.loads(_send(net_connect, CONFIG_COMMAND)))


def sonic_push_config(task: Task, content: str, config_subcommand: str) -> Result:
    """Apply a JSON document with a `config` subcommand, rolling back to a checkpoint when it fails.

    Args:
        task (Task): Nornir Task.
        content (str): The JSON document to apply.
        config_subcommand (str): The `config` subcommand that applies the file, `apply-patch` or `replace`.
    """
    net_connect = _get_connection(task)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    checkpoint = f"nornir_nautobot_{re.sub(r'[^A-Za-z0-9_-]', '_', task.host.name)}_{timestamp}"
    remote_path = f"{REMOTE_FOLDER}/{checkpoint}.json"
    try:
        _upload_file(net_connect, content, remote_path)
        _send(net_connect, f"sudo -n config checkpoint {checkpoint}")
        try:
            output = _send(
                net_connect, f"sudo -n config {config_subcommand} -v {remote_path}", read_timeout=APPLY_READ_TIMEOUT
            )
        except RuntimeError as apply_exc:
            try:
                _send(net_connect, f"sudo -n config rollback {checkpoint}", read_timeout=APPLY_READ_TIMEOUT)
            except RuntimeError as rollback_exc:
                raise RuntimeError(
                    f"{apply_exc}; the rollback to checkpoint `{checkpoint}` also failed: {rollback_exc}"
                ) from apply_exc
            raise RuntimeError(f"{apply_exc}; rolled back to checkpoint `{checkpoint}`") from apply_exc
        # A failed change keeps its checkpoint for troubleshooting.
        net_connect.send_command(f"sudo -n config delete-checkpoint {checkpoint}")
    finally:
        net_connect.send_command(f"rm -f {remote_path} {remote_path}.b64")
    return Result(host=task.host, result=output, changed=True)


def sonic_save_config(task: Task) -> Result:
    """Save the running configuration to `config_db.json` with `config save`."""
    net_connect = _get_connection(task)
    return Result(host=task.host, result=_send(net_connect, "sudo -n config save -y", read_timeout=120))


class NetmikoSonic(DispatcherMixin):
    """Golden Config dispatcher for community SONiC over SSH."""

    @classmethod
    def _run(  # pylint: disable=too-many-positional-arguments
        cls, task: Task, logger, obj, method: str, nornir_task, error_code: str = "E1015", **kwargs
    ) -> Result:
        """Run a Nornir task, and turn its failure into a `NornirNautobotException`.

        Args:
            task (Task): Nornir Task.
            logger (logging.Logger): Logger that may be a Nautobot Jobs or Python logger.
            obj (Device): A Nautobot Device Django ORM object instance.
            method (str): The name of the dispatcher method running the task, for error messages.
            nornir_task (Callable): The Nornir task to run.
            error_code (str): The error code for a failure that is not an authentication or timeout error.
            kwargs (Any): The arguments of the Nornir task.
        """
        try:
            return task.run(task=nornir_task, **kwargs)
        except NornirSubTaskError as exc:
            error_code = EXCEPTION_TO_ERROR_MAPPER.get(type(exc.result.exception), error_code)
            error_msg = get_error_message(error_code, method=method, exc=exc)
            logger.error(error_msg, extra={"object": obj})
            raise NornirNautobotException(error_msg) from exc

    @classmethod
    def _load_json(cls, logger, obj, config: str, expected_type: type, method: str):
        """Parse the candidate configuration, and check that it is the JSON type the method expects."""
        try:
            data = json.loads(config)
        except json.JSONDecodeError as exc:
            error_msg = f"The method {method} failed, the configuration is not valid JSON: `{exc}`"
            logger.error(error_msg, extra={"object": obj})
            raise NornirNautobotException(error_msg) from exc
        if not isinstance(data, expected_type):
            json_type = "array" if expected_type is list else "object"
            error_msg = f"The method {method} failed, the configuration is not a JSON {json_type}."
            logger.error(error_msg, extra={"object": obj})
            raise NornirNautobotException(error_msg)
        return data

    @classmethod
    def _push(cls, task: Task, logger, obj, content: str, config_subcommand: str, method: str) -> Result:
        """Push a JSON document, save it, and return the result of the change."""
        result = cls._run(
            task,
            logger,
            obj,
            method,
            sonic_push_config,
            content=content,
            config_subcommand=config_subcommand,
        )
        output = result[0].result
        logger.info(f"result: {output}, changed: True", extra={"object": obj})
        cls._run(task, logger, obj, method, sonic_save_config, error_code="E1016")
        logger.info("Config save ended", extra={"object": obj})
        return Result(host=task.host, result={"changed": True, "result": output}, changed=True)

    @classmethod
    def get_config(  # pylint: disable=too-many-positional-arguments
        cls,
        task: Task,
        logger,
        obj,
        backup_file: str,
        remove_lines: list,
        substitute_lines: list,
    ) -> Result:
        """Get the running configuration from the device as JSON from `show runningconfiguration all`.

        Args:
            task (Task): Nornir Task.
            logger (logging.Logger): Logger that may be a Nautobot Jobs or Python logger.
            obj (Device): A Nautobot Device Django ORM object instance.
            backup_file (str): The file location of where the back configuration should be saved.
            remove_lines (list): A list of regex lines to remove configurations.
            substitute_lines (list): A list of dictionaries with to remove and replace lines.

        Returns:
            Result: Nornir Result object with a dict as a result containing the running configuration
                { "config: <running configuration> }
        """
        logger.debug(f"Executing get_config for {task.host.name} on {task.host.platform}")
        result = cls._run(task, logger, obj, "get_config", sonic_get_config)
        running_config = json.dumps(result[0].result, indent=4)
        running_config = cls._process_config(logger, running_config, remove_lines, substitute_lines, backup_file)
        return Result(host=task.host, result={"config": running_config})

    @classmethod
    def merge_config(  # pylint: disable=too-many-positional-arguments
        cls,
        task: Task,
        logger,
        obj,
        config: str,
        can_diff: bool = True,
    ) -> Result:
        """Apply a JSON Patch to the running configuration with `config apply-patch`, then save it.

        Args:
            task (Task): Nornir Task.
            logger (logging.Logger): Logger that may be a Nautobot Jobs or Python logger.
            obj (Device): A Nautobot Device Django ORM object instance.
            config (str): A JSON Patch (RFC 6902) against the CONFIG_DB, as rendered by a template.
            can_diff (bool): Whether to show the diff or not. Defaults to True.

        Returns:
            Result: Nornir Result object with a dict as a result containing what changed and the result of the push.
        """
        logger.info("Config merge starting", extra={"object": obj})
        patch = cls._load_json(logger, obj, config, list, "merge_config")
        if not patch:
            logger.info("The JSON Patch is empty, nothing to merge", extra={"object": obj})
            return Result(host=task.host, result={"changed": False, "result": ""})

        # The patch is the diff: it lists every change made to the running configuration.
        if can_diff:
            logger.info(f"Diff:\n```\n{json.dumps(patch, indent=2)}\n```", extra={"object": obj})
        else:
            logger.warning("Diff was requested but may include sensitive data. Ignoring...", extra={"object": obj})

        return cls._push(task, logger, obj, json.dumps(patch), "apply-patch", "merge_config")

    @classmethod
    def replace_config(cls, task: Task, logger, obj, config: str) -> Result:
        """Replace the running configuration with a full `config_db.json` document with `config replace`, then save it.

        Args:
            task (Task): Nornir Task.
            logger (logging.Logger): Logger that may be a Nautobot Jobs or Python logger.
            obj (Device): A Nautobot Device Django ORM object instance.
            config (str): The candidate config, a full `config_db.json` document as rendered by a template.

        Returns:
            Result: Nornir Result object with a dict as a result containing what changed and the result of the push.
        """
        logger.info("Config provision starting", extra={"object": obj})
        candidate = cls._load_json(logger, obj, config, dict, "replace_config")
        return cls._push(task, logger, obj, json.dumps(candidate), "replace", "replace_config")
