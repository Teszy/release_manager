"""
Utilities for filtering and extracting information from commit messages and tags.

Includes functions to extract version numbers from tag strings, identify Jira issue
keys from commit logs, and determine applicable tags for release comparisons.
"""

import logging
import re
from typing import List, Set

from packaging.version import parse as parse_version

from release_manager.api.types import GitHubCommit, GitHubTagList
from release_manager.core.exceptions import GithubTagsFetchError, NoCommitsFoundError

logger = logging.getLogger(__name__)


def extract_version_from_tag(tag_name: str) -> str:
    """
    Extract the version number from a tag name using semantic versioning patterns.

    Args:
        tag_name (str): The Git tag name, typically including a version suffix.

    Returns:
        str: The extracted version string (e.g., '1.2.3'), or an empty string if not found.
    """
    match = re.search(r"(\d+\.\d+(?:\.\d+)*)$", tag_name)
    return match.group(1) if match else ""


def filter_commits_by_jira_key(commits: List[GitHubCommit], jira_project_key: str) -> Set[str]:
    """
    Extract Jira issue keys from commit messages that match the given project key.

    Args:
        commits (List[GitHubCommit]): A list of commit dictionaries with nested message fields.
        jira_project_key (str): The Jira project key prefix (e.g., 'ABC').

    Returns:
        Set[str]: A list of Jira issue keys containing the Jira project key.

    Raises:
        NoCommitsFoundError: If no Jira project key found in passed GitHub commit message list
    """
    separator_pattern = r"[-_\s]+"
    issue_keys: Set[str] = set()

    # Regex explanation:
    # \b - word boundary to avoid partial matches
    # re.escape to safely escape jira_project_key if it contains special chars
    # [-_\s]+ to allow one or more dashes, underscores, or whitespace characters as separators
    # \d+ matches one or more digits
    # \b - word boundary at the end
    pattern = re.compile(rf"\b{re.escape(jira_project_key)}{separator_pattern}\d+\b", flags=re.IGNORECASE)

    for commit in commits:
        raw_msg = commit.get("commit", {}).get("message")
        msg = raw_msg or ""

        # Find all matches
        keys = pattern.findall(msg)

        # Normalize keys to uppercase and strip trailing punctuation
        for key in keys:
            clean_key = key.upper().strip(".,;:!?)(")
            issue_keys.add(clean_key)

    if not issue_keys:
        raise NoCommitsFoundError(f"No GitHub commits found which contains {jira_project_key} Jira project key.")

    formatted_issue_keys = {re.sub(separator_pattern, "-", key.upper()) for key in issue_keys}

    return formatted_issue_keys


def filter_tags_before_head(prod_tags: GitHubTagList, head_tag: str) -> GitHubTagList:
    """
    Filter production tags to include only those that come before the specified head tag version.

    Args:
        prod_tags (GitHubTagList): A list of production Git tags.
        head_tag (str): The Git tag representing the current head release.

    Returns:
        GitHubTagList: Tags that are semantically older than the head tag.

    Raises:
        GithubTagsFetchError: If no earlier production tags are found.
    """
    head_version = parse_version(extract_version_from_tag(head_tag))
    earlier_prod_tags: GitHubTagList = [
        tag for tag in prod_tags if (prod_tag := extract_version_from_tag(tag["name"])) and parse_version(prod_tag) < head_version
    ]
    if not earlier_prod_tags:
        raise GithubTagsFetchError(f"No 'prod-*' tag found preceding the given tag: '{head_tag}'.")
    return earlier_prod_tags
