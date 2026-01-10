# Meters — DLMS Push Listener (Gurux-based)

Evaluation-stage **DLMS Push Listener** + **simulator** in Python, aligned with the client requirements and DB schema.

Refs:
- Client technical task: `Project Requirements/Pilot Technical Task 1.0.pdf`
- Client DB schema: `Project Requirements/DB_Schema_1.2.sql`
- Gurux push listener example (reference): `https://github.com/Gurux/Gurux.DLMS.Python/tree/master/Gurux.DLMS.Push.Listener.Example.python`

## What this project does

- **TCP listener** accepts incoming DLMS push traffic (IEC 62056-47 Wrapper framing supported).
- **Non-blocking pipeline**: Listener thread → `queue.Queue` → worker threads.
- **Decrypt + parse** using **Gurux DLMS** (AES-GCM / Security Suite 0).
- **Store**:
  - raw frame into `push_message_raw`
  - decoded JSON into `reading_decrypted`
  - audit + technical logs into `audit_log` / `listener_log`
- **Simulator** can generate valid Wrapper `DataNotification` frames (plain or encrypted) for load tests.

## Project layout

- `meters_listener/` — main package
  - `service/` — listener + pipeline
  - `dlms/` — Gurux decoding + wrapper framing helpers
  - `db/` — Postgres access layer (psycopg pool)
  - `templates/` — push templates (ordered field list)

## Setup

### 1) Python deps

Create a venv and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

If you prefer env files, use `env.example` as a starting point.

### 2) Database

You must create a Postgres DB and apply the client schema:

```bash
export DATABASE_URL="postgresql://postgres:postgres@localhost:5499/postgres"
python -m meters_listener init-db --schema "Project Requirements/DB_Schema_1.2.sql"
```

> Note: `meter.*_key` columns are `UUID` in the provided schema. This project follows the client approach: keys are stored as UUIDs but interpreted as raw 16-byte key material during decrypt.

### 3) Run listener

```bash
export DATABASE_URL="postgresql://postgres:postgres@localhost:5432/meters"
python -m meters_listener run --host 0.0.0.0 --port 50005 --workers 4 --template dlms_clock_c
```

To seed test meters (from the client Gurux test setup):

```bash
psql "$DATABASE_URL" -f scripts/sample_meter_inserts.sql
```

### 4) Send traffic (simulator)

Plain push:

```bash
python -m meters_listener simulate --host 127.0.0.1 --port 50005 --meters 10 --rate 1 --template dlms_clock_c --mode plain
```

Encrypted push (requires keys + meter system titles in config):

```bash
python -m meters_listener simulate --host 127.0.0.1 --port 50005 --meters 10 --rate 1 --template dlms_clock_c --mode encrypted
```

## Configuration notes

- **Templates**: Push payload values must be decoded by position. Edit/add templates under `meters_listener/templates/`.
- **Meter identification**:
  - Plain pushes: identified by **LDN** in the decoded first field.
  - Encrypted pushes: best-effort identification via system title heuristics (see `meters_listener/dlms/system_title.py`). For production-grade reliability, you should store a system-title mapping per meter (outside the provided schema) or agree on a deterministic derivation with the client.

## Meters (DLMS Push Listener Prototype)

Evaluation-stage **DLMS Push Listener** + **simulator** based on **Gurux DLMS Python**, aligned to the client requirements and DB schema.

Refs:
- Client task: `Project Requirements/Pilot Technical Task 1.0.pdf`
- DB schema: `Project Requirements/DB_Schema_1.2.sql`
- Gurux example: `https://github.com/Gurux/Gurux.DLMS.Python/tree/master/Gurux.DLMS.Push.Listener.Example.python`

### What’s included

- **Non-blocking pipeline**: TCP listener → queue → parser → DB writer
- **PostgreSQL integration**: `meter`, `push_message_raw`, `reading_decrypted`, `audit_log`, `listener_log`
- **Key conversion helper**: client stores keys as UUIDs; meters provide hex keys
- **Template registry stub**: plug in Ensor push templates (register-only / register+load profile)
- **Simulator stub**: plain push generator (extend for encrypted mode)

### Requirements

- Python 3.11+ (project is pure Python; client doc mentions 3.15, not required for prototype scaffolding)
- PostgreSQL (for full end-to-end)

### Setup

Create a venv and install:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Configure

Copy `.env.example` to `.env` and edit values:

```bash
cp .env.example .env
```

### Run listener

```bash
python -m meters_listener listener
```

### Run simulator (plain mode stub)

```bash
python -m meters_listener simulate --host 127.0.0.1 --port 50010 --ldn ESR1030612305275
```

### Notes: client key storage (UUID)

Meters provide AES keys as 32 hex chars (16 bytes). Client DB stores keys as UUIDs.
This prototype uses the client approach: **reinterpret the 16 key bytes as a UUID** by inserting hyphens in `8-4-4-4-12` format.

Example:

- Hex: `D98BCBDA1B3579A27C4FD8FA10DBA67C`
- UUID: `d98bcbda-1b35-79a2-7c4f-d8fa10dba67c`

LLS passwords are often 8 bytes (16 hex chars). Client schema stores `lls_key` as UUID too; this prototype pads to 16 bytes with zeros:

- Hex: `44796876344F3058`
- UUID: `44796876-344f-3058-0000-000000000000`


