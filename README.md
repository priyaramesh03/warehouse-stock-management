# Warehouse & Stock Management System

A Django-based multi-entity warehouse and stock management application.

## Features

- Role-based access for Admin, Manager, and Warehouse Staff
- Selling entities, products, suppliers, customers, warehouses, and locations
- Supplier shipments, goods receipt notes, stock batches, and stock adjustments
- FIFO order allocation across warehouses
- Dispatch and invoice workflows
- SQLite for local development and PostgreSQL configuration for production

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

## PostgreSQL

Set `DB_ENGINE=postgresql` and provide `DB_NAME`, `DB_USER`, `DB_PASSWORD`,
`DB_HOST`, and `DB_PORT`.

Set `DJANGO_SECRET_KEY` to a secure random value outside development.

## Tests

```powershell
python manage.py test
```
