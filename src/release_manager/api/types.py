from dataclasses import dataclass
from typing import Any, Dict, List, Literal, TypeAlias, TypedDict

from packaging.version import Version

JSONDict: TypeAlias = Dict[str, Any]
JSONList: TypeAlias = List[JSONDict]


class JiraIssueFields(TypedDict):
    issuetype: Dict[str, str]
    summary: str
    resolution: Dict[str, str] | None


class JiraIssue(TypedDict):
    key: str
    fields: JiraIssueFields


# --- Jira ADF (Atlassian Document Format) Types ---
class JiraADFDoc(TypedDict):
    type: Literal["doc"]
    version: int
    content: List[Any]


class GitHubRelease(TypedDict):
    id: int
    name: str
    draft: bool
    prerelease: bool


class GitHubUser(TypedDict):
    login: str


class GitHubCommitAuthor(TypedDict):
    name: str


class GitHubCommitMeta(TypedDict):
    message: str
    author: GitHubCommitAuthor


class GitHubCommit(TypedDict):
    sha: str
    html_url: str
    url: str | None
    author: GitHubUser | None
    commit: GitHubCommitMeta


class GitHubTag(TypedDict):
    name: str
    version: Version


GitHubTagList: TypeAlias = List[GitHubTag]
GitHubCommitList: TypeAlias = List[GitHubCommit]


class GitHubCompareCommitsResponse(TypedDict):
    commits: GitHubCommitList


@dataclass
class JiraReleaseVersionData:
    """
    Container for Jira release-related metadata used in release note generation.

    Attributes:
        issues (List[JiraIssue]): List of Jira issues associated with this release.
        base_url (str | None): The base URL for the Jira instance.
        project_key (str | None): The Jira project key.
        version (str | None): The Jira version corresponding to the release.

    Methods:
        is_empty(): Returns True if any of the required fields are missing or empty.
    """

    issues: List[JiraIssue]
    base_url: str | None
    project_key: str | None
    version: int | None

    # Patch JiraVersionData methods as per instructions
    def is_empty(self) -> bool:
        return not any([self.issues, self.base_url, self.project_key, self.version])

    def validate(self) -> None:
        fields = [self.issues, self.base_url, self.project_key, self.version]
        if any(fields) and not all(fields):
            raise ValueError("Jira release data is partially filled. All fields must be set if any are provided.")
