# Danish housing dashboard

- **Every card, table, chart and filter follows the dashboard rules.** Before changing anything a
  reader sees, read `~/.claude/rules/dashboards.md` and use the `bi-dashboard` skill, then check
  every changed view at phone and laptop width, light and dark, with
  `~/.claude/tools/bi_audit.py`.
- **Data change only through `pipeline.py`.** The readme holds the runbook, the sources and their
  terms.
- **`.worktrees/refresh_job` belongs to the scheduled job.** Never remove it.
