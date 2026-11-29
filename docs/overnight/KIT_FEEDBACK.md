# Kit feedback

Ideas for claude-kit from the overnight run, 2026-11-29.

- Task branches made with `git checkout -b <task> origin/<feature>` track the remote, so after
  the lead fast-forwards locally `git branch -d` refuses ("not merged to upstream"). The
  README's merge-back step could say `git branch -D` after `git merge-base --is-ancestor`, or
  tell implementers to use `--no-track`.
- The harness also leaves a `worktree-agent-<id>` branch per worktree; the merge-back step
  should delete it too.
- An implementer ran `pkill -f "fare-dodger play"`, which can kill another agent's server.
  The implementer prompt should say: kill only the pids you started.
- Overnight runs: when the 5-hour usage limit hits, background agents fail and nothing
  resumes the lead after the reset. A scheduled wakeup (or a note in the plan-feature skill)
  for long runs would save hours.
- `uv run ruff format` in the main checkout also touches agent scratch files under git-ignored
  paths such as `results/`, so the format check count changes while agents work.
- A shared "API notes" file in the scratchpad, appended after each merge, worked well for
  briefing parallel implementers on what earlier tasks built.
- The overnight brief expects a `kit:designer` agent, but the installed kit (0.2.1) has none. The LOOK step ran on a general-purpose agent with a designer brief. A designer agent (Playwright screenshots at desktop and phone, look at the PNGs, report by severity) would fit the cycle.
