.PHONY: dev api web test lint reset-db migrate install

VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
ALEMBIC := $(VENV)/bin/alembic

install:
	python3 -m venv $(VENV)
	$(PIP) install -r requirements.txt
	cd web && npm install

api:
	PYTHONPATH=$(CURDIR) $(VENV)/bin/uvicorn backend.app.main:app --reload --port 8000

web:
	cd web && npm run dev

dev:
	@echo "Run 'make api' and 'make web' in two terminals."

migrate:
	PYTHONPATH=$(CURDIR) $(ALEMBIC) -c backend/alembic.ini upgrade head

test:
	PYTHONPATH=$(CURDIR) $(VENV)/bin/pytest backend/tests -q

lint:
	$(VENV)/bin/python -m compileall -q backend/app && \
	cd web && npx tsc --noEmit

reset-db:
	rm -f data/jobapply.db data/jobapply.db-wal data/jobapply.db-shm
	$(MAKE) migrate
