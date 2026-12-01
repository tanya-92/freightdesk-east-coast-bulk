PYTHON ?= .venv/Scripts/python.exe
PIP ?= .venv/Scripts/pip.exe

setup:
	$(PIP) install -r requirements.txt
	$(PYTHON) manage.py migrate
	$(PYTHON) manage.py loaddata vessels ports routes assumptions
	$(PYTHON) manage.py import_dataset --path data/freight_project_dataset.csv
	$(PYTHON) manage.py collectstatic --noinput
	$(PYTHON) manage.py backtest
	$(PYTHON) manage.py train

run:
	$(PYTHON) manage.py runserver

backtest:
	$(PYTHON) manage.py backtest

train:
	$(PYTHON) manage.py train

test:
	$(PYTHON) -m pytest -v

check:
	$(PYTHON) manage.py check --deploy
