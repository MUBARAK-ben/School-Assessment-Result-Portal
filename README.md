# AL-HILAL MODEL ACADEMY — Commercial School & Result Portal (`v4.0.0-commercial`)

A full-stack school management, bursary, result verification, and annual subscription portal built with **FastAPI**, **SQLAlchemy 2.0**, **PostgreSQL / SQLite**, and a modular **HTML / CSS / JavaScript** frontend.

## Key Features

* **Annual Subscription & Annual Renewal System**
  * Tracks plan name, annual fee amount, start/expiry dates, grace period days, status (`ACTIVE`, `DUE_SOON`, `GRACE_PERIOD`, `EXPIRED`), and renewal history with receipt references.
  * Admin controls to renew for 1–3+ years, view renewal history, and toggle subscription enforcement.
* **Role-Based Portals**
  * **Parent / Student Result Checker:** Public result lookup by Admission Number, Result PIN, and Academic Term/Session, with class position, remarks, active grading scale, and print/PDF report view.
  * **Teacher Workspace:** Assigned classes/subjects, dual attendance (school gate + classroom periods), CA/exam score entry, live grading/positions, and CSV export.
  * **Admin Command Center:** Sessions, terms, sections, classes, subjects, teachers & assignments, student enrollment & class promotion, bursary fee clearance & part-payment receipts, Result PIN generation/rotation/CSV export, grading rules, and audit logs.
* **Dual Teacher Attendance**
  * **School Gate Attendance:** Sign-in and sign-out logs with status and CSV export.
  * **Classroom Period Attendance:** Per-class and per-subject period sign-in/out with lesson/topic notes.

## Default Seeded Demo Accounts & Sample Data

On first startup, the application seeds sample data automatically:

* **Admin:** `admin` / `Admin@123` (Staff ID: `ADM-001`)
* **Teacher 1:** `TCH-001` (or `ustadh_yusuf`) / `Teacher@123`
* **Teacher 2:** `TCH-002` (or `malama_amina`) / `Teacher@123`
* **Sample Student Lookup:** Admission `AHMA/2026/001`, PIN `HILAL-2026A`, Term `2026/2027 - First Term`

*(Change default passwords and secrets before going live in production.)*

## Run Locally

1. Install backend dependencies:
   ```bash
   cd backend
   pip install -r requirements.txt