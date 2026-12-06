# MUTHU AI - Your Intelligence. Your USB. No Internet.
Phases 1-6 complete (env check, OCR, <<< >>> detection, local AI engine, action planning, safety + executor). Run: `python app.py --check`
Tests: `python -m unittest discover -s tests -t .`
Try the executor without any AI model: `python app.py --run-plan plan.json` (see docs/ARCHITECTURE.md). Files land in workspace/.
With a model: `python app.py --run "create a file hello.txt with Hello"`.
See docs/ARCHITECTURE.md.
