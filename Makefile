# local.mk is not in git; it sets REMOTE = user@container-server
-include local.mk
REMOTE ?= set-REMOTE-in-local.mk
REMOTE_DIR ?= /opt/plumbline
RUN = ssh $(REMOTE) cd $(REMOTE_DIR) '&&'

.PHONY: check lint test sync remote-up remote-test remote-logs remote-down remote-keys remote-review test-live score eval publish plan up down deploy test-rollback eval-retrieval

check: lint test  ## Everything that runs without Docker

lint:
	uv run ruff check
	uv run ruff format --check

test:
	uv run pytest

test-live:  ## Prompt-injection test with the real model; costs a few cents
	uv run pytest -m live tests/live

sync:  ## Copy the code to the container server (its .env is never touched)
	rsync -a --delete --exclude-from=.dockerignore --exclude=.env --exclude=.aws-dev ./ $(REMOTE):$(REMOTE_DIR)/

remote-up: sync
	$(RUN) docker compose up -d --build --wait

remote-test: sync
	$(RUN) docker compose --profile test run --rm --build test

remote-logs:
	$(RUN) docker compose logs --tail=100

remote-down:  ## Stops the containers and keeps the database
	$(RUN) docker compose down

remote-keys:  ## Send the Claude key and one-hour embedding credentials
	REMOTE=$(REMOTE) REMOTE_DIR=$(REMOTE_DIR) scripts/remote-keys.sh
	$(RUN) docker compose up -d --wait  # restarts only what has new settings

remote-review: remote-keys  ## make remote-review REPO=owner/name
	$(RUN) docker compose exec -T worker plumbline review $(REPO)

JOB = ssh $(REMOTE) cd $(REMOTE_DIR) '&&' docker compose exec -T worker python -m plumbline.evaluation.run

plan:  ## Show what `make up` would change on AWS
	scripts/infra.sh plan

up:  ## Create the AWS environment; costs money
	scripts/infra.sh up

down:  ## Remove the site after a last backup; reports and backups stay
	scripts/infra.sh down

test-rollback:  ## Prove on the live server that broken versions are undone; restarts the site twice
	scripts/infra.sh test-rollback

deploy:  ## Deploy this commit from GitHub Actions; refuses unless every check passed
	scripts/checks-passed.sh
	gh workflow run Deploy --repo juliowriter/plumbline-dev --ref main

publish:  ## Copy main to the public repository; refuses unless every check passed
	scripts/publish.sh

score:  ## Score the golden set by hand; it saves after every answer
	@uv run python -m plumbline.evaluation.sheet

eval: remote-keys  ## make eval GROUP=tuning|held_out|all; spends about $$0.17 per repository
	uv run python -m plumbline.evaluation.report reviews $(or $(GROUP),tuning) -- $(JOB)

eval-retrieval: remote-keys  ## How often the search finds the right file; ENGINE=azure for Azure
	uv run python -m plumbline.evaluation.report retrieval $(or $(ENGINE),pgvector) -- $(JOB)
