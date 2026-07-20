.PHONY: test format static compile check run db-status db-upgrade db-backup db-restore-test

test:
	python -m pytest -q

format:
	python scripts/check_format.py

static:
	python scripts/static_check.py

compile:
	python -m compileall -q src tests scripts

check: test format static compile

run:
	python scripts/run_dev.py

db-status:
	python scripts/db_manage.py status

db-upgrade:
	python scripts/db_manage.py upgrade

db-backup:
	python scripts/db_manage.py backup

db-restore-test:
	python scripts/db_manage.py restore-test
