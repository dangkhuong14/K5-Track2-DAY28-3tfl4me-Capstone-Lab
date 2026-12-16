PROFILES ?= core,data,agents,observability
export PROFILES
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
test seed datacheck scan demo chaos:
	bash scripts/pending.sh $@
