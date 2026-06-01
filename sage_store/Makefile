# Sage Store Makefile

PYTHON = python3
PORT = 54322
STORAGE = artifacts

.PHONY: run clean test

run:
	$(PYTHON) -m sage_store.main --port $(PORT) --storage $(STORAGE)

clean:
	rm -rf __pycache__ sage_store/__pycache__
	rm -rf $(STORAGE)

test-upload:
	echo "Test Artifact Content" > test_artifact.txt
	curl -X POST -F "file=@test_artifact.txt" -F "sub_dir=test_project" http://localhost:$(PORT)/artifacts/upload
	rm test_artifact.txt

test-list:
	curl http://localhost:$(PORT)/artifacts/list
