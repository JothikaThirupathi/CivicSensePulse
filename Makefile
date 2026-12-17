.PHONY: rebuild load test dashboard report

rebuild:
	python -m src.pipeline rebuild

test:
	python -m pytest -v

dashboard:
	streamlit run app/dashboard.py

report:
	python -m src.pipeline report
