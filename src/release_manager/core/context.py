"""
Context definitions used throughout the release manager.

Contains data classes encapsulating information about the release process,
including GitHub and Jira clients and relevant release identifiers. These
contexts are passed through various stages of the release pipeline to
maintain consistent configuration and metadata.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from release_manager.utils.formatting import build_github_release_name

if TYPE_CHECKING:
    from release_manager.api.github_client import GitHubClient
    from release_manager.api.jira_client import JiraClient


@dataclass
class GitHubContext:
    """
    Encapsulates GitHub-related context for the release process.

    Attributes:
        client (GithubClient): The GitHub API client instance.
        head_tag (str): The target tag for the release.
        base_tag (str | None): An optional tag indicating the start of the comparison range.
                                  If not provided, a base tag will be calculated separately.
    """

    client: "GitHubClient"
    head_tag: str
    base_tag: str | None

    @property
    def release_name(self) -> str:
        return build_github_release_name(self.head_tag)


@dataclass
class JiraContext:
    """
    Encapsulates Jira-related context for managing release versions and issues.

    Attributes:
        client (JiraClient): The Jira API client instance.
        project_key (str): The Jira project key.
        release_name (str): The name of the release version in Jira.
    """

    client: "JiraClient"
    project_key: str
    release_name: str


@dataclass
class ReleaseOptions:
    """
    Holds user-supplied options passed to the release process via CLI or other inputs.

    Attributes:
        head_tag (str): The Git tag representing the version being released.
        base_tag (str | None): Optional tag for defining the base of the comparison.
        github_owner (str): GitHub repository owner.
        github_repo (str): GitHub repository name.
        enable_jira (bool): Whether to include Jira integration in the release process.
        env (str): The environment name where the code is running: dev/int/prod. Default is 'int'.
        release_phase (str): Phase of the current run (prepare/finalize). Default is 'prepare'.
    """

    head_tag: str
    base_tag: str | None
    github_owner: str
    github_repo: str
    enable_jira: bool = False
    env: str = field(default="int")
    release_phase: str = field(default="prepare")
