dev:
	docker compose -f 'docker-compose.yml' up -d --build
openclaude:
	openclaude --provider-env-file .env

.PHONY: smoke-search-prepare smoke-search
smoke-search-prepare:
	./tests/smoke-search/run.sh prepare
smoke-search:
	./tests/smoke-search/run.sh run
