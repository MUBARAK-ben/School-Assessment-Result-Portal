from fastapi import status
import schemas
import hashlib
import os
import secrets
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from models import (
    AuditLog,
    Base,
    CbtAnswer,
    CbtAttempt,
    CbtQuestion,
    CbtTest,
    ClassSessionLog,
    FeePayment,
    FeeReminder,
    FeeStructure,
    LessonNote,
    ReportCardLock,
    SchemeOfWorkItem,
    School,
    SchoolClass,
    SchoolNotice,
    StaffGateLog,
    Student,
    StudentAttendance,
    StudentDisciplineLog,
    StudentDomainRating,
    StudentFeeAccount,
    StudentLifecycleEvent,
    StudentScore,
    Subject,
    SubscriptionPayment,
    TimetableSlot,
    User,
)
from schemas import NoticeCreateRequest

# ---------------------------------------------------------------------------
# App & Database Configuration
# ---------------------------------------------------------------------------

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./katheer_school_portal.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

JWT_SECRET = os.getenv("JWT_SECRET", "katheer-tech-school-portal-secret-change-in-prod")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = int(os.getenv("ACCESS_TOKEN_EXPIRE_HOURS", "24"))

engine_kwargs: Dict[str, Any] = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)

app = FastAPI(
    title="Katheer School Portal API",
    description="Multi-School Academic, CBT, Bursar, VP & Operations Backend",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Auth & Helper Functions
# ---------------------------------------------------------------------------

def hash_secret(raw: str) -> str:
    return pwd_context.hash(raw or "")


def verify_secret(raw: str, hashed: str) -> bool:
    if not raw or not hashed:
        return False
    try:
        return pwd_context.verify(raw, hashed)
    except Exception:
        return hashlib.sha256(raw.encode()).hexdigest() == hashed


def create_access_token(payload: Dict[str, Any]) -> str:
    to_encode = dict(payload)
    to_encode["exp"] = datetime.utcnow() + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    return jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)


def get_current_session(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Dict[str, Any]:
    if not credentials or not credentials.credentials:
        raise HTTPException(status_code=401, detail="Missing authentication token.")
    try:
        claims = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return claims
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token.")


def require_roles(*allowed_roles: str):
    allowed_set = {r.lower() for r in allowed_roles}

    def _checker(session: Dict[str, Any] = Depends(get_current_session)) -> Dict[str, Any]:
        role = (session.get("role") or "").lower()
        is_super = bool(session.get("is_super_admin")) or role == "super_admin"
        if is_super and ("super_admin" in allowed_set or "admin" in allowed_set):
            return session
        if role not in allowed_set:
            raise HTTPException(status_code=403, detail="Insufficient permissions for this action.")
        return session

    return _checker


def is_super_admin(session: Dict[str, Any]) -> bool:
    role = (session.get("role") or "").lower()
    return bool(session.get("is_super_admin")) or role == "super_admin"


def resolve_school_id(session: Dict[str, Any], requested_school_id: Optional[int] = None) -> int:
    session_school_id = session.get("school_id")
    if requested_school_id is not None:
        if session_school_id and int(requested_school_id) != int(session_school_id) and not is_super_admin(session):
            raise HTTPException(status_code=403, detail="Access to another school is not allowed.")
        return int(requested_school_id)
    if session_school_id:
        return int(session_school_id)
    raise HTTPException(status_code=400, detail="School context is required.")


def record_audit(
    db: Session,
    school_id: Optional[int],
    session: Optional[Dict[str, Any]],
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    details: Optional[str] = None,
):
    entry = AuditLog(
        school_id=school_id,
        actor_user_id=session.get("user_id") if session else None,
        actor_role=session.get("role") if session else "system",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details,
    )
    db.add(entry)


def compute_grade_and_remark(total: float) -> tuple[str, str]:
    if total >= 70:
        return "A", "Excellent"
    if total >= 60:
        return "B", "Very Good"
    if total >= 50:
        return "C", "Good"
    if total >= 45:
        return "D", "Fair"
    if total >= 40:
        return "E", "Pass"
    return "F", "Needs Improvement"


def serialize_school(school: School) -> Dict[str, Any]:
    now = datetime.utcnow()
    days_remaining: Optional[int] = None
    computed_status = (school.license_status or "ACTIVE").upper()
    if school.license_expires_at:
        delta = school.license_expires_at - now
        days_remaining = int(delta.total_seconds() // 86400)
        if days_remaining <= 0:
            computed_status = "EXPIRED"
        elif days_remaining <= 30 and computed_status == "ACTIVE":
            computed_status = "EXPIRING_SOON"

    return {
        "id": school.id,
        "school_code": school.school_code,
        "code": school.school_code,
        "name": school.name,
        "motto": school.motto,
        "address": school.address,
        "phone": school.phone,
        "email": school.email,
        "logo_data": school.logo_data,
        "primary_color": school.primary_color,
        "current_session": school.current_session,
        "current_term": school.current_term,
        "closing_date": school.closing_date,
        "resumption_date": school.resumption_date,
        "ca1_max": school.ca1_max,
        "ca2_max": school.ca2_max,
        "exam_max": school.exam_max,
        "subscription_plan": school.subscription_plan,
        "billing_currency": school.billing_currency,
        "annual_price_usd": float(school.annual_price_usd or 300),
        "annual_price_ngn": float(school.annual_price_ngn or 300000),
        "ngn_per_usd": float(school.ngn_per_usd or 1360),
        "license_status": computed_status,
        "license_expires_at": school.license_expires_at.isoformat() if school.license_expires_at else None,
        "days_remaining": days_remaining,
        "show_expiry_warning": bool(days_remaining is not None and 0 < days_remaining <= 30),
        "is_active": school.is_active,
    }


def serialize_student(st: Student, class_name: Optional[str] = None) -> Dict[str, Any]:
    return {
        "id": st.id,
        "school_id": st.school_id,
        "class_id": st.class_id,
        "class_name": class_name or (st.school_class.name if st.school_class else None),
        "admission_number": st.admission_number,
        "full_name": st.full_name,
        "gender": st.gender,
        "date_of_birth": st.date_of_birth,
        "passport_data": st.passport_data,
        "parent_name": st.parent_name,
        "parent_phone": st.parent_phone,
        "parent_whatsapp": st.parent_whatsapp,
        "parent_email": st.parent_email,
        "result_pin": st.result_pin,
        "result_pin_active": bool(st.result_pin_active),
        "cbt_pin": st.cbt_pin,
        "cbt_pin_active": bool(st.cbt_pin_active),
        "report_card_locked": bool(st.report_card_locked),
        "lifecycle_status": st.lifecycle_status,
        "status_reason": st.status_reason,
    }


# ---------------------------------------------------------------------------
# Startup Schema & Seed Initialization
# ---------------------------------------------------------------------------

def ensure_schema_columns():
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    if "students" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("students")}
        statements = []
        if "result_pin" not in cols:
            statements.append("ALTER TABLE students ADD COLUMN result_pin VARCHAR(40)")
        if "result_pin_active" not in cols:
            statements.append("ALTER TABLE students ADD COLUMN result_pin_active BOOLEAN NOT NULL DEFAULT FALSE")
        if "cbt_pin" not in cols:
            statements.append("ALTER TABLE students ADD COLUMN cbt_pin VARCHAR(40)")
        if "cbt_pin_active" not in cols:
            statements.append("ALTER TABLE students ADD COLUMN cbt_pin_active BOOLEAN NOT NULL DEFAULT FALSE")
        if "report_card_locked" not in cols:
            statements.append("ALTER TABLE students ADD COLUMN report_card_locked BOOLEAN NOT NULL DEFAULT FALSE")
        with engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))


def seed_initial_data(db: Session):
    school = db.query(School).filter(School.school_code == "AMANAH").first()
    if not school:
        school = School(
            school_code="AMANAH",
            name="Katheer Model Academy",
            motto="Knowledge, Integrity & Excellence",
            address="Gwarinpa / Life Camp, Abuja",
            phone="+2348131904476",
            email="info@katheertech.com.ng",
            current_session="2026/2027",
            current_term="First Term",
            resumption_date="January 11, 2027",
            subscription_plan="Annual Pro",
            billing_currency="NGN",
            annual_price_usd=Decimal("300.00"),
            annual_price_ngn=Decimal("300000.00"),
            license_status="ACTIVE",
            license_expires_at=datetime.utcnow() + timedelta(days=365),
            is_active=True,
        )
        db.add(school)
        db.flush()

    if not db.query(User).filter(User.school_id == school.id, User.role == "admin").first():
        admin_user = User(
            school_id=school.id,
            full_name="Portal Administrator",
            email="admin@katheertech.com.ng",
            phone="+2348131904476",
            staff_or_admission_code="ADM-001",
            role="admin",
            custom_pin_code="1234",
            password_hash=hash_secret("1234"),
            is_active=True,
        )
        db.add(admin_user)

    if not db.query(User).filter(User.school_id == school.id, User.role == "teacher").first():
        teacher_user = User(
            school_id=school.id,
            full_name="Subject Teacher",
            email="teacher@katheertech.com.ng",
            phone="+2348131904476",
            staff_or_admission_code="TCH-001",
            role="teacher",
            custom_pin_code="2222",
            password_hash=hash_secret("2222"),
            is_active=True,
        )
        db.add(teacher_user)

    if not db.query(User).filter(User.school_id == school.id, User.role == "vp").first():
        vp_user = User(
            school_id=school.id,
            full_name="Vice Principal",
            email="vp@katheertech.com.ng",
            staff_or_admission_code="VP-001",
            role="vp",
            custom_pin_code="3333",
            password_hash=hash_secret("3333"),
            is_active=True,
        )
        db.add(vp_user)

    if not db.query(User).filter(User.school_id == school.id, User.role == "bursar").first():
        bursar_user = User(
            school_id=school.id,
            full_name="School Bursar",
            email="bursar@katheertech.com.ng",
            staff_or_admission_code="BUR-001",
            role="bursar",
            custom_pin_code="4444",
            password_hash=hash_secret("4444"),
            is_active=True,
        )
        db.add(bursar_user)

    db.flush()

    cls1 = db.query(SchoolClass).filter(SchoolClass.school_id == school.id, SchoolClass.name == "JSS 1A").first()
    if not cls1:
        cls1 = SchoolClass(school_id=school.id, name="JSS 1A", section="JSS", capacity=40, is_active=True)
        db.add(cls1)
        db.flush()

    if not db.query(Subject).filter(Subject.school_id == school.id).first():
        for nm, cd in [("Mathematics", "MTH101"), ("English Language", "ENG101"), ("Arabic Language", "ARB101")]:
            db.add(Subject(school_id=school.id, class_id=cls1.id, name=nm, code=cd, max_score=100, is_active=True))
        db.flush()

    if not db.query(Student).filter(Student.school_id == school.id, Student.admission_number == "STD/2026/001").first():
        st1 = Student(
            school_id=school.id,
            class_id=cls1.id,
            admission_number="STD/2026/001",
            full_name="Sample Student",
            gender="Male",
            parent_name="Parent / Guardian",
            parent_phone="+2348131904476",
            parent_whatsapp="+2348131904476",
            result_pin="9001",
            result_pin_active=True,
            cbt_pin="8001",
            cbt_pin_active=True,
            report_card_locked=False,
            lifecycle_status="ACTIVE",
        )
        db.add(st1)
        db.flush()
        db.add(
            StudentFeeAccount(
                school_id=school.id,
                student_id=st1.id,
                session_label=school.current_session,
                term_label=school.current_term,
                balance_brought_forward=Decimal("0.00"),
                current_term_bill=Decimal("50000.00"),
                discount_amount=Decimal("0.00"),
                total_payable=Decimal("50000.00"),
                amount_paid=Decimal("20000.00"),
                balance_due=Decimal("30000.00"),
            )
        )

    if not db.query(SchoolNotice).filter(SchoolNotice.school_id == school.id).first():
        db.add(
            SchoolNotice(
                school_id=school.id,
                title="Welcome to Katheer School Portal",
                body="Academic records, CBT assessments, PIN controls, and fee summaries are active.",
                audience="ALL",
            )
        )

    db.commit()


@app.on_event("startup")
def on_startup():
    ensure_schema_columns()
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Pydantic Request Schemas
# ---------------------------------------------------------------------------

class StaffLoginRequest(BaseModel):
    school_code: str = Field(..., min_length=1)
    identifier: str = Field(..., min_length=1)
    pin_or_password: str = Field(..., min_length=1)


class StudentParentLoginRequest(BaseModel):
    school_code: str = Field(..., min_length=1)
    admission_number: str = Field(..., min_length=1)
    result_pin: Optional[str] = None


class SchoolCreateRequest(BaseModel):
    school_code: Optional[str] = None
    code: Optional[str] = None
    name: str = Field(..., min_length=2)
    motto: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    logo_data: Optional[str] = None
    billing_currency: str = "NGN"
    annual_price_usd: float = 300.0
    annual_price_ngn: float = 300000.0
    license_days: int = 365
    admin_name: Optional[str] = None
    admin_full_name: Optional[str] = None
    admin_pin: str = "1234"


class SchoolBrandingUpdateRequest(BaseModel):
    name: Optional[str] = None
    motto: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    logo_data: Optional[str] = None
    current_session: Optional[str] = None
    current_term: Optional[str] = None
    closing_date: Optional[str] = None
    resumption_date: Optional[str] = None


class SubscriptionRenewRequest(BaseModel):
    add_days: int = Field(default=365, ge=1)
    payment_amount: Optional[float] = None
    annual_price_ngn: Optional[float] = None
    annual_price_usd: Optional[float] = None
    payment_method: str = "Bank Transfer"
    reference_code: Optional[str] = None
    notes: Optional[str] = None


class StaffCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2)
    role: str = Field(..., min_length=2)
    custom_pin_code: str = Field(..., min_length=1)
    staff_or_admission_code: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class StaffUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    custom_pin_code: Optional[str] = None
    is_active: Optional[bool] = None


class ClassCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    section: str = "JSS"
    capacity: int = 40
    form_teacher_id: Optional[int] = None


class SubjectCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    code: Optional[str] = None
    class_id: Optional[int] = None
    teacher_id: Optional[int] = None
    max_score: int = 100


class BatchSubjectItem(BaseModel):
    name: str = Field(..., min_length=1)
    code: Optional[str] = None
    class_id: Optional[int] = None
    teacher_id: Optional[int] = None
    max_score: int = Field(default=100, ge=1)


class BatchSubjectCreateRequest(BaseModel):
    school_id: Optional[int] = None
    class_id: Optional[int] = None
    subjects: List[BatchSubjectItem] = Field(..., min_length=1)


class StudentCreateRequest(BaseModel):
    admission_number: str = Field(..., min_length=1)
    full_name: str = Field(..., min_length=2)
    class_id: Optional[int] = None
    gender: Optional[str] = None
    date_of_birth: Optional[str] = None
    passport_data: Optional[str] = None
    parent_name: Optional[str] = None
    parent_phone: Optional[str] = None
    parent_whatsapp: Optional[str] = None
    parent_email: Optional[str] = None


class StudentLifecycleRequest(BaseModel):
    lifecycle_status: str = Field(..., min_length=2)
    to_class_id: Optional[int] = None
    remarks: Optional[str] = None


class ReportCardLockRequest(BaseModel):
    school_id: Optional[int] = None
    student_id: Optional[int] = None
    class_id: Optional[int] = None
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    is_locked: bool
    reason: Optional[str] = None


class PinGenerateRequest(BaseModel):
    school_id: Optional[int] = None
    class_id: Optional[int] = None
    pin_type: str = "both"


class PinToggleRequest(BaseModel):
    school_id: Optional[int] = None
    class_id: Optional[int] = None
    student_ids: Optional[List[int]] = None
    result_pin_active: Optional[bool] = None
    cbt_pin_active: Optional[bool] = None


class GateActionRequest(BaseModel):
    staff_user_id: int
    action: str = "SIGN_IN"
    notes: Optional[str] = None


class ClassroomEnterRequest(BaseModel):
    class_id: int
    subject_id: Optional[int] = None
    topic_taught: Optional[str] = None


class ClassroomExitRequest(BaseModel):
    session_log_id: int


class TimetableCreateRequest(BaseModel):
    day_of_week: str
    period_number: int = 1
    period_label: Optional[str] = None
    class_id: int
    subject_id: Optional[int] = None
    teacher_id: Optional[int] = None
    start_time: str = "08:00"
    end_time: str = "08:40"


class LessonNoteCreateRequest(BaseModel):
    class_id: int
    subject_id: int
    week_number: int = 1
    title: str
    content: str
    scheme_item_id: Optional[int] = None


class LessonNoteReviewRequest(BaseModel):
    vp_status: str = "APPROVED"
    vp_remark: Optional[str] = None


class CbtTestCreateRequest(BaseModel):
    title: str
    class_id: int
    subject_id: int
    exam_type: str = "CA"
    duration_minutes: int = 30
    sync_target: str = "CA1"
    show_result_immediately: bool = True


class CbtQuestionCreateRequest(BaseModel):
    question_order: int = 1
    question_text: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    correct_option: str
    marks: float = 1.0


class CbtAdminControlRequest(BaseModel):
    is_active: Optional[bool] = None
    is_locked: Optional[bool] = None


class CbtVerifyPinRequest(BaseModel):
    school_code: Optional[str] = None
    school_id: Optional[int] = None
    admission_number: str
    cbt_pin: str
    test_id: Optional[int] = None


class CbtAnswerItem(BaseModel):
    question_id: int
    selected_option: Optional[str] = None


class CbtSubmitRequest(BaseModel):
    student_id: int
    answers: List[CbtAnswerItem] = Field(default_factory=list)


class ScoreCreateRequest(BaseModel):
    student_id: int
    class_id: int
    subject_id: int
    ca1_score: float = 0.0
    ca2_score: float = 0.0
    exam_score: float = 0.0


class FeeAccountCreateRequest(BaseModel):
    student_id: int
    current_term_bill: float = 0.0
    balance_brought_forward: float = 0.0
    discount_amount: float = 0.0
    discount_reason: Optional[str] = None


class FeePaymentCreateRequest(BaseModel):
    student_id: int
    amount_paid: float
    payment_method: str = "Bank Transfer"
    reference_code: Optional[str] = None
    notes: Optional[str] = None


class FeeReminderRequest(BaseModel):
    student_id: int
    channel: str = "WHATSAPP"


class DisciplineCreateRequest(BaseModel):
    student_id: int
    category: str = "CONDUCT"
    severity: str = "MINOR"
    description: str
    action_taken: Optional[str] = None


# ---------------------------------------------------------------------------
# Public & Authentication Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "Katheer School Portal API"}


@app.get("/api/schools/public/{school_code}")
def get_public_school(school_code: str, db: Session = Depends(get_db)):
    clean = (school_code or "").strip().upper()
    school = db.query(School).filter(School.school_code == clean).first()
    if not school:
        raise HTTPException(status_code=404, detail="School not found.")
    return {
        "id": school.id,
        "school_code": school.school_code,
        "name": school.name,
        "motto": school.motto,
        "address": school.address,
        "phone": school.phone,
        "logo_data": school.logo_data,
        "current_session": school.current_session,
        "current_term": school.current_term,
    }


@app.post("/api/auth/staff-login")
def staff_login(payload: StaffLoginRequest, db: Session = Depends(get_db)):
    code = payload.school_code.strip().upper()
    ident = payload.identifier.strip()
    secret = payload.pin_or_password.strip()

    school = db.query(School).filter(School.school_code == code).first()
    if not school or not school.is_active:
        raise HTTPException(status_code=401, detail="Invalid school code or inactive school.")

    user = (
        db.query(User)
        .filter(
            User.school_id == school.id,
            User.is_deleted == False,  # noqa: E712
            (User.email.ilike(ident))
            | (User.staff_or_admission_code.ilike(ident))
            | (User.full_name.ilike(ident)),
        )
        .first()
    )
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid staff credentials.")

    pin_match = bool(user.custom_pin_code and secret == user.custom_pin_code)
    pwd_match = verify_secret(secret, user.password_hash)
    if not (pin_match or pwd_match):
        raise HTTPException(status_code=401, detail="Invalid PIN or password.")

    user.last_login_at = datetime.utcnow()
    db.commit()

    role_lower = (user.role or "teacher").lower()
    is_super = role_lower == "super_admin"
    token = create_access_token(
        {
            "mode": "staff",
            "user_id": user.id,
            "school_id": school.id,
            "role": role_lower,
            "is_super_admin": is_super,
            "full_name": user.full_name,
        }
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "mode": "staff",
        "user": {
            "id": user.id,
            "school_id": school.id,
            "full_name": user.full_name,
            "role": role_lower,
            "is_super_admin": is_super,
            "staff_or_admission_code": user.staff_or_admission_code,
        },
        "school": serialize_school(school),
    }


@app.post("/api/auth/student-parent-login")
def student_parent_login(payload: StudentParentLoginRequest, db: Session = Depends(get_db)):
    code = payload.school_code.strip().upper()
    adm_no = payload.admission_number.strip()
    pin = (payload.result_pin or "").strip()

    school = db.query(School).filter(School.school_code == code).first()
    if not school or not school.is_active:
        raise HTTPException(status_code=401, detail="Invalid school code.")

    student = (
        db.query(Student)
        .filter(Student.school_id == school.id, Student.admission_number.ilike(adm_no))
        .first()
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student admission number not found.")

    if student.result_pin and student.result_pin_active:
        if not pin or pin != student.result_pin:
            raise HTTPException(status_code=401, detail="Valid active Result PIN is required.")

    class_name = student.school_class.name if student.school_class else None
    token = create_access_token(
        {
            "mode": "student_parent",
            "student_id": student.id,
            "school_id": school.id,
            "role": "parent",
            "full_name": student.full_name,
        }
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "mode": "student_parent",
        "student": {
            "id": student.id,
            "school_id": school.id,
            "class_id": student.class_id,
            "class_name": class_name,
            "admission_number": student.admission_number,
            "full_name": student.full_name,
        },
        "school": serialize_school(school),
    }


# ---------------------------------------------------------------------------
# Schools & Subscription Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/schools")
def list_schools(
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    if is_super_admin(session):
        schools = db.query(School).order_by(School.id.asc()).all()
        return [serialize_school(s) for s in schools]
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    return [serialize_school(school)] if school else []


@app.post("/api/schools", status_code=201)
def create_school(
    payload: SchoolCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("super_admin", "admin")),
):
    raw_code = (payload.school_code or payload.code or "").strip().upper()
    if not raw_code:
        raise HTTPException(status_code=400, detail="School code is required.")
    if db.query(School).filter(School.school_code == raw_code).first():
        raise HTTPException(status_code=400, detail="School code already exists.")

    school = School(
        school_code=raw_code,
        name=payload.name.strip(),
        motto=payload.motto,
        address=payload.address,
        phone=payload.phone,
        email=payload.email,
        logo_data=payload.logo_data,
        billing_currency=(payload.billing_currency or "NGN").upper(),
        annual_price_usd=Decimal(str(payload.annual_price_usd)),
        annual_price_ngn=Decimal(str(payload.annual_price_ngn)),
        license_status="ACTIVE",
        license_expires_at=datetime.utcnow() + timedelta(days=max(1, payload.license_days)),
        is_active=True,
    )
    db.add(school)
    db.flush()

    admin_full_name = (payload.admin_full_name or payload.admin_name or "School Administrator").strip()
    admin_user = User(
        school_id=school.id,
        full_name=admin_full_name,
        email=payload.email,
        phone=payload.phone,
        staff_or_admission_code=f"{raw_code}-ADM",
        role="admin",
        custom_pin_code=payload.admin_pin,
        password_hash=hash_secret(payload.admin_pin),
        is_active=True,
    )
    db.add(admin_user)
    record_audit(db, school.id, session, "CREATE_SCHOOL", "school", school.id, f"Created school {school.name}")
    db.commit()
    db.refresh(school)
    return serialize_school(school)


@app.put("/api/schools/{school_id}/branding")
def update_school_branding(
    school_id: int,
    payload: SchoolBrandingUpdateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("super_admin", "admin")),
):
    target_id = resolve_school_id(session, school_id)
    school = db.query(School).filter(School.id == target_id).first()
    if not school:
        raise HTTPException(status_code=404, detail="School not found.")

    for field in [
        "name",
        "motto",
        "address",
        "phone",
        "email",
        "logo_data",
        "current_session",
        "current_term",
        "closing_date",
        "resumption_date",
    ]:
        val = getattr(payload, field)
        if val is not None:
            setattr(school, field, val)

    record_audit(db, school.id, session, "UPDATE_SCHOOL_BRANDING", "school", school.id, "Updated school settings")
    db.commit()
    db.refresh(school)
    return serialize_school(school)


@app.post("/api/schools/{school_id}/subscription")
def renew_school_subscription(
    school_id: int,
    payload: SubscriptionRenewRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("super_admin", "admin")),
):
    target_id = resolve_school_id(session, school_id)
    school = db.query(School).filter(School.id == target_id).first()
    if not school:
        raise HTTPException(status_code=404, detail="School not found.")

    if payload.annual_price_ngn is not None:
        school.annual_price_ngn = Decimal(str(payload.annual_price_ngn))
    if payload.annual_price_usd is not None:
        school.annual_price_usd = Decimal(str(payload.annual_price_usd))

    base_dt = school.license_expires_at if (school.license_expires_at and school.license_expires_at > datetime.utcnow()) else datetime.utcnow()
    school.license_expires_at = base_dt + timedelta(days=max(1, payload.add_days))
    school.license_status = "ACTIVE"

    amt = payload.payment_amount
    if amt is None:
        amt = float(school.annual_price_ngn if school.billing_currency == "NGN" else school.annual_price_usd)

    payment = SubscriptionPayment(
        school_id=school.id,
        amount=Decimal(str(amt)),
        currency=school.billing_currency or "NGN",
        days_added=payload.add_days,
        payment_method=payload.payment_method,
        reference_code=payload.reference_code,
        notes=payload.notes,
        recorded_by_user_id=session.get("user_id"),
    )
    db.add(payment)
    record_audit(
        db,
        school.id,
        session,
        "RENEW_SUBSCRIPTION",
        "subscription",
        school.id,
        f"Added {payload.add_days} days ({amt} {school.billing_currency})",
    )
    db.commit()
    db.refresh(school)
    return serialize_school(school)


# ---------------------------------------------------------------------------
# Staff, Classes & Subjects Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/staff")
def list_staff(
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "bursar", "super_admin")),
):
    school_id = resolve_school_id(session)
    users = (
        db.query(User)
        .filter(User.school_id == school_id, User.is_deleted == False)  # noqa: E712
        .order_by(User.id.asc())
        .all()
    )
    if not is_super_admin(session):
        users = [u for u in users if (u.role or "").lower() != "super_admin"]
    return [
        {
            "id": u.id,
            "school_id": u.school_id,
            "full_name": u.full_name,
            "email": u.email,
            "phone": u.phone,
            "staff_or_admission_code": u.staff_or_admission_code,
            "role": u.role,
            "custom_pin_code": u.custom_pin_code,
            "is_active": u.is_active,
        }
        for u in users
    ]


@app.post("/api/staff", status_code=201)
def create_staff(
    payload: StaffCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    user = User(
        school_id=school_id,
        full_name=payload.full_name.strip(),
        role=payload.role.strip().lower(),
        custom_pin_code=payload.custom_pin_code.strip(),
        password_hash=hash_secret(payload.custom_pin_code.strip()),
        staff_or_admission_code=payload.staff_or_admission_code,
        email=payload.email,
        phone=payload.phone,
        is_active=True,
    )
    db.add(user)
    record_audit(db, school_id, session, "CREATE_STAFF", "user", None, f"Created staff {user.full_name} ({user.role})")
    db.commit()
    db.refresh(user)
    return {
        "id": user.id,
        "full_name": user.full_name,
        "role": user.role,
        "custom_pin_code": user.custom_pin_code,
        "is_active": user.is_active,
    }


@app.put("/api/staff/{user_id}")
def update_staff(
    user_id: int,
    payload: StaffUpdateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    user = db.query(User).filter(User.id == user_id, User.school_id == school_id, User.is_deleted == False).first()  # noqa: E712
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role is not None:
        user.role = payload.role.strip().lower()
    if payload.custom_pin_code is not None:
        user.custom_pin_code = payload.custom_pin_code.strip()
        user.password_hash = hash_secret(payload.custom_pin_code.strip())
    if payload.is_active is not None:
        user.is_active = payload.is_active
    db.commit()
    return {"id": user.id, "is_active": user.is_active}


@app.delete("/api/staff/{user_id}")
def delete_staff(
    user_id: int,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    user = db.query(User).filter(User.id == user_id, User.school_id == school_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    user.is_deleted = True
    user.is_active = False
    user.deleted_at = datetime.utcnow()
    db.commit()
    return {"deleted": True, "id": user_id}


@app.get("/api/classes")
def list_classes(
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    classes = db.query(SchoolClass).filter(SchoolClass.school_id == school_id, SchoolClass.is_active == True).order_by(SchoolClass.id.asc()).all()  # noqa: E712
    return [
        {
            "id": c.id,
            "school_id": c.school_id,
            "name": c.name,
            "section": c.section,
            "capacity": c.capacity,
            "form_teacher_id": c.form_teacher_id,
        }
        for c in classes
    ]


@app.post("/api/classes", status_code=201)
def create_class(
    payload: ClassCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    cls = SchoolClass(
        school_id=school_id,
        name=payload.name.strip(),
        section=payload.section.strip() or "JSS",
        capacity=payload.capacity,
        form_teacher_id=payload.form_teacher_id,
        is_active=True,
    )
    db.add(cls)
    record_audit(db, school_id, session, "CREATE_CLASS", "class", None, f"Created class {cls.name}")
    db.commit()
    db.refresh(cls)
    return {"id": cls.id, "name": cls.name, "section": cls.section, "capacity": cls.capacity}


@app.get("/api/subjects")
def list_subjects(
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    subjects = db.query(Subject).filter(Subject.school_id == school_id, Subject.is_active == True).order_by(Subject.id.asc()).all()  # noqa: E712
    return [
        {
            "id": s.id,
            "school_id": s.school_id,
            "class_id": s.class_id,
            "name": s.name,
            "code": s.code,
            "teacher_id": s.teacher_id,
            "max_score": s.max_score,
        }
        for s in subjects
    ]


@app.post("/api/subjects", status_code=201)
def create_subject(
    payload: SubjectCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    subj = Subject(
        school_id=school_id,
        class_id=payload.class_id,
        name=payload.name.strip(),
        code=(payload.code or "").strip().upper() or None,
        teacher_id=payload.teacher_id,
        max_score=payload.max_score,
        is_active=True,
    )
    db.add(subj)
    record_audit(db, school_id, session, "CREATE_SUBJECT", "subject", None, f"Created subject {subj.name}")
    db.commit()
    db.refresh(subj)
    return {"id": subj.id, "name": subj.name, "code": subj.code, "class_id": subj.class_id, "max_score": subj.max_score}


@app.post("/api/subjects/batch", status_code=201)
def create_subjects_batch(
    payload: BatchSubjectCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    school_id = resolve_school_id(session, payload.school_id)
    created = []
    for item in payload.subjects:
        subj = Subject(
            school_id=school_id,
            class_id=item.class_id if item.class_id is not None else payload.class_id,
            name=item.name.strip(),
            code=(item.code or "").strip().upper() or None,
            teacher_id=item.teacher_id,
            max_score=item.max_score,
            is_active=True,
        )
        db.add(subj)
        created.append(subj)
    db.flush()
    record_audit(
        db,
        school_id=school_id,
        session=session,
        action="BATCH_CREATE_SUBJECTS",
        entity_type="subject",
        entity_id="batch",
        details=f"Created {len(created)} subjects",
    )
    db.commit()
    return {
        "created_count": len(created),
        "subjects": [
            {
                "id": s.id,
                "school_id": s.school_id,
                "class_id": s.class_id,
                "name": s.name,
                "code": s.code,
                "max_score": s.max_score,
                "is_active": s.is_active,
            }
            for s in created
        ],
    }


# ---------------------------------------------------------------------------
# Students, Lifecycle, Report Card Locks & PIN Management Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/students")
def list_students(
    class_id: Optional[int] = None,
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    q = db.query(Student).filter(Student.school_id == school_id)
    if class_id:
        q = q.filter(Student.class_id == class_id)
    students = q.order_by(Student.id.asc()).all()
    class_map = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == school_id).all()}
    return [serialize_student(s, class_map.get(s.class_id)) for s in students]


@app.post("/api/students", status_code=201)
def create_student(
    payload: StudentCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "bursar", "super_admin")),
):
    school_id = resolve_school_id(session)
    adm = payload.admission_number.strip()
    existing = db.query(Student).filter(Student.school_id == school_id, Student.admission_number == adm).first()
    if existing:
        raise HTTPException(status_code=400, detail="Admission number already exists in this school.")

    st = Student(
        school_id=school_id,
        class_id=payload.class_id,
        admission_number=adm,
        full_name=payload.full_name.strip(),
        gender=payload.gender,
        date_of_birth=payload.date_of_birth,
        passport_data=payload.passport_data,
        parent_name=payload.parent_name,
        parent_phone=payload.parent_phone,
        parent_whatsapp=payload.parent_whatsapp or payload.parent_phone,
        parent_email=payload.parent_email,
        result_pin=f"{secrets.randbelow(9000) + 1000}",
        result_pin_active=False,
        cbt_pin=f"{secrets.randbelow(9000) + 1000}",
        cbt_pin_active=False,
        report_card_locked=False,
        lifecycle_status="ACTIVE",
    )
    db.add(st)
    db.flush()
    record_audit(db, school_id, session, "ENROLL_STUDENT", "student", st.id, f"Enrolled {st.full_name} ({st.admission_number})")
    db.commit()
    db.refresh(st)
    return serialize_student(st)


@app.post("/api/students/{student_id}/lifecycle")
def update_student_lifecycle(
    student_id: int,
    payload: StudentLifecycleRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "bursar", "super_admin")),
):
    school_id = resolve_school_id(session)
    st = db.query(Student).filter(Student.id == student_id, Student.school_id == school_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")

    from_class = st.class_id
    next_status = payload.lifecycle_status.strip().upper()
    st.lifecycle_status = next_status
    st.status_reason = payload.remarks
    st.status_changed_at = datetime.utcnow()
    if payload.to_class_id is not None:
        st.class_id = payload.to_class_id

    school = db.query(School).filter(School.id == school_id).first()
    db.add(
        StudentLifecycleEvent(
            school_id=school_id,
            student_id=st.id,
            event_type=next_status,
            from_class_id=from_class,
            to_class_id=st.class_id,
            session_label=school.current_session if school else "2026/2027",
            term_label=school.current_term if school else "First Term",
            remarks=payload.remarks,
            actor_user_id=session.get("user_id"),
        )
    )
    db.commit()
    return serialize_student(st)


@app.get("/api/report-cards/locks")
def get_report_card_locks(
    class_id: Optional[int] = None,
    school_id: Optional[int] = None,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "super_admin")),
):
    target_school_id = resolve_school_id(session, school_id)
    school = db.query(School).filter(School.id == target_school_id).first()
    sess_label = school.current_session if school else "2026/2027"
    term_label = school.current_term if school else "First Term"

    q = db.query(Student).filter(Student.school_id == target_school_id)
    if class_id:
        q = q.filter(Student.class_id == class_id)
    students = q.order_by(Student.full_name.asc()).all()

    locks = (
        db.query(ReportCardLock)
        .filter(
            ReportCardLock.school_id == target_school_id,
            ReportCardLock.session_label == sess_label,
            ReportCardLock.term_label == term_label,
        )
        .all()
    )
    lock_map = {lk.student_id: lk for lk in locks}

    items = []
    for st in students:
        lk = lock_map.get(st.id)
        is_locked = lk.is_locked if lk is not None else bool(st.report_card_locked)
        items.append(
            {
                "student_id": st.id,
                "admission_number": st.admission_number,
                "full_name": st.full_name,
                "class_id": st.class_id,
                "is_locked": is_locked,
                "reason": lk.reason if lk else None,
                "session_label": sess_label,
                "term_label": term_label,
            }
        )

    return {"session_label": sess_label, "term_label": term_label, "locks": items}


@app.post("/api/report-cards/lock")
def set_report_card_lock(
    payload: ReportCardLockRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    target_school_id = resolve_school_id(session, payload.school_id)
    school = db.query(School).filter(School.id == target_school_id).first()
    sess_label = payload.session_label or (school.current_session if school else "2026/2027")
    term_label = payload.term_label or (school.current_term if school else "First Term")

    q = db.query(Student).filter(Student.school_id == target_school_id)
    if payload.student_id is not None:
        q = q.filter(Student.id == payload.student_id)
    elif payload.class_id is not None:
        q = q.filter(Student.class_id == payload.class_id)

    students = q.all()
    if not students:
        raise HTTPException(status_code=404, detail="No matching students found for lock operation.")

    actor_id = session.get("user_id")
    for st in students:
        st.report_card_locked = payload.is_locked
        existing = (
            db.query(ReportCardLock)
            .filter(
                ReportCardLock.school_id == target_school_id,
                ReportCardLock.student_id == st.id,
                ReportCardLock.session_label == sess_label,
                ReportCardLock.term_label == term_label,
            )
            .first()
        )
        if existing:
            existing.is_locked = payload.is_locked
            existing.reason = payload.reason
            existing.updated_by_user_id = actor_id
            existing.updated_at = datetime.utcnow()
        else:
            db.add(
                ReportCardLock(
                    school_id=target_school_id,
                    student_id=st.id,
                    class_id=st.class_id,
                    session_label=sess_label,
                    term_label=term_label,
                    is_locked=payload.is_locked,
                    reason=payload.reason,
                    updated_by_user_id=actor_id,
                )
            )

    scope_desc = (
        f"student_id={payload.student_id}"
        if payload.student_id is not None
        else f"class_id={payload.class_id}"
        if payload.class_id is not None
        else "whole_school"
    )
    record_audit(
        db,
        school_id=target_school_id,
        session=session,
        action="REPORT_CARD_LOCK_UPDATE",
        entity_type="report_card",
        entity_id=scope_desc,
        details=f"is_locked={payload.is_locked} ({scope_desc}, {sess_label} {term_label})",
    )
    db.commit()
    return {
        "updated_count": len(students),
        "is_locked": payload.is_locked,
        "scope": scope_desc,
    }


@app.post("/api/pins/generate")
def generate_pins(
    payload: PinGenerateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    target_school_id = resolve_school_id(session, payload.school_id)
    q = db.query(Student).filter(Student.school_id == target_school_id)
    if payload.class_id:
        q = q.filter(Student.class_id == payload.class_id)
    students = q.all()

    pin_type = (payload.pin_type or "both").lower()
    count = 0
    for st in students:
        if pin_type in ("result", "both") and not st.result_pin:
            st.result_pin = f"{secrets.randbelow(9000) + 1000}"
        if pin_type in ("cbt", "both") and not st.cbt_pin:
            st.cbt_pin = f"{secrets.randbelow(9000) + 1000}"
        count += 1

    db.commit()
    return {"updated": count, "message": f"Generated PINs for {count} student(s)."}


@app.post("/api/pins/toggle")
def toggle_pins(
    payload: PinToggleRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    target_school_id = resolve_school_id(session, payload.school_id)
    q = db.query(Student).filter(Student.school_id == target_school_id)
    if payload.student_ids:
        q = q.filter(Student.id.in_(payload.student_ids))
    elif payload.class_id:
        q = q.filter(Student.class_id == payload.class_id)

    students = q.all()
    for st in students:
        if isinstance(payload.result_pin_active, bool):
            st.result_pin_active = payload.result_pin_active
        if isinstance(payload.cbt_pin_active, bool):
            st.cbt_pin_active = payload.cbt_pin_active

    db.commit()
    return {"updated": len(students)}


@app.get("/api/pins/slips")
def get_pin_slips(
    school_id: Optional[int] = None,
    class_id: Optional[int] = None,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    target_school_id = resolve_school_id(session, school_id)
    q = db.query(Student).filter(Student.school_id == target_school_id)
    if class_id:
        q = q.filter(Student.class_id == class_id)
    students = q.order_by(Student.full_name.asc()).all()
    class_map = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == target_school_id).all()}
    return {
        "slips": [
            {
                "id": s.id,
                "full_name": s.full_name,
                "admission_number": s.admission_number,
                "class_id": s.class_id,
                "class_name": class_map.get(s.class_id, ""),
                "result_pin": s.result_pin,
                "result_pin_active": bool(s.result_pin_active),
                "cbt_pin": s.cbt_pin,
                "cbt_pin_active": bool(s.cbt_pin_active),
            }
            for s in students
        ]
    }


# ---------------------------------------------------------------------------
# Gate & Classroom Tracking Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/gate-logs")
def list_gate_logs(
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "bursar", "super_admin")),
):
    school_id = resolve_school_id(session)
    logs = db.query(StaffGateLog).filter(StaffGateLog.school_id == school_id).order_by(StaffGateLog.id.desc()).limit(100).all()
    user_map = {u.id: u.full_name for u in db.query(User).filter(User.school_id == school_id).all()}
    return [
        {
            "id": g.id,
            "staff_user_id": g.staff_user_id,
            "staff_name": user_map.get(g.staff_user_id, f"Staff #{g.staff_user_id}"),
            "log_date": g.log_date,
            "session_label": g.session_label,
            "term_label": g.term_label,
            "sign_in_time": g.sign_in_time,
            "sign_out_time": g.sign_out_time,
            "status": g.status,
        }
        for g in logs
    ]


@app.post("/api/gate-logs/action", status_code=201)
def record_gate_action(
    payload: GateActionRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    now = datetime.utcnow()
    today_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M:%S")
    action = payload.action.strip().upper()

    existing = (
        db.query(StaffGateLog)
        .filter(
            StaffGateLog.school_id == school_id,
            StaffGateLog.staff_user_id == payload.staff_user_id,
            StaffGateLog.log_date == today_str,
            StaffGateLog.sign_out_time.is_(None),
        )
        .order_by(StaffGateLog.id.desc())
        .first()
    )

    if action == "SIGN_OUT":
        if not existing:
            raise HTTPException(status_code=400, detail="No active sign-in record found for today.")
        existing.sign_out_time = time_str
        existing.status = "SIGNED_OUT"
        db.commit()
        return {"id": existing.id, "status": existing.status}

    log = StaffGateLog(
        school_id=school_id,
        staff_user_id=payload.staff_user_id,
        recorded_by_admin_id=session.get("user_id"),
        log_date=today_str,
        session_label=school.current_session if school else "2026/2027",
        term_label=school.current_term if school else "First Term",
        sign_in_time=time_str,
        status="SIGNED_IN",
        notes=payload.notes,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return {"id": log.id, "status": log.status}


@app.get("/api/classroom-logs")
def list_classroom_logs(
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "bursar", "super_admin")),
):
    school_id = resolve_school_id(session)
    logs = db.query(ClassSessionLog).filter(ClassSessionLog.school_id == school_id).order_by(ClassSessionLog.id.desc()).limit(100).all()
    user_map = {u.id: u.full_name for u in db.query(User).filter(User.school_id == school_id).all()}
    class_map = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == school_id).all()}
    subj_map = {s.id: s.name for s in db.query(Subject).filter(Subject.school_id == school_id).all()}
    return [
        {
            "id": r.id,
            "teacher_name": user_map.get(r.teacher_id, f"Teacher #{r.teacher_id}"),
            "class_name": class_map.get(r.class_id, f"Class #{r.class_id}"),
            "subject_name": subj_map.get(r.subject_id, "General"),
            "log_date": r.log_date,
            "entered_at_time": r.entered_at_time,
            "exited_at_time": r.exited_at_time,
            "session_label": r.session_label,
            "term_label": r.term_label,
            "topic_taught": r.topic_taught,
            "is_open": bool(r.is_open),
        }
        for r in logs
    ]


@app.post("/api/classroom-logs/enter", status_code=201)
def enter_classroom(
    payload: ClassroomEnterRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    now = datetime.utcnow()
    entry = ClassSessionLog(
        school_id=school_id,
        teacher_id=session.get("user_id") or 1,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        logged_by_user_id=session.get("user_id"),
        log_date=now.strftime("%Y-%m-%d"),
        session_label=school.current_session if school else "2026/2027",
        term_label=school.current_term if school else "First Term",
        entered_at_time=now.strftime("%H:%M:%S"),
        topic_taught=payload.topic_taught,
        is_open=True,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return {"id": entry.id, "is_open": entry.is_open}


@app.post("/api/classroom-logs/exit")
def exit_classroom(
    payload: ClassroomExitRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "super_admin")),
):
    school_id = resolve_school_id(session)
    entry = db.query(ClassSessionLog).filter(ClassSessionLog.id == payload.session_log_id, ClassSessionLog.school_id == school_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Classroom session log not found.")
    entry.exited_at_time = datetime.utcnow().strftime("%H:%M:%S")
    entry.is_open = False
    db.commit()
    return {"id": entry.id, "is_open": entry.is_open}


# ---------------------------------------------------------------------------
# Timetable, Scheme of Work & Lesson Notes Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/timetable")
def list_timetable(
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    slots = db.query(TimetableSlot).filter(TimetableSlot.school_id == school_id).order_by(TimetableSlot.id.asc()).all()
    return [
        {
            "id": t.id,
            "day_of_week": t.day_of_week,
            "period_number": t.period_number,
            "class_id": t.class_id,
            "subject_id": t.subject_id,
            "start_time": t.start_time,
            "end_time": t.end_time,
        }
        for t in slots
    ]


@app.post("/api/timetable", status_code=201)
def create_timetable_slot(
    payload: TimetableCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    slot = TimetableSlot(
        school_id=school_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        teacher_id=payload.teacher_id or session.get("user_id"),
        day_of_week=payload.day_of_week,
        period_number=payload.period_number,
        period_label=payload.period_label,
        start_time=payload.start_time,
        end_time=payload.end_time,
        session_label=school.current_session if school else "2026/2027",
        term_label=school.current_term if school else "First Term",
    )
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return {"id": slot.id}


@app.get("/api/scheme-of-work")
def list_scheme(
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    items = db.query(SchemeOfWorkItem).filter(SchemeOfWorkItem.school_id == school_id).order_by(SchemeOfWorkItem.week_number.asc()).all()
    return [{"id": i.id, "week_number": i.week_number, "topic": i.topic, "status": i.status} for i in items]


@app.get("/api/lesson-notes")
def list_lesson_notes(
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    notes = db.query(LessonNote).filter(LessonNote.school_id == school_id).order_by(LessonNote.id.desc()).all()
    return [
        {
            "id": n.id,
            "week_number": n.week_number,
            "title": n.title,
            "content": n.content,
            "vp_status": n.vp_status,
            "vp_remark": n.vp_remark,
        }
        for n in notes
    ]


@app.post("/api/lesson-notes", status_code=201)
def create_lesson_note(
    payload: LessonNoteCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "teacher", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    note = LessonNote(
        school_id=school_id,
        scheme_item_id=payload.scheme_item_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        teacher_id=session.get("user_id") or 1,
        session_label=school.current_session if school else "2026/2027",
        term_label=school.current_term if school else "First Term",
        week_number=payload.week_number,
        title=payload.title.strip(),
        content=payload.content.strip(),
        vp_status="SUBMITTED",
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return {"id": note.id, "vp_status": note.vp_status}


@app.post("/api/lesson-notes/{note_id}/review")
def review_lesson_note(
    note_id: int,
    payload: LessonNoteReviewRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("vp", "admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    note = db.query(LessonNote).filter(LessonNote.id == note_id, LessonNote.school_id == school_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="Lesson note not found.")
    note.vp_status = payload.vp_status.upper()
    note.vp_remark = payload.vp_remark
    note.reviewed_by_vp_id = session.get("user_id")
    note.reviewed_at = datetime.utcnow()
    db.commit()
    return {"id": note.id, "vp_status": note.vp_status}


# ---------------------------------------------------------------------------
# CBT Exams, Questions, PIN Verification, Submission & Results Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/cbt/tests")
def list_cbt_tests(
    class_id: Optional[int] = None,
    student_view: bool = False,
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    q = db.query(CbtTest).filter(CbtTest.school_id == school_id)
    if class_id:
        q = q.filter(CbtTest.class_id == class_id)
    if student_view:
        q = q.filter(CbtTest.is_active == True, CbtTest.is_locked == False)  # noqa: E712

    tests = q.order_by(CbtTest.id.desc()).all()
    out = []
    for t in tests:
        qs = db.query(CbtQuestion).filter(CbtQuestion.cbt_test_id == t.id).order_by(CbtQuestion.question_order.asc(), CbtQuestion.id.asc()).all()
        out.append(
            {
                "id": t.id,
                "school_id": t.school_id,
                "class_id": t.class_id,
                "subject_id": t.subject_id,
                "title": t.title,
                "exam_type": t.exam_type,
                "duration_minutes": t.duration_minutes,
                "total_marks": float(t.total_marks or 0),
                "sync_target": t.sync_target,
                "is_active": bool(t.is_active),
                "is_locked": bool(t.is_locked),
                "question_count": len(qs),
                "questions": [
                    {
                        "id": item.id,
                        "question_order": item.question_order,
                        "question_text": item.question_text,
                        "option_a": item.option_a,
                        "option_b": item.option_b,
                        "option_c": item.option_c,
                        "option_d": item.option_d,
                        "marks": float(item.marks or 1),
                    }
                    for item in qs
                ],
            }
        )
    return out


@app.post("/api/cbt/tests", status_code=201)
def create_cbt_test(
    payload: CbtTestCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("teacher", "vp", "admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    test = CbtTest(
        school_id=school_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        created_by_teacher_id=session.get("user_id") or 1,
        title=payload.title.strip(),
        exam_type=payload.exam_type,
        session_label=school.current_session if school else "2026/2027",
        term_label=school.current_term if school else "First Term",
        duration_minutes=payload.duration_minutes,
        sync_target=payload.sync_target,
        show_result_immediately=payload.show_result_immediately,
        is_active=False,
        is_locked=True,
    )
    db.add(test)
    db.commit()
    db.refresh(test)
    return {"id": test.id, "title": test.title}


@app.post("/api/cbt/tests/{test_id}/questions", status_code=201)
def add_cbt_question(
    test_id: int,
    payload: CbtQuestionCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("teacher", "vp", "admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    test = db.query(CbtTest).filter(CbtTest.id == test_id, CbtTest.school_id == school_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="CBT test not found.")

    marks_dec = Decimal(str(payload.marks))
    q = CbtQuestion(
        cbt_test_id=test.id,
        question_order=payload.question_order,
        question_text=payload.question_text.strip(),
        option_a=payload.option_a.strip(),
        option_b=payload.option_b.strip(),
        option_c=payload.option_c.strip(),
        option_d=payload.option_d.strip(),
        correct_option=(payload.correct_option or "A").strip().upper(),
        marks=marks_dec,
    )
    db.add(q)
    test.total_marks = Decimal(str(test.total_marks or 0)) + marks_dec
    db.commit()
    db.refresh(q)
    return {"id": q.id, "question_text": q.question_text}


@app.post("/api/cbt/tests/{test_id}/admin-control")
def cbt_admin_control(
    test_id: int,
    payload: CbtAdminControlRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    test = db.query(CbtTest).filter(CbtTest.id == test_id, CbtTest.school_id == school_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="CBT test not found.")

    if isinstance(payload.is_active, bool):
        test.is_active = payload.is_active
    if isinstance(payload.is_locked, bool):
        test.is_locked = payload.is_locked

    db.commit()
    return {"id": test.id, "is_active": test.is_active, "is_locked": test.is_locked}


@app.post("/api/cbt/verify-pin")
def verify_cbt_pin(payload: CbtVerifyPinRequest, db: Session = Depends(get_db)):
    school = None
    if payload.school_id:
        school = db.query(School).filter(School.id == payload.school_id).first()
    elif payload.school_code:
        school = db.query(School).filter(School.school_code == payload.school_code.strip().upper()).first()
    if not school:
        raise HTTPException(status_code=404, detail="School not found.")

    student = (
        db.query(Student)
        .filter(Student.school_id == school.id, Student.admission_number.ilike(payload.admission_number.strip()))
        .first()
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    if not student.cbt_pin_active or not student.cbt_pin or payload.cbt_pin.strip() != student.cbt_pin:
        raise HTTPException(status_code=401, detail="Invalid or inactive CBT PIN.")

    test = None
    if payload.test_id:
        test = db.query(CbtTest).filter(CbtTest.id == payload.test_id, CbtTest.school_id == school.id).first()
    if not test:
        test = (
            db.query(CbtTest)
            .filter(CbtTest.school_id == school.id, CbtTest.is_active == True, CbtTest.is_locked == False)  # noqa: E712
            .order_by(CbtTest.id.desc())
            .first()
        )
    if not test or not test.is_active or test.is_locked:
        raise HTTPException(status_code=400, detail="CBT exam is currently locked or inactive.")

    questions = (
        db.query(CbtQuestion)
        .filter(CbtQuestion.cbt_test_id == test.id)
        .order_by(CbtQuestion.question_order.asc(), CbtQuestion.id.asc())
        .all()
    )

    return {
        "verified": True,
        "student": {"id": student.id, "full_name": student.full_name, "admission_number": student.admission_number},
        "test": {
            "id": test.id,
            "title": test.title,
            "duration_minutes": test.duration_minutes,
            "total_marks": float(test.total_marks or 0),
        },
        "questions": [
            {
                "id": q.id,
                "question_order": q.question_order,
                "question_text": q.question_text,
                "option_a": q.option_a,
                "option_b": q.option_b,
                "option_c": q.option_c,
                "option_d": q.option_d,
                "marks": float(q.marks or 1),
            }
            for q in questions
        ],
    }


@app.post("/api/cbt/tests/{test_id}/submit")
def submit_cbt_test(
    test_id: int,
    payload: CbtSubmitRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    test = db.query(CbtTest).filter(CbtTest.id == test_id, CbtTest.school_id == school_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="CBT test not found.")

    student = db.query(Student).filter(Student.id == payload.student_id, Student.school_id == school_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    questions = db.query(CbtQuestion).filter(CbtQuestion.cbt_test_id == test.id).all()
    q_map = {q.id: q for q in questions}
    answer_map = {a.question_id: (a.selected_option or "").strip().upper() for a in payload.answers}

    total_marks = sum((Decimal(str(q.marks or 1)) for q in questions), Decimal("0.00"))
    score_obtained = Decimal("0.00")
    graded_rows = []

    for q in questions:
        chosen = answer_map.get(q.id) or None
        correct = (q.correct_option or "").strip().upper()
        is_right = bool(chosen and chosen == correct)
        marks_q = Decimal(str(q.marks or 1)) if is_right else Decimal("0.00")
        score_obtained += marks_q
        graded_rows.append((q.id, chosen, is_right, marks_q))

    pct = Decimal("0.00")
    if total_marks > 0:
        pct = ((score_obtained / total_marks) * Decimal("100.00")).quantize(Decimal("0.01"))

    attempt = (
        db.query(CbtAttempt)
        .filter(CbtAttempt.cbt_test_id == test.id, CbtAttempt.student_id == student.id)
        .first()
    )
    if not attempt:
        attempt = CbtAttempt(
            school_id=school_id,
            cbt_test_id=test.id,
            student_id=student.id,
        )
        db.add(attempt)
        db.flush()

    attempt.score_obtained = score_obtained
    attempt.total_marks = total_marks
    attempt.percentage = pct
    attempt.status = "SUBMITTED"
    attempt.submitted_at = datetime.utcnow()

    db.query(CbtAnswer).filter(CbtAnswer.attempt_id == attempt.id).delete()
    for q_id, chosen, is_right, marks_q in graded_rows:
        db.add(
            CbtAnswer(
                attempt_id=attempt.id,
                question_id=q_id,
                selected_option=chosen,
                is_correct=is_right,
                marks_awarded=marks_q,
            )
        )

    db.commit()
    return {
        "attempt_id": attempt.id,
        "score_obtained": float(score_obtained),
        "total_marks": float(total_marks),
        "percentage": float(pct),
        "status": attempt.status,
    }


@app.get("/api/cbt/results")
def list_cbt_results(
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    test_id: Optional[int] = None,
    school_id: Optional[int] = None,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("teacher", "vp", "admin", "super_admin")),
):
    target_school_id = resolve_school_id(session, school_id)

    query = (
        db.query(CbtAttempt, CbtTest, Student, SchoolClass, Subject)
        .join(CbtTest, CbtAttempt.cbt_test_id == CbtTest.id)
        .join(Student, CbtAttempt.student_id == Student.id)
        .outerjoin(SchoolClass, Student.class_id == SchoolClass.id)
        .outerjoin(Subject, CbtTest.subject_id == Subject.id)
        .filter(CbtAttempt.school_id == target_school_id)
    )

    if test_id:
        query = query.filter(CbtAttempt.cbt_test_id == test_id)
    if class_id:
        query = query.filter((CbtTest.class_id == class_id) | (Student.class_id == class_id))
    if subject_id:
        query = query.filter(CbtTest.subject_id == subject_id)

    rows = query.order_by(CbtAttempt.submitted_at.desc(), CbtAttempt.id.desc()).all()
    results = []
    for attempt, test, student, sclass, subj in rows:
        results.append(
            {
                "attempt_id": attempt.id,
                "test_id": test.id,
                "test_title": test.title,
                "exam_type": test.exam_type,
                "class_id": student.class_id or test.class_id,
                "class_name": sclass.name if sclass else f"Class #{student.class_id or test.class_id}",
                "subject_id": test.subject_id,
                "subject_name": subj.name if subj else f"Subject #{test.subject_id}",
                "student_id": student.id,
                "student_name": student.full_name,
                "admission_number": student.admission_number,
                "score_obtained": float(attempt.score_obtained or 0),
                "total_marks": float(attempt.total_marks or 0),
                "percentage": float(attempt.percentage or 0),
                "status": attempt.status,
                "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
            }
        )

    return {"results": results, "count": len(results)}


# ---------------------------------------------------------------------------
# Scores & Report Card Endpoints
# ---------------------------------------------------------------------------

@app.post("/api/scores", status_code=201)
def save_score(
    payload: ScoreCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("teacher", "vp", "admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    sess_label = school.current_session if school else "2026/2027"
    term_label = school.current_term if school else "First Term"

    total = float(payload.ca1_score) + float(payload.ca2_score) + float(payload.exam_score)
    grade, remark = compute_grade_and_remark(total)

    rec = (
        db.query(StudentScore)
        .filter(
            StudentScore.school_id == school_id,
            StudentScore.student_id == payload.student_id,
            StudentScore.subject_id == payload.subject_id,
            StudentScore.session_label == sess_label,
            StudentScore.term_label == term_label,
        )
        .first()
    )
    if not rec:
        rec = StudentScore(
            school_id=school_id,
            student_id=payload.student_id,
            class_id=payload.class_id,
            subject_id=payload.subject_id,
            session_label=sess_label,
            term_label=term_label,
        )
        db.add(rec)

    rec.ca1_score = Decimal(str(payload.ca1_score))
    rec.ca2_score = Decimal(str(payload.ca2_score))
    rec.exam_score = Decimal(str(payload.exam_score))
    rec.total_score = Decimal(str(total))
    rec.grade = grade
    rec.remark = remark
    rec.updated_by_user_id = session.get("user_id")
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "total": total, "grade": grade, "remark": remark}


@app.get("/api/report-card/{student_id}")
def get_report_card(
    student_id: int,
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    student = db.query(Student).filter(Student.id == student_id, Student.school_id == school_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    school = db.query(School).filter(School.id == school_id).first()
    sess_label = school.current_session if school else "2026/2027"
    term_label = school.current_term if school else "First Term"

    lock_rec = (
        db.query(ReportCardLock)
        .filter(
            ReportCardLock.school_id == school_id,
            ReportCardLock.student_id == student.id,
            ReportCardLock.session_label == sess_label,
            ReportCardLock.term_label == term_label,
        )
        .first()
    )
    is_locked = lock_rec.is_locked if lock_rec is not None else bool(student.report_card_locked)
    if is_locked and session.get("mode") == "student_parent":
        raise HTTPException(status_code=403, detail="This report card is currently locked by school administration.")

    scores_q = (
        db.query(StudentScore, Subject)
        .join(Subject, StudentScore.subject_id == Subject.id)
        .filter(
            StudentScore.school_id == school_id,
            StudentScore.student_id == student.id,
            StudentScore.session_label == sess_label,
            StudentScore.term_label == term_label,
        )
        .all()
    )

    score_items = []
    overall_total = 0.0
    for sc_row, subj in scores_q:
        tot = float(sc_row.total_score or 0)
        overall_total += tot
        score_items.append(
            {
                "subject_name": subj.name,
                "ca1": float(sc_row.ca1_score or 0),
                "ca2": float(sc_row.ca2_score or 0),
                "exam": float(sc_row.exam_score or 0),
                "total": tot,
                "grade": sc_row.grade or "-",
                "remark": sc_row.remark or "-",
            }
        )

    subj_count = len(score_items)
    avg_score = round(overall_total / subj_count, 2) if subj_count else 0.0
    pct_str = f"{round(avg_score, 1)}%" if subj_count else "0%"

    dom = (
        db.query(StudentDomainRating)
        .filter(
            StudentDomainRating.school_id == school_id,
            StudentDomainRating.student_id == student.id,
            StudentDomainRating.session_label == sess_label,
            StudentDomainRating.term_label == term_label,
        )
        .first()
    )

    acct = (
        db.query(StudentFeeAccount)
        .filter(
            StudentFeeAccount.school_id == school_id,
            StudentFeeAccount.student_id == student.id,
            StudentFeeAccount.session_label == sess_label,
            StudentFeeAccount.term_label == term_label,
        )
        .first()
    )

    class_count = (
        db.query(Student)
        .filter(Student.school_id == school_id, Student.class_id == student.class_id)
        .count()
        if student.class_id
        else 0
    )

    return {
        "school": serialize_school(school) if school else {},
        "student": {
            "id": student.id,
            "full_name": student.full_name,
            "admission_number": student.admission_number,
            "class_name": student.school_class.name if student.school_class else "",
            "number_in_class": class_count,
            "passport_data": student.passport_data,
            "report_card_locked": is_locked,
        },
        "term_summary": {
            "session": sess_label,
            "term": term_label,
            "times_present": 0,
            "times_opened": 0,
            "overall_total": overall_total,
            "average": avg_score,
            "percentage": pct_str,
        },
        "scores": score_items,
        "domains": {
            "punctuality": dom.punctuality if dom else 4,
            "attendance": dom.attendance_rating if dom else 4,
            "self_control": dom.self_control if dom else 4,
            "neatness": dom.neatness if dom else 4,
            "responsibility": dom.responsibility if dom else 4,
            "diligence": dom.diligence if dom else 4,
            "attentiveness": dom.attentiveness if dom else 4,
            "sports_and_games": dom.sports_and_games if dom else 4,
            "teacher_remark": dom.teacher_remark if dom else "",
            "vp_remark": dom.vp_remark if dom else "",
            "principal_remark": dom.principal_remark if dom else "",
        },
        "bill": {
            "tuition_fee": float(acct.current_term_bill) if acct else 0.0,
            "exam_fee": 0.0,
            "sport_wear_fee": 0.0,
            "lesson_fee": 0.0,
            "pta_and_other_fee": 0.0,
            "balance_brought_forward": float(acct.balance_brought_forward) if acct else 0.0,
            "amount_paid": float(acct.amount_paid) if acct else 0.0,
            "balance_due": float(acct.balance_due) if acct else 0.0,
        },
    }


# ---------------------------------------------------------------------------
# Bursar, Discipline, Notices & Audit Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/bursar/overview")
def bursar_overview(
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("bursar", "admin", "vp", "super_admin")),
):
    school_id = resolve_school_id(session)
    accts = db.query(StudentFeeAccount).filter(StudentFeeAccount.school_id == school_id).order_by(StudentFeeAccount.id.desc()).all()
    stu_map = {s.id: s for s in db.query(Student).filter(Student.school_id == school_id).all()}

    total_collected = sum((float(a.amount_paid or 0) for a in accts), 0.0)
    total_due = sum((float(a.balance_due or 0) for a in accts), 0.0)

    account_rows = []
    for a in accts:
        st = stu_map.get(a.student_id)
        account_rows.append(
            {
                "id": a.id,
                "student_id": a.student_id,
                "student_name": st.full_name if st else f"Student #{a.student_id}",
                "admission_number": st.admission_number if st else "",
                "total_payable": float(a.total_payable or 0),
                "amount_paid": float(a.amount_paid or 0),
                "balance_due": float(a.balance_due or 0),
            }
        )

    return {
        "summary": {
            "total_collected": total_collected,
            "total_due": total_due,
        },
        "accounts": account_rows,
    }


@app.post("/api/bursar/accounts", status_code=201)
def save_bursar_account(
    payload: FeeAccountCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("bursar", "admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    sess_label = school.current_session if school else "2026/2027"
    term_label = school.current_term if school else "First Term"

    acct = (
        db.query(StudentFeeAccount)
        .filter(
            StudentFeeAccount.school_id == school_id,
            StudentFeeAccount.student_id == payload.student_id,
            StudentFeeAccount.session_label == sess_label,
            StudentFeeAccount.term_label == term_label,
        )
        .first()
    )
    if not acct:
        acct = StudentFeeAccount(
            school_id=school_id,
            student_id=payload.student_id,
            session_label=sess_label,
            term_label=term_label,
            amount_paid=Decimal("0.00"),
        )
        db.add(acct)

    acct.current_term_bill = Decimal(str(payload.current_term_bill))
    acct.balance_brought_forward = Decimal(str(payload.balance_brought_forward))
    acct.discount_amount = Decimal(str(payload.discount_amount))
    acct.discount_reason = payload.discount_reason
    payable = acct.current_term_bill + acct.balance_brought_forward - acct.discount_amount
    acct.total_payable = payable if payable > 0 else Decimal("0.00")
    due = acct.total_payable - (acct.amount_paid or Decimal("0.00"))
    acct.balance_due = due if due > 0 else Decimal("0.00")

    db.commit()
    db.refresh(acct)
    return {"id": acct.id, "total_payable": float(acct.total_payable), "balance_due": float(acct.balance_due)}


@app.post("/api/bursar/payments", status_code=201)
def record_bursar_payment(
    payload: FeePaymentCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("bursar", "admin", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    sess_label = school.current_session if school else "2026/2027"
    term_label = school.current_term if school else "First Term"

    acct = (
        db.query(StudentFeeAccount)
        .filter(
            StudentFeeAccount.school_id == school_id,
            StudentFeeAccount.student_id == payload.student_id,
            StudentFeeAccount.session_label == sess_label,
            StudentFeeAccount.term_label == term_label,
        )
        .first()
    )
    if not acct:
        acct = StudentFeeAccount(
            school_id=school_id,
            student_id=payload.student_id,
            session_label=sess_label,
            term_label=term_label,
            current_term_bill=Decimal("0.00"),
            balance_brought_forward=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            total_payable=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
            balance_due=Decimal("0.00"),
        )
        db.add(acct)
        db.flush()

    amt = Decimal(str(payload.amount_paid))
    acct.amount_paid = (acct.amount_paid or Decimal("0.00")) + amt
    due = (acct.total_payable or Decimal("0.00")) - acct.amount_paid
    acct.balance_due = due if due > 0 else Decimal("0.00")

    receipt_no = f"RCP-{secrets.randbelow(900000) + 100000}"
    payment = FeePayment(
        school_id=school_id,
        student_id=payload.student_id,
        fee_account_id=acct.id,
        receipt_number=receipt_no,
        session_label=sess_label,
        term_label=term_label,
        amount_paid=amt,
        payment_method=payload.payment_method,
        reference_code=payload.reference_code,
        notes=payload.notes,
        recorded_by_bursar_id=session.get("user_id"),
    )
    db.add(payment)
    db.commit()
    return {"receipt_number": receipt_no, "balance_due": float(acct.balance_due)}


@app.post("/api/bursar/reminders", status_code=201)
def send_bursar_reminder(
    payload: FeeReminderRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("bursar", "admin", "vp", "super_admin")),
):
    school_id = resolve_school_id(session)
    student = db.query(Student).filter(Student.id == payload.student_id, Student.school_id == school_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    acct = (
        db.query(StudentFeeAccount)
        .filter(StudentFeeAccount.school_id == school_id, StudentFeeAccount.student_id == student.id)
        .order_by(StudentFeeAccount.id.desc())
        .first()
    )
    balance_val = float(acct.balance_due) if acct else 0.0
    phone = (student.parent_whatsapp or student.parent_phone or "").strip()
    msg = f"Fee Reminder for {student.full_name} ({student.admission_number}): Outstanding balance is NGN {balance_val:,.2f}."

    rem = FeeReminder(
        school_id=school_id,
        student_id=student.id,
        channel=payload.channel.upper(),
        recipient_phone=phone or "N/A",
        balance_at_reminder=Decimal(str(balance_val)),
        message_preview=msg,
        sent_by_user_id=session.get("user_id"),
    )
    db.add(rem)
    db.commit()

    clean_phone = "".join(ch for ch in phone if ch.isdigit())
    wa_url = f"https://wa.me/{clean_phone}?text={msg.replace(' ', '%20')}" if clean_phone else None
    sms_url = f"sms:{phone}?body={msg.replace(' ', '%20')}" if phone else None
    return {"channel": rem.channel, "whatsapp_url": wa_url, "sms_url": sms_url}


@app.get("/api/discipline")
def list_discipline(
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("vp", "admin", "teacher", "super_admin")),
):
    school_id = resolve_school_id(session)
    rows = db.query(StudentDisciplineLog).filter(StudentDisciplineLog.school_id == school_id).order_by(StudentDisciplineLog.id.desc()).all()
    return [
        {
            "id": r.id,
            "student_id": r.student_id,
            "incident_date": r.incident_date,
            "category": r.category,
            "severity": r.severity,
            "description": r.description,
            "status": r.status,
        }
        for r in rows
    ]


@app.post("/api/discipline", status_code=201)
def create_discipline(
    payload: DisciplineCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("vp", "admin", "teacher", "super_admin")),
):
    school_id = resolve_school_id(session)
    school = db.query(School).filter(School.id == school_id).first()
    rec = StudentDisciplineLog(
        school_id=school_id,
        student_id=payload.student_id,
        reported_by_user_id=session.get("user_id"),
        session_label=school.current_session if school else "2026/2027",
        term_label=school.current_term if school else "First Term",
        incident_date=datetime.utcnow().strftime("%Y-%m-%d"),
        category=payload.category,
        severity=payload.severity,
        description=payload.description.strip(),
        action_taken=payload.action_taken,
        status="OPEN",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "status": rec.status}


@app.get("/api/notices")
def list_notices(
    db: Session = Depends(get_db),
    session: dict = Depends(get_current_session),
):
    school_id = resolve_school_id(session)
    notices = db.query(SchoolNotice).filter(SchoolNotice.school_id == school_id).order_by(SchoolNotice.id.desc()).all()
    return [
        {
            "id": n.id,
            "title": n.title,
            "body": n.body,
            "audience": n.audience,
            "event_date": n.event_date,
        }
        for n in notices
    ]


@app.post("/api/notices")
def create_notice(
    payload: NoticeCreateRequest,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "super_admin")),
):
    school_id = resolve_school_id(session)
    if not school_id:
        raise HTTPException(status_code=400, detail="Active school context is required")
    title = (payload.title or "").strip()
    body = (payload.body or "").strip()
    if not title or not body:
        raise HTTPException(status_code=400, detail="Title and body are required")
    notice = SchoolNotice(
        school_id=school_id,
        title=title,
        body=body,
        audience=(payload.audience or "ALL").strip().upper(),
        event_date=(payload.event_date or "").strip() or None,
    )
    db.add(notice)
    db.commit()
    db.refresh(notice)
    return {
        "id": notice.id,
        "title": notice.title,
        "body": notice.body,
        "audience": notice.audience,
        "event_date": notice.event_date,
    }


@app.delete("/api/notices/{notice_id}")
def delete_notice(
    notice_id: int,
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "super_admin")),
):
    school_id = resolve_school_id(session)
    query = db.query(SchoolNotice).filter(SchoolNotice.id == notice_id)
    if school_id:
        query = query.filter(SchoolNotice.school_id == school_id)
    notice = query.first()
    if not notice:
        raise HTTPException(status_code=404, detail="Notice not found")
    db.delete(notice)
    db.commit()
    return {"deleted": True, "id": notice_id}


@app.get("/api/audit-logs")
def list_audit_logs(
    limit: int = Query(default=60, ge=1, le=200),
    db: Session = Depends(get_db),
    session: dict = Depends(require_roles("admin", "vp", "super_admin")),
):
    school_id = resolve_school_id(session)
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.school_id == school_id)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": a.id,
            "actor_role": a.actor_role,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "details": a.details,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in logs
    ]


@app.post("/assignments", response_model=schemas.AssignmentOut, status_code=status.HTTP_201_CREATED)
def create_assignment(
    payload: schemas.AssignmentCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_session),
):
    role = getattr(current_user, "role", "").lower()
    if role not in {"teacher", "admin", "school_admin", "principal", "super_admin"}:
        raise HTTPException(status_code=403, detail="Not authorized to create assignments")

    school_id = getattr(current_user, "school_id", None)
    if not school_id:
        raise HTTPException(status_code=400, detail="Missing school context")

    class_model = models.SchoolClass if hasattr(models, "SchoolClass") else models.Class
    target_class = (
        db.query(class_model)
        .filter(
            class_model.id == payload.class_id,
            class_model.school_id == school_id,
        )
        .first()
    )
    if not target_class:
        raise HTTPException(status_code=404, detail="Class not found in this school")

    assignment = models.Assignment(
        school_id=school_id,
        class_id=payload.class_id,
        teacher_user_id=current_user.id,
        subject=payload.subject,
        title=payload.title.strip(),
        instructions=payload.instructions.strip(),
        due_date=payload.due_date,
        is_published=payload.is_published,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


@app.get("/assignments", response_model=list[schemas.AssignmentOut])
def list_assignments(
    class_id: Optional[int] = Query(default=None),
    student_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    school_id: Optional[int] = Query(default=None),
    current_user=Depends(get_current_session),
):
    school_id = resolve_school_id(current_user, school_id)

    query = db.query(models.Assignment).filter(
        models.Assignment.school_id == school_id,
        models.Assignment.is_published == True,
    )

    if student_id is not None:
        student = (
            db.query(models.Student)
            .filter(
                models.Student.id == student_id,
                models.Student.school_id == school_id,
            )
            .first()
        )
        if not student:
            raise HTTPException(status_code=404, detail="Student not found in this school")
        query = query.filter(models.Assignment.class_id == student.class_id)
    elif class_id is not None:
        query = query.filter(models.Assignment.class_id == class_id)

    assignments = query.order_by(models.Assignment.created_at.desc()).all()

    completed_ids = set()
    if student_id is not None and assignments:
        rows = (
            db.query(models.AssignmentCompletion.assignment_id)
            .filter(
                models.AssignmentCompletion.school_id == school_id,
                models.AssignmentCompletion.student_id == student_id,
                models.AssignmentCompletion.assignment_id.in_([a.id for a in assignments]),
            )
            .all()
        )
        completed_ids = {r[0] for r in rows}

    return [
        schemas.AssignmentOut(
            id=a.id,
            school_id=a.school_id,
            class_id=a.class_id,
            teacher_user_id=a.teacher_user_id,
            subject=a.subject,
            title=a.title,
            instructions=a.instructions,
            due_date=a.due_date,
            is_published=a.is_published,
            created_at=a.created_at,
            completed=(a.id in completed_ids),
        )
        for a in assignments
    ]


@app.post("/assignments/{assignment_id}/complete")
def toggle_assignment_complete(
    assignment_id: int,
    payload: schemas.AssignmentCompleteToggle,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_session),
):
    school_id = getattr(current_user, "school_id", None)
    if not school_id:
        raise HTTPException(status_code=400, detail="Missing school context")

    assignment = (
        db.query(models.Assignment)
        .filter(
            models.Assignment.id == assignment_id,
            models.Assignment.school_id == school_id,
        )
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    student = (
        db.query(models.Student)
        .filter(
            models.Student.id == payload.student_id,
            models.Student.school_id == school_id,
            models.Student.class_id == assignment.class_id,
        )
        .first()
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student not found in this assignment's class")

    existing = (
        db.query(models.AssignmentCompletion)
        .filter(
            models.AssignmentCompletion.school_id == school_id,
            models.AssignmentCompletion.assignment_id == assignment_id,
            models.AssignmentCompletion.student_id == payload.student_id,
        )
        .first()
    )

    if payload.completed:
        if not existing:
            db.add(
                models.AssignmentCompletion(
                    school_id=school_id,
                    assignment_id=assignment_id,
                    student_id=payload.student_id,
                    marked_by_user_id=current_user.id,
                )
            )
            db.commit()
        return {"assignment_id": assignment_id, "student_id": payload.student_id, "completed": True}
    else:
        if existing:
            db.delete(existing)
            db.commit()
        return {"assignment_id": assignment_id, "student_id": payload.student_id, "completed": False}



