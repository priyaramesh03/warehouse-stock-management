# Warehouse & Stock Management System

A Django-based multi-entity warehouse and stock management application.

## Features

- Role-based access for Admin, Manager, and Warehouse Staff
- Selling entities, products, suppliers, customers, warehouses, and locations
- Supplier shipments, goods receipt notes, stock batches, and stock adjustments
- FIFO order allocation across warehouses
- Dispatch, invoice, and pending-order cancellation workflows with audit history
- SQLite for local development and PostgreSQL configuration for production

Order confirmation reserves available stock using FIFO, so `usable_quantity`
represents stock available for new orders. Dispatch confirmation records delivery
and does not deduct the reserved quantity a second time.
Only pending orders can be cancelled; the cancellation reason, user, and time are
recorded for audit.

## Requirements

- Python 3.12
- Django 5.2

## Setup

```powershell
cd warehouse_system
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

## Environment configuration

Copy `.env.example` to `.env` for local configuration. Django does not load `.env`
automatically in every deployment, so the hosting process or shell should export
the variables explicitly.

Production variables:

- `DJANGO_ENV=production`
- `DJANGO_SECRET_KEY`: a strong unique secret
- `DJANGO_ALLOWED_HOSTS`: comma-separated host names
- `DJANGO_CSRF_TRUSTED_ORIGINS`: comma-separated HTTPS origins
- `WEASYPRINT_GTK_BIN`: optional GTK runtime directory on Windows

SQLite is the default local database. Set `DB_ENGINE=postgresql` and provide
`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` for PostgreSQL.

## Stock and fulfillment policy

- A stock batch cannot be edited to change received or damaged quantity after it is
  created. Use an immutable audit adjustment or an explicit reversal instead.
- Saving or editing an existing stock adjustment does not apply it again.
- Only pending orders can receive items or be cancelled.
- Confirming an order reserves the oldest available batches using FIFO.
- Dispatch requires full delivery of every allocation in the current one-dispatch
  policy. Partial dispatch is rejected.
- Invoice totals use the unit price and tax rate captured on the order item.

## Core workflow

```text
Supplier
  -> Shipment
  -> Goods Receipt Note
  -> Stock Batch
  -> FIFO Order Allocation
  -> Full Dispatch
  -> Invoice
```

## Verification

From a clean checkout:

```powershell
python manage.py check
python manage.py migrate
python manage.py test
python manage.py check --deploy
```

PostgreSQL is the recommended database for production and concurrent allocation
testing. The provided deployment environment variables must be set before the
production server starts.

## PostgreSQL

Set `DB_ENGINE=postgresql` and provide `DB_NAME`, `DB_USER`, `DB_PASSWORD`,
`DB_HOST`, and `DB_PORT`.

Set `DJANGO_SECRET_KEY` to a secure random value outside development.
Set `DJANGO_ALLOWED_HOSTS` to a comma-separated list of production domains.
Set `DJANGO_CSRF_TRUSTED_ORIGINS` to the full HTTPS origins, for example
`https://warehouse.example.com`.

## Tests

```powershell
python manage.py test
```
