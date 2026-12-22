PYTHON ?= python3

.PHONY: install lock test validate lint format site serve share

# install: install the libraries of the pipeline and the dev tools, in their locked versions
install:
	$(PYTHON) -m pip install --require-hashes -r requirements/dev.txt

# lock: after changing a requirements/*.in file, write the .txt files again (needs pip-tools)
lock:
	cd requirements && for name in run preview dev; do \
		pip-compile --quiet --generate-hashes --strip-extras --output-file=$$name.txt $$name.in || exit 1; \
	done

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
