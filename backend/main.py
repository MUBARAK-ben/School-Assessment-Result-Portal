from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
import os
import secrets
from typing import Any, Dict, List, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import Boolean, Column, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Session

try:
    from backend.auth import (
        create_access_token,
        get_current_user,
        hash_password,
        require_admin,
        require_staff,
        verify_password,
    )
    from backend.db import Base, SessionLocal, engine, get_db
    from backend.models import (
        AssessmentSheetLock,
        AssessmentTemplate,
        PeriodSignInLog,
        ResultPin,
        SchoolClass,
        Score,
        ScoreTamperLog,
        StaffAssignment,
        Subject,
        TeacherAttendance,
        TermReportSummary,
        TimetableSlot,
        User,
    )
    from backend.schemas import (
        AssignmentCreate,
        AssignmentOut,
        ClassCreate,
        ClassOut,
        LoginRequest,
        ReportSheetOut,
        ScoreEntry,
        ScoreOut,
        SubjectCreate,
        SubjectOut,
        SummaryUpdate,
        TemplateOut,
        TemplateUpdate,
        TokenResponse,
        UserCreate,
        UserOut,
    )
except ModuleNotFoundError:
    from auth import (
        create_access_token,
        get_current_user,
        hash_password,
        require_admin,
        require_staff,
        verify_password,
    )
    from db import Base, SessionLocal, engine, get_db
    from models import (
        AssessmentSheetLock,
        AssessmentTemplate,
        PeriodSignInLog,
        ResultPin,
        SchoolClass,
        Score,
        ScoreTamperLog,
        StaffAssignment,
        Subject,
        TeacherAttendance,
        TermReportSummary,
        TimetableSlot,
        User,
    )
    from schemas import (
        AssignmentCreate,
        AssignmentOut,
        ClassCreate,
        ClassOut,
        LoginRequest,
        ReportSheetOut,
        ScoreEntry,
        ScoreOut,
        SubjectCreate,
        SubjectOut,
        SummaryUpdate,
        TemplateOut,
        TemplateUpdate,
        TokenResponse,
        UserCreate,
        UserOut,
    )


class StudentSubscription(Base):
    __tablename__ = "student_subscriptions"
    __table_args__ = (
        UniqueConstraint("student_id", "academic_session", "term", name="uq_student_term_sub"),
    )

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, nullable=False, index=True)
    academic_session = Column(String(64), nullable=False)
    term = Column(String(64), nullable=False)
    plan = Column(String(100), nullable=False, default="Term Subscription")
    status = Column(String(20), nullable=False, default="unpaid")  # "paid" or "unpaid"
    reference = Column(String(120), nullable=True)
    pin_code = Column(String(32), nullable=True)
    is_active = Column(Boolean, nullable=False, default=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class StudentCreateIn(BaseModel):
    full_name: str
    username: str
    email: Optional[EmailStr] = None
    password: str
    class_id: Optional[int] = None
    gender: Optional[str] = None
    parent_phone: Optional[str] = None


class SubscriptionUpsertIn(BaseModel):
    student_id: str | int = Field(..., description="Student numeric ID or admission username")
    plan: Optional[str] = None
    status: Literal["paid", "unpaid"] = "paid"
    reference: Optional[str] = None


class BulkScoreSaveIn(BaseModel):
    class_id: int
    subject_id: int
    scores: List[Dict[str, Any]]


class ReportRemarksIn(BaseModel):
    student_id: str | int
    form_teacher_remark: Optional[str] = None
    principal_remark: Optional[str] = None


optional_bearer = HTTPBearer(auto_error=False)


def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_bearer),
    db: Session = Depends(get_db),
) -> Optional[User]:
    if not credentials or not credentials.credentials:
        return None
    raw_token = credentials.credentials.strip()
    if not raw_token or raw_token.lower() in {"null", "undefined"}:
        return None
    try:
        return get_current_user(raw_token, db)
    except TypeError:
        try:
            return get_current_user(token=raw_token, db=db)
        except TypeError:
            return None
            
def calculate_grade(percentage: float) -> tuple[str, str]:
    if percentage >= 70:
        return "A", "Excellent"
    if percentage >= 60:
        return "B", "Very Good"
    if percentage >= 50:
        return "C", "Credit"
    if percentage >= 45:
        return "D", "Pass"
    if percentage >= 40:
        return "E", "Fair"
    return "F", "Fail"


def ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _get_template_or_create(db: Session) -> AssessmentTemplate:
    tpl = db.query(AssessmentTemplate).first()
    if not tpl:
        tpl = AssessmentTemplate()
        db.add(tpl)
        db.commit()
        db.refresh(tpl)
    return tpl


def _resolve_student(db: Session, student_identifier: str | int) -> Optional[User]:
    raw = str(student_identifier).strip()
    if not raw:
        return None
    if raw.isdigit():
        by_id = db.query(User).filter(User.id == int(raw), User.role == "student").first()
        if by_id:
            return by_id
    return db.query(User).filter(User.username == raw, User.role == "student").first()


def _serialize_subscription(sub: StudentSubscription, db: Session) -> Dict[str, Any]:
    student = db.query(User).filter(User.id == sub.student_id).first()
    return {
        "id": sub.id,
        "student_id": sub.student_id,
        "admission_no": student.username if student else str(sub.student_id),
        "student_name": student.full_name if student else f"Student #{sub.student_id}",
        "academic_session": sub.academic_session,
        "term": sub.term,
        "plan": sub.plan,
        "status": sub.status,
        "is_active": sub.is_active,
        "reference": sub.reference,
        "pin_code": sub.pin_code,
        "updated_at": sub.updated_at.isoformat() if sub.updated_at else None,
    }


def _log_score_tamper(
    db: Session,
    *,
    staff_id: int,
    student_id: int,
    class_id: int,
    subject_id: int,
    academic_session: str,
    term: str,
    action_type: str,
    old_values: Optional[str] = None,
    new_values: Optional[str] = None,
) -> None:
    db.add(
        ScoreTamperLog(
            staff_id=staff_id,
            student_id=student_id,
            class_id=class_id,
            subject_id=subject_id,
            academic_session=academic_session,
            term=term,
            action_type=action_type,
            old_values=old_values,
            new_values=new_values,
            is_acknowledged=False,
        )
    )


def serialize_user(user: User, db: Session) -> UserOut:
    class_name = None
    if user.class_id:
        cls = db.query(SchoolClass).filter(SchoolClass.id == user.class_id).first()
        class_name = cls.name if cls else None
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        role=user.role,
        class_id=user.class_id,
        class_name=class_name,
        gender=user.gender,
        is_active=user.is_active,
    )


def seed_initial_data():
    db = SessionLocal()
    try:
        if not db.query(AssessmentTemplate).first():
            db.add(AssessmentTemplate())

        admin_password = os.getenv("DEFAULT_ADMIN_PASSWORD", "admin123")
        if not db.query(User).filter(User.username == "admin").first():
            db.add(
                User(
                    username="admin",
                    full_name="School Principal / Exam Officer",
                    email="admin@schoolportal.edu.ng",
                    password_hash=hash_password(admin_password),
                    role="admin",
                )
            )
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_initial_data()
    yield


app = FastAPI(title="School Assessment & Result Portal API", lifespan=lifespan)

raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "https://school-assessment-result-portal-1.onrender.com,http://127.0.0.1:5500,http://localhost:5500",
)
allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {"status": "online"}


# -------------------- AUTHENTICATION --------------------

@app.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username.strip()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/admission number or password",
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")

    token = create_access_token(user)
    return TokenResponse(access_token=token, user=serialize_user(user, db))


@app.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return serialize_user(current_user, db)


# -------------------- ADMIN: USERS, CLASSES, SUBJECTS & TEMPLATE --------------------

@app.post("/admin/students", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_student(
    payload: StudentCreateIn,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    username_clean = payload.username.strip()
    existing = db.query(User).filter(User.username == username_clean).first()
    if existing:
        raise HTTPException(status_code=400, detail="Username / Admission number already exists")

    if payload.class_id is not None:
        cls = db.query(SchoolClass).filter(SchoolClass.id == payload.class_id).first()
        if not cls:
            raise HTTPException(status_code=404, detail="Assigned class not found")

    student_kwargs: Dict[str, Any] = {
        "username": username_clean,
        "full_name": payload.full_name.strip(),
        "email": str(payload.email).strip() if payload.email else None,
        "password_hash": hash_password(payload.password),
        "role": "student",
        "class_id": payload.class_id,
        "gender": payload.gender,
    }
    if payload.parent_phone and hasattr(User, "parent_phone"):
        student_kwargs["parent_phone"] = payload.parent_phone.strip()

    student = User(**student_kwargs)
    db.add(student)
    db.commit()
    db.refresh(student)
    return serialize_user(student, db)


@app.post("/admin/users", response_model=UserOut)
def create_user(
    payload: UserCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = db.query(User).filter(User.username == payload.username.strip()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Username / Admission number already exists")

    if payload.role == "student" and not payload.class_id:
        raise HTTPException(status_code=400, detail="Students must be assigned to a class")

    user = User(
        username=payload.username.strip(),
        full_name=payload.full_name.strip(),
        email=payload.email.strip() if payload.email else None,
        password_hash=hash_password(payload.password),
        role=payload.role,
        class_id=payload.class_id if payload.role == "student" else None,
        gender=payload.gender,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return serialize_user(user, db)


@app.get("/admin/users", response_model=List[UserOut])
def list_users(
    role: Optional[str] = None,
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    query = db.query(User)
    if role:
        query = query.filter(User.role == role)
    users = query.order_by(User.full_name.asc()).all()
    return [serialize_user(u, db) for u in users]


@app.post("/admin/classes", response_model=ClassOut)
def create_class(
    payload: ClassCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.query(SchoolClass).filter(SchoolClass.name == payload.name.strip()).first():
        raise HTTPException(status_code=400, detail="Class already exists")
    cls = SchoolClass(
        name=payload.name.strip(),
        level=payload.level,
        form_teacher_id=payload.form_teacher_id,
    )
    db.add(cls)
    db.commit()
    db.refresh(cls)
    return ClassOut(
        id=cls.id,
        name=cls.name,
        level=cls.level,
        form_teacher_id=cls.form_teacher_id,
        student_count=0,
    )


@app.get("/classes", response_model=List[ClassOut])
def list_classes(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    classes = db.query(SchoolClass).order_by(SchoolClass.name.asc()).all()
    result = []
    for c in classes:
        count = db.query(User).filter(User.role == "student", User.class_id == c.id).count()
        result.append(
            ClassOut(
                id=c.id,
                name=c.name,
                level=c.level,
                form_teacher_id=c.form_teacher_id,
                student_count=count,
            )
        )
    return result


@app.post("/admin/subjects", response_model=SubjectOut)
def create_subject(
    payload: SubjectCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.query(Subject).filter(Subject.name == payload.name.strip()).first():
        raise HTTPException(status_code=400, detail="Subject already exists")
    subj = Subject(name=payload.name.strip(), code=payload.code)
    db.add(subj)
    db.commit()
    db.refresh(subj)
    return subj


@app.get("/subjects", response_model=List[SubjectOut])
def list_subjects(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(Subject).order_by(Subject.name.asc()).all()


@app.post("/admin/assignments", response_model=AssignmentOut)
def assign_staff(
    payload: AssignmentCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    staff = db.query(User).filter(User.id == payload.staff_id, User.role == "staff").first()
    cls = db.query(SchoolClass).filter(SchoolClass.id == payload.class_id).first()
    subj = db.query(Subject).filter(Subject.id == payload.subject_id).first()
    if not staff or not cls or not subj:
        raise HTTPException(status_code=404, detail="Staff, Class, or Subject not found")

    existing = (
        db.query(StaffAssignment)
        .filter_by(staff_id=payload.staff_id, class_id=payload.class_id, subject_id=payload.subject_id)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="This assignment already exists")

    item = StaffAssignment(
        staff_id=payload.staff_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return AssignmentOut(
        id=item.id,
        staff_id=staff.id,
        staff_name=staff.full_name,
        class_id=cls.id,
        class_name=cls.name,
        subject_id=subj.id,
        subject_name=subj.name,
    )


@app.get("/assignments", response_model=List[AssignmentOut])
def list_assignments(
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    query = db.query(StaffAssignment)
    if current_user.role == "staff":
        query = query.filter(StaffAssignment.staff_id == current_user.id)

    rows = query.all()
    output = []
    for r in rows:
        staff = db.query(User).filter(User.id == r.staff_id).first()
        cls = db.query(SchoolClass).filter(SchoolClass.id == r.class_id).first()
        subj = db.query(Subject).filter(Subject.id == r.subject_id).first()
        if staff and cls and subj:
            output.append(
                AssignmentOut(
                    id=r.id,
                    staff_id=staff.id,
                    staff_name=staff.full_name,
                    class_id=cls.id,
                    class_name=cls.name,
                    subject_id=subj.id,
                    subject_name=subj.name,
                )
            )
    return output


@app.get("/template", response_model=TemplateOut)
def get_template(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_template_or_create(db)


@app.put("/admin/template", response_model=TemplateOut)
def update_template(
    payload: TemplateUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if round(payload.ca1_max + payload.ca2_max + payload.exam_max, 2) != 100.0:
        raise HTTPException(
            status_code=400,
            detail="CA1 + CA2 + Exam maximum scores must equal 100%",
        )
    tpl = _get_template_or_create(db)
    for key, value in payload.model_dump().items():
        setattr(tpl, key, value)
    db.commit()
    db.refresh(tpl)
    return tpl


# -------------------- ADMIN: STUDENT SUBSCRIPTIONS --------------------

@app.get("/admin/subscriptions")
@app.get("/subscriptions")
def list_subscriptions(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    subs = (
        db.query(StudentSubscription)
        .filter_by(academic_session=tpl.academic_session, term=tpl.current_term)
        .order_by(StudentSubscription.id.desc())
        .all()
    )
    return {"items": [_serialize_subscription(s, db) for s in subs]}


@app.post("/admin/subscriptions", status_code=status.HTTP_201_CREATED)
@app.post("/subscriptions", status_code=status.HTTP_201_CREATED)
def upsert_subscription(
    payload: SubscriptionUpsertIn,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    student = _resolve_student(db, payload.student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    sub = (
        db.query(StudentSubscription)
        .filter_by(
            student_id=student.id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
        )
        .first()
    )

    is_paid = payload.status == "paid"
    issued_pin: Optional[str] = sub.pin_code if sub else None

    if is_paid:
        existing_pin = (
            db.query(ResultPin)
            .filter_by(
                academic_session=tpl.academic_session,
                term=tpl.current_term,
                bound_student_id=student.id,
                is_active=True,
            )
            .order_by(ResultPin.id.desc())
            .first()
        )
        if existing_pin and existing_pin.uses_count < existing_pin.max_uses:
            issued_pin = existing_pin.pin_code
        else:
            pin_code = secrets.token_hex(4).upper()
            serial_number = f"SN-{secrets.token_hex(4).upper()}"
            pin_row = ResultPin(
                pin_code=pin_code,
                serial_number=serial_number,
                academic_session=tpl.academic_session,
                term=tpl.current_term,
                bound_student_id=student.id,
                max_uses=5,
                is_active=True,
            )
            db.add(pin_row)
            issued_pin = pin_code
    else:
        db.query(ResultPin).filter_by(
            academic_session=tpl.academic_session,
            term=tpl.current_term,
            bound_student_id=student.id,
        ).update({"is_active": False})

    plan_label = (payload.plan or f"{tpl.academic_session} {tpl.current_term}").strip()
    ref_clean = payload.reference.strip() if payload.reference else None

    if sub:
        sub.plan = plan_label
        sub.status = payload.status
        sub.is_active = is_paid
        sub.reference = ref_clean
        sub.pin_code = issued_pin
    else:
        sub = StudentSubscription(
            student_id=student.id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
            plan=plan_label,
            status=payload.status,
            is_active=is_paid,
            reference=ref_clean,
            pin_code=issued_pin,
        )
        db.add(sub)

    db.commit()
    db.refresh(sub)
    return _serialize_subscription(sub, db)


# -------------------- TIMETABLE & PERIOD SIGN-IN --------------------

def _serialize_timetable_slots(slots: List[TimetableSlot], db: Session) -> List[Dict[str, Any]]:
    results = []
    for s in slots:
        teacher = db.query(User).filter(User.id == s.staff_id).first()
        cls = db.query(SchoolClass).filter(SchoolClass.id == s.class_id).first()
        subj = db.query(Subject).filter(Subject.id == s.subject_id).first()
        results.append(
            {
                "id": s.id,
                "staff_id": s.staff_id,
                "teacher_name": teacher.full_name if teacher else "Teacher",
                "class_id": s.class_id,
                "class_name": cls.name if cls else "Class",
                "subject_id": s.subject_id,
                "subject_name": subj.name if subj else "Subject",
                "day_of_week": s.day_of_week,
                "period_label": s.period_label,
                "start_time": s.start_time,
                "end_time": s.end_time,
            }
        )
    return results


@app.get("/timetable")
@app.get("/timetable/slots")
def list_timetable_slots(
    day: Optional[str] = None,
    day_of_week: Optional[str] = None,
    class_id: Optional[int] = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(TimetableSlot)
    target_day = day_of_week or day
    if target_day:
        query = query.filter(TimetableSlot.day_of_week == target_day)
    if class_id:
        query = query.filter(TimetableSlot.class_id == class_id)
    return _serialize_timetable_slots(query.all(), db)


@app.post("/timetable/slots", status_code=status.HTTP_201_CREATED)
def create_timetable_slot(
    payload: Dict[str, Any],
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    slot = TimetableSlot(
        staff_id=int(payload.get("staff_id") or payload["teacher_id"]),
        class_id=int(payload["class_id"]),
        subject_id=int(payload["subject_id"]),
        day_of_week=str(payload.get("day_of_week") or payload.get("day") or "Monday").strip(),
        period_label=str(payload.get("period_label") or payload.get("period") or "1st Period").strip(),
        start_time=str(payload.get("start_time", "08:00")).strip(),
        end_time=str(payload.get("end_time", "08:40")).strip(),
    )
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return {"id": slot.id, "message": "Timetable slot created"}


@app.get("/timetable/sign-ins")
def list_period_sign_ins(
    lesson_date: Optional[date] = None,
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    query = db.query(PeriodSignInLog)
    if lesson_date:
        query = query.filter(PeriodSignInLog.lesson_date == lesson_date)
    rows = query.order_by(PeriodSignInLog.id.desc()).all()
    return [
        {
            "id": r.id,
            "timetable_slot_id": r.timetable_slot_id,
            "staff_id": r.staff_id,
            "class_id": r.class_id,
            "subject_id": r.subject_id,
            "lesson_date": r.lesson_date.isoformat() if r.lesson_date else None,
            "signed_in_at": r.signed_in_at.isoformat() if r.signed_in_at else None,
            "topic_taught": r.topic_taught,
        }
        for r in rows
    ]


@app.post("/timetable/sign-in", status_code=status.HTTP_201_CREATED)
@app.post("/timetable/{slot_id}/sign", status_code=status.HTTP_201_CREATED)
def sign_in_period(
    payload: Optional[Dict[str, Any]] = None,
    slot_id: Optional[int] = None,
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    data = payload or {}
    resolved_slot_id = int(
        slot_id
        or data.get("timetable_slot_id")
        or data.get("slot_id")
        or 0
    )
    if not resolved_slot_id:
        raise HTTPException(status_code=400, detail="Timetable slot ID is required")

    slot = db.query(TimetableSlot).filter(TimetableSlot.id == resolved_slot_id).first()
    if not slot:
        raise HTTPException(status_code=404, detail="Timetable slot not found")

    target_date = (
        date.fromisoformat(str(data["lesson_date"]))
        if data.get("lesson_date")
        else date.today()
    )
    existing = (
        db.query(PeriodSignInLog)
        .filter_by(timetable_slot_id=slot.id, lesson_date=target_date)
        .first()
    )
    if existing:
        existing.topic_taught = data.get("topic_taught") or data.get("note") or existing.topic_taught
        existing.signed_in_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(existing)
        return {"id": existing.id, "message": "Period sign-in updated"}

    signin = PeriodSignInLog(
        timetable_slot_id=slot.id,
        staff_id=int(data.get("staff_id") or data.get("teacher_id") or current_user.id),
        class_id=int(data.get("class_id") or slot.class_id),
        subject_id=int(data.get("subject_id") or slot.subject_id),
        lesson_date=target_date,
        topic_taught=data.get("topic_taught") or data.get("note"),
    )
    db.add(signin)
    db.commit()
    db.refresh(signin)
    return {"id": signin.id, "message": "Period sign-in recorded"}


# -------------------- TEACHER ATTENDANCE --------------------

@app.get("/admin/attendance")
@app.get("/attendance")
@app.get("/attendance/teachers")
def list_teacher_attendance(
    attendance_date: Optional[date] = None,
    target_date: Optional[date] = None,
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    query = db.query(TeacherAttendance)
    effective_date = attendance_date or target_date
    if effective_date:
        query = query.filter(TeacherAttendance.attendance_date == effective_date)
    rows = query.order_by(TeacherAttendance.id.desc()).all()
    out = []
    for r in rows:
        staff = db.query(User).filter(User.id == r.staff_id).first()
        out.append(
            {
                "id": r.id,
                "staff_id": r.staff_id,
                "staff_name": staff.full_name if staff else "Staff",
                "attendance_date": r.attendance_date.isoformat() if r.attendance_date else None,
                "clock_in_time": r.clock_in_time.isoformat() if r.clock_in_time else None,
                "status": r.status,
            }
        )
    return out


@app.post("/admin/attendance", status_code=status.HTTP_201_CREATED)
@app.post("/attendance", status_code=status.HTTP_201_CREATED)
@app.post("/attendance/teachers", status_code=status.HTTP_201_CREATED)
def record_teacher_attendance(
    payload: Dict[str, Any],
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    staff_id = int(payload.get("staff_id") or payload.get("teacher_id") or current_user.id)
    att_date = (
        date.fromisoformat(str(payload["attendance_date"]))
        if payload.get("attendance_date")
        else (
            date.fromisoformat(str(payload["date"]))
            if payload.get("date")
            else date.today()
        )
    )
    att_status = str(payload.get("status", "Present")).strip()

    existing = (
        db.query(TeacherAttendance)
        .filter_by(staff_id=staff_id, attendance_date=att_date)
        .first()
    )
    if existing:
        existing.status = att_status
        existing.clock_in_time = datetime.now(timezone.utc)
        db.commit()
        db.refresh(existing)
        return {"id": existing.id, "message": "Teacher attendance updated"}

    record = TeacherAttendance(
        staff_id=staff_id,
        attendance_date=att_date,
        status=att_status,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {"id": record.id, "message": "Teacher attendance saved"}


# -------------------- STAFF PORTAL: SCORES & REMARKS --------------------

@app.get("/staff/class-students/{class_id}", response_model=List[UserOut])
def get_class_students(
    class_id: int,
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    students = (
        db.query(User)
        .filter(User.role == "student", User.class_id == class_id)
        .order_by(User.full_name.asc())
        .all()
    )
    return [serialize_user(s, db) for s in students]


@app.get("/staff/scores", response_model=List[ScoreOut])
def get_class_subject_scores(
    class_id: int,
    subject_id: int,
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    subj = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found")

    scores = (
        db.query(Score)
        .filter_by(
            class_id=class_id,
            subject_id=subject_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
        )
        .all()
    )
    out = []
    for sc in scores:
        st = db.query(User).filter(User.id == sc.student_id).first()
        if st:
            out.append(
                ScoreOut(
                    id=sc.id,
                    student_id=st.id,
                    student_name=st.full_name,
                    admission_no=st.username,
                    subject_id=subj.id,
                    subject_name=subj.name,
                    ca1=sc.ca1,
                    ca2=sc.ca2,
                    exam=sc.exam,
                    total=sc.total,
                    grade=sc.grade,
                    remark=sc.remark,
                )
            )
    return out


def _upsert_single_score(
    payload: ScoreEntry,
    current_user: User,
    db: Session,
    tpl: AssessmentTemplate,
) -> ScoreOut:
    if payload.ca1 > tpl.ca1_max or payload.ca2 > tpl.ca2_max or payload.exam > tpl.exam_max:
        raise HTTPException(
            status_code=400,
            detail=f"Scores exceed template limits ({tpl.ca1_max}/{tpl.ca2_max}/{tpl.exam_max})",
        )

    lock = (
        db.query(AssessmentSheetLock)
        .filter_by(
            class_id=payload.class_id,
            subject_id=payload.subject_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
            is_locked=True,
        )
        .first()
    )
    if lock and current_user.role != "admin":
        _log_score_tamper(
            db,
            staff_id=current_user.id,
            student_id=payload.student_id,
            class_id=payload.class_id,
            subject_id=payload.subject_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
            action_type="BLOCKED_LOCKED_EDIT",
            new_values=f"CA1:{payload.ca1}, CA2:{payload.ca2}, Exam:{payload.exam}",
        )
        db.commit()
        raise HTTPException(status_code=423, detail="This score sheet is locked by administration")

    if current_user.role == "staff":
        assigned = (
            db.query(StaffAssignment)
            .filter_by(
                staff_id=current_user.id,
                class_id=payload.class_id,
                subject_id=payload.subject_id,
            )
            .first()
        )
        if not assigned:
            raise HTTPException(
                status_code=403,
                detail="You are not assigned to teach this subject in this class",
            )

    student = db.query(User).filter(User.id == payload.student_id, User.role == "student").first()
    subj = db.query(Subject).filter(Subject.id == payload.subject_id).first()
    if not student or not subj:
        raise HTTPException(status_code=404, detail="Student or Subject not found")

    total = round(payload.ca1 + payload.ca2 + payload.exam, 2)
    grade, remark = calculate_grade(total)

    existing = (
        db.query(Score)
        .filter_by(
            student_id=payload.student_id,
            subject_id=payload.subject_id,
            class_id=payload.class_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
        )
        .first()
    )

    if existing:
        old_str = f"CA1:{existing.ca1}, CA2:{existing.ca2}, Exam:{existing.exam}"
        new_str = f"CA1:{payload.ca1}, CA2:{payload.ca2}, Exam:{payload.exam}"
        existing.ca1 = payload.ca1
        existing.ca2 = payload.ca2
        existing.exam = payload.exam
        existing.total = total
        existing.grade = grade
        existing.remark = remark
        existing.entered_by_id = current_user.id
        score_obj = existing
        _log_score_tamper(
            db,
            staff_id=current_user.id,
            student_id=student.id,
            class_id=payload.class_id,
            subject_id=subj.id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
            action_type="MODIFIED_SCORE",
            old_values=old_str,
            new_values=new_str,
        )
    else:
        score_obj = Score(
            student_id=payload.student_id,
            subject_id=payload.subject_id,
            class_id=payload.class_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
            ca1=payload.ca1,
            ca2=payload.ca2,
            exam=payload.exam,
            total=total,
            grade=grade,
            remark=remark,
            entered_by_id=current_user.id,
        )
        db.add(score_obj)

    db.flush()
    return ScoreOut(
        id=score_obj.id,
        student_id=student.id,
        student_name=student.full_name,
        admission_no=student.username,
        subject_id=subj.id,
        subject_name=subj.name,
        ca1=score_obj.ca1,
        ca2=score_obj.ca2,
        exam=score_obj.exam,
        total=score_obj.total,
        grade=score_obj.grade,
        remark=score_obj.remark,
    )


@app.post("/staff/scores", response_model=ScoreOut)
def save_score(
    payload: ScoreEntry,
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    out = _upsert_single_score(payload, current_user, db, tpl)
    db.commit()
    return out


@app.post("/assessments/scores")
def save_bulk_scores(
    payload: BulkScoreSaveIn,
    current_user: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    saved_items: List[ScoreOut] = []
    for row in payload.scores:
        raw_student = row.get("student_id") or row.get("admission_no")
        student = _resolve_student(db, raw_student) if raw_student is not None else None
        if not student:
            continue
        entry = ScoreEntry(
            student_id=student.id,
            class_id=payload.class_id,
            subject_id=payload.subject_id,
            ca1=float(row.get("ca1") or 0),
            ca2=float(row.get("ca2") or 0),
            exam=float(row.get("exam") or 0),
        )
        saved_items.append(_upsert_single_score(entry, current_user, db, tpl))

    db.commit()
    return {"saved_count": len(saved_items), "items": saved_items}


@app.post("/staff/summary", response_model=SummaryUpdate)
def save_student_summary(
    payload: SummaryUpdate,
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    student = db.query(User).filter(User.id == payload.student_id, User.role == "student").first()
    if not student or not student.class_id:
        raise HTTPException(status_code=404, detail="Student or student class not found")

    existing = (
        db.query(TermReportSummary)
        .filter_by(
            student_id=payload.student_id,
            class_id=student.class_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
        )
        .first()
    )
    if existing:
        for k, v in payload.model_dump(exclude={"student_id"}).items():
            setattr(existing, k, v)
    else:
        db.add(
            TermReportSummary(
                student_id=payload.student_id,
                class_id=student.class_id,
                academic_session=tpl.academic_session,
                term=tpl.current_term,
                **payload.model_dump(exclude={"student_id"}),
            )
        )
    db.commit()
    return payload


@app.post("/reports/remarks")
def save_report_remarks(
    payload: ReportRemarksIn,
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    student = _resolve_student(db, payload.student_id)
    if not student or not student.class_id:
        raise HTTPException(status_code=404, detail="Student or student class not found")

    existing = (
        db.query(TermReportSummary)
        .filter_by(
            student_id=student.id,
            class_id=student.class_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
        )
        .first()
    )
    if existing:
        if payload.form_teacher_remark is not None:
            existing.teacher_remark = payload.form_teacher_remark
        if payload.principal_remark is not None:
            existing.principal_remark = payload.principal_remark
    else:
        db.add(
            TermReportSummary(
                student_id=student.id,
                class_id=student.class_id,
                academic_session=tpl.academic_session,
                term=tpl.current_term,
                teacher_remark=payload.form_teacher_remark,
                principal_remark=payload.principal_remark,
            )
        )
    db.commit()
    return {
        "student_id": student.id,
        "form_teacher_remark": payload.form_teacher_remark,
        "principal_remark": payload.principal_remark,
    }


# -------------------- MANAGEMENT ANALYSIS, SHEET LOCKS, PINS & TAMPER LOGS --------------------

@app.get("/admin/teaching-analysis")
@app.get("/management/overview")
def get_management_overview(
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    assignments_count = db.query(StaffAssignment).count()
    scores_count = (
        db.query(Score)
        .filter_by(academic_session=tpl.academic_session, term=tpl.current_term)
        .count()
    )
    locks_count = db.query(AssessmentSheetLock).filter_by(is_locked=True).count()
    pins_count = db.query(ResultPin).count()
    active_subs_count = (
        db.query(StudentSubscription)
        .filter_by(academic_session=tpl.academic_session, term=tpl.current_term, is_active=True)
        .count()
    )
    return {
        "teaching_coverage_records": assignments_count,
        "term_score_records": scores_count,
        "sheet_locks_count": locks_count,
        "result_pins_count": pins_count,
        "active_subscriptions_count": active_subs_count,
    }


@app.get("/admin/sheet-locks")
@app.get("/management/locks")
def list_sheet_locks(
    _: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    existing_locks = (
        db.query(AssessmentSheetLock)
        .filter_by(academic_session=tpl.academic_session, term=tpl.current_term)
        .all()
    )
    lock_map = {(l.class_id, l.subject_id): l for l in existing_locks}

    # Gather all class+subject pairs from StaffAssignments (fallback to all classes x subjects if none assigned yet)
    assignments = db.query(StaffAssignment).all()
    pairs = {(a.class_id, a.subject_id) for a in assignments}
    if not pairs:
        classes = db.query(SchoolClass).all()
        subjects = db.query(Subject).all()
        pairs = {(c.id, s.id) for c in classes for s in subjects}

    # Include any locked sheets not in assignments
    pairs.update(lock_map.keys())

    results = []
    for class_id, subject_id in sorted(pairs):
        cls = db.query(SchoolClass).filter(SchoolClass.id == class_id).first()
        subj = db.query(Subject).filter(Subject.id == subject_id).first()
        lock_row = lock_map.get((class_id, subject_id))
        results.append(
            {
                "id": lock_row.id if lock_row else None,
                "class_id": class_id,
                "class_name": cls.name if cls else f"Class #{class_id}",
                "subject_id": subject_id,
                "subject_name": subj.name if subj else f"Subject #{subject_id}",
                "academic_session": tpl.academic_session,
                "term": tpl.current_term,
                "is_locked": bool(lock_row.is_locked) if lock_row else False,
                "updated_at": lock_row.updated_at.isoformat() if (lock_row and lock_row.updated_at) else None,
            }
        )
    return results


@app.post("/admin/sheet-locks/toggle")
@app.post("/management/locks/toggle")
def toggle_sheet_lock(
    payload: Dict[str, Any],
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    class_id = int(payload["class_id"])
    subject_id = int(payload["subject_id"])
    lock = (
        db.query(AssessmentSheetLock)
        .filter_by(
            class_id=class_id,
            subject_id=subject_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
        )
        .first()
    )
    if lock:
        lock.is_locked = not lock.is_locked
        lock.updated_by_id = current_user.id
    else:
        lock = AssessmentSheetLock(
            class_id=class_id,
            subject_id=subject_id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
            is_locked=True,
            updated_by_id=current_user.id,
        )
        db.add(lock)

    db.commit()
    db.refresh(lock)
    return {"id": lock.id, "is_locked": lock.is_locked}


@app.get("/admin/result-pins")
def list_result_pins(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    pins = (
        db.query(ResultPin)
        .filter_by(academic_session=tpl.academic_session, term=tpl.current_term)
        .order_by(ResultPin.id.desc())
        .all()
    )
    return [
        {
            "id": p.id,
            "pin_code": p.pin_code,
            "serial_number": p.serial_number,
            "academic_session": p.academic_session,
            "term": p.term,
            "bound_student_id": p.bound_student_id,
            "uses_count": p.uses_count,
            "max_uses": p.max_uses,
            "is_active": p.is_active,
        }
        for p in pins
    ]


@app.post("/admin/result-pins/generate", status_code=status.HTTP_201_CREATED)
@app.post("/management/pins/generate", status_code=status.HTTP_201_CREATED)
def generate_result_pin(
    payload: Optional[Dict[str, Any]] = None,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    tpl = _get_template_or_create(db)
    data = payload or {}
    raw_bound = data.get("student_id") or data.get("bound_student_id")
    bound_student = _resolve_student(db, raw_bound) if raw_bound is not None else None
    pin_code = secrets.token_hex(4).upper()
    serial_number = f"SN-{secrets.token_hex(4).upper()}"
    pin = ResultPin(
        pin_code=pin_code,
        serial_number=serial_number,
        academic_session=tpl.academic_session,
        term=tpl.current_term,
        bound_student_id=bound_student.id if bound_student else None,
        max_uses=int(data.get("max_uses", 5)),
        is_active=True,
    )
    db.add(pin)
    db.commit()
    db.refresh(pin)
    return {
        "id": pin.id,
        "pin_code": pin.pin_code,
        "serial_number": pin.serial_number,
        "academic_session": pin.academic_session,
        "term": pin.term,
        "bound_student_id": pin.bound_student_id,
        "max_uses": pin.max_uses,
    }


@app.get("/admin/tamper-logs")
@app.get("/management/tamper-logs")
def get_tamper_logs(
    unacknowledged_only: bool = False,
    limit: int = 50,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    query = db.query(ScoreTamperLog)
    if unacknowledged_only:
        query = query.filter(ScoreTamperLog.is_acknowledged.is_(False))
    logs = query.order_by(ScoreTamperLog.id.desc()).limit(limit).all()
    return [
        {
            "id": l.id,
            "timestamp": l.created_at.isoformat() if l.created_at else None,
            "staff_id": l.staff_id,
            "student_id": l.student_id,
            "class_id": l.class_id,
            "subject_id": l.subject_id,
            "action_type": l.action_type,
            "old_values": l.old_values,
            "new_values": l.new_values,
            "is_acknowledged": l.is_acknowledged,
        }
        for l in logs
    ]


# -------------------- STUDENT & REPORT SHEET ENDPOINT --------------------

@app.get("/reports/student/{student_id}", response_model=ReportSheetOut)
def get_student_report_sheet(
    student_id: str,
    pin: Optional[str] = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    student = _resolve_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    if current_user is None:
        if not pin or not pin.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Result PIN is required for parent lookup",
            )
    elif current_user.role == "student" and current_user.id != student.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students can only view their own report sheet",
        )

    tpl = _get_template_or_create(db)

    requires_pin_check = (current_user is None) or (
        tpl.require_pin_for_results and current_user.role == "student"
    )
    if requires_pin_check:
        sub = (
            db.query(StudentSubscription)
            .filter_by(
                student_id=student.id,
                academic_session=tpl.academic_session,
                term=tpl.current_term,
            )
            .first()
        )
        if sub and (not sub.is_active or sub.status != "paid"):
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="Active subscription is required to view report sheet",
            )

        if not pin or not pin.strip():
            raise HTTPException(status_code=400, detail="Result PIN is required to view report sheet")
        pin_row = (
            db.query(ResultPin)
            .filter_by(
                pin_code=pin.strip().upper(),
                academic_session=tpl.academic_session,
                term=tpl.current_term,
                is_active=True,
            )
            .first()
        )
        if not pin_row or pin_row.uses_count >= pin_row.max_uses:
            raise HTTPException(status_code=400, detail="Invalid or exhausted result PIN")
        if pin_row.bound_student_id and pin_row.bound_student_id != student.id:
            raise HTTPException(status_code=403, detail="Result PIN is bound to another student")
        if not pin_row.bound_student_id:
            pin_row.bound_student_id = student.id
        pin_row.uses_count += 1
        db.commit()

    scores = (
        db.query(Score)
        .filter_by(
            student_id=student.id,
            academic_session=tpl.academic_session,
            term=tpl.current_term,
        )
        .all()
    )

    score_items: List[ScoreOut] = []
    for sc in scores:
        subj = db.query(Subject).filter(Subject.id == sc.subject_id).first()
        score_items.append(
            ScoreOut(
                id=sc.id,
                student_id=student.id,
                student_name=student.full_name,
                admission_no=student.username,
                subject_id=sc.subject_id,
                subject_name=subj.name if subj else "Subject",
                ca1=sc.ca1,
                ca2=sc.ca2,
                exam=sc.exam,
                total=sc.total,
                grade=sc.grade,
                remark=sc.remark,
            )
        )

    score_items.sort(key=lambda x: x.subject_name)

    max_per_subject = float(tpl.ca1_max + tpl.ca2_max + tpl.exam_max)
    grand_total = round(sum(s.total for s in score_items), 2)
    max_obtainable = round(len(score_items) * max_per_subject, 2)
    average = round((grand_total / max_obtainable) * 100, 2) if max_obtainable else 0.0
    overall_grade, _ = calculate_grade(average)

    classmates = db.query(User).filter(User.role == "student", User.class_id == student.class_id).all()
    averages = []
    for mate in classmates:
        mate_scores = (
            db.query(Score)
            .filter_by(student_id=mate.id, academic_session=tpl.academic_session, term=tpl.current_term)
            .all()
        )
        mate_total = sum(m.total for m in mate_scores)
        mate_max = len(mate_scores) * max_per_subject
        mate_avg = round((mate_total / mate_max) * 100, 2) if mate_max else 0.0
        averages.append((mate.id, mate_avg))

    averages.sort(key=lambda x: x[1], reverse=True)
    rank = next((idx + 1 for idx, item in enumerate(averages) if item[0] == student.id), 1)

    summary_row = (
        db.query(TermReportSummary)
        .filter_by(student_id=student.id, academic_session=tpl.academic_session, term=tpl.current_term)
        .first()
    )
    summary_data = (
        SummaryUpdate(
            student_id=student.id,
            days_opened=summary_row.days_opened,
            days_present=summary_row.days_present,
            punctuality=summary_row.punctuality,
            neatness=summary_row.neatness,
            conduct=summary_row.conduct,
            teacher_remark=summary_row.teacher_remark,
            principal_remark=summary_row.principal_remark,
        )
        if summary_row
        else SummaryUpdate(student_id=student.id)
    )

    return ReportSheetOut(
        template=TemplateOut.model_validate(tpl),
        student=serialize_user(student, db),
        scores=score_items,
        summary=summary_data,
        grand_total=grand_total,
        max_obtainable=max_obtainable,
        average=average,
        overall_grade=overall_grade,
        class_size=len(classmates),
        position=ordinal(rank),
    )