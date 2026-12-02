# Al-Hilal Complete School Portal

Multi-school academic, Computer-Based Testing (CBT), Bursary, Vice Principal (VP) academic/conduct supervision, gate attendance, classroom tracking, timetable, scheme of work/lesson notes, and official report card platform built with **FastAPI**, **SQLAlchemy**, **PostgreSQL / SQLite**, and a modular **HTML / CSS / JavaScript** frontend.

---

## Project Structure

```text
school-portal/
├── backend/
│   ├── auth.py
│   ├── database.py
│   ├── main.py
│   ├── models.py
│   ├── requirements.txt
│   └── schemas.py
├── frontend/
│   ├── css/
│   │   ├── animations.css
│   │   ├── report-card.css
│   │   └── styles.css
│   ├── js/
│   │   ├── api.js
│   │   ├── app.js
│   │   └── auth.js
│   └── index.html
├── sql/
│   └── schema.sql
├── .env.example
├── .gitignore
├── README.md
└── render.yaml