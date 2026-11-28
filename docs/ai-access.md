# AI Tool Access

What each tool can reach in this project, and how we know. **Verified** means a test was performed and the result recorded. **Assumed** means it should work based on the tool's documented features, but hasn't been tested here. Update this file after each test.

Last updated: 2026-11-27 (Claude GitHub connector corrected after the PR #2 review).

| Tool | Access path | Read | Write | Review PRs | Status and evidence |
|---|---|---|---|---|---|
| Anyone, logged out | Public GitHub page and `git clone` | Yes | No | No | **Verified** 2026-11-27: anonymous `git fetch` and a logged-out page load both succeeded |
| Claude (claude.ai chat) | Anonymous `git clone` of the public repository | Yes | No | No | **Verified** 2026-11-27: cloned the updated repository anonymously and independently explained it from the files (owner-reported). Anonymous access can't push. Authenticated access through the GitHub connector is tracked in its own row |
| Claude (claude.ai, desktop app with a connected folder) | Local folder on the owner's Mac | Yes | Local only | No | **Verified** 2026-11-27: a repository audit read, edited and committed locally. It can't push to GitHub |
| Claude Code (owner's Mac) | Local folder | Yes | Local; push **failed** | No | **Verified** 2026-11-27: read, edited, ran the test suite and committed locally on branch `docs/repo-corrections`. **Push tested and failed:** `git push` over HTTPS stopped with "could not read Username for 'https://github.com'", because the Mac has no stored GitHub credential for Claude Code's shell, and the GitHub CLI (`gh`) is not installed. Until that is set up, the owner pushes and opens pull requests. Read-only GitHub API queries work anonymously (used to check Actions results) |
| Codex CLI (owner's Mac) | Local folder | Yes | Not used | Local files | **Verified indirectly:** seven read-only review rounds on local files ([stage-2-review-log.md](stage-2-review-log.md)). Not tested through GitHub |
| ChatGPT (GitHub connector) | GitHub, authenticated connector | Yes | Not tested | Not tested | **Read verified** 2026-11-27: retrieved the updated repository through its authenticated GitHub connection (owner-reported). Write and pull-request review not yet tested |
| Codex (cloud, via GitHub) | GitHub | Assumed | Assumed (branches and PRs) | Assumed | **Not tested.** Requires connecting GitHub to Codex and granting access to this repository |
| Claude (claude.ai, GitHub connector) | GitHub, authenticated connector | Not verified | Not verified | Not verified | **Connected, not verified** (2026-11-27, owner-reported): the connector is connected in claude.ai, but no authenticated read, write or review test has been run. Claude's verified access to GitHub is anonymous only (the row above) |
| Claude Code on the web / Claude GitHub app | GitHub | Assumed | Assumed (branches and PRs) | Assumed | **Not tested.** Requires installing the Claude GitHub app on this repository |

## Test procedure for each tool

Run these in order. Don't start the write test until the read test passes.

1. **Read:** ask the tool to open this repository and answer from it: the current stage, the open items for 2.A, and the decision recorded in ADR-043. Compare the answers with the files.
2. **Context:** ask it to explain the confidentiality rules and the independent-review requirement using only the repository.
3. **Write:** ask it to create a branch named `test/<tool>-access`, add one line to `docs/access-tests.md`, and open a pull request. Confirm the pull request appears and the tests run.
4. **Review:** ask it to review a pull request it didn't write and leave comments.
5. Record each result here with the date, then close the test pull request without merging.
