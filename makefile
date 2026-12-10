dev:
	docker compose -f 'docker-compose.yml' up -d --build
openclaude:
	openclaude --provider-env-file .env

.PHONY: smoke-search-prepare smoke-search bench-search-prepare bench-search bench-search-metrics
smoke-search-prepare:
	./tests/smoke-search/run.sh prepare
smoke-search:
	./tests/smoke-search/run.sh run
bench-search-prepare:
	./tests/bench-search/run.sh prepare
bench-search:
	./tests/bench-search/run.sh run
bench-search-metrics:
	cd tests/bench-search && python3 -m unittest test_metrics
