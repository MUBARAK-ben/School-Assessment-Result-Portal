import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./school_portal.db")

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=not DATABASE_URL.startswith("sqlite"),
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_schema_columns():
    inspector = inspect(engine)
    tables = inspector.get_table_names()

    if "assessment_templates" in tables:
        cols = {c["name"] for c in inspector.get_columns("assessment_templates")}
        if "require_pin_for_results" not in cols:
            default_sql = "1" if DATABASE_URL.startswith("sqlite") else "TRUE"
            with engine.begin() as conn:
                conn.execute(
                    text(
                        f"ALTER TABLE assessment_templates "
                        f"ADD COLUMN require_pin_for_results BOOLEAN NOT NULL DEFAULT {default_sql}"
                    )
                )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()