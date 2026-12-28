"""The client's call for a worker's registered signing key."""
import pytest

from gcon_sdk import GconAPIError, GconClient


def test_get_node_public_key_asks_for_the_right_path():
    client = GconClient("k", "http://example.test")
    seen = []
    client._request = lambda method, path, **kw: seen.append((method, path)) or {"node_id": "n1", "algorithm": "ed25519", "public_key_pem": "pem"}
    assert client.get_node_public_key("n1")["public_key_pem"] == "pem"
    assert seen == [("GET", "/nodes/n1/public-key")]


def test_an_unknown_worker_raises_the_api_error():
    client = GconClient("k", "http://example.test")

    def refuse(method, path, **kw):
        raise GconAPIError(404, "Node 'x' not found.")
    client._request = refuse
    with pytest.raises(GconAPIError) as e:
        client.get_node_public_key("x")
    assert e.value.status_code == 404
