# Every step of the pipeline. `make help` lists them.
PY    ?= python3
AS_OF ?= 2026-12-10

.PHONY: help all offline fetch catalog normalize import references lean check analyze report export crosscheck reviews fixtures test clean

help:
	@echo "make all         fetch from DRE, then run the whole pipeline (network: DRE, about 1 request/second)"
	@echo "make offline     the same from datasets/snapshots/$(AS_OF), without network"
	@echo "make test        unit and end-to-end tests on the fixture (no network; builds Lean if lake is installed)"
	@echo "make check       lake build + source guard + axiom audit of the generated Lean"
	@echo "make reviews     cross-check defect candidates against the acts as published (network), record verdicts, re-classify"
	@echo "single steps:    fetch catalog normalize import references lean check analyze report export crosscheck fixtures"
	@echo "AS_OF=YYYY-MM-DD selects the snapshot date (default $(AS_OF))"

all: fetch normalize pipeline
offline: import pipeline
.PHONY: pipeline
pipeline: references lean check analyze report

fetch:
	$(PY) -m ptlaw fetch --as-of $(AS_OF)
catalog:
	$(PY) -m ptlaw catalog
normalize:
	$(PY) -m ptlaw normalize --as-of $(AS_OF)
import:
	$(PY) -m ptlaw import --as-of $(AS_OF)
export:
	$(PY) -m ptlaw export --as-of $(AS_OF)
references:
	$(PY) -m ptlaw references
lean:
	$(PY) -m ptlaw lean
check:
	$(PY) scripts/check_lean.py
analyze:
	$(PY) -m ptlaw analyze
report:
	$(PY) -m ptlaw report
crosscheck:
	$(PY) -m ptlaw crosscheck
# The verdicts in scripts/make_reviews.py belong to snapshot 2026-12-10.
reviews: crosscheck
	$(PY) scripts/make_reviews.py
	$(PY) -m ptlaw analyze
	$(PY) -m ptlaw report
fixtures:
	$(PY) scripts/make_fixtures.py
test:
	$(PY) -m unittest discover -s tests -t .
clean:
	rm -rf build .lake
