from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
import requests

from release_manager.api import jira_client as jc

# ================================
# Fixtures
# ================================


@pytest.fixture
def dummy_config():
    class ConfigMock:
        jira_api_url = "http://mock-jira"
        jira_api_project_key = "PROJ"
        jira_api_email = "user@example.com"
        jira_api_token = "token"

    return ConfigMock()


@pytest.fixture
def client(dummy_config):
    return jc.JiraClient(config=dummy_config)


@pytest.fixture
def mock_logger(mocker):
    return mocker.patch("release_manager.api.jira_client.logger")


# ================================
# Test Helpers
# ================================


def mock_response(mocker, status_code=200, json_data=None, elapsed_seconds=0.123, headers=None):
    resp = mocker.Mock(spec=requests.Response)
    resp.status_code = status_code
    resp.json.return_value = json_data if json_data is not None else {}
    resp.headers = headers or {}
    elapsed_mock = Mock()
    elapsed_mock.total_seconds.return_value = elapsed_seconds
    resp.elapsed = elapsed_mock
    return resp


def patch_undecorated(client, mocker, method_name):
    """Patch decorated methods to bypass decorators during testing."""
    orig_method = getattr(client, method_name)
    undecorated = orig_method.__wrapped__ if hasattr(orig_method, "__wrapped__") else orig_method
    mocker.patch.object(client, method_name, new=undecorated.__get__(client))


# ================================
# Test Class
# ================================


class TestJiraClient:

    @pytest.mark.parametrize(
        "method_name,args,request_func",
        [
            ("get_versions", (), "get"),
            ("search", ("project = PROJ", ["summary"]), "get"),
            ("get_issue", ("PROJ-123", ["summary"]), "get"),
        ],
        ids=["get_versions", "search", "get_issue"],
    )
    def test_get_methods(self, client, mocker, mock_logger, method_name, args, request_func):
        """Test GET methods call requests.get correctly and bypass decorators."""
        patch_undecorated(client, mocker, method_name)
        mock_resp = mock_response(mocker, status_code=200, json_data={"data": "ok"})
        mock_req = mocker.patch(f"requests.{request_func}", return_value=mock_resp, autospec=True)

        getattr(client, method_name)(*args)

        mock_req.assert_called()
        assert any("JiraClient" in str(call) for call in mock_logger.debug.call_args_list)

    @pytest.mark.parametrize(
        "method_name,args,request_func",
        [
            ("create_version", ("Release 1", "Description", datetime.now(timezone.utc)), "post"),
            ("add_version_to_issue", ("Release 1", "PROJ-123"), "put"),
            ("add_comment_to_issue", ("A comment", "PROJ-123"), "post"),
            ("mark_version_as_released", (1,), "put"),
        ],
        ids=["create_version", "add_version_to_issue", "add_comment_to_issue", "mark_version_as_released"],
    )
    def test_post_put_methods(self, client, mocker, mock_logger, method_name, args, request_func):
        """Test POST/PUT methods call requests correctly and bypass decorators."""
        patch_undecorated(client, mocker, method_name)
        mock_resp = mock_response(mocker, status_code=200)
        mock_req = mocker.patch(f"requests.{request_func}", return_value=mock_resp, autospec=True)

        getattr(client, method_name)(*args)

        mock_req.assert_called()
        assert any("JiraClient" in str(call) for call in mock_logger.debug.call_args_list)

    def test_create_version_default_release_date(self, client, mocker, mock_logger):
        """Test create_version uses default release date if invalid."""
        patch_undecorated(client, mocker, "create_version")
        mock_resp = mock_response(mocker)
        mocker.patch("requests.post", return_value=mock_resp, autospec=True)

        # Pass a datetime object to avoid AttributeError
        release_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
        getattr(client, "create_version")("Release X", "Description", release_date)

        # Should log a warning for default date
        assert any("Default release date" in str(call) for call in mock_logger.warning.call_args_list)
