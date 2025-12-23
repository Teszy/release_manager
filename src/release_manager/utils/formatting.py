"""
Utility functions for formatting Jira versions and GitHub release notes.

This module provides helpers for constructing version names, truncating descriptions,
formatting release notes in markdown, and organizing Jira issues and GitHub commits.
"""

import logging
import re
from typing import Dict, List, Set, cast

from release_manager import __version__
from release_manager.api.decorator import rethrow_as
from release_manager.api.types import GitHubCommitList, JiraADFDoc, JiraIssue, JiraReleaseVersionData
from release_manager.core.exceptions import GitHubGenerateReleaseMarkdownError

logger = logging.getLogger(__name__)


# Cached resolved version of the Release Manager package for use in comments and logs
RELEASE_MANAGER_VERSION = __version__
RELEASE_MANAGER_REPO_URL = "https://git.i.mercedes-benz.com/AQUAFuture/release-manager"


def build_jira_release_version_name(repo_name: str, tag_name: str) -> str:
    """
    Build a Jira-compatible version name by combining the repository name with the version extracted from a tag.

    The function strips common environment prefixes (e.g., 'dev-', 'prod-') from the tag name before concatenation.

    Args:
        repo_name (str): The name of the repository.
        tag_name (str): The tag name, potentially with an environment prefix.

    Returns:
        str: A formatted version string in the format '<repo_name>-<version>'.
    """
    # Split on first dash
    parts = tag_name.split("-", 1)
    if len(parts) == 2:
        version_part = parts[1]
    else:
        # fallback if no dash present
        version_part = tag_name

    jira_version_name = f"{repo_name}-{version_part}"
    logger.debug("Building Jira version name from repo='%s' and tag='%s' -> '%s'", repo_name, tag_name, jira_version_name)
    return jira_version_name


# Define a filter function for contributor usernames
def build_github_release_name(tag_name: str) -> str:
    """
    Build a GitHub release name from a tag by extracting the version number.

    Attempts to find a version pattern (e.g., '1.2.3' or '2024.06') at the end of the tag string.

    Args:
        tag_name (str): The git tag name.

    Returns:
        str: A formatted release name prefixed with 'v', or the original tag if no version is found.
    """
    # Try to find a version pattern like 1.2.3 or 2024.06
    match = re.search(r"(\d+\.\d+(?:\.\d+)*)$", tag_name)
    if match:
        logger.debug("Extracted version '%s' from tag '%s' -> GitHub release name: 'v%s'", match.group(1), tag_name, match.group(1))
        return f"v{match.group(1)}"

    logger.debug("Returning original tag '%s' as GitHub release name", tag_name)
    logger.warning("⚠️ Could not extract version from '%s'. Returning original tag.", tag_name)
    return tag_name


def generate_jira_release_description(issues: List[JiraIssue]) -> str:
    """
    Generate a Jira-friendly plain-text release description from a set of Jira issue keys.

    Args:
        issues (Set[str]): Set of Jira issue keys extracted from commit messages.

    Returns:
        str: Plain-text release description listing issue summaries.
    """
    if not issues:
        return "No Jira issues associated with this release."

    lines = ["📌 Issues:"]
    for issue in issues:
        summary = issue["fields"].get("summary", "")
        lines.append(f"- [{issue['key']}] {summary}")
    lines.append("")  # Final newline
    return _truncate_description("\n".join(lines))


# --- Additional formatting utilities for Jira plain-text descriptions ---
MAX_JIRA_DESCRIPTION_LENGTH = 8000


@rethrow_as(GitHubGenerateReleaseMarkdownError, "Failed to validate provided data for release markdown", catch=(ValueError,))
def generate_github_release_description(github_base_url: str, commit_list: GitHubCommitList, jira_release_data: JiraReleaseVersionData) -> str:
    """
    Generate a markdown-formatted GitHub release note from commits and optional Jira issue data.

    This function builds a release summary including grouped Jira issues (if available) and
    a list of commits and contributors. Jira sections are only rendered if all required Jira
    metadata is present in the JiraReleaseData object.

    Args:
        github_base_url (str): The GitHub base URL for linking to contributor profiles.
        commit_list (GitHubCommitList): List of GitHub commits to include in the release notes.
        jira_release_data (JiraReleaseData): Container of optional Jira issue data and release metadata.

    Returns:
        str: Markdown-formatted release notes.
    """
    lines: List[str] = ["# 🚀 Changes Included", "", "## 📋 Completed Work Items", ""]

    jira_release_data.validate()

    if not jira_release_data.is_empty():
        # This is for the linter to trust the is_empty function check.
        issues: List[JiraIssue] = jira_release_data.issues
        jira_base_url: str = cast(str, jira_release_data.base_url)
        jira_project_key: str = cast(str, jira_release_data.project_key)
        jira_release_version: str = cast(str, jira_release_data.version)

        grouped_issues = _group_jira_issues_by_type(issues)
        lines += _format_jira_issues_markdown(grouped_issues, jira_base_url)
        lines.append("### 🔗 Jira Release Info\n")
        lines.append(generate_jira_link(jira_base_url, jira_project_key, jira_release_version))

    commit_list = commit_list or []
    contributors = _extract_contributors(commit_list)

    if commit_list or contributors:
        lines.append("## 🔧 Technical Details\n")
        lines += _format_commits_markdown(commit_list)
        if contributors:
            lines += _format_contributors_markdown(contributors, github_base_url)

    return "\n".join(lines)


def _truncate_description(text: str, max_length: int = MAX_JIRA_DESCRIPTION_LENGTH) -> str:
    """
    Truncate the description text to a maximum length without cutting off lines.

    Adds a truncation note if the text is cut.

    Args:
        text (str): The full description text.
        max_length (int): Maximum allowed length for the description.

    Returns:
        str: Truncated text if needed, otherwise original.
    """
    if len(text) <= max_length:
        return text

    lines = text.splitlines()
    truncated_lines: List[str] = []
    current_length = 0

    for line in lines:
        line_length = len(line) + 1  # +1 for newline character
        if current_length + line_length > max_length:
            break
        truncated_lines.append(line)
        current_length += line_length

    truncated_lines.append("\n...truncated, see full release notes in GitHub.")
    return "\n".join(truncated_lines)


def _is_valid_github_contributor(name: str) -> bool:
    """
    Determine if a contributor name is valid (i.e., not a system-generated username).

    Args:
        name (str): Contributor username.

    Returns:
        bool: True if valid, False if it appears to be system-generated.
    """
    # Exclude system-generated usernames like 'PID9C80' (all caps + digits)
    return not re.fullmatch(r"PID[0-9A-Z]{4,}", name)


def _extract_contributors(commit_list: GitHubCommitList) -> List[str]:
    """
    Extract and deduplicate valid GitHub contributor usernames from the commit list.

    Args:
        commit_list (GitHubCommitList): List of GitHub commits.

    Returns:
        List[str]: List of unique contributor usernames.
    """
    seen: Set[str] = set()
    contributors: List[str] = []

    for commit in commit_list:
        author = commit.get("author")
        login = (author.get("login") if author else "").strip()

        if not login or not _is_valid_github_contributor(login) or login in seen:
            continue

        contributors.append(login)
        seen.add(login)

    return contributors


def _group_jira_issues_by_type(issues: List[JiraIssue]) -> Dict[str, List[JiraIssue]]:
    """
    Group Jira issues by their issue type.

    Args:
        issues (List[JiraIssue]): List of Jira issue objects.

    Returns:
        Dict[str, List[JiraIssue]]: Dictionary mapping issue type names to lists of issues.
    """
    grouped: Dict[str, List[JiraIssue]] = {}
    for issue in issues:
        issue_type = issue["fields"].get("issuetype", {}).get("name", "Other")
        grouped.setdefault(issue_type, []).append(issue)
    return grouped


def _format_jira_issues_markdown(grouped: Dict[str, List[JiraIssue]], jira_url: str) -> List[str]:
    """
    Format grouped Jira issues into markdown sections categorized by issue type.

    Args:
        grouped (Dict[str, List[JiraIssue]]): Issues grouped by type.
        jira_url (str): Base URL to the Jira instance.

    Returns:
        List[str]: Markdown lines for each issue group.
    """
    issue_type_meta = {
        "Bug": {"icon": "🐛", "label": "Bugs"},
        "Story": {"icon": "✨", "label": "Stories"},
        "Task": {"icon": "🧩", "label": "Tasks"},
    }

    lines: List[str] = []
    for issue_type in sorted(grouped.keys()):
        meta = issue_type_meta.get(issue_type, {"icon": "📌", "label": f"{issue_type}s"})
        icon = meta["icon"]
        label = meta["label"]

        lines.append(f"### {icon} {label}\n")
        for issue in grouped[issue_type]:
            key = issue["key"]
            summary = issue["fields"].get("summary", "")
            url = f"{jira_url}/browse/{key}"
            lines.append(f"- [{key}]({url}): {summary}")
        lines.append("")
    return lines


def _format_commits_markdown(commit_list: GitHubCommitList) -> List[str]:
    """
    Format a list of GitHub commits into markdown bullet points.

    Args:
        commit_list (GitHubCommitList): List of GitHub commits.

    Returns:
        List[str]: Markdown lines for commits.
    """
    lines = ["### Commits", ""]
    for commit in commit_list:
        sha = commit.get("sha", "")[:7]
        message = commit.get("commit", {}).get("message", "").splitlines()[0]
        url = commit.get("html_url") or commit.get("url") or ""
        lines.append(f"- [`{sha}`]({url}): {message}" if url else f"- {sha}: {message}")
    lines.append("")
    return lines


def _format_contributors_markdown(contributors: List[str], github_base_url: str) -> List[str]:
    """
    Format GitHub contributor usernames into markdown with profile links.

    Args:
        contributors (List[str]): List of GitHub usernames.
        github_base_url (str): Base URL of the GitHub instance.

    Returns:
        List[str]: Markdown lines listing contributors.
    """
    count = len(contributors)
    h3_text = f"Contributor{'s' if count > 1 else ''}"
    lines = [f"### {h3_text}", ""]

    for contributor in contributors:
        lines.append(f"- [{contributor}]({github_base_url}/{contributor})")
    lines.append("")
    return lines


def generate_jira_link(jira_url: str, project_key: str, release_version: str) -> str:
    """
    Generate a Jira URL linking to the release version report.

    Args:
        jira_url (str): Base Jira instance URL.
        project_key (str): Jira project key.
        version (str): Release version identifier.

    Returns:
        str: Formatted Jira release URL string.
    """
    return (
        f"See the Jira release for business insights and comprehensive details: "
        f"[Release {release_version}]({jira_url}/projects/{project_key}/versions/{release_version}/tab/release-report-all-issues)"
    )


def format_finalize_comment(version_name: str) -> JiraADFDoc:
    """
    Create a structured, professional comment for version finalization in Jira ADF format.

    Args:
        version_name (str): The version name related to the finalized deployment.

    Returns:
        JiraADFDoc: A dictionary representing the comment in Jira API v3 ADF format.
    """
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "🔧 Release Automation Notice > ✅ FINALIZE PHASE", "marks": [{"type": "strong"}]},
                ],
            },
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "🎉 Deployment for version "},
                    {"type": "text", "text": version_name, "marks": [{"type": "em"}]},
                    {"type": "text", "text": " has been successfully completed."},
                ],
            },
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "ℹ️ This message was generated automatically by the "},
                    {
                        "type": "text",
                        "text": "release-manager CLI",
                        "marks": [{"type": "link", "attrs": {"href": RELEASE_MANAGER_REPO_URL}}],
                    },
                    {"type": "text", "text": " tool version: "},
                    {"type": "text", "text": f"v{RELEASE_MANAGER_VERSION}", "marks": [{"type": "em"}]},
                    {"type": "text", "text": "."},
                ],
            },
        ],
    }


def format_prepare_comment(version_name: str) -> JiraADFDoc:
    """
    Create a structured, professional comment for the prepare phase in Jira ADF format.

    Args:
        version_name (str): The version name applied to the issue.

    Returns:
        JiraADFDoc: A dictionary representing the comment in Jira API v3 ADF format.
    """
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "🔧 Release Automation Notice > 🔄 PREPARE PHASE", "marks": [{"type": "strong"}]},
                ],
            },
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "🛠️ This issue has been updated with fixVersion: "},
                    {"type": "text", "text": version_name, "marks": [{"type": "em"}]},
                    {"type": "text", "text": "."},
                ],
            },
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "ℹ️ This message was generated automatically by the "},
                    {
                        "type": "text",
                        "text": "release-manager CLI",
                        "marks": [{"type": "link", "attrs": {"href": RELEASE_MANAGER_REPO_URL}}],
                    },
                    {"type": "text", "text": " tool version: "},
                    {"type": "text", "text": f"v{RELEASE_MANAGER_VERSION}", "marks": [{"type": "em"}]},
                    {"type": "text", "text": "."},
                ],
            },
        ],
    }
