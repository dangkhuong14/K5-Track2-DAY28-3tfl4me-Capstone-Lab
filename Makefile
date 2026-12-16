PROFILES ?= core,data,agents,observability
export PROFILES
SEED ?= 42
export SEED
CP ?=
.PHONY: models up test verify stop status init-env preflight seed datacheck logs clean scan demo chaos
init-env:
	bash scripts/init-env.sh
preflight:
	bash scripts/preflight.sh
verify:
	@if [ -n "$(CP)" ]; then bash scripts/verify/cp$(CP).sh; else \
	    for script in $$(printf "%s\n" scripts/verify/cp*.sh | LC_ALL=C sort); do \
	        bash "$$script" || exit $$?; \
	    done; \
	fi
up stop status logs clean:
	bash scripts/$@.sh
models:
	bash scripts/models.sh
seed datacheck:
	bash scripts/$@.sh
test:
	ACCEPTANCE_EVIDENCE=1 python3 -u -X utf8 tests/run_acceptance.py
scan:
	bash scripts/scan-secrets.sh
demo:
	bash scripts/demo.sh
chaos:
	bash scripts/chaos.sh
unit:
	docker compose run --rm --no-deps mcp-data python -m unittest discover -s tests -v
