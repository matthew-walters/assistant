APP = Winston.app/Contents
PYTHON = .venv/bin/python
export UV_CACHE_DIR := $(CURDIR)/.uv-cache
export PYTHONPATH := $(CURDIR)/worker

.PHONY: build setup run test live
build: $(APP)/MacOS/Winston

$(APP)/MacOS/Winston: $(wildcard Sources/*.swift) Info.plist Makefile
	mkdir -p $(APP)/MacOS .build/ModuleCache
	cp Info.plist $(APP)/
	swiftc -swift-version 5 -module-cache-path .build/ModuleCache -target arm64-apple-macos14.0 Sources/*.swift -o $@
	codesign --force --sign - Winston.app
	codesign --verify --strict Winston.app

setup:
	test -f .venv/bin/python || uv venv --python 3.12 .venv
	uv pip install --python $(PYTHON) -r requirements.txt
	sh download.sh
	$(MAKE) build

run: build
	open Winston.app

test:
	$(PYTHON) -m unittest discover -s tests -v

live:
	$(PYTHON) tests/live.py
	$(PYTHON) tests/audio.py
	$(PYTHON) tests/project.py
