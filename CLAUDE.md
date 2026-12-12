# Danish housing dashboard

- **Every card, table, chart and filter follows the dashboard rules.** Before changing anything a
  reader sees, read `~/.claude/rules/dashboards.md` and use the `bi-dashboard` skill, then check
  every changed view at phone and laptop width, light and dark, with
  `~/.claude/tools/bi_audit.py`.
- **Data change only through `pipeline.py`.** The readme holds the runbook, the sources and their
  terms.
- **`.worktrees/refresh_job` belongs to the scheduled job.** Never remove it.
- **Navigation, header and footer.** Pages are grouped in `views.SECTIONS`; a renamed page goes
  into `views.EARLIER` so shared links keep working. The page is framed as SEE (Social,
  Environmental, Economic; `see.py`). The footer carries the Qidcas partners logo and motto.
- **Every text a reader sees is in English and Danish.** Write it through `i18n.t()` or `mark()`
  and add its Danish to `locales/da.json`; the readme's Languages section says how.
- **Icons are Material Symbols, never emojis** (`tests/test_look.py`).
- **Two `bi_audit.py` warnings are deliberate.** BI-AXIS-TITLE: each chart sits under a heading
  that says what it shows, and an axis title would take width from a phone. BI-CVD on the
  mortgage-rate chart: the two close colours are also drawn dash-dot and dotted.
