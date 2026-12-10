PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)

.PHONY: install demo test verify eval ui api

install:
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.2" "torchvision>=0.17"
	.venv/bin/pip install -r requirements.txt

demo:
	$(PYTHON) -m vericlaim demo

test:
	$(PYTHON) -m pytest -v

verify:
	$(PYTHON) scripts/verify_all.py

eval:
	$(PYTHON) -m vericlaim eval
	$(PYTHON) scripts/plot_fraud_histogram.py

ui:
	$(PYTHON) -m uvicorn api.main:app --host 0.0.0.0 --port 8000

streamlit:
	$(PYTHON) -m streamlit run ui/app.py

api:
	$(PYTHON) -m uvicorn api.main:app --reload --port 8000

.PHONY: extraction
extraction:
	$(PYTHON) -m scripts.eval_extraction
