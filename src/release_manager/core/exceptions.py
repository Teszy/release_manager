"""Custom exceptions used throughout the release manager application.

Defines specific error classes for release process failures, API errors,
environment issues, and JSON parsing errors to enable precise exception handling.
"""

# ReleaseErrors


class ReleaseError(Exception):
    """Raised when a release process fails due to a known issue."""


class NoCommitsFoundError(ReleaseError):
    """Raised when no commits with Jira keys are found."""


class JiraReleaseCreationError(ReleaseError):
    """Raised when Jira release creation fails."""


class JiraSearchError(ReleaseError):
    """Raised when searching Jira with JQL fails or returns an unexpected response."""


class JiraBatchUpdateError(ReleaseError):
    """Raised when one or more Jira issue updates fail."""


class JiraVersionsFetchError(ReleaseError):
    """Raised when fetching Jira version list fails."""


class JiraVersionsUpdateError(ReleaseError):
    """Raised when updating Jira version list fails."""


class JiraWebhookError(ReleaseError):
    """Raised when webhook request fails."""


class JiraAddCommentToIssueError(ReleaseError):
    """Raised when failed to add comment to an Jira issue"""


class GitHubGenerateReleaseMarkdownError(ReleaseError):
    """Raised when GitHub markdown release notes creation fails."""


class GithubReleaseCreationError(ReleaseError):
    """Raised when a GitHub release could not be created."""


class GithubReleaseFetchingError(ReleaseError):
    """Raised when fetching release from GitHub fails."""


class GithubReleaseUpdateError(ReleaseError):
    """Raised when GitHub release update fails"""


class GithubTagsFetchError(ReleaseError):
    """Raised when fetching tags from GitHub fails."""


class GitHubCommitsFetchError(ReleaseError):
    """Raised when fetching commits from GitHub fails."""


# API errors


class APIError(Exception):
    """Base class for API-related errors."""


class APIAuthError(APIError):
    """Raised when authentication fails (401)."""


class APINotFoundError(APIError):
    """Raised when a resource is not found (404)."""


class APIServerError(APIError):
    """Raised for 5xx server errors."""


class APINotAcceptedHeaderError(APIError):
    """Raised when HTTP header is not accepted (406)."""


class APINetworkError(APIError):
    """Raised for network-related exceptions (connection errors, timeouts, etc)."""


# EnvironmentErrors


class MissingEnvVarError(EnvironmentError):
    """Raised when required environment variable is missing."""


class InvalidEnvVarError(EnvironmentError):
    """Raised when required environment variable is missing."""


class JSONParseError(Exception):
    """Raised when JSON parsing fails."""
