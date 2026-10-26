.PHONY: test format static compile verify check run db-status db-upgrade db-backup db-restore-test

test:
	PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider

format:
	python scripts/check_format.py

static:
	python scripts/static_check.py

compile:
	python scripts/run_verification.py --steps compile

verify:
	python scripts/run_verification.py

check: verify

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
