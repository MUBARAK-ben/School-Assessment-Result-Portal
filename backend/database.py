import os
from datetime import datetime, timedelta
from decimal import Decimal
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models import Base, School, SchoolClass, Subject, User

load_dotenv()

RAW_DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./al_hilal_portal.db").strip()

# Render PostgreSQL URLs sometimes start with postgres:// instead of postgresql://
if RAW_DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = RAW_DATABASE_URL.replace("postgres://", "postgresql://", 1)
else:
    DATABASE_URL = RAW_DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(hash_secret_fn):
    """Create all tables and seed the default Al-Hilal school & staff roles if empty."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing_school = db.query(School).filter(School.school_code == "AL-HILAL").first()
        if not existing_school:
            school = School(
                school_code="AL-HILAL",
                name="AL-HILAL MODEL ACADEMY",
                motto="Excellence in Knowledge, Character & Discipline",
                address="Zaria, Kaduna State, Nigeria",
                phone="+234 800 000 0000",
                email="info@alhilalacademy.edu.ng",
                logo_data=None,  # School admin uploads logo self-service in Settings
                primary_color="#14532d",
                current_session="2026/2027",
                current_term="First Term",
                closing_date="2026-12-18",
                resumption_date="2027-01-11",
                ca1_max=20,
                ca2_max=20,
                exam_max=60,
                subscription_plan="Annual Pro",
                billing_currency="USD",
                annual_price_usd=Decimal("300.00"),
                annual_price_ngn=Decimal("300000.00"),
                ngn_per_usd=Decimal("1360.00"),
                license_status="ACTIVE",
                license_expires_at=datetime.utcnow() + timedelta(days=365),
                whatsapp_reminder_template=(
                    "Assalamu Alaikum / Dear {parent_name}, this is a gentle reminder from {school_name} "
                    "regarding {student_name} ({class_name}) for {term} ({session}). "
                    "Outstanding school fee balance: {balance}. Kindly settle at the Bursary or via school account. Thank you."
                ),
                sms_reminder_template=(
                    "{school_name}: Reminder for {student_name} ({class_name}) {term} fee balance: {balance}. "
                    "Please pay at the Bursary. Thank you."
                ),
                is_active=True,
            )
            db.add(school)
            db.flush()

            # Seed core staff roles with custom admin-set PINs
            seed_users = [
               User(
                   school_id=school.id,
                   full_name="Kathir Tech Limited",
                   email="katheertech@portal.local",
                   staff_or_admission_code="KTL-001",
                   role="super_admin",
                   custom_pin_code="7788",
                   password_hash=hash_secret_fn("7788"),
                   is_active=True,
                ),
                User(
                    school_id=school.id,
                    full_name="Abdullah Mubarak (Principal Admin)",
                    email="admin@alhilal.edu.ng",
                    staff_or_admission_code="ADM-001",
                    role="admin",
                    custom_pin_code="1234",
                    password_hash=hash_secret_fn("1234"),
                    is_active=True,
                ),
                User(
                    school_id=school.id,
                    full_name="Vice Principal (Academics)",
                    email="vp@alhilal.edu.ng",
                    staff_or_admission_code="VP-001",
                    role="vp",
                    custom_pin_code="2222",
                    password_hash=hash_secret_fn("2222"),
                    is_active=True,
                ),
                User(
                    school_id=school.id,
                    full_name="School Bursar",
                    email="bursar@alhilal.edu.ng",
                    staff_or_admission_code="BUR-001",
                    role="bursar",
                    custom_pin_code="3333",
                    password_hash=hash_secret_fn("3333"),
                    is_active=True,
                ),
                User(
                    school_id=school.id,
                    full_name="Mallam Yusuf Musa",
                    email="teacher1@alhilal.edu.ng",
                    staff_or_admission_code="TCH-001",
                    role="teacher",
                    custom_pin_code="4444",
                    password_hash=hash_secret_fn("4444"),
                    is_active=True,
                ),
            ]
            db.add_all(seed_users)
            db.flush()

            teacher_user = seed_users[-1]

            # Seed sample classes & subjects
            jss1 = SchoolClass(
                school_id=school.id,
                name="JSS 1A",
                section="Junior Secondary",
                form_teacher_id=teacher_user.id,
            )
            primary1 = SchoolClass(
                school_id=school.id,
                name="Primary 1",
                section="Primary",
                form_teacher_id=teacher_user.id,
            )
            db.add_all([jss1, primary1])
            db.flush()

            db.add_all(
                [
                    Subject(school_id=school.id, class_id=jss1.id, name="Arabic Language", code="ARB101", teacher_id=teacher_user.id),
                    Subject(school_id=school.id, class_id=jss1.id, name="Mathematics", code="MTH101", teacher_id=teacher_user.id),
                    Subject(school_id=school.id, class_id=jss1.id, name="English Studies", code="ENG101", teacher_id=teacher_user.id),
                    Subject(school_id=school.id, class_id=primary1.id, name="Mathematics", code="PRM101", teacher_id=teacher_user.id),
                    Subject(school_id=school.id, class_id=primary1.id, name="English Language", code="PRE101", teacher_id=teacher_user.id),
                ]
            )
            target_school = existing_school or (school if "school" in locals() else None)
        existing_super_admin = (
            db.query(User)
            .filter(User.role == "super_admin", User.is_deleted.is_(False))
            .first()
        )
        if target_school and not existing_super_admin:
            db.add(
                User(
                    school_id=target_school.id,
                    full_name="Kathir Tech Limited",
                    email="kathirtech@portal.local",
                    staff_or_admission_code="KTL-001",
                    role="super_admin",
                    custom_pin_code="7788",
                    password_hash=hash_secret_fn("7788"),
                    is_active=True,
                )
            )
        db.commit()
            db.commit()
    finally:
        db.close()