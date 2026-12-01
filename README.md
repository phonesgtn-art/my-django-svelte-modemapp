# Modem store

Web application for the Divisional Engineer's office to track DSL modems from receipt to issue, return and repair, with monthly and yearly stock statements.

- **Backend:** Django, Django REST Framework, MySQL
- **Frontend:** Svelte 5, Vite, Tailwind CSS 3
- **Deployment:** PythonAnywhere, with GitHub Actions

```
backend/    Django project (config/, apps/accounts, customers, inventory, issuing, statements, core)
frontend/   Svelte app
docs/       Deployment guide, accounting notes, roadmap
scripts/    Server-side deploy and backup scripts
```

## Features

- Modem inventory with statuses: in stock, issued, faulty, under repair, retired. Purchase cost, supplier and GRN number are recorded on receipt.
- The issue form lists only modems in stock. Modems under repair are never offered.
- New installations, replacements and plain returns, each linked to the customer and DSL line.
- Replacement workflow: the faulty modem is returned and linked to its replacement. Both keep their history.
- **NTC Service Advice Note:** every issue prints the supplied NTC form, filled in from the records.
- **Signed customer receipt:** attach the scanned receipt, signed and stamped by the customer. Issues show Attached or Pending.
- Append-only stock log of every receipt, issue, return and status change, with user and time.
- Unique serial numbers and phone numbers, with clear validation messages.
- Stock levels with low-stock flags, and activity reports by month and customer.
- **Monthly and yearly stock statements** by fiscal year: roll-forward, valuation, ageing, write-offs and impairment review. Approved statements are locked.
- Search and filters by serial, phone, customer, office, status and date range. Sortable tables and filter chips.
- Global search in the top bar (press `/`).
- CSV export of stock, stock log and issues. CSV import of stock.
- Roles: administrator, store keeper, engineer, accounts officer, read-only auditor.

## Roles

Every signed-in user can read all data except the user list.

| Role | Can also do |
|---|---|
| Administrator | Everything, including user management and approving statements |
| Store keeper | Receive and import modems, change status, issue, replace, return, attach receipts |
| Engineer | Manage offices, customers and DSL services; change modem status |
| Accounts officer | Prepare statements; set unit costs on stock that has none |
| Auditor | Read only |

## Local setup

Requirements: Python 3.10+, MySQL 8, Node 20+. `mysqlclient` needs the MySQL client headers (`libmysqlclient-dev` on Debian or Ubuntu).

```bash
# Database
mysql -u root -p -e "CREATE DATABASE modem_store CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements/dev.txt
cp .env.example .env          # then edit the values
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver

# Frontend (second terminal)
cd frontend
npm install
npm run dev                   # http://localhost:5173, proxies /api to port 8000
```

To serve the built app from Django instead, run `npm run build` in `frontend/` and open `http://localhost:8000/`.

## Running tests and lint

Tests need MySQL, and the database user must be allowed to create `test_modem_store`.

```bash
cd backend
python manage.py test
ruff check .
python manage.py makemigrations --check --dry-run
```

## Settings

- `config.settings.dev`: debug on, localhost only. Default for `manage.py`.
- `config.settings.prod`: debug off, HTTPS cookies and redirect, persistent database connections. Default for WSGI.
- Secrets come from environment variables or `backend/.env`. Never commit `.env`.

| Variable | Purpose | Default |
|---|---|---|
| `DJANGO_SECRET_KEY` | Secret key | required |
| `DJANGO_ALLOWED_HOSTS` | Host names (production) | required in production |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | MySQL connection | |
| `TIME_ZONE` | Time zone | `Asia/Karachi` |
| `LOW_STOCK_THRESHOLD` | Low-stock level per model | `10` |
| `ORG_NAME`, `ORG_UNIT`, `ORG_ADDRESS`, `ORG_CONTACT` | Advice note letterhead | NTC values |
| `CURRENCY` | Currency on statements | `PKR` |
| `FISCAL_YEAR_START_MONTH` | 7 for July to June, 1 for calendar year | `7` |
| `ALLOW_SELF_APPROVAL` | Let a preparer approve their own statement | `false` |
| `MEDIA_ROOT` | Folder for signed receipts | `backend/media` |

## Documentation

- [docs/PYTHONANYWHERE.md](docs/PYTHONANYWHERE.md): step-by-step deployment, optimization, backups, troubleshooting.
- [docs/ACCOUNTING_STATEMENTS.md](docs/ACCOUNTING_STATEMENTS.md): statements, workflow, valuation basis, points to confirm with your finance office.
- [docs/ROADMAP.md](docs/ROADMAP.md): suggested next improvements.

Pushes to `main` run `.github/workflows/ci-cd.yml`: lint, migration check and tests on MySQL, frontend build, then deploy.

## NTC Service Advice Note

Click **Advice note** on the Issued modems page, or **Print advice note** right after issuing. It opens as one A4 page.

| Form field | Filled from |
|---|---|
| Advice Note# | `NTC-` plus the issue number |
| Date | Issue date |
| Request Type | New or Replacement, from the issue. Package change, shifting, disconnection and port change stay unticked. |
| Service Type, Bandwidth | DSL service type and bandwidth |
| Name, Designation, BPS | Customer contact person (or customer name), designation and BPS |
| Telephone No | The line's phone numbers |
| Department | Customer section and office |
| Address | Customer address, or the office address |
| Equipment, Modem Serial No. | Modem model and serial number |
| Remarks | "Replaces faulty modem ..." for replacements, plus the issue notes |
| Accessories | Ticked in the issue wizard |
| Dept. code, MSAG/Location, Slot/Port, Package, File No, Activation Date | Office code and DSL service fields |

Left blank for handwriting: subscriber signature and stamp, technician P# and signature, billing person, ADE (DNW) and ADE / ES (P).

## Signed receipts

- Files are PDF, JPG or PNG, up to 5 MB. The server checks the extension and file header.
- Files are stored under `backend/media/`. They are not public: the API serves them only to signed-in users.
- Store keepers and administrators attach receipts. Everyone signed in can view them.
- Once attached, only an administrator can replace a receipt. The uploader and time are recorded.
- Back up the media folder together with the database.

## Statements

Open **Statements** in the sidebar. See [docs/ACCOUNTING_STATEMENTS.md](docs/ACCOUNTING_STATEMENTS.md) for the workflow. In short: an accounts officer prepares a draft, a different administrator approves it after the period ends, and the approved statement is locked.

## Branding

- Frontend: edit `frontend/src/config.js`.
- Advice note letterhead: set the `ORG_*` variables in `backend/.env`.

## API

All endpoints are under `/api/` and need `Authorization: Token <token>`. Get a token from `POST /api/auth/login/`.

| Endpoint | Purpose |
|---|---|
| `modems/`, `modems/available/` | List modems; list modems that can be issued |
| `modems/{id}/history/`, `change-status/` | Full history; change status |
| `modems/import/`, `modems/export/` | CSV import and export |
| `movements/`, `movements/export/` | Stock log (read only) |
| `issues/`, `issues/replace/`, `issues/{id}/return/` | Issue, replace, return |
| `issues/{id}/delivery-note/`, `issues/{id}/receipt/` | Printable advice note; signed receipt |
| `offices/`, `customers/`, `dsl-services/` | Customer records |
| `stock/summary/`, `reports/activity/`, `search/?q=` | Stock levels; activity report; global search |
| `statements/`, `statements/generate/`, `statements/{id}/approve/`, `statements/{id}/export/` | Stock statements |
| `statements/uncosted/`, `statements/set-cost/` | Units without cost; set cost |
| `users/`, `auth/login/`, `auth/logout/`, `auth/me/` | Users and sign-in |

List endpoints accept `ordering` (for example `-issued_at`) and are paginated (`page`, `page_size` up to 200). Filters are query parameters, for example `/api/issues/?phone=0421&office=Revenue&date_from=2026-01-01`.

## CSV import format

Columns `serial_number` and `model_name` are required. `received_at` (YYYY-MM-DD), `unit_cost`, `supplier`, `grn_no` and `notes` are optional.
The import is all-or-nothing: if any row is invalid, nothing is imported and the rows with errors are listed.

## Assumptions

- A **customer** is a subscriber (section or person) that belongs to an office. A customer can have several DSL services.
- A **DSL service** has zero or more phone numbers, because most lines but not all carry voice. Each number is unique across all services.
- Only one modem can be installed on a DSL line at a time.
- Serial numbers are 4 to 64 characters, stored upper case.
- Phone numbers are stored without spaces, dashes or brackets: 6 to 15 digits, optional leading `+`.
- A modem leaves the issued status only through a recorded return or replacement. Retired modems cannot be reactivated.
- Stock history is exported but not imported, because the log is append-only.
- Low stock uses one threshold for all models.
- Authentication uses DRF tokens kept in the browser's local storage. Logging out deletes the token.
- Users are deactivated, not deleted, so the log keeps their names.
- Modem serial numbers cannot be edited after receipt. Retire a wrongly entered modem and receive it again.
- Each issue, including each replacement, needs its own signed receipt.
- The advice note header spelling ("TELECOMUNICATION") is copied from the supplied form. Change `ORG_NAME` to correct it.
- Migrations were written by hand. CI runs `makemigrations --check`. If it reports changes, run `makemigrations` and commit.
- CI runs `npm install` when there is no `package-lock.json`. Commit the lock file after the first install.
- This build has not been run end to end. Run the tests and the frontend build before going live.
