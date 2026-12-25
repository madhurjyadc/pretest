# Pretest

Synthetic-user testing via Semantic Similarity Rating (arXiv 2510.08338). $0 budget: Gemini free tier only.

- Run the UI: `.venv/bin/python app.py` → http://127.0.0.1:5050
- Check after every edit: `./check.sh` (ruff + pytest)
- Re-run a project from the CLI: `.venv/bin/python run_experiment.py projects/<name>`

Walls between files (keep them):
- `ssr.py` is pure math. No API or file I/O. Every change gets a test in `test_ssr.py`.
- `odds.py` is pure math too: sharpened forecasts, likely ranges, chances of winning, and what real visitors change. Tests in `test_odds.py`.
- `llm.py` is the only file that calls Gemini.
- `project.py` owns the layout of one test, `projects/<name>/`.
- `library.py` owns projects and audiences (`projects/.library/`) and which tests belong to them. A run copies each audience into the test (`crowds.json`), so editing an audience never changes a finished result.
- `capture.py` takes a picture of a live page with the installed Chrome.
- `report.py` reads results only and never calls the API.
- `app.py` only passes things between the pages and these files.

The app is a professional tool for product engineers: simple on the surface, one obvious thing to do on each screen. The app is a quiet black and white frame around drawn worlds. Every project stands somewhere (`library.PLACES`, drawn in `static/places.js`: kitchen, street, metro, home, cafe, office, park), guessed from its words unless someone picks one in Edit. A place is drawn in five shades of the project's colour (`library.TINTS`, `[data-tint]` in `app.css`: wall, middle, pencil, paper, pen). People who said yes are in full colour in it; everyone else is a sketch in its pencil shade. The result numbers hang in it like signs, and the box you write in is the counter people stand behind. The typeface is Google Sans Flex (OFL), round for headings and numbers, plain for text. The home page never moves. Inside a project or a test people walk in, react when clicked (`Crowd.ripple`) and change sides as results land, all within about a second. "Play out 10 launches" on a result lets the crowd act out ten futures from `odds.launches`. A project holds audiences (who you ask) and tests (what you ask them). `templates/base.html` is the shell (sidebar of projects, command menu); `static/app.js` runs the menu, dialogs, toasts and copying. `project.html` is the dashboard: the audiences stand behind a box, and what you write, paste or drop there becomes a test, one version per line (`static/project.js`; `static/room.js` draws the people). A test is set up as one sentence: ask WHO if they would DO IT when they see it WHERE. `audience.html` and `static/audience.js` are for meeting and swapping the ten people. `templates/stage.html` is one test; `static/stage.js` draws its three states (compose, run, result) and the conversation panel from one state object (`GET /p/<slug>/state`), and every change posts and gets the new state back. Nothing is asked until Run. `static/people.js` builds and colours the people from `static/people.json` (Open Peeps by Pablo Stanley, CC0). The hundred people show the forecast; the ten interviewed stand among them. `home`, `record` and `report` are plain pages. Do not borrow from the waitlist page, and no canvas-editor chrome or poster colours.

Prove changes on a real run and read `results.json`, not just tests.

The headline number is `forecast_share` in `llm.py` (one Opus call per image). Before changing its wording, run `benchmark_share.py practice`; run `check` only to confirm a finished version.

`results.json` keeps the AI's own number. Everything shown goes through `odds.sharpen`, because AI forecasts stay too close to the middle: fitted on practice, it cut the miss on unseen groceries from 10.5 to 8.3 points. A winner is named when it wins 80 of 100 imagined launches and leads by 5 points (right 94% of the time on groceries). After changing anything in `odds.py`, run `benchmark_odds.py` (free, saved forecasts only). Real visitors are typed in as counts (`counts.json`); the forecast only gives them a head start, and a real share counts after `project.ENOUGH` people.

Tried and dropped, so do not try again without a new reason: averaging repeated forecasts (they differ by under 3 points), letting the ten people's ratings move the number (worse on unseen options), a separate correction learned from past results (no gain over showing them to the AI), forecasting the crowd in groups and adding them up (10.3 against 9.7 points off).

The ten interviewed people split the way the forecast does: `ssr.minds_to_change` picks who is asked again, because simulated people say no about 17 points too often. Real results typed into a project are shown to its later forecasts for the same audience and action (never an option's own). `benchmark_past.py` measures that: 11.2 to 9.9 points off on 40 practice options, likely gain between -0.4 and 2.8, so promising and not proven.

Code can run a test: `POST /api/tests`, then `GET /api/tests/<id>` (the project page shows the command).
