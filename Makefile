.PHONY: demo test dbt quality clean
demo:            ## generate, load, build, gate, report
	python run_demo.py 20000
test:
	pytest tests/ -q
dbt:
	cd dbt && DBT_PROFILES_DIR=. dbt build
quality:
	python -m src.quality
clean:
	rm -rf data/*.duckdb data/*.jsonl dbt/target dbt/logs
