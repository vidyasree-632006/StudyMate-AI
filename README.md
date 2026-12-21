# StudyMate AI – Personal AI Study Assistant

StudyMate AI is a Django application for organizing study tasks and notes, tracking progress, and getting study help from a locally hosted Ollama model. It includes account registration and login so task and note data is scoped to the signed-in user.

## Features

- Create, view, edit, complete, search, filter, and delete study tasks; overdue tasks are highlighted.
- Create, view, edit, search, organize by subject, and delete study notes.
- Dashboard with task and note totals, progress information, upcoming deadlines, overdue work, and recent items.
- Ollama-powered study chat, with session conversation history and read-only access to the signed-in user's tasks and notes.
- Study planner that considers the selected start and exam dates and validates generated schedule dates on the Django backend.
- Registration, login, logout, and protected pages for private study data.
- Responsive interface for desktop, tablet, and mobile layouts.

## Technologies

- Python 3.14 (the existing development environment; Django 6.1.4)
- Django and SQLite
- Ollama with `llama3.2:3b` by default
- Python standard-library HTTP client for the Ollama API; no Ollama Python package is required
- HTML, CSS, and JavaScript

## Requirements

- Python 3.12 or later
- Ollama installed and running for AI chat and planner generation
- The `llama3.2:3b` model pulled into Ollama (or set `OLLAMA_MODEL` to another installed model)

## Install and run on Windows

Open PowerShell in the project directory. The project already has a `venv`; reuse it with these commands:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py runserver
```

For a fresh checkout that does not yet have a virtual environment, create only the environment (not another Django project), then run the same install and migration commands:

```powershell
py -3 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Open <http://127.0.0.1:8000/> and register an account. Existing users can sign in at `/accounts/login/`. To create a Django administrator, run:

```powershell
.\venv\Scripts\python.exe manage.py createsuperuser
```

For local development, Django generates a temporary secret key when `DJANGO_SECRET_KEY` is not set. To use a stable key in a PowerShell session, set it before starting Django:

```powershell
$env:DJANGO_SECRET_KEY = (& .\venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())")
```

The generated development key changes when a new shell starts unless you save it in your local environment. Never commit a production secret. Set `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY`, and `DJANGO_ALLOWED_HOSTS` appropriately for deployment. Non-debug mode enforces HTTPS redirects and secure session/CSRF cookies. Set `DJANGO_SECURE_HSTS_SECONDS` only after confirming the entire site will remain HTTPS-only. Enable `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` only when every subdomain is HTTPS-only, and `DJANGO_SECURE_HSTS_PRELOAD` only when you have deliberately opted into the browser preload list. Run `manage.py check --deploy` against the actual deployment settings; the app refuses to start in non-debug mode without a secret key.

## Start Ollama and use the AI features

In a separate PowerShell window, check Ollama and its models:

```powershell
ollama --version
ollama list
```

If needed, install the default model:

```powershell
ollama pull llama3.2:3b
```

Ollama normally starts its local API at `http://127.0.0.1:11434`. If it is not already running as a background app/service, start it in that separate window:

```powershell
ollama serve
```

The app defaults to the `llama3.2:3b` model and the local Ollama URL. To configure either value for the current PowerShell session before running Django:

```powershell
$env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"
$env:OLLAMA_MODEL = "llama3.2:3b"
.\venv\Scripts\python.exe manage.py runserver
```

Chat and planner pages report Ollama connection or generation errors in the application. Planner responses are parsed and validated server-side; after a retry, a complete consecutive schedule can be safely aligned to the requested dates, while invalid or incomplete output is rejected with a clear error.

## Checks and tests

Run these commands from the project directory:

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\venv\Scripts\python.exe manage.py test
```

## Project structure

```text
.
├── assistant/
│   ├── migrations/          # Database schema history
│   ├── static/assistant/    # Application stylesheet
│   ├── templates/assistant/ # Dashboard, task, note, chat, and planner pages
│   ├── agent_tools.py       # Read-only study-assistant tools and planner validation
│   ├── forms.py
│   ├── models.py            # StudyTask and StudyNote
│   ├── ollama.py            # Local Ollama HTTP integration
│   ├── tests.py
│   ├── urls.py
│   └── views.py
├── .vscode/
│   └── settings.json        # Selects the existing venv interpreter
├── study_assistant/
│   ├── settings.py
│   └── urls.py
├── manage.py
├── requirements.txt
└── README.md
```

`db.sqlite3` is local application data and is intentionally excluded from Git. Existing database contents are not removed by these setup steps. The `.gitignore` also excludes virtual environments, generated output, and local secrets while leaving VS Code workspace settings available.
