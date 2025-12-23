"""
Jira API client for managing versions and issues.

Provides functionality to create, fetch, update, search, and delete Jira versions,
as well as update issues with release information using the Jira REST API.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

import requests
from requests.auth import HTTPBasicAuth

from release_manager.api.decorator import http_error_handler
from release_manager.api.types import JiraADFDoc
from release_manager.config.config import Config

logger = logging.getLogger(__name__)


class JiraClient:
    """Client for interacting with Jira API."""

    def __init__(self, config: Config):
        self.base_url = config.jira_api_url
        self.base_api = f"{self.base_url}/rest/api/3"
        self.project_key = config.jira_api_project_key
        self.auth = HTTPBasicAuth(config.jira_api_email, config.jira_api_token)
        self.headers = {"Accept": "application/json", "Content-Type": "application/json"}
        self.timeout = 10

    @http_error_handler
    def get_versions(self) -> requests.Response:
        """Retrieve all versions in the project."""
        logger.debug("[JiraClient] Fetching versions for project key %s from %s", self.project_key, self.base_api)
        response = requests.get(f"{self.base_api}/project/{self.project_key}/versions", auth=self.auth, headers=self.headers, timeout=self.timeout)
        return response

    @http_error_handler
    def create_version(self, release_name: str, release_description: str, release_date: datetime) -> requests.Response:
        """Create a new release in Jira."""
        if release_date is not datetime:
            default_release_date = datetime.now(timezone.utc).date().isoformat()
            logger.warning("No release date added. Default release date is set to %s.", default_release_date)

        logger.debug("[JiraClient] Creating version with name: %s and release date: %s", release_name, release_date)
        response = requests.post(
            f"{self.base_api}/version",
            auth=self.auth,
            headers=self.headers,
            timeout=self.timeout,
            json={
                "name": release_name,
                "releaseDate": release_date.date().isoformat(),
                "project": self.project_key,
                "description": release_description,
                "released": False,
            },
        )
        return response

    @http_error_handler
    def add_version_to_issue(self, version_name: str, issue_key: str) -> requests.Response:
        """Add release version to a Jira issue by setting their fixVersion."""
        logger.debug("[JiraClient] Updating issue %s with version %s", issue_key, version_name)
        response = requests.put(
            f"{self.base_api}/issue/{issue_key}",
            auth=self.auth,
            headers=self.headers,
            timeout=self.timeout,
            json={"fields": {"fixVersions": [{"name": version_name}]}},
        )
        return response

    @http_error_handler
    def add_comment_to_issue(self, comment_body: JiraADFDoc, issue_key: str) -> requests.Response:
        """Add a comment to a Jira issue."""
        logger.debug("[JiraClient] Adding comment to issue %s", issue_key)
        payload = {"body": comment_body}
        response = requests.post(
            f"{self.base_api}/issue/{issue_key}/comment", auth=self.auth, headers=self.headers, timeout=self.timeout, json=payload
        )
        return response

    @http_error_handler
    def search(self, jql: str, fields: List[str] | None = None) -> requests.Response:
        """Search for issues matching a Jira Query Language expression."""
        logger.debug("[JiraClient] Executing JQL search: %s", jql)
        request_params = {"jql": jql}
        if fields:
            params = {"fields": ",".join(fields)}
            request_params.update(params)
        response = requests.get(f"{self.base_api}/search/jql", auth=self.auth, headers=self.headers, timeout=self.timeout, params=request_params)
        return response

    @http_error_handler
    def get_issue(self, issue_key: str, fields: List[str] | None = None) -> requests.Response:
        """Retrieve a Jira issue by its key."""
        logger.debug("[JiraClient] Fetching issue with key: %s", issue_key)
        params = {"fields": ",".join(fields)} if fields else None
        response = requests.get(f"{self.base_api}/issue/{issue_key}", auth=self.auth, headers=self.headers, timeout=self.timeout, params=params)
        return response

    @http_error_handler
    def mark_version_as_released(self, version_id: int) -> requests.Response:
        """Mark a Jira version as released."""
        payload: Dict[str, Any] = {"released": True}

        payload["releaseDate"] = datetime.now(timezone.utc).date().isoformat()

        logger.debug("[JiraClient] Releasing version %s with payload: %s", version_id, payload)
        response = requests.put(f"{self.base_api}/version/{version_id}", auth=self.auth, headers=self.headers, timeout=self.timeout, json=payload)
        return response
