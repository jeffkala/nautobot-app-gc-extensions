from types import SimpleNamespace
from unittest import mock

from gc_extensions.netconf.dispatcher import NetconfDefault, netconf_get_config, pretty_xml

DATA = '<data xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">\n  <system>   <hostname>r1</hostname>\n</system></data>'
PRETTY = '<data xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">\n  <system>\n    <hostname>r1</hostname>\n  </system>\n</data>\n'


def with_connection(task, port=None, extras=None):
    params = SimpleNamespace(hostname="192.0.2.1", username="admin", password="pass", port=port, extras=extras)
    task.host.get_connection_parameters = mock.Mock(return_value=params)
    return task


def test_pretty_xml_reindents_device_whitespace():
    assert pretty_xml(DATA) == PRETTY


def test_the_connection_uses_the_netconf_connection_options(task):
    extras = {"hostkey_verify": False, "device_params": {"name": "iosxe"}, "port": 2830}
    with mock.patch("gc_extensions.netconf.dispatcher.manager.connect") as connect:
        connect.return_value.__enter__.return_value.get_config.return_value.data_xml = DATA
        result = netconf_get_config(with_connection(task, extras=extras))

    task.host.get_connection_parameters.assert_called_once_with("netconf")
    connect.assert_called_once_with(
        host="192.0.2.1",
        username="admin",
        password="pass",
        hostkey_verify=False,
        device_params={"name": "iosxe"},
        port=2830,
    )
    connect.return_value.__enter__.return_value.get_config.assert_called_once_with(source="running")
    assert result.result == DATA


def test_the_port_defaults_to_830(task):
    with mock.patch("gc_extensions.netconf.dispatcher.manager.connect") as connect:
        netconf_get_config(with_connection(task))
    assert connect.call_args.kwargs["port"] == 830


def test_get_config_writes_indented_xml(task, logger, make_device, tmp_path):
    backup_file = tmp_path / "dev1.xml"
    with mock.patch("gc_extensions.netconf.dispatcher.manager.connect") as connect:
        connect.return_value.__enter__.return_value.get_config.return_value.data_xml = DATA
        result = NetconfDefault.get_config(with_connection(task), logger, make_device(), str(backup_file), [], [])
    assert result.result == {"config": PRETTY}
    assert backup_file.read_text() == PRETTY


def test_connectivity_is_checked_on_the_netconf_port(make_device):
    assert NetconfDefault._get_tcp_port(SimpleNamespace(cf={}, get_config_context=dict)) == 830
