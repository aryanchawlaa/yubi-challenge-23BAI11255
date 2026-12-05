# One command: `make run` builds the image and runs tests + the end-to-end
# pipeline on generated evaluation data; results are copied to ./out.
IMAGE     ?= voiceguard:latest
CONTAINER ?= voiceguard-run
BUILD_FLAGS ?=
INPUT     ?= samples/scenarios/calls.jsonl

.PHONY: run run-clean audit bench-batch test local

run:
	docker build $(BUILD_FLAGS) -t $(IMAGE) .
	-docker rm -f $(CONTAINER)
	docker run --name $(CONTAINER) $(IMAGE)
	docker cp $(CONTAINER):/app/out/. ./out
	docker rm $(CONTAINER)

# Same, from a cold cache (what the 3-minute budget is measured against).
run-clean: BUILD_FLAGS = --no-cache --pull
run-clean: run

# Audit your own JSONL (one call per line): make audit INPUT=path/to/calls.jsonl
audit:
	docker build -t $(IMAGE) .
	docker run --rm -i $(IMAGE) python -m voiceguard audit --input - < $(INPUT)

# Time and peak memory for auditing 100,000 calls in one batch (not part of `make run`).
bench-batch:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE) python -m voiceguard.batchbench 100000

# Without Docker (needs Python 3.12 and requirements.lock installed).
test:
	PYTHONPATH=src python -m pytest

local:
	PYTHONPATH=src python -m voiceguard pipeline --out out
