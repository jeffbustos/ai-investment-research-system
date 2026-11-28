# AI Tool Access

What each tool can reach in this project, and how we know. **Verified** means a test was performed and the result recorded. **Assumed** means it should work based on the tool's documented features, but hasn't been tested here. Update this file after each test.

Last updated: 2026-11-27.

| Tool | Access path | Read | Write | Review PRs | Status and evidence |
|---|---|---|---|---|---|
| Anyone, logged out | Public GitHub page and `git clone` | Yes | No | No | **Verified** 2026-11-27: anonymous `git fetch` and a logged-out page load both succeeded |
| Claude (claude.ai, desktop app with a connected folder) | Local folder on the owner's Mac | Yes | Local only | No | **Verified** 2026-11-27: this repository audit read, edited and committed locally. It can't push to GitHub, because no GitHub account is linked to claude.ai |
| Claude Code (owner's Mac) | Local folder | Yes | Local | No | **Verified indirectly:** most of the code and docs were built in Claude Code sessions (co-author tags in history). Pushing from Claude Code depends on the Mac's GitHub credentials. **Not yet tested** |
| Codex CLI (owner's Mac) | Local folder | Yes | Not used | Local files | **Verified indirectly:** seven read-only review rounds on local files ([stage-2-review-log.md](stage-2-review-log.md)). Not tested through GitHub |
| ChatGPT (GitHub connector) | GitHub | Assumed | Assumed no | Assumed | **Not tested.** Requires connecting GitHub in ChatGPT settings |
| Codex (cloud, via GitHub) | GitHub | Assumed | Assumed (branches and PRs) | Assumed | **Not tested.** Requires connecting GitHub to Codex and granting access to this repository |
| Claude Code on the web / Claude GitHub app | GitHub | Assumed | Assumed (branches and PRs) | Assumed | **Not tested.** Requires connecting GitHub in claude.ai settings and installing the Claude GitHub app on this repository |

## Test procedure for each tool

Run these in order. Don't start the write test until the read test passes.

1. **Read:** ask the tool to open this repository and answer from it: the current stage, the open items for 2.A, and the decision recorded in ADR-043. Compare the answers with the files.
2. **Context:** ask it to explain the confidentiality rules and the independent-review requirement using only the repository.
3. **Write:** ask it to create a branch named `test/<tool>-access`, add one line to `docs/access-tests.md`, and open a pull request. Confirm the pull request appears and the tests run.
4. **Review:** ask it to review a pull request it didn't write and leave comments.
5. Record each result here with the date, then close the test pull request without merging.
