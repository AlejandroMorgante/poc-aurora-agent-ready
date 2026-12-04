.PHONY: deploy destroy demo verify emulator
deploy:
	terraform -chdir=infra init
	terraform -chdir=infra apply
destroy:
	terraform -chdir=infra destroy
demo:
	python3 scripts/demo.py
verify:
	python3 scripts/demo.py verify
emulator:
ifdef EMULATOR_CONFIG_DIR
	python3 scripts/emulator.py
else
	sh emulator/run.sh
endif

.PHONY: lint plan
plan:
	terraform -chdir=infra init
	terraform -chdir=infra plan
lint:
	terraform fmt -check -recursive infra
	terraform -chdir=infra init -backend=false
	terraform -chdir=infra validate
	tflint --chdir=infra --init
	tflint --chdir=infra
	trivy config --severity HIGH,CRITICAL --exit-code 1 infra
	ruff check --target-version py311 scripts tests
	python3 -m unittest discover -s tests
