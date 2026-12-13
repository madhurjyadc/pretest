# Pretest

Synthetic-user testing via Semantic Similarity Rating (arXiv 2510.08338). $0 budget: Gemini free tier only.

- Run the UI: `.venv/bin/python app.py` → http://127.0.0.1:5050
- Check after every edit: `./check.sh` (ruff + pytest)
- Re-run a project from the CLI: `.venv/bin/python run_experiment.py projects/<name>`

Walls between files (keep them):
- `ssr.py` is pure math. No API or file I/O. Every change gets a test in `test_ssr.py`.
- `llm.py` is the only file that calls Gemini.
- `project.py` owns the `projects/<name>/` folder layout.
- `report.py` reads results only and never calls the API.

Prove changes on a real run and read `results.json`, not just tests.
