# Claude Code Briefing

The shared briefing for all AI agents is in AGENTS.md, imported here so Claude Code and Codex work from the same instructions:

@AGENTS.md

## Claude-specific notes

- In this project, Claude Code usually builds and Codex reviews independently. If Codex built a change, you are the reviewer. Review against the plan and acceptance criteria, not only the diff.
- Start each session by reading the "Next" section of `docs/STATUS.md` and listing open pull requests. Don't rely on memory from earlier conversations.
