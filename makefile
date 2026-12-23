ENGINE ?= $(shell command -v docker >/dev/null 2>&1 && echo docker || (command -v podman >/dev/null 2>&1 && echo podman) || echo docker)

ifeq ($(ENGINE),podman)
	CONTAINER_SOCKET ?= /run/user/$(shell id -u)/podman/podman.sock
else
	CONTAINER_SOCKET ?= /var/run/docker.sock
endif

COMPOSE_CLI ?= $(shell if $(ENGINE) compose version >/dev/null 2>&1; then echo "$(ENGINE) compose"; elif command -v $(ENGINE)-compose >/dev/null 2>&1; then echo "$(ENGINE)-compose"; fi)
CONTAINER_CLI ?= $(if $(filter $(ENGINE),docker podman),$(ENGINE),docker)
COMPOSE := CONTAINER_SOCKET=$(CONTAINER_SOCKET) CONTAINER_ENGINE=$(ENGINE) CONTAINER_CLI=$(CONTAINER_CLI) $(COMPOSE_CLI)
BASE_IMAGE := localhost/stackbox-module-base:latest

.PHONY: help socket base up down restart logs clean

help:
	@echo "stackBox targets (detected engine: $(ENGINE)):"
	@echo "  make socket   - Enable the container engine socket when supported"
	@echo "  make base     - Build the shared Python module base image"
	@echo "  make up       - Build and start stackBox in detached mode"
	@echo "  make down     - Stop and remove stackBox core containers"
	@echo "  make restart  - Restart stackBox services"
	@echo "  make logs     - Follow controller and edge-proxy logs"
	@echo "  make clean    - Stop stack, purge dynamic module containers/images, and reset state"

socket:
ifeq ($(ENGINE),podman)
	systemctl --user enable --now podman.socket
else
	@echo "Using container engine socket at $(CONTAINER_SOCKET)"
endif

base:
	$(ENGINE) build -f modules/base/Containerfile -t $(BASE_IMAGE) modules/base

up: socket base
	$(COMPOSE) up -d --build --force-recreate
	@printf '%s\n' "$(ENGINE)" > .stackbox-engine
	@echo "stackBox running at http://localhost:8080/"

down:
	$(COMPOSE) down

restart: down up

logs:
	$(COMPOSE) logs -f

clean:
	-$(COMPOSE) down --remove-orphans
	-for name in $$($(ENGINE) ps -a --filter "network=stackbox-net" --format "{{.Names}}"); do \
		$(ENGINE) rm -f "$$name"; \
	done
	-for img in $$($(ENGINE) images --format "{{.Repository}}:{{.Tag}}" | grep "^localhost/stackbox-"); do \
		$(ENGINE) rmi -f "$$img"; \
	done
	rm -f .stackbox-engine controller/state/*.json controller/state/*.tmp proxy/*.tmp
