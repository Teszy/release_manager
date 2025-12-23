"""
GitHub API client for interacting with repository releases, commits, and tags.

Provides methods for fetching commits, comparing tags, creating releases, and querying release metadata.
"""

import logging
from typing import Any, Dict
from urllib.parse import quote

import requests

from release_manager.api.decorator import http_error_handler
from release_manager.config.config import Config

logger = logging.getLogger(__name__)


class GitHubClient:
    """Client for interacting with GitHub API."""

    def __init__(self, config: Config, owner: str, repo: str):
        """
        Initializes the GitHubClient with base API URL, repository, and authentication.

        Args:
            config (Config): Config parameters
        """
        self.owner_name = owner
        self.repo_name = repo
        self.base_url = config.github_url
        self.base_api = f"{config.github_url}/api/v3/repos/{self.owner_name}/{self.repo_name}"
        self.headers = {"Authorization": f"Bearer {config.github_token}", "Content-Type": "application/json", "Accept": "application/json"}
        self.timeout = 10

    @http_error_handler
    def get_commits(self, tag: str) -> requests.Response:
        """Retrieve commits for a tag."""
        logger.debug("[GitHubClient] Fetching commits for tag: %s", tag)
        response = requests.get(f"{self.base_api}/commits", headers=self.headers, params={"sha": tag}, timeout=self.timeout)
        return response

    @http_error_handler
    def create_release(self, release_name: str, tag: str, release_body: str, draft: bool = False) -> requests.Response:
        """Create a new GitHub release with a generated release body."""
        logger.info("[GitHubClient] Creating GitHub release for tag %s.", tag)
        logger.debug("[GitHubClient] Release data being sent: tag_name=%s, draft=%s", tag, draft)
        response = requests.post(
            f"{self.base_api}/releases",
            headers=self.headers,
            json={"tag_name": tag, "body": release_body, "draft": draft, "name": release_name, "prerelease": True},
            timeout=self.timeout,
        )
        return response

    @http_error_handler
    def get_compare_commits(self, base_tag: str, head_tag: str) -> requests.Response:
        """Compare commits between two tags."""
        logger.debug("[GitHubClient] Comparing commits from %s to %s", base_tag, head_tag)
        response = requests.get(f"{self.base_api}/compare/{base_tag}...{head_tag}", headers=self.headers, timeout=self.timeout)
        return response

    @http_error_handler
    def get_tags(self, page: int = 1) -> requests.Response:
        """Fetch a page of tags from GitHub."""
        logger.debug("[GitHubClient] Requesting tag page %d", page)
        response = requests.get(f"{self.base_api}/tags", headers=self.headers, params={"per_page": 100, "page": page}, timeout=self.timeout)
        return response

    @http_error_handler
    def get_release(self, tag: str) -> requests.Response:
        """Check if a GitHub release exists for a given tag."""
        encoded_tag = quote(tag, safe="")
        logger.debug("[GitHubClient] Checking for existing release with tag: %s", tag)
        response = requests.get(f"{self.base_api}/releases/tags/{encoded_tag}", headers=self.headers, timeout=self.timeout)
        return response

    @http_error_handler
    def update_release(self, release_id: int, updated_fields: Dict[str, Any]) -> requests.Response:
        """Update an existing GitHub release by release ID.

        Args:
            release_id (int): The ID of the release to update.
            updated_fields (Dict): Dictionary of fields to update (e.g., {"draft": False}).

        Returns:
            requests.Response: The HTTP response from the GitHub API.
        """
        logger.info("[GitHubClient] Updating GitHub release with ID %s.", release_id)
        logger.debug("[GitHubClient] Fields being updated: %s", updated_fields)
        response = requests.patch(f"{self.base_api}/releases/{release_id}", headers=self.headers, json=updated_fields, timeout=self.timeout)
        return response
