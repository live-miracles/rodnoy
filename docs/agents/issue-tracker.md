# Issue tracker

Issues and specs are GitHub Issues of `live-miracles/rodnoy`, handled with the `gh` CLI. The repository is public, and so is everything written in an issue.

Triage labels use their default names: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`.

- **Blocking** uses GitHub's native dependencies: `gh issue create --blocked-by <n>,<n>`, or `gh issue edit <child> --add-blocked-by <blocker>`.
- **Open blockers**: `gh api repos/{owner}/{repo}/issues/<n> --jq .issue_dependencies_summary.blocked_by` (0 means startable).
- **Close with an explanation**: `gh issue comment` first, then `gh issue close`.
