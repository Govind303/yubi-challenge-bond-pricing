# Runtime needs only the Python 3.12 standard library, so `make run` needs no installs.
PY ?= python3
export PYTHONPATH := $(CURDIR)/src:$(CURDIR)

.PHONY: run test bench clean

run:            ## price the sample data end to end + quick benchmark (about 10 s)
	$(PY) -m bondpricer.cli run
	$(PY) -m bondpricer.cli bench --n 5000

test:           ## needs pytest + hypothesis: pip install -r requirements.lock
	$(PY) -m pytest

bench:          ## full benchmark used in SUBMISSION.md
	$(PY) -m bondpricer.cli bench --n 20000

clean:
	rm -rf out .pytest_cache .hypothesis
