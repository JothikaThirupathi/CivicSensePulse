
.PHONY: install ingest test verify

install:
	python -m pip install -r requirements.txt

ingest:
	python -m pipeline.ingest

test:
	python -m pytest -v

verify:
	python -c "import duckdb; c=duckdb.connect('data/clean/civicpulse.duckdb', read_only=True); print(c.execute('SELECT status, rows_read, rows_loaded, rows_set_aside FROM ingestion_runs ORDER BY started_at DESC LIMIT 1').fetchall()); c.close()"
