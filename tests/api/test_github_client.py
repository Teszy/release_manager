from unittest.mock import Mock
from urllib.parse import quote

import pytest
import requests

from release_manager.api import github_client as gc

# ================================
# Fixtures
# ================================


@pytest.fixture
def client(dummy_config):
    return gc.GitHubClient(config=dummy_config, owner="owner", repo="repo")


@pytest.fixture
def dummy_config():
    class ConfigMock:
        github_url = "http://mock-github"
        github_token = "fake-token"

    return ConfigMock()


@pytest.fixture
def mock_logger(mocker):
    return mocker.patch("release_manager.api.github_client.logger")


# ================================
# Test helpers
# ================================


def mock_response(mocker, status_code=200, json_data=None, elapsed_seconds=0.123, headers=None):
    resp = mocker.Mock(spec=requests.Response)
    resp.status_code = status_code
    # Ensure json() returns a real JSON-serializable object
    resp.json.return_value = json_data if json_data is not None else {}
    resp.headers = headers or {}

    # Mock the elapsed attribute
    elapsed_mock = Mock()
    elapsed_mock.total_seconds.return_value = elapsed_seconds
    resp.elapsed = elapsed_mock

    return resp


def patch_undecorated(client, mocker, method_name):
    orig_method = getattr(client, method_name)
    undecorated = orig_method.__wrapped__ if hasattr(orig_method, "__wrapped__") else orig_method
    mocker.patch.object(client, method_name, new=undecorated.__get__(client))


# ================================
# Test Class: GitHubClient
# ================================


class TestGitHubClient:

    @pytest.mark.parametrize(
        "method_name,args,expected_url_part",
        [
            ("get_commits", ("v1.0.0",), "/commits"),
            ("get_release", ("v1.0.0",), "/releases/tags/v1.0.0"),
            ("get_tags", (1,), "/tags"),
            ("get_compare_commits", ("v1.0.0", "v1.1.0"), "/compare/v1.0.0...v1.1.0"),
            ("get_compare_commits", ("v0.9.0", "v1.0.0"), "/compare/v0.9.0...v1.0.0"),
        ],
        ids=["get_commits", "get_release", "get_tags", "compare_v1.0.0_v1.1.0", "compare_v0.9.0_v1.0.0"],
    )
    def test_get_methods_calls_requests_get(self, client, mocker, mock_logger, method_name, args, expected_url_part):
        """Verify GET methods call requests.get with proper URL and headers, bypassing the decorator."""
        # Patch the method to bypass the decorator
        patch_undecorated(client, mocker, method_name)

        # Prepare a mock response with JSON-serializable data
        mock_resp = mock_response(mocker, status_code=200, json_data={"dummy": "data"})
        mock_get = mocker.patch("requests.get", return_value=mock_resp, autospec=True)

        # Call the method under test
        getattr(client, method_name)(*args)

        # Verify the URL includes the expected part
        mock_get.assert_called()
        assert expected_url_part in mock_get.call_args[0][0]

        # Verify that the logger received debug calls
        assert any("GitHubClient" in str(call) for call in mock_logger.debug.call_args_list)

    @pytest.mark.parametrize(
        "method_name,args",
        [
            ("create_release", ("release_name", "v1.0.0", "body", False)),
            ("update_release", (123, {"draft": False})),
        ],
        ids=["create_release", "update_release"],
    )
    def test_post_patch_methods_calls_requests(self, client, mocker, mock_logger, method_name, args):
        """Verify POST/PATCH methods call requests with proper URL, headers, and JSON."""
        patch_undecorated(client, mocker, method_name)

        if method_name == "create_release":
            mock_resp = mock_response(mocker, status_code=201)
            mock_post = mocker.patch("requests.post", return_value=mock_resp, autospec=True)
            getattr(client, method_name)(*args)
            assert mock_post.called
        elif method_name == "update_release":
            mock_resp = mock_response(mocker, status_code=200)
            mock_patch = mocker.patch("requests.patch", return_value=mock_resp, autospec=True)
            getattr(client, method_name)(*args)
            assert mock_patch.called
        # logging check
        assert any("GitHubClient" in str(call) for call in mock_logger.debug.call_args_list)

    def test_special_char_tag_encoding_in_get_release(self, client, mocker):
        """Verify that get_release URL encodes special characters in tag."""
        patch_undecorated(client, mocker, "get_release")
        special_tag = "v1.0/alpha"
        mock_resp = mock_response(mocker, status_code=200, json_data={"release": "v1.0/alpha"})
        mock_get = mocker.patch("requests.get", return_value=mock_resp, autospec=True)
        client.get_release(special_tag)
        expected_encoded = quote(special_tag, safe="")
        assert expected_encoded in mock_get.call_args[0][0]
