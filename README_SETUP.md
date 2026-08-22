# SSBikez ERP — Setup Guide

## Before you start

Use **Python 3.11 or 3.12**. Not 3.14 — some dependencies have no wheels for it yet.

The app runs on SQLite locally, so there is nothing to install for the database.

## Mac / Linux

```bash
git clone https://github.com/Satyawiwijj/ssbikez-erp.git
cd ssbikez-erp
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

export DEBUG=True                 # see the note below — without this it will not start

python manage.py migrate
python manage.py create_default_superuser
python manage.py runserver
```

## Windows (PowerShell)

```powershell
git clone https://github.com/Satyawiwijj/ssbikez-erp.git
cd ssbikez-erp
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:DEBUG = "True"               # see the note below — without this it will not start

python manage.py migrate
python manage.py create_default_superuser
python manage.py runserver
```

Then open **http://127.0.0.1:8000**

## Why DEBUG=True is required locally

`DEBUG` defaults to `False`, and the app deliberately refuses to start in that mode
without a real `DJANGO_SECRET_KEY` and a production `ALLOWED_HOSTS`. That guard exists
so a misconfigured production deploy fails loudly instead of running with a default key.

Setting `DEBUG=True` is the local-development path and needs no secret key. If you skip
it, the very first command stops with:

```
RuntimeError: DJANGO_SECRET_KEY environment variable must be set in production.
```

That is the guard doing its job, not a broken install.

## Logging in

`create_default_superuser` makes a user called **admin**. It uses the password in
`DJANGO_SUPERUSER_PASSWORD` if that variable is set, and otherwise generates a random
one and prints it to the console — copy it from there. Change it after first login.

Login sends a one-time code by email. With no mail server configured, Django prints the
email to the console instead, so **read the OTP from the terminal** where `runserver`
is running.

To skip the OTP entirely while testing, use `python manage.py createsuperuser` and log
in through `/admin/` instead.

## Finding your way around

Once logged in, open **`/doctype-index/`**.

It lists all 94 documents from the client's review — in their own wording and grouping —
each linking straight to its screen. It is the fastest way to walk the whole system
without learning our menu structure first. Availability on that page is checked as the
page loads, so it always reflects what actually works.

## Sample data

The database starts empty. To exercise a full flow you will need a customer, a bike
model and some vehicle stock — create them under **Customers** and **Vehicle Stock**,
or from **Masters**, before raising a sales order.

## Running the tests

```bash
export DEBUG=True
python manage.py test
```

1,036 checks, including 32 that drive a real browser. The browser ones need Chromium:

```bash
pip install -r requirements-e2e.txt
python -m playwright install chromium
```

Without Chromium installed those 32 fail; the rest still run.
