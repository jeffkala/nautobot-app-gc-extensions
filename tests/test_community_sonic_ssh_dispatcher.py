import base64
import json
import re
from unittest import mock

import pytest
from nornir_nautobot.exceptions import NornirNautobotException

from gc_extensions.community_sonic_ssh import dispatcher
from gc_extensions.community_sonic_ssh.dispatcher import RETURN_CODE_MARKER, NetmikoSonic

RUNNING_CONFIG = {"PORT": {"Ethernet0": {"mtu": "9100"}}, "VLAN": {}}


class FakeConnection:
    """A Netmiko session that records each command and answers from `responses`, failing commands in `failing`."""

    def __init__(self, failing=()):
        self.commands = []
        self.failing = failing

    def send_command(self, command, read_timeout=None):
        command = command.split(f'; echo "{RETURN_CODE_MARKER}', 1)[0]
        self.commands.append(command)
        return_code = 1 if any(part in command for part in self.failing) else 0
        output = json.dumps(RUNNING_CONFIG) if command == dispatcher.CONFIG_COMMAND else "ok"
        return f"{output}\n{RETURN_CODE_MARKER}={return_code}"

    def ran(self, pattern):
        return [command for command in self.commands if re.search(pattern, command)]


@pytest.fixture
def connection():
    with mock.patch.object(dispatcher, "_get_connection") as get_connection:
        get_connection.return_value = FakeConnection()
        yield get_connection.return_value


def test_send_raises_on_a_non_zero_return_code():
    with pytest.raises(RuntimeError, match="exited with return code 1"):
        dispatcher._send(FakeConnection(failing=["false"]), "false")


def test_upload_writes_the_content_in_base64_chunks():
    net_connect = FakeConnection()
    content = "x" * 1000
    dispatcher._upload_file(net_connect, content, "/tmp/f.json")
    chunks = [re.search(r"printf '%s' '(.*)'", c).group(1) for c in net_connect.ran("^printf")]
    assert len(chunks) > 1
    assert base64.b64decode("".join(chunks)).decode() == content
    assert net_connect.ran(r"^base64 -d /tmp/f.json.b64 > /tmp/f.json")


def test_get_config_returns_and_writes_the_running_config_as_json(task, logger, make_device, connection, tmp_path):
    backup_file = tmp_path / "dev1.cfg"
    result = NetmikoSonic.get_config(task, logger, make_device(), str(backup_file), [], [])
    assert json.loads(result.result["config"]) == RUNNING_CONFIG
    assert backup_file.read_text() == result.result["config"]


def test_merge_applies_the_patch_with_a_checkpoint_and_saves(task, logger, make_device, connection):
    patch = [{"op": "replace", "path": "/PORT/Ethernet0/mtu", "value": "9000"}]
    result = NetmikoSonic.merge_config(task, logger, make_device(), json.dumps(patch))

    assert result.changed is True
    assert result.result["changed"] is True
    assert connection.ran(r"^sudo -n config checkpoint nornir_nautobot_dev1_")
    assert connection.ran(r"^sudo -n config apply-patch -v /tmp/nornir_nautobot_dev1_.*\.json$")
    assert connection.ran(r"^sudo -n config delete-checkpoint ")
    assert connection.ran(r"^sudo -n config save -y$")
    assert not connection.ran("rollback")


def test_an_empty_patch_changes_nothing(task, logger, make_device, connection):
    result = NetmikoSonic.merge_config(task, logger, make_device(), "[]")
    assert result.changed is False
    assert connection.commands == []


@pytest.mark.parametrize(
    "method, config",
    [("merge_config", "{}"), ("merge_config", "not json"), ("replace_config", "[]")],
    ids=["merge-object", "merge-invalid", "replace-array"],
)
def test_the_wrong_json_type_is_rejected_before_connecting(task, logger, make_device, connection, method, config):
    with pytest.raises(NornirNautobotException, match=method):
        getattr(NetmikoSonic, method)(task, logger, make_device(), config)
    assert connection.commands == []


def test_replace_uses_config_replace(task, logger, make_device, connection):
    result = NetmikoSonic.replace_config(task, logger, make_device(), json.dumps(RUNNING_CONFIG))
    assert result.changed is True
    assert connection.ran(r"^sudo -n config replace -v /tmp/nornir_nautobot_dev1_.*\.json$")


def test_a_failed_apply_rolls_back_and_keeps_the_checkpoint(task, logger, make_device, connection):
    connection.failing = ["apply-patch"]
    with pytest.raises(NornirNautobotException, match="rolled back to checkpoint"):
        NetmikoSonic.merge_config(task, logger, make_device(), json.dumps([{"op": "remove", "path": "/VLAN"}]))
    assert connection.ran(r"^sudo -n config rollback nornir_nautobot_dev1_")
    assert not connection.ran("delete-checkpoint")
    assert not connection.ran("config save")
    assert connection.ran(r"^rm -f /tmp/nornir_nautobot_dev1_")
