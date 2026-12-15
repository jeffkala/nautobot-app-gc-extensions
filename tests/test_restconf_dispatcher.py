import json

import pytest
import requests

from gc_extensions.restconf.dispatcher import RestconfDefault, canonical_json, restconf_get

BASE = "https://192.0.2.1:443"


def test_responses_are_merged_into_one_document(task, requests_mock):
    requests_mock.get(f"{BASE}/restconf/data/m:a", json={"m:a": {"x": 1}})
    requests_mock.get(f"{BASE}/restconf/data/m:b", json={"m:b": {"y": 2}})
    result = restconf_get(task, ["/restconf/data/m:a", "/restconf/data/m:b"], port=443, verify=True)
    assert result.result == {"m:a": {"x": 1}, "m:b": {"y": 2}}
    assert requests_mock.last_request.headers["Accept"] == "application/yang-data+json"


@pytest.mark.parametrize(
    "response",
    [
        pytest.param({"status_code": 404}, id="404"),
        pytest.param({"status_code": 204}, id="204"),
        pytest.param({"status_code": 200, "text": ""}, id="empty-body"),
        pytest.param({"status_code": 200, "json": {}}, id="empty-object"),
    ],
)
def test_an_empty_container_is_stored_as_an_empty_mapping(task, requests_mock, response):
    requests_mock.get(f"{BASE}/restconf/data/m:a", **response)
    assert restconf_get(task, ["/restconf/data/m:a"], port=443, verify=True).result == {"m:a": {}}


def test_an_error_response_raises(task, requests_mock):
    requests_mock.get(f"{BASE}/restconf/data/m:a", status_code=401)
    with pytest.raises(requests.HTTPError):
        restconf_get(task, ["/restconf/data/m:a"], port=443, verify=True)


def test_get_config_writes_canonical_json_from_the_config_context_paths(
    task, logger, make_device, requests_mock, tmp_path
):
    device = make_device({"restconf": {"port": 8443, "paths": ["/restconf/data/m:b", "/restconf/data/m:a"]}})
    requests_mock.get("https://192.0.2.1:8443/restconf/data/m:a", json={"m:a": {"z": 1, "a": 2}})
    requests_mock.get("https://192.0.2.1:8443/restconf/data/m:b", json={"m:b": {}})
    backup_file = tmp_path / "dev1" / "dev1.cfg"

    result = RestconfDefault.get_config(task, logger, device, str(backup_file), [], [])

    expected = canonical_json({"m:a": {"a": 2, "z": 1}, "m:b": {}})
    assert result.result == {"config": expected}
    assert backup_file.read_text() == expected
    assert list(json.loads(expected)) == ["m:a", "m:b"]


def test_get_config_applies_config_replace_to_the_json_text(task, logger, make_device, requests_mock):
    requests_mock.get(f"{BASE}/restconf/data/ietf-system:system", json={"ietf-system:system": {"secret": "hunter2"}})
    substitute = [{"regex": r"hunter2", "replace": "<redacted>"}]
    result = RestconfDefault.get_config(task, logger, make_device(), "", [], substitute)
    assert "<redacted>" in result.result["config"]
    assert "hunter2" not in result.result["config"]


def test_connectivity_is_checked_on_the_restconf_port(make_device):
    assert RestconfDefault._get_tcp_port(make_device()) == 443
    assert RestconfDefault._get_tcp_port(make_device({"restconf": {"port": 80}})) == 80
