# local.mk is not in git; it sets REMOTE = user@container-server
-include local.mk
REMOTE ?= set-REMOTE-in-local.mk
REMOTE_DIR ?= /opt/plumbline
RUN = ssh $(REMOTE) cd $(REMOTE_DIR) '&&'

.PHONY: check lint test sync remote-up remote-test remote-logs remote-down

check: lint test  ## Everything that runs without Docker

lint:
	uv run ruff check
	uv run ruff format --check

test:
	uv run pytest

sync:  ## Copy the code to the container server (its .env is never touched)
	rsync -a --delete --exclude-from=.dockerignore --exclude=.env ./ $(REMOTE):$(REMOTE_DIR)/

remote-up: sync
	$(RUN) docker compose up -d --build --wait

remote-test: sync
	$(RUN) docker compose --profile test run --rm --build test

remote-logs:
	$(RUN) docker compose logs --tail=100

remote-down:  ## Stops the containers and keeps the database
	$(RUN) docker compose down
