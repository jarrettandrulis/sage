from unittest.mock import MagicMock, patch

import pytest
import requests
from sagent.client import SageClient


@pytest.fixture
def client():
    # Mock time.sleep globally for all client tests to speed up retry testing
    with patch("time.sleep"):
        yield SageClient(server_url="http://server")


def test_client_register_error(client):
    with patch("requests.post", side_effect=requests.exceptions.RequestException):
        res = client.register({})
        assert res is None


def test_client_checkin_error(client):
    with patch("requests.post", side_effect=requests.exceptions.Timeout):
        res = client.checkin({})
        assert res is None


def test_client_get_next_task_error(client):
    with patch("requests.get", side_effect=requests.exceptions.ConnectionError):
        res = client.get_next_task("w1")
        assert res is None


def test_client_health_check_error(client):
    with patch("requests.get", side_effect=Exception("error")):
        res = client.check_server_health()
        assert res is False


def test_client_download_error(client):
    with patch("requests.get", side_effect=requests.exceptions.RequestException):
        res = client.download_job_package("http://pkg", "path")
        assert res is False


def test_update_task_status_error(client):
    with patch("requests.post", side_effect=Exception):
        res = client.update_task_status("t1", "FAILED")
        assert res is False
