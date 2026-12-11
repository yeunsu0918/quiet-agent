PY ?= .venv/bin/python
PIP ?= .venv/bin/pip

.PHONY: setup demo eval trace ablation personalization test verify clean

setup:
	python3 -m venv .venv || true
	$(PIP) install -q --upgrade pip
	$(PIP) install -q -e ".[dev]"

demo:
	$(PY) -m quiet_agent.cli demo --all

eval:
	$(PY) -m quiet_agent.cli eval

trace:
	$(PY) -m quiet_agent.cli trace

ablation:
	$(PY) -m quiet_agent.cli ablation

personalization:
	$(PY) -m quiet_agent.cli personalization

test:
	$(PY) -m pytest -q

verify:
	$(PY) -m quiet_agent.cli demo --all
	$(PY) -m quiet_agent.cli eval
	$(PY) -m quiet_agent.cli ablation
	$(PY) -m quiet_agent.cli personalization
	$(PY) -m pytest -q
	@echo "ALL CHECKS PASSED"

clean:
	rm -rf state/*.db state/*.json traces/*.jsonl traces/*.html scenarios/*.json outbox/*.json artifacts/*.md
	mkdir -p state traces scenarios outbox artifacts
