from unittest.mock import Mock

import requests

# ───────────────
# Helper functions
# ───────────────


def patch_undecorated(client, mocker, method_name):
    """
    Patch decorated methods to bypass decorators during testing.
    Example: patch_undecorated(client, mocker, "send_request")
    """
    orig_method = getattr(client, method_name)
    undecorated = orig_method.__wrapped__ if hasattr(orig_method, "__wrapped__") else orig_method
    mocker.patch.object(client, method_name, new=undecorated.__get__(client))


def assert_logged(mock_logger, expected_substrings, method="debug"):
    """
    Assert that at least one call to mock_logger.method contains all expected_substrings.
    Example:
        assert_logged(mock_logger, ["Sending request", "Response status"], method="info")
    """
    calls = getattr(mock_logger, method).call_args_list
    for substr in expected_substrings:
        assert any(substr in str(call[0]) for call in calls), f"Log '{substr}' not found in {calls}"


def mock_jira_response(mocker, status_code=200, text="ok", json_data=None, elapsed_seconds=0.123, headers=None):
    resp = mocker.Mock(spec=requests.Response)
    resp.status_code = status_code
    resp.text = text
    resp.url = "http://test"
    resp.json.return_value = json_data if json_data is not None else {}
    resp.headers = headers or {}
    elapsed_mock = Mock()
    elapsed_mock.total_seconds.return_value = elapsed_seconds
    resp.elapsed = elapsed_mock
    return resp
