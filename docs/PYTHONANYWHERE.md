# PythonAnywhere deployment guide

This guide takes the project from a GitHub repository to a running site at `https://USER.pythonanywhere.com`.
Replace `USER` with your PythonAnywhere username everywhere. EU accounts use `eu.pythonanywhere.com` and
`ssh.eu.pythonanywhere.com`, and their MySQL host is `USER.mysql.eu.pythonanywhere-services.com`.

## Choose a plan

| Need | Free plan | Paid plan |
|---|---|---|
| Web app on `USER.pythonanywhere.com` | Yes. Click "Run until 3 months from today" on the Web tab every few months. | Yes |
| MySQL database | One small database | More and larger databases |
| SSH, so GitHub Actions can deploy | No. Use the manual route in Part C. | Yes |
| Several web workers | One | Set under "Processes" on the Web tab |
| Scheduled tasks for backups | One daily task | More |

For a real office, use a paid plan. It gives you SSH deploys, more CPU time and several workers.

## Part A. One-time setup

### 1. Put the code on GitHub

1. Create a private repository and push the project to the `main` branch.
2. Check that `backend/.env` is not committed. `.gitignore` already excludes it.

### 2. Create the MySQL database

1. Open the **Databases** tab.
2. Set a MySQL password and keep it safe.
3. In "Create a database", enter `modem_store` and click **Create**.
4. Note the two values you need later:
   - Database name: `USER$modem_store`
   - Host: `USER.mysql.pythonanywhere-services.com`

### 3. Create the project folder and virtualenv

Open a **Bash** console from the **Consoles** tab and run:

```bash
mkdir -p ~/modem-store/backend
mkvirtualenv --python=python3.12 modem-store-venv
```

If Python 3.12 is not offered, use the newest version in the list. The project needs 3.10 or later.
The virtualenv path is now `/home/USER/.virtualenvs/modem-store-venv`.

### 4. Create the environment file

Create `~/modem-store/backend/.env`. Deploys never overwrite or delete this file.

```bash
nano ~/modem-store/backend/.env
```

```ini
DJANGO_SECRET_KEY=<paste a long random string>
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_ALLOWED_HOSTS=USER.pythonanywhere.com

DB_NAME=USER$modem_store
DB_USER=USER
DB_PASSWORD=<your MySQL password>
DB_HOST=USER.mysql.pythonanywhere-services.com
DB_PORT=3306
DB_CONN_MAX_AGE=60

TIME_ZONE=Asia/Karachi
LOW_STOCK_THRESHOLD=10

CURRENCY=PKR
FISCAL_YEAR_START_MONTH=7
ALLOW_SELF_APPROVAL=false

ORG_NAME=NATIONAL TELECOMUNICATION CORPORATION
ORG_UNIT=Assistant Divisional Engineer DSL (Phones)
ORG_ADDRESS=NTC Regional H/Q building 6 Race Course Road Lahore
ORG_CONTACT=Phone No: 042-99205505 Fax No: 042-99203535
```

Generate the secret key and lock the file:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(60))"
chmod 600 ~/modem-store/backend/.env
```

Notes:
- `DB_USER` is your PythonAnywhere username. `DB_NAME` keeps the `USER$` prefix.
- Do not put quotes around values.
- If you later add a custom domain, add it to `DJANGO_ALLOWED_HOSTS`, separated by commas.

### 5. Create the web app

1. Open the **Web** tab and click **Add a new web app**.
2. Accept the domain, choose **Manual configuration**, and pick the same Python version as the virtualenv.
3. Under **Virtualenv**, enter `/home/USER/.virtualenvs/modem-store-venv`.

### 6. Edit the WSGI file

On the **Web** tab, click the WSGI configuration file link. Replace everything in it with:

```python
import sys

path = "/home/USER/modem-store/backend"
if path not in sys.path:
    sys.path.insert(0, path)

from config.wsgi import application  # noqa: E402
```

`config.wsgi` defaults to production settings, and the settings read `backend/.env`. Save the file.

### 7. Map static files

In the **Static files** section of the Web tab, add one row:

| URL | Directory |
|---|---|
| `/static/` | `/home/USER/modem-store/backend/staticfiles` |

`collectstatic` fills this folder with the built Svelte app and the Django admin files.

### 8. Turn on HTTPS

On the Web tab, switch **Force HTTPS** on. The settings already redirect and use secure cookies.

## Part B. Deploy with GitHub Actions (paid plan)

### 9. Create an SSH key for deploys

On your computer:

```bash
ssh-keygen -t ed25519 -f pa_deploy -N ""
```

1. Copy the contents of `pa_deploy.pub` into `~/.ssh/authorized_keys` on PythonAnywhere. Create the folder and file if needed, then run `chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys`.
2. Keep `pa_deploy` (the private key) for the next step, then delete both files from your computer.

### 10. Add the GitHub secrets

In the repository, open **Settings > Environments** and create an environment named `production`. Then open **Settings > Secrets and variables > Actions** and add:

| Secret | Value |
|---|---|
| `PA_USERNAME` | `USER` |
| `PA_SSH_PRIVATE_KEY` | The full contents of `pa_deploy` |
| `PA_SSH_HOST` | Only for EU accounts: `ssh.eu.pythonanywhere.com` |
| `PA_PROJECT_DIR` | `/home/USER/modem-store` |
| `PA_VENV_DIR` | `/home/USER/.virtualenvs/modem-store-venv` |
| `PA_WSGI_FILE` | `/var/www/USER_pythonanywhere_com_wsgi.py` |

### 11. Run the first deploy

1. Push to `main`, or open **Actions > CI/CD > Run workflow**.
2. The workflow runs lint, the migration check and tests on MySQL, builds the frontend, uploads the code and runs `scripts/pa_deploy.sh`.
3. That script installs packages, migrates the database, collects static files, runs `check --deploy` and reloads the app.

If the first run fails at the upload step, check that the key is in `authorized_keys` and that `PA_PROJECT_DIR` exists.

## Part C. Manual deploy (free plan)

1. On your computer build the frontend: `cd frontend && npm install && npm run build`.
2. Zip the whole project, including `frontend/dist`, and upload it with the **Files** tab. Unzip it into `~/modem-store`, keeping your `backend/.env`.
3. In a Bash console run:

```bash
PROJECT_DIR=~/modem-store VENV_DIR=~/.virtualenvs/modem-store-venv \
WSGI_FILE=/var/www/USER_pythonanywhere_com_wsgi.py bash ~/modem-store/scripts/pa_deploy.sh
```

Repeat these steps for every update.

## Part D. First sign-in

### 12. Create the administrator

```bash
source ~/.virtualenvs/modem-store-venv/bin/activate
cd ~/modem-store/backend
DJANGO_SETTINGS_MODULE=config.settings.prod python manage.py createsuperuser
```

### 13. Check the site

1. Open `https://USER.pythonanywhere.com/` and sign in.
2. On the **Users** page, create the store keeper, engineer and auditor accounts.
3. Add an office, a customer and a DSL service, then receive a modem.
4. Issue the modem, print the advice note, and attach a test receipt.
5. Open `https://USER.pythonanywhere.com/api/auth/me/`. It should answer `401`, which shows the API is protected.

## Part E. Optimization

### Already built in

| Area | What the project does |
|---|---|
| Frontend | Vite builds minified bundles with hashed file names, so browsers cache them safely. |
| Static files | PythonAnywhere serves `/static/` directly, so Python is not involved. |
| Database | Indexes on serial and phone numbers, `select_related` and `prefetch_related` on lists, pagination, and report grouping done without MySQL time zone tables. |
| Connections | `CONN_MAX_AGE=60` with health checks, so stale MySQL connections are replaced. |
| Deploys | Packages reinstall only when the requirement files change. |
| Security | HTTPS redirect, secure cookies, HSTS and `check --deploy` on every deploy. |

### Settings to tune

1. **Workers (paid):** on the Web tab raise **Processes** to 2 or 3 for an office of 10 to 20 users. More workers use more CPU time.
2. **Time zone:** keep `TIME_ZONE=Asia/Karachi` so dates in reports and notes match local time.
3. **HSTS:** after a week without problems, set `HSTS_SECONDS=31536000` in `.env`.
4. **Page size:** the lists default to 25 rows. Keep it there on small plans, because it limits memory and query time.
5. **Disk:** free accounts have 512 MB. Receipts are capped at 5 MB each. Scan at 150 to 200 dpi in grey to keep them small.
6. **Reload:** after editing `.env`, click **Reload** on the Web tab.

### Daily backup

1. Open the **Tasks** tab and create a daily task, for example at 02:00:

```bash
bash /home/USER/modem-store/scripts/pa_backup.sh
```

2. The script writes `db-<time>.sql.gz` and `media-<time>.tar.gz` to `~/backups` and deletes files older than 14 days. Set `KEEP_DAYS` to change that.
3. Download a backup now and then to your own computer. A backup that only lives on the same server is not enough.
4. Test a restore once into a spare database:

```bash
gunzip -c ~/backups/db-YYYYMMDD-HHMM.sql.gz | mysql -h USER.mysql.pythonanywhere-services.com -u USER -p 'USER$test_restore'
```

## Part F. Updates, rollback and monitoring

- **Update:** push to `main`. On the free plan repeat Part C.
- **Roll back code:** revert the commit on GitHub and push. Database migrations are not undone automatically, so take a backup before any release that adds migrations.
- **Logs:** on the Web tab open the **Error log** and **Server log**. Errors from the app appear there.
- **Disk and CPU:** the **Account** tab shows disk use and, on the free plan, CPU seconds.
- **Add a user or reset a password:** use the **Users** page, or `createsuperuser` for a new administrator.
- **Python upgrades:** if PythonAnywhere retires your Python version, create a new virtualenv with `mkvirtualenv`, update the path on the Web tab and in `PA_VENV_DIR`, then redeploy.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Blank page or "The frontend is not built" at `/` | `frontend/dist` was not uploaded. Re-run the workflow, or follow Part C. |
| Page loads but looks unstyled, assets return 404 | The static files row is missing or wrong. Check step 7 and run `collectstatic` again. |
| `DisallowedHost` error | Add the host name to `DJANGO_ALLOWED_HOSTS` and reload. |
| `ImproperlyConfigured: Set the ... variable` | A value is missing from `.env`. Fix it and reload. |
| `Access denied for user` or `Unknown database` | `DB_USER` is your PythonAnywhere username and `DB_NAME` includes the `USER$` prefix. |
| `MySQL server has gone away` | Lower `DB_CONN_MAX_AGE`, for example to `30`. |
| Redirect loop after enabling HTTPS | Set `SECURE_SSL_REDIRECT=False` in `.env`, reload, and rely on the Force HTTPS toggle. |
| Login works but every API call returns 401 | The browser kept an old token. Sign out, or clear local storage for the site. |
| Receipt upload fails or hangs | The file is over 5 MB. Compress or rescan it. |
| GitHub deploy: `Permission denied (publickey)` | The public key is not in `authorized_keys`, or the secret has extra spaces. Paste the whole private key including the BEGIN and END lines. |
| 500 error with no detail | Read the **Error log** on the Web tab. |

## Go-live checklist

- [ ] `DJANGO_SECRET_KEY` is long, random and only in `.env`
- [ ] `DJANGO_ALLOWED_HOSTS` lists only your host names
- [ ] Force HTTPS is on
- [ ] Static files row is set and the site is styled
- [ ] Administrator created, and all users have strong passwords
- [ ] Daily backup task created and one restore tested
- [ ] A test issue, advice note print and receipt upload worked
- [ ] Anonymous access to `/api/modems/` returns 401
