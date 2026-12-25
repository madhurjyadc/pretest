# Pretest

Synthetic-user testing via Semantic Similarity Rating (arXiv 2510.08338). $0 budget: Gemini free tier only.

- Run the UI: `.venv/bin/python app.py` → http://127.0.0.1:5050
- Packages live in `.venv` (`.venv/bin/pip install -r requirements.txt`, plus pytest and ruff)
- Run it for other people: `.venv/bin/python serve.py` or the `Dockerfile`, with the settings in `.env.example`. One process, one disk
- Check after every edit: `./check.sh` (ruff + pytest)
- Re-run a project from the CLI: `.venv/bin/python run_experiment.py projects/<name>`

Walls between files (keep them):
- `ssr.py` is pure math. No API or file I/O. Every change gets a test in `test_ssr.py`.
- `odds.py` is pure math too: sharpened forecasts, likely ranges, chances of winning, and what real visitors change. Tests in `test_odds.py`.
- `llm.py` is the only file that calls Gemini.
- `project.py` owns the layout of one test, `projects/<name>/`.
- `library.py` owns projects and audiences (`projects/.library/`) and which tests belong to them. A run copies each audience into the test (`crowds.json`), so editing an audience never changes a finished result.
- `accounts.py` owns signing in and the accounts. It is the only file that talks to Google or GitHub.
- `capture.py` takes a picture of a live page with the installed Chrome.
- `prices.py` is pure math: the price ladder, the fitted curve and the best price. Tests in `test_prices.py`.
- `sheets.py` is pure too: CSV out (formulas made harmless) and analytics exports in.
- `studies.py` runs questions, headline tests and price searches. `library.py` stores them in `.library/studies/`.
- `links.py` owns the links for voting, sharing and joining. `outside.py` holds every page that opens without an account; nothing else may be open.
- `connections.py` is the only file that messages Slack, Discord or Zapier, and only those hosts.
- `prefs.py` is what one person likes (looks, order, starting values). What a team sees the same way (colour, place, `sure`, `brand`, `news`) is on the project.
- `spending.py` counts what the paid API costs and stops at the monthly limits. `hosting.py` is everything that differs online.
- `files.py` hands out `static/`: compressed, and at an address with a fingerprint so browsers keep it. In templates write `{{ static }}/app.css`; between scripts import `./people.js`. Never a bare `/static/`.
- `report.py` reads results only and never calls the API.
- `app.py` only passes things between the pages and these files.

The app is a professional tool for product engineers, and it has to look like one: small straight type (page titles 26px, text 14px), one-pixel lines, 8 to 12px corners, one colour per project, and real information on every screen before decoration. Simple on the surface, one obvious thing to do on each screen. The life in it comes from the people and their drawn places; everything around them stays quiet black and white. No rounded lettering, thick outlines, oversized headings or several pastel colours on one page.

Every project stands somewhere (`library.PLACES`, drawn in `static/places.js`: kitchen, street, metro, home, cafe, office, park), guessed from its words while you name it, unless someone picks one. A place is drawn in five shades of the project's colour (`library.TINTS`, `[data-tint]` in `app.css`: wall, middle, pencil, paper, pen). People who said yes are in full colour in it; everyone else is a sketch in its pencil shade. The typeface is Google Sans Flex (OFL). On the home page nothing moves by itself; a card's people hop when you point at it. Inside a project or a test people walk in, react when clicked (`Crowd.ripple`) and change sides as results land, all within about a second. "Play out 10 launches" on a result lets the crowd act out ten futures from `odds.launches`.

Pages: `templates/base.html` is the shell (sidebar, account, command menu, new project); `static/app.js` runs it. `home.html` is the projects and a table of recent tests. `project.html` is one project: the audiences stand behind a box, and what you write, paste or drop there becomes a test, one version per line (`static/project.js`; `static/room.js` draws the people); below it every test in one row with its two best versions, then what to do next. Everything else about a project is in the … menu (`data-menu` in `app.js`). A test is set up as one sentence: ask WHO if they would DO IT when they see it WHERE. `audience.html` and `static/audience.js` are for meeting and swapping the ten people. `stage.html` is one test; `static/stage.js` draws its three states (compose, run, result) and the conversation panel from one state object (`GET /p/<slug>/state`), and every change posts and gets the new state back. Nothing is asked until Run. `static/people.js` builds and colours the people from `static/people.json` (Open Peeps by Pablo Stanley, CC0). The hundred people show the forecast; the ten interviewed stand among them. `record` and `report` are plain pages. A result shows one part at a time under the picture: `views` in `app.js`, with `[data-part]` for each part (Why, What they said, How sure, Real people); the test page and `study.html` share it, so put new things in a part, not below. Say a number once. Pointing at an answer, a price or a quote in a study lights up the people it came from (the `light` event of `room.js`). `.glide` on any row of choices makes its highlight slide. A clear winner at the end of a run gets paper once (`celebrate` in `stage.js`). Do not borrow from the waitlist page, and no canvas-editor chrome or poster colours.

Signing in: `accounts.py` (Authlib) owns Google and GitHub and the accounts in `projects/.library/accounts/`. A provider is on when `.env` has its `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (or `GITHUB_...`); with none on, the app is open to whoever is at this computer and `/sign-in` explains the set-up. A project has an `owner`, and everything else belongs to a project, so every route must get its project through `a_project`, `project_dir`, `an_audience` or `my_projects`. Someone else's work is a 404. `test_accounts.py` walks every address in the app as a stranger, so a new route is covered by itself, and only `SIGNED_OUT` in `app.py` is open. Code uses `Authorization: Bearer <the account's key>`.

Prove changes on a real run and read `results.json`, not just tests.

The headline number is `forecast_share` in `llm.py` (one Opus call per image). Before changing its wording, run `benchmark_share.py practice`; run `check` only to confirm a finished version.

`results.json` keeps the AI's own number. Everything shown goes through `odds.sharpen`, because AI forecasts stay too close to the middle: fitted on practice, it cut the miss on unseen groceries from 10.5 to 8.3 points. A winner is named when it wins 80 of 100 imagined launches and leads by 5 points (right 94% of the time on groceries). After changing anything in `odds.py`, run `benchmark_odds.py` (free, saved forecasts only). Real visitors are typed in as counts (`counts.json`); the forecast only gives them a head start, and a real share counts after `project.ENOUGH` people.

"Would you buy it" at a price goes through feelings: `llm.price_feelings` (one more Opus call per picture) rates what the crowd feels about the thing, next to nine everyday products (`library.everyday`), and `odds.felt` turns that and the picture forecast into the share. **No real answers are shown to the AI.** Without a price, or for another action, it is the plain forecast through `odds.sharpen`. Asked the app's way: 91.0% to 92.3% accurate (100 minus points off) on 28 products, each scored by a formula that never saw it, 69% of single numbers within 10 points, and 98% right when a winner is named. Asked in batches: 90.8% to 92.6% on 40 products. The survey is so small that a perfect forecast would score about 95.7%. Fitted on food, drinks or household things and scored on the other two kinds: 90.8% to 91.5%, so expect less away from supermarkets. Doubt is asked for but kept out of the formula (see `felt_view`). After changing the wording or the formula, run `benchmark_feelings.py practice`, then `check` once, then put the output of `weights` in `odds.FELT`.

The price search (`studies._price_shares`) still learns from real groceries in `known_crowds.json` when `llm.same_kind` says it fits. Older tests that did carry `alike` and keep `odds.TAUGHT`. `benchmark_known.py`: 9.3 to 7.2 points off on the exam group, no better than the feelings formula without any answers. **Every group of groceries has been opened (26 Dec 2026) and cannot prove anything new.** To prove another kind of test, find real answers of that kind, with a licence that allows it, and benchmark it.

`benchmark_contexts.py` asks the same forecaster written questions from twelve real studies (money, jobs, trust, news, fees, products). The headline share was 5.0 points off on practice and 6.9 on six unseen studies. Real answers from other kinds of studies did not help there (6.4 without them). The studies are public, so the AI may have read about some of them. The exam (`contexts/exam.json`, 126 questions from four studies no method had used, opened 26 Dec 2026 by `benchmark_feelings.py exam --final`): 8.5 points off for the plain question, so 92% accurate over all 173 unseen questions. Its answers to the TikTok and Netflix study were seen by the developer before the run, but nothing was changed afterwards. These scores are on the Track record page (`record.html`); change them there too.

Headline clicks with 100 real past tests: picks the clear winner 86% on practice, 90.5% on check. The app does not do this yet.

Tried and dropped, so do not try again without a new reason: splitting a crowd into moods for written questions (93.8% against 94.0% without on unseen studies), a second AI model as a second opinion (worse on groceries), showing both headlines in one question (no gain), a word model trained on 11,400 past headline tests mixed with the AI (89.7% on practice, but 89.0% against 90.2% without it on check), averaging repeated forecasts (they differ by under 3 points), letting the ten people's ratings move the number (worse on unseen options), a separate correction learned from past results (no gain over showing them to the AI), forecasting the crowd in groups and adding them up (10.3 against 9.7 points off).

The ten interviewed people split the way the forecast does: `ssr.minds_to_change` picks who is asked again, because simulated people say no about 17 points too often. Real results typed into a project are shown to its later forecasts for the same audience and action (never an option's own). `benchmark_past.py` measures that: 11.2 to 9.9 points off on 40 practice options, likely gain between -0.4 and 2.8, so promising and not proven.

Code can run a test: `POST /api/tests`, then `GET /api/tests/<id>` (the project page shows the command).

Questions, headlines and prices: a study belongs to a project and is shown at `/s/<id>` (`study.html`, `study.js`). Prices were checked on real groceries: the picked price earned 91% of the best possible on 8 unseen products (worst 62%). Headlines learn from `known_headlines.json` (Upworthy Research Archive, CC BY 4.0, credited on the page): right 90.5% on 300 unseen tests with one clear winner. Questions: the likely range held the real number 88% of the time on unseen studies. Say these limits where the result is shown.

Who may ask the crowd: without `ANTHROPIC_API_KEY` it runs on the owner's own Claude plan, so `spender()` in `app.py` lets only the first account ask. With a key everyone may, up to `PRETEST_LIMIT_PERSON` and `PRETEST_LIMIT_TOTAL` dollars a month. All accuracy numbers were measured through the CLI; run `benchmark_share.py practice` again after switching to the key.

Looks: every colour, corner and text size in the CSS goes through the variables at the top of `app.css`, because people can change them (`data-theme`, `data-accent`, `data-size` ... on `<html>`). Use `var(--sheet)`, `var(--ink)`, `calc(14px*var(--z))`, `calc(8px*var(--r))`, never a fixed white or black. Places (`[data-place]`) stay light in the dark. Inline scripts need `nonce="{{ nonce() }}"`.

Speed: lists come from `remembered` in `app.py`, which keeps what a test said until one of its files, its people or its project changes; do not change what it returns. Pages are fetched while you point at a link (`#ahead` in `base.html`; fetching beat preparing the whole page, about 100 ms against 80 to 270). Anything that posts must go through `post` in `app.js`, because it drops pages fetched before the change. `static/moves.js` runs before the first picture: it paints the places and opens a clicked card into the room of the next page.
