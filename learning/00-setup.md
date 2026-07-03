# Lesson 00 — Setup

## Goal

Get a clean Python project ready to build in. By the end you'll have a virtual
environment, the two dependencies installed, and the folder skeleton we'll fill in.

You'll learn: **virtual environments**, **`requirements.txt`**, and the **package layout**
we'll use.

## Concepts

### Why a virtual environment?

A *virtualenv* is a private copy of Python for one project. Anything you `pip install`
goes into that copy, not your system Python. This keeps projects from fighting over
package versions. We create it once and "activate" it whenever we work on the project.

### Our two dependencies

This whole app needs only two third-party packages:

- **`pyyaml`** — reads and writes `config.yaml` (our settings file)
- **`requests`** — makes HTTP calls to the LLM APIs

Everything else (`json`, `threading`, `subprocess`, `time`, `random`, `os`) is in
Python's standard library — already installed, nothing to add.

### Package layout

We'll organize code as a **Python package** called `something/`. A folder becomes an
importable package when it contains an `__init__.py` file (it can be empty). Then from
`main.py` we can write `from something.config import load_config`.

```
my-assistant/
├── main.py              # entry point (Lesson 11)
├── config.yaml          # your settings (auto-created in Lesson 01)
├── requirements.txt
├── something/           # the package — all our modules live here
│   └── __init__.py      # makes "something" importable (empty file)
└── data/                # created at runtime for saved memory
```

## Build it

### Step 1 — Create the project folder and enter it

```bash
mkdir ~/my-assistant
cd ~/my-assistant
```

### Step 2 — Create and activate a virtualenv

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Your prompt should now show `(.venv)`. To leave the environment later, type `deactivate`.

> On Windows (PowerShell) the activate command is `.venv\Scripts\Activate.ps1`.

### Step 3 — Declare dependencies

Create `requirements.txt`:

```
pyyaml>=5.4
requests>=2.28
```

The `>=` means "this version or newer." Pinning a *minimum* lets the app work with a
range of versions while guaranteeing features we rely on exist.

### Step 4 — Install them

```bash
pip install -r requirements.txt
```

### Step 5 — Create the package skeleton

```bash
mkdir something
touch something/__init__.py
```

That empty `__init__.py` is what turns the `something/` folder into a package.

## Checkpoint

Prove the environment works and both packages import:

```bash
python3 -c "import yaml, requests; print('deps OK')"
```

You should see `deps OK`. If you get `ModuleNotFoundError`, your virtualenv probably
isn't activated — re-run `source .venv/bin/activate`.

## Recap & Next

You have an activated virtualenv, `pyyaml` + `requests` installed, and a `something/`
package ready to fill. Nothing runs yet — that's expected.

Next: **[Lesson 01 — Config](01-config.md)**, where we write the first real module: the
settings loader.
