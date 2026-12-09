# ZKBioTime Attendance Sync for Odoo 18 Community

Independent integration by Mrjane888. This project is unaffiliated with ZKTeco.

Import attendance transactions from ZKBio Time TH 9.0.6. The module keeps the source punch behind each check-in and check-out for review. It does not download biometric templates or images.

```mermaid
flowchart TD
    A[ZKBio Time REST API] --> B[JWT client and pagination]
    B --> C[UTC raw punches]
    C --> D[Order by employee and time]
    D --> E[Attendance with punch references]
    D --> F[Unpaired or rejected punches]
    E --> G[Sync log]
    F --> G
```

## Setup

1. Clone this repository as `zk_biotime_attendance` under an Odoo 18 addons directory. Install `requests` and `pytz` in the Odoo environment. Restart Odoo, update the Apps list and search for ZKBioTime with the Apps filter removed.
2. Install the module. An Attendance administrator can open BioTime → Settings. Create one connection per company. Use HTTPS or loopback HTTP, a read-only API account and the server timezone (default Asia/Bangkok). The URL and company are fixed after creation.
3. In Employees, set BioTime Emp Code near Badge ID. The badge is used when the custom code is empty. For example, map the synthetic code `DEMO001` to a test employee.
4. Click Test Connection to verify authentication, then Sync Now. Check Punches, Sync Logs and Attendances before enabling the 15-minute scheduled action in developer mode. It starts disabled.

## API and processing

The API documentation bundled with TH build 20260605.22282 describes POST `/jwt-api-token-auth/` and GET `/iclock/api/transactions/`. The client sends local start_time and end_time with page and page_size and checks data and next. It converts incoming times once to UTC. The first run covers 24 hours by default. Later runs overlap the prior successful fetch by the configured lookback. A failed API fetch retains the old cursor.

The source id is provisionally unique per company and terminal. Missing serials share a placeholder. Verify this key before live rollout. Check-in uses 0 and the provisional check-out uses 1. Only missing states alternate. Other values require review. Punches within two minutes of the previous accepted punch are ignored by default. An orphan checkout, a second check-in or a shift exceeding 16 hours remains unpaired. The module never fabricates a missing checkout.

A savepoint isolates each attendance update. Failed validations retain the raw punch. Unmapped employees are skipped and logged. Correct mappings or open shifts and rerun within the lookback window. Expand that window for older offline records. Review late arrivals against existing attendance manually.

Credentials and JWT cache entries live in ir.config_parameter per connection. These values are accessible to privileged database and system administrators. The module does not return the saved password or token in its forms. The local token reuse window is four minutes. API failure clears it for the next run. Protect backups and restrict administrator access.

## Verification

Run on an isolated database with the parent directory in addons_path.

```sh
odoo-bin -d zk_test -i zk_biotime_attendance --test-tags=/zk_biotime_attendance --stop-after-init
```

Six Odoo 18 TransactionCase tests passed with PostgreSQL 16 and synthetic data. They cover UTC, reversed input across midnight, replay, orphan checkout, debounce, mocked HTTP pagination, malformed rows, missed checkout and recovery after an ORM constraint. Live device behavior and server-specific mappings remain unverified.
