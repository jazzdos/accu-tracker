profile: research-code
status: active
standards: ~/Documents/standards/STANDARDS.md

@AGENTS.md

## Claude Code

- Kit chain for code work: brainstorming, writing-plans, build-flow, verify, finish-branch.
- Environment is conda (`environment.yml`), not uv, per geospatial-framework ADR 0001. Never install into base; ask before installing into any other environment. Agents never install anything.
- The rules in `geospatial-practices.md` apply to every notebook and script; the skills of the `geospatial` plugin apply when a task matches their description (installed per the framework template README step 6).
- This repo is the framework's first spike test. Every framework touchpoint, good or bad, goes in `docs/research/framework-findings.md` in the same task.
- This machine is on a metered connection: no command downloads data or packages without Jarrod's say-so. `accu-tracker ingest` refuses to download without `--yes`.
