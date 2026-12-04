load_aws_env = set -e; if [ -f ./.env ]; then set -a; . ./.env; set +a; fi;

.PHONY: deploy destroy demo verify emulator
deploy:
	@$(load_aws_env) python3 scripts/preflight.py
	@$(load_aws_env) terraform -chdir=infra init
	@echo "+ terraform -chdir=infra apply"
	@$(load_aws_env) terraform -chdir=infra apply
destroy:
	@echo "+ terraform -chdir=infra destroy"
	@$(load_aws_env) terraform -chdir=infra destroy
demo:
	@$(load_aws_env) python3 scripts/demo.py
verify:
	@$(load_aws_env) python3 scripts/demo.py verify
emulator:
ifdef EMULATOR_CONFIG_DIR
	python3 scripts/emulator.py
else
	sh emulator/run.sh
endif

.PHONY: lint plan
plan:
	@$(load_aws_env) terraform -chdir=infra init
	@$(load_aws_env) terraform -chdir=infra plan
lint:
	terraform fmt -check -recursive infra
	terraform -chdir=infra init -backend=false
	terraform -chdir=infra validate
	tflint --chdir=infra --init
	tflint --chdir=infra
	trivy config --severity HIGH,CRITICAL --exit-code 1 infra
	ruff check --target-version py311 scripts tests
	python3 -m unittest discover -s tests
