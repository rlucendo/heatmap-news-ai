PYTHON ?= python3

.PHONY: install test validate lint format site serve share

# install: install the pipeline in editable mode with the dev tools
install:
	$(PYTHON) -m pip install -e ".[dev]"

# test: validate the data and run the tests
test: validate
	$(PYTHON) -m pytest

# validate: check data/ against the JSON Schemas and the rubric
validate:
	$(PYTHON) -m pipeline.validate

# lint: check style and formatting without changing files
lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

# format: fix style and formatting
format:
	$(PYTHON) -m ruff check --fix .
	$(PYTHON) -m ruff format .

# site: build the publishable site (site/ + data/) into _site/
site:
	$(PYTHON) -m pipeline.build_site

# serve: build the site and serve it at http://127.0.0.1:8000/
serve:
	$(PYTHON) -m pipeline.build_site --serve

# share: build the site and draw the image of shared links, _site/share.png
share: site
	$(PYTHON) -m pipeline.share_image
