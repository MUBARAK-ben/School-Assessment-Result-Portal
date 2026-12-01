import csv
import io
import os
import secrets
import uuid
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import asc, desc
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import (
    ACTIVE_TOKENS,
    create_session_token,
    get_current_user,
    hash_password,
    require_admin,
    require_staff,
    revoke_session_token,
    verify_password,
)
from database import Base, SessionLocal, engine, get_db
from models import (
    AcademicSession,
    AcademicTerm,
    AuditLog,
    ClassAttendanceLog,
    FeePayment,
    GradingRule,
    ResultPin,
    SchoolAttendanceLog,
    SchoolClass,
    SchoolSection,
    SchoolSettings,
    Student,
    StudentResult,
    Subject,
    SubscriptionRenewal,
    TeacherAssignment,
    TermRemark,
    User,
)
from schemas import (
    AnnualRenewalRequest,
    AssignmentCreate,
    BatchScoreEntry,
    ClassCreate,
    ClassSignInRequest,
    ClassSignOutRequest,
    FeePaymentCreate,
    GradingRuleCreate,
    GradingRuleUpdate,
    LoginRequest,
    PinGenerateRequest,
    PromoteClassRequest,
    ResultLookupRequest,
    SchoolSignInRequest,
    SchoolSignOutRequest,
    SectionCreate,
    SessionCreate,
    SettingsUpdate,
    StudentBulkImport,
    StudentCreate,
    StudentFeeUpdate,
    SubjectCreate,
    TeacherCreate,
    TermCreate,
    TermRemarkUpdate,
    UserOut,
)

app = FastAPI(
    title="AL-HILAL MODEL ACADEMY Portal API",
    version="4.0.0-commercial",
    description="Commercial School Management, Annual Subscription Renewal, Bursary, Result PIN, Grading & Dual Attendance API",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def make_unique_username(db: Session, preferred: Optional[str], staff_id: str, email: str) -> str:
    raw_base = (
        (preferred or "").strip()
        or (email.split("@")[0].strip() if email and "@" in email else "")
        or staff_id.strip()
        or "staff"
    )
    cleaned = "".join(ch if ch.isalnum() or ch in ("_", ".") else "_" for ch in raw_base.lower()).strip("_.")
    if not cleaned:
        cleaned = "staff"
    candidate = cleaned
    counter = 1
    while db.query(User).filter(User.username == candidate).first() is not None:
        candidate = f"{cleaned}_{counter}"
        counter += 1
    return candidate


def make_unique_serial(db: Session) -> str:
    for _ in range(15):
        serial = f"AHMA-SN-{uuid.uuid4().hex[:10].upper()}"
        if db.query(ResultPin).filter(ResultPin.serial_number == serial).first() is None:
            return serial
    return f"AHMA-SN-{secrets.token_hex(6).upper()}"


def make_unique_pin(db: Session) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(25):
        code = "".join(secrets.choice(alphabet) for _ in range(10))
        formatted = f"{code[:5]}-{code[5:]}"
        if db.query(ResultPin).filter(ResultPin.pin_code == formatted).first() is None:
            return formatted
    return f"PIN-{secrets.token_hex(4).upper()}"


def make_receipt_number(prefix: str = "RCP") -> str:
    return f"{prefix}-{datetime.utcnow().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def evaluate_subscription(settings: Optional[SchoolSettings]) -> dict:
    now = datetime.utcnow()
    if not settings:
        return {
            "status": "ACTIVE",
            "days_remaining": 365,
            "expires_at": (now + timedelta(days=365)).isoformat(),
            "grace_end_at": (now + timedelta(days=379)).isoformat(),
            "in_grace": False,
            "blocked": False,
            "plan_name": "Annual Commercial License",
            "annual_fee_amount": 250000.0,
            "grace_period_days": 14,
            "enforce_subscription": True,
            "last_renewal_ref": "INIT-ANNUAL-2026",
        }

    expires_at = settings.subscription_expires_at or (now + timedelta(days=365))
    grace_days = int(settings.grace_period_days or 0)
    grace_end = expires_at + timedelta(days=grace_days)
    seconds_left = (expires_at - now).total_seconds()
    days_remaining = int(seconds_left // 86400) if seconds_left > 0 else -int(abs(seconds_left) // 86400)

    if now <= expires_at:
        sub_status = "DUE_SOON" if days_remaining <= 30 else "ACTIVE"
        in_grace = False
        blocked = False
    elif now <= grace_end:
        sub_status = "GRACE_PERIOD"
        in_grace = True
        blocked = False
    else:
        sub_status = "EXPIRED"
        in_grace = False
        blocked = bool(settings.enforce_subscription)

    return {
        "status": sub_status,
        "days_remaining": days_remaining,
        "expires_at": expires_at.isoformat(),
        "grace_end_at": grace_end.isoformat(),
        "in_grace": in_grace,
        "blocked": blocked,
        "plan_name": settings.subscription_plan,
        "annual_fee_amount": settings.annual_fee_amount,
        "grace_period_days": grace_days,
        "enforce_subscription": bool(settings.enforce_subscription),
        "last_renewal_ref": settings.last_renewal_ref,
    }


def assert_subscription_active(db: Session, allow_admin_manage: bool = False) -> dict:
    settings = db.query(SchoolSettings).first()
    sub = evaluate_subscription(settings)
    if sub["blocked"] and not allow_admin_manage:
        raise HTTPException(
            status_code=402,
            detail=f"Annual subscription expired on {sub['expires_at'][:10]} (grace ended {sub['grace_end_at'][:10]}). Please renew annual license.",
        )
    return sub


def compute_grade_and_remark(db: Session, score: float) -> tuple[str, str]:
    rules = db.query(GradingRule).order_by(asc(GradingRule.sort_order), desc(GradingRule.max_score)).all()
    for r in rules:
        if r.min_score <= score <= r.max_score:
            return r.grade, r.remark
    if score >= 70:
        return "A", "Distinction"
    if score >= 60:
        return "B", "Very Good"
    if score >= 50:
        return "C", "Credit"
    if score >= 45:
        return "D", "Pass"
    if score >= 40:
        return "E", "Fair"
    return "F", "Needs Improvement"


def log_audit(db: Session, actor_username: str, actor_role: str, action: str, detail: str = "") -> None:
    db.add(
        AuditLog(
            actor_username=actor_username or "system",
            actor_role=actor_role or "system",
            action=action,
            detail=detail[:295],
        )
    )


def get_active_term(db: Session, explicit_term_id: Optional[int] = None) -> AcademicTerm:
    if explicit_term_id:
        term = db.query(AcademicTerm).filter(AcademicTerm.id == explicit_term_id).first()
        if not term:
            raise HTTPException(status_code=404, detail="Selected academic term not found.")
        return term
    term = db.query(AcademicTerm).filter(AcademicTerm.is_active == True).first()
    if not term:
        term = db.query(AcademicTerm).order_by(desc(AcademicTerm.id)).first()
    if not term:
        raise HTTPException(status_code=400, detail="No academic term configured yet.")
    return term


def seed_initial_data(db: Session) -> None:
    now = datetime.utcnow()
    settings = db.query(SchoolSettings).first()
    if not settings:
        settings = SchoolSettings(
            school_code="AHMA-NG",
            school_name="AL-HILAL MODEL ACADEMY",
            motto="Excellence in Knowledge, Character & Discipline",
            address="Plot 14 Crescent Road, Zaria / Kaduna & Kogi Corridor",
            contact_email="admissions@alhilalmodel.edu.ng",
            contact_phone="+234 800 000 0000",
            primary_color="#0f5132",
            accent_color="#c59b27",
            principal_name="Alhaji M. Bello (Principal)",
            next_term_resumption="January 12, 2027",
            results_published=True,
            results_locked=False,
            grading_locked=False,
            enforce_fee_clearance=True,
            max_pin_attempts=5,
            lock_message="Official results are currently locked by School Administration.",
            license_tier="Commercial Pro Annual",
            license_status="ACTIVE",
            subscription_plan="Annual Commercial License",
            annual_fee_amount=250000.0,
            subscription_started_at=now,
            subscription_expires_at=now + timedelta(days=365),
            grace_period_days=14,
            enforce_subscription=True,
            last_renewal_ref="INIT-ANNUAL-2026",
            demo_mode_enabled=True,
        )
        db.add(settings)
        db.flush()

        db.add(
            SubscriptionRenewal(
                school_code=settings.school_code,
                plan_name=settings.subscription_plan,
                amount_paid=settings.annual_fee_amount,
                receipt_ref="INIT-ANNUAL-2026",
                previous_expiry=now,
                new_expiry=settings.subscription_expires_at,
                renewed_by="system",
                notes="Initial 1-year commercial subscription provisioned",
            )
        )

    session_obj = db.query(AcademicSession).filter(AcademicSession.name == "2026/2027").first()
    if not session_obj:
        session_obj = AcademicSession(name="2026/2027", is_current=True)
        db.add(session_obj)
        db.flush()

    first_term = db.query(AcademicTerm).filter(AcademicTerm.label == "2026/2027 - First Term").first()
    if not first_term:
        first_term = AcademicTerm(
            session_id=session_obj.id,
            name="First Term",
            label="2026/2027 - First Term",
            is_active=True,
        )
        db.add(first_term)
        db.flush()

    for t_name in ("Second Term", "Third Term"):
        t_label = f"2026/2027 - {t_name}"
        if db.query(AcademicTerm).filter(AcademicTerm.label == t_label).first() is None:
            db.add(
                AcademicTerm(
                    session_id=session_obj.id,
                    name=t_name,
                    label=t_label,
                    is_active=False,
                )
            )

    sections_spec = [
        ("Early Years & Nursery", "NUR", "Foundational literacy, numeracy & moral guidance", 1),
        ("Primary School", "PRI", "Primary 1 to Primary 5 core & Islamic/Arabic studies", 2),
        ("Junior Secondary", "JSS", "JSS 1 to JSS 3 basic education & pre-vocational", 3),
        ("Senior Secondary", "SSS", "SS 1 to SS 3 science, arts & commercial tracks", 4),
    ]
    sec_map: dict[str, SchoolSection] = {}
    for s_name, s_code, s_desc, s_order in sections_spec:
        sec = db.query(SchoolSection).filter(SchoolSection.code == s_code).first()
        if not sec:
            sec = SchoolSection(name=s_name, code=s_code, description=s_desc, sort_order=s_order)
            db.add(sec)
            db.flush()
        sec_map[s_code] = sec

    classes_spec = [
        ("JSS 1A", "JSS", 1),
        ("JSS 2A", "JSS", 2),
        ("SS 1 Science", "SSS", 3),
        ("Primary 5A", "PRI", 4),
    ]
    cls_map: dict[str, SchoolClass] = {}
    for c_name, s_code, lvl in classes_spec:
        cls = db.query(SchoolClass).filter(SchoolClass.name == c_name).first()
        if not cls:
            cls = SchoolClass(section_id=sec_map[s_code].id, name=c_name, level_order=lvl)
            db.add(cls)
            db.flush()
        cls_map[c_name] = cls

    subjects_spec = [
        ("Mathematics", "MTH101", 40.0, 60.0),
        ("English Language", "ENG101", 40.0, 60.0),
        ("Arabic & Islamic Studies", "ARB101", 40.0, 60.0),
        ("Basic Science & ICT", "SCI101", 40.0, 60.0),
    ]
    subj_map: dict[str, Subject] = {}
    for sub_name, sub_code, max_ca, max_ex in subjects_spec:
        subj = db.query(Subject).filter(Subject.code == sub_code).first()
        if not subj:
            subj = Subject(name=sub_name, code=sub_code, max_ca_score=max_ca, max_exam_score=max_ex)
            db.add(subj)
            db.flush()
        subj_map[sub_code] = subj

    default_rules = [
        ("A", 70.0, 100.0, "Distinction", 1),
        ("B", 60.0, 69.9, "Very Good", 2),
        ("C", 50.0, 59.9, "Credit", 3),
        ("D", 45.0, 49.9, "Pass", 4),
        ("E", 40.0, 44.9, "Fair", 5),
        ("F", 0.0, 39.9, "Needs Improvement", 6),
    ]
    for g, lo, hi, rem, order in default_rules:
        if db.query(GradingRule).filter(GradingRule.grade == g).first() is None:
            db.add(GradingRule(grade=g, min_score=lo, max_score=hi, remark=rem, sort_order=order))

    if db.query(User).filter(User.username == "admin").first() is None:
        db.add(
            User(
                username="admin",
                staff_id="ADM-001",
                full_name="Abdullah Mubarak (Principal Admin)",
                email="admin@alhilalmodel.edu.ng",
                phone="+234 803 000 0001",
                role="admin",
                password_hash=hash_password("Admin@123"),
                is_active=True,
            )
        )

    t1 = db.query(User).filter(User.staff_id == "TCH-001").first()
    if not t1:
        t1 = User(
            username="ustadh_yusuf",
            staff_id="TCH-001",
            full_name="Ustadh Yusuf Ibrahim",
            email="yusuf@alhilalmodel.edu.ng",
            phone="+234 803 000 0002",
            role="teacher",
            password_hash=hash_password("Teacher@123"),
            is_active=True,
        )
        db.add(t1)
        db.flush()

    t2 = db.query(User).filter(User.staff_id == "TCH-002").first()
    if not t2:
        t2 = User(
            username="malama_amina",
            staff_id="TCH-002",
            full_name="Malama Amina Bello",
            email="amina@alhilalmodel.edu.ng",
            phone="+234 803 000 0003",
            role="teacher",
            password_hash=hash_password("Teacher@123"),
            is_active=True,
        )
        db.add(t2)
        db.flush()

    if db.query(TeacherAssignment).count() == 0:
        db.add_all(
            [
                TeacherAssignment(
                    teacher_id=t1.id,
                    class_id=cls_map["JSS 1A"].id,
                    subject_id=subj_map["ARB101"].id,
                    term_id=first_term.id,
                ),
                TeacherAssignment(
                    teacher_id=t1.id,
                    class_id=cls_map["JSS 1A"].id,
                    subject_id=subj_map["MTH101"].id,
                    term_id=first_term.id,
                ),
                TeacherAssignment(
                    teacher_id=t2.id,
                    class_id=cls_map["JSS 1A"].id,
                    subject_id=subj_map["ENG101"].id,
                    term_id=first_term.id,
                ),
            ]
        )

    s1 = db.query(Student).filter(Student.admission_number == "AHMA/2026/001").first()
    if not s1:
        s1 = Student(
            admission_number="AHMA/2026/001",
            full_name="Zainab Abdullahi",
            gender="Female",
            guardian_name="Alhaji Abdullahi Musa",
            guardian_phone="+234 806 111 2233",
            class_id=cls_map["JSS 1A"].id,
            total_fee_due=65000.0,
            amount_paid=65000.0,
            fee_cleared=True,
            fee_balance=0.0,
            days_present=54,
            days_total=56,
        )
        db.add(s1)
        db.flush()

    s2 = db.query(Student).filter(Student.admission_number == "AHMA/2026/002").first()
    if not s2:
        s2 = Student(
            admission_number="AHMA/2026/002",
            full_name="Ibrahim Suleiman",
            gender="Male",
            guardian_name="Hajiya Hafsat Suleiman",
            guardian_phone="+234 806 444 5566",
            class_id=cls_map["JSS 1A"].id,
            total_fee_due=65000.0,
            amount_paid=50000.0,
            fee_cleared=False,
            fee_balance=15000.0,
            days_present=50,
            days_total=56,
        )
        db.add(s2)
        db.flush()

    if db.query(ResultPin).filter(ResultPin.pin_code == "HILAL-2026A").first() is None:
        db.add(
            ResultPin(
                serial_number=make_unique_serial(db),
                pin_code="HILAL-2026A",
                batch_code="SEED-BATCH-01",
                student_id=s1.id,
                term_id=first_term.id,
                max_uses=10,
                uses_count=0,
                failed_attempts=0,
                is_active=True,
            )
        )

    if db.query(ResultPin).filter(ResultPin.pin_code == "HILAL-2026B").first() is None:
        db.add(
            ResultPin(
                serial_number=make_unique_serial(db),
                pin_code="HILAL-2026B",
                batch_code="SEED-BATCH-01",
                student_id=s2.id,
                term_id=first_term.id,
                max_uses=10,
                uses_count=0,
                failed_attempts=0,
                is_active=True,
            )
        )

    if db.query(StudentResult).filter(StudentResult.student_id == s1.id, StudentResult.term_id == first_term.id).count() == 0:
        for subj, ca, ex in [
            (subj_map["ARB101"], 36.0, 52.0),
            (subj_map["MTH101"], 34.0, 49.0),
            (subj_map["ENG101"], 32.0, 46.0),
        ]:
            tot = round(ca + ex, 1)
            gr, rem = compute_grade_and_remark(db, tot)
            db.add(
                StudentResult(
                    student_id=s1.id,
                    subject_id=subj.id,
                    term_id=first_term.id,
                    teacher_id=t1.id,
                    ca_score=ca,
                    exam_score=ex,
                    total_score=tot,
                    grade=gr,
                    remark=rem,
                    teacher_remark="Consistent and focused in class.",
                    principal_remark="Commendable performance.",
                )
            )

    if db.query(TermRemark).filter(TermRemark.student_id == s1.id, TermRemark.term_id == first_term.id).first() is None:
        db.add(
            TermRemark(
                student_id=s1.id,
                term_id=first_term.id,
                teacher_remark="Exemplary conduct, neat notes, and steady academic growth.",
                principal_remark="A role model student at Al-Hilal Model Academy. Keep shining.",
                punctuality_rating=5,
                neatness_rating=5,
                conduct_rating=5,
            )
        )

    if db.query(AuditLog).count() == 0:
        log_audit(db, "admin", "admin", "SYSTEM_SEED", "Initialized Al-Hilal Model Academy v4.0.0 commercial database.")

    db.commit()


@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()


# ---------------- HEALTH, SUBSCRIPTION & PUBLIC BOOTSTRAP ----------------
@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    term_count = db.query(AcademicTerm).count()
    settings = db.query(SchoolSettings).first()
    sub = evaluate_subscription(settings)
    return {
        "status": "ok",
        "service": settings.school_name if settings else "AL-HILAL MODEL ACADEMY Portal",
        "subscription_status": sub["status"],
        "days_remaining": sub["days_remaining"],
        "terms_configured": term_count,
        "timestamp": datetime.utcnow().isoformat(),
    }


@app.get("/api/public/bootstrap")
def public_bootstrap(db: Session = Depends(get_db)):
    settings = db.query(SchoolSettings).first()
    terms = db.query(AcademicTerm).order_by(asc(AcademicTerm.id)).all()
    sessions = db.query(AcademicSession).order_by(asc(AcademicSession.id)).all()
    rules = db.query(GradingRule).order_by(asc(GradingRule.sort_order), desc(GradingRule.max_score)).all()
    active_term = next((t for t in terms if t.is_active), terms[0] if terms else None)
    sub = evaluate_subscription(settings)

    return {
        "settings": {
            "school_code": settings.school_code if settings else "AHMA-NG",
            "school_name": settings.school_name if settings else "AL-HILAL MODEL ACADEMY",
            "motto": settings.motto if settings else "",
            "address": settings.address if settings else "",
            "contact_email": settings.contact_email if settings else "",
            "contact_phone": settings.contact_phone if settings else "",
            "primary_color": settings.primary_color if settings else "#0f5132",
            "accent_color": settings.accent_color if settings else "#c59b27",
            "principal_name": settings.principal_name if settings else "",
            "next_term_resumption": settings.next_term_resumption if settings else "",
            "results_published": bool(settings.results_published) if settings else True,
            "results_locked": bool(settings.results_locked) if settings else False,
            "grading_locked": bool(settings.grading_locked) if settings else False,
            "enforce_fee_clearance": bool(settings.enforce_fee_clearance) if settings else True,
            "max_pin_attempts": settings.max_pin_attempts if settings else 5,
            "lock_message": settings.lock_message if settings else "",
            "license_tier": settings.license_tier if settings else "Commercial Pro Annual",
            "license_status": sub["status"],
            "demo_mode_enabled": bool(settings.demo_mode_enabled) if settings else True,
        },
        "subscription": sub,
        "active_term": {
            "id": active_term.id,
            "name": active_term.name,
            "label": active_term.label,
            "is_active": active_term.is_active,
        }
        if active_term
        else None,
        "sessions": [{"id": s.id, "name": s.name, "is_current": s.is_current} for s in sessions],
        "terms": [
            {"id": t.id, "session_id": t.session_id, "name": t.name, "label": t.label, "is_active": t.is_active}
            for t in terms
        ],
        "grading_rules": [
            {
                "id": r.id,
                "grade": r.grade,
                "min_score": r.min_score,
                "max_score": r.max_score,
                "remark": r.remark,
                "sort_order": r.sort_order,
            }
            for r in rules
        ],
    }


# ---------------- AUTH ----------------
@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    ident = payload.identifier.strip().lower()
    user = (
        db.query(User)
        .filter(
            (User.username == ident)
            | (User.staff_id == payload.identifier.strip().upper())
            | (User.staff_id == payload.identifier.strip())
            | (User.email == ident)
        )
        .first()
    )
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials or inactive account.")

    token = create_session_token(user)
    log_audit(db, user.username, user.role, "LOGIN", f"Signed in as {user.role}")
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "staff_id": user.staff_id,
            "full_name": user.full_name,
            "email": user.email,
            "phone": user.phone,
            "role": user.role,
        },
    }


@app.post("/api/auth/logout")
def logout(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)):
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        revoke_session_token(token)
        log_audit(db, "staff", "staff", "LOGOUT", "Session token revoked")
        db.commit()
    return {"message": "Signed out."}


@app.get("/api/auth/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user


# ---------------- ANNUAL SUBSCRIPTION & RENEWAL ----------------
@app.get("/api/admin/subscription")
def get_subscription_status(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    settings = db.query(SchoolSettings).first()
    sub = evaluate_subscription(settings)
    history = db.query(SubscriptionRenewal).order_by(desc(SubscriptionRenewal.id)).limit(30).all()
    return {
        "subscription": sub,
        "history": [
            {
                "id": h.id,
                "school_code": h.school_code,
                "plan_name": h.plan_name,
                "amount_paid": h.amount_paid,
                "receipt_ref": h.receipt_ref,
                "previous_expiry": h.previous_expiry.isoformat(),
                "new_expiry": h.new_expiry.isoformat(),
                "renewed_by": h.renewed_by,
                "notes": h.notes,
                "created_at": h.created_at.isoformat(),
            }
            for h in history
        ],
    }


@app.post("/api/admin/subscription/renew")
def renew_annual_subscription(
    payload: AnnualRenewalRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = db.query(SchoolSettings).first()
    if not settings:
        settings = SchoolSettings()
        db.add(settings)
        db.flush()

    now = datetime.utcnow()
    base_date = (
        settings.subscription_expires_at
        if settings.subscription_expires_at and settings.subscription_expires_at > now
        else now
    )
    days_to_add = 365 * int(payload.years)
    new_expiry = base_date + timedelta(days=days_to_add)
    receipt_ref = (payload.payment_ref or "").strip().upper() or make_receipt_number("REN")

    if db.query(SubscriptionRenewal).filter(SubscriptionRenewal.receipt_ref == receipt_ref).first():
        receipt_ref = make_receipt_number("REN")

    plan_label = (payload.plan_name or settings.subscription_plan or "Annual Commercial License").strip()
    renewal = SubscriptionRenewal(
        school_code=settings.school_code,
        plan_name=plan_label,
        amount_paid=float(payload.amount_paid),
        receipt_ref=receipt_ref,
        previous_expiry=base_date,
        new_expiry=new_expiry,
        renewed_by=admin.username,
        notes=payload.notes.strip() or f"Renewed +{payload.years} year(s)",
    )
    db.add(renewal)

    settings.subscription_plan = plan_label
    settings.annual_fee_amount = float(payload.amount_paid) if payload.amount_paid > 0 else settings.annual_fee_amount
    settings.subscription_expires_at = new_expiry
    settings.last_renewal_ref = receipt_ref
    settings.license_status = "ACTIVE"
    settings.updated_at = now

    log_audit(
        db,
        admin.username,
        admin.role,
        "RENEW_SUBSCRIPTION",
        f"Renewed +{payload.years} yr(s) until {new_expiry.strftime('%Y-%m-%d')} | Ref: {receipt_ref}",
    )
    db.commit()
    db.refresh(settings)

    return {
        "message": f"Annual subscription renewed through {new_expiry.strftime('%Y-%m-%d')}.",
        "receipt_ref": receipt_ref,
        "subscription": evaluate_subscription(settings),
    }


# ---------------- ADMIN OVERVIEW, SETTINGS, SESSIONS, TERMS & PROMOTION ----------------
@app.get("/api/admin/overview")
def admin_overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    active_term = get_active_term(db)
    settings = db.query(SchoolSettings).first()
    sub = evaluate_subscription(settings)

    on_campus_count = (
        db.query(SchoolAttendanceLog)
        .filter(SchoolAttendanceLog.term_id == active_term.id, SchoolAttendanceLog.sign_out_time.is_(None))
        .count()
    )
    active_classes_count = (
        db.query(ClassAttendanceLog)
        .filter(ClassAttendanceLog.term_id == active_term.id, ClassAttendanceLog.exited_at.is_(None))
        .count()
    )
    total_outstanding = sum(float(s.fee_balance or 0.0) for s in db.query(Student).all())

    return {
        "active_term": active_term.label,
        "teachers_count": db.query(User).filter(User.role == "teacher").count(),
        "students_count": db.query(Student).count(),
        "classes_count": db.query(SchoolClass).count(),
        "subjects_count": db.query(Subject).count(),
        "pins_count": db.query(ResultPin).count(),
        "active_pins_count": db.query(ResultPin).filter(ResultPin.is_active == True).count(),
        "grading_rules_count": db.query(GradingRule).count(),
        "teachers_on_campus": on_campus_count,
        "active_class_sessions": active_classes_count,
        "outstanding_fees": round(total_outstanding, 2),
        "subscription_status": sub["status"],
        "days_remaining": sub["days_remaining"],
    }


@app.put("/api/admin/settings")
def update_settings(payload: SettingsUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    settings = db.query(SchoolSettings).first()
    if not settings:
        settings = SchoolSettings()
        db.add(settings)
        db.flush()

    data = payload.model_dump(exclude_unset=True)
    for field, val in data.items():
        if val is not None:
            setattr(settings, field, val)
    settings.updated_at = datetime.utcnow()
    log_audit(db, admin.username, admin.role, "UPDATE_SETTINGS", f"Updated keys: {', '.join(data.keys())}")
    db.commit()
    db.refresh(settings)
    return {
        "message": "School & portal settings saved.",
        "subscription": evaluate_subscription(settings),
        "settings": {
            "school_code": settings.school_code,
            "school_name": settings.school_name,
            "motto": settings.motto,
            "address": settings.address,
            "contact_phone": settings.contact_phone,
            "principal_name": settings.principal_name,
            "next_term_resumption": settings.next_term_resumption,
            "results_published": settings.results_published,
            "results_locked": settings.results_locked,
            "grading_locked": settings.grading_locked,
            "enforce_fee_clearance": settings.enforce_fee_clearance,
            "enforce_subscription": settings.enforce_subscription,
            "max_pin_attempts": settings.max_pin_attempts,
            "lock_message": settings.lock_message,
        },
    }


@app.post("/api/admin/sessions")
def create_session(payload: SessionCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    if db.query(AcademicSession).filter(AcademicSession.name == payload.name.strip()).first():
        raise HTTPException(status_code=400, detail="Academic session already exists.")
    if payload.set_current:
        db.query(AcademicSession).update({AcademicSession.is_current: False})
    sess = AcademicSession(name=payload.name.strip(), is_current=payload.set_current)
    db.add(sess)
    log_audit(db, admin.username, admin.role, "CREATE_SESSION", f"Created session {sess.name}")
    db.commit()
    db.refresh(sess)
    return {"id": sess.id, "name": sess.name, "is_current": sess.is_current}


@app.put("/api/admin/sessions/{session_id}/activate")
def activate_session(session_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sess = db.query(AcademicSession).filter(AcademicSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")
    db.query(AcademicSession).update({AcademicSession.is_current: False})
    sess.is_current = True
    log_audit(db, admin.username, admin.role, "ACTIVATE_SESSION", f"Set {sess.name} as current session")
    db.commit()
    return {"message": f"Session {sess.name} is now active."}


@app.post("/api/admin/terms")
def create_term(payload: TermCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    sess = db.query(AcademicSession).filter(AcademicSession.id == payload.session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")
    label = f"{sess.name} - {payload.name.strip()}"
    if db.query(AcademicTerm).filter(AcademicTerm.label == label).first():
        raise HTTPException(status_code=400, detail="Term already exists for this session.")
    if payload.set_active:
        db.query(AcademicTerm).update({AcademicTerm.is_active: False})
    term = AcademicTerm(
        session_id=sess.id,
        name=payload.name.strip(),
        label=label,
        is_active=payload.set_active,
    )
    db.add(term)
    log_audit(db, admin.username, admin.role, "CREATE_TERM", f"Created term {label}")
    db.commit()
    db.refresh(term)
    return {"id": term.id, "session_id": term.session_id, "name": term.name, "label": term.label, "is_active": term.is_active}


@app.put("/api/admin/terms/{term_id}/activate")
def activate_term(term_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    term = db.query(AcademicTerm).filter(AcademicTerm.id == term_id).first()
    if not term:
        raise HTTPException(status_code=404, detail="Term not found.")
    db.query(AcademicTerm).update({AcademicTerm.is_active: False})
    term.is_active = True
    log_audit(db, admin.username, admin.role, "ACTIVATE_TERM", f"Activated {term.label}")
    db.commit()
    return {"message": f"Active term set to {term.label}."}


@app.post("/api/admin/students/promote")
def promote_students(payload: PromoteClassRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    if payload.from_class_id == payload.to_class_id:
        raise HTTPException(status_code=400, detail="Source and destination classes must be different.")
    from_cls = db.query(SchoolClass).filter(SchoolClass.id == payload.from_class_id).first()
    to_cls = db.query(SchoolClass).filter(SchoolClass.id == payload.to_class_id).first()
    if not from_cls or not to_cls:
        raise HTTPException(status_code=404, detail="Source or target class not found.")

    students = db.query(Student).filter(Student.class_id == from_cls.id).all()
    for st in students:
        st.class_id = to_cls.id
        if not payload.carry_over_balance:
            st.fee_balance = 0.0
            st.fee_cleared = True

    log_audit(
        db,
        admin.username,
        admin.role,
        "PROMOTE_CLASS",
        f"Promoted {len(students)} student(s) from {from_cls.name} to {to_cls.name}",
    )
    db.commit()
    return {"message": f"Promoted {len(students)} student(s) from {from_cls.name} to {to_cls.name}.", "promoted_count": len(students)}


# ---------------- SECTIONS, CLASSES, SUBJECTS ----------------
@app.get("/api/academic/structure")
def academic_structure(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sections = db.query(SchoolSection).order_by(asc(SchoolSection.sort_order), asc(SchoolSection.id)).all()
    classes = db.query(SchoolClass).order_by(asc(SchoolClass.level_order), asc(SchoolClass.id)).all()
    subjects = db.query(Subject).order_by(asc(Subject.name)).all()
    sec_lookup = {s.id: s.name for s in sections}
    return {
        "sections": [
            {"id": s.id, "name": s.name, "code": s.code, "description": s.description, "sort_order": s.sort_order}
            for s in sections
        ],
        "classes": [
            {
                "id": c.id,
                "section_id": c.section_id,
                "section_name": sec_lookup.get(c.section_id, ""),
                "name": c.name,
                "level_order": c.level_order,
            }
            for c in classes
        ],
        "subjects": [
            {
                "id": sub.id,
                "name": sub.name,
                "code": sub.code,
                "max_ca_score": sub.max_ca_score,
                "max_exam_score": sub.max_exam_score,
            }
            for sub in subjects
        ],
    }


@app.post("/api/admin/sections")
def create_section(payload: SectionCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    sec = SchoolSection(
        name=payload.name.strip(),
        code=payload.code.strip().upper(),
        description=payload.description.strip(),
        sort_order=payload.sort_order,
    )
    db.add(sec)
    try:
        log_audit(db, admin.username, admin.role, "CREATE_SECTION", f"Added section {sec.name}")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Section name or code already exists.")
    db.refresh(sec)
    return {"id": sec.id, "name": sec.name, "code": sec.code, "description": sec.description, "sort_order": sec.sort_order}


@app.post("/api/admin/classes")
def create_class(payload: ClassCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    if not db.query(SchoolSection).filter(SchoolSection.id == payload.section_id).first():
        raise HTTPException(status_code=404, detail="Selected section does not exist.")
    cls = SchoolClass(section_id=payload.section_id, name=payload.name.strip(), level_order=payload.level_order)
    db.add(cls)
    try:
        log_audit(db, admin.username, admin.role, "CREATE_CLASS", f"Added class {cls.name}")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Class name already exists.")
    db.refresh(cls)
    return {"id": cls.id, "section_id": cls.section_id, "name": cls.name, "level_order": cls.level_order}


@app.post("/api/admin/subjects")
def create_subject(payload: SubjectCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    subj = Subject(
        name=payload.name.strip(),
        code=payload.code.strip().upper(),
        max_ca_score=payload.max_ca_score,
        max_exam_score=payload.max_exam_score,
    )
    db.add(subj)
    try:
        log_audit(db, admin.username, admin.role, "CREATE_SUBJECT", f"Added subject {subj.name} ({subj.code})")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Subject code already exists.")
    db.refresh(subj)
    return {
        "id": subj.id,
        "name": subj.name,
        "code": subj.code,
        "max_ca_score": subj.max_ca_score,
        "max_exam_score": subj.max_exam_score,
    }


# ---------------- TEACHERS & ASSIGNMENTS ----------------
@app.get("/api/admin/teachers")
def list_teachers(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    teachers = db.query(User).filter(User.role == "teacher").order_by(asc(User.full_name)).all()
    assignments = db.query(TeacherAssignment).all()
    classes = {c.id: c.name for c in db.query(SchoolClass).all()}
    subjects = {s.id: s.name for s in db.query(Subject).all()}
    terms = {t.id: t.label for t in db.query(AcademicTerm).all()}
    out = []
    for t in teachers:
        t_assigns = [
            {
                "id": a.id,
                "class_id": a.class_id,
                "class_name": classes.get(a.class_id, ""),
                "subject_id": a.subject_id,
                "subject_name": subjects.get(a.subject_id, ""),
                "term_id": a.term_id,
                "term_label": terms.get(a.term_id, ""),
            }
            for a in assignments
            if a.teacher_id == t.id
        ]
        out.append(
            {
                "id": t.id,
                "username": t.username,
                "staff_id": t.staff_id,
                "full_name": t.full_name,
                "email": t.email,
                "phone": t.phone,
                "is_active": t.is_active,
                "assignments": t_assigns,
            }
        )
    return {"teachers": out}


@app.post("/api/admin/teachers")
def create_teacher(payload: TeacherCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    staff_id = payload.staff_id.strip().upper()
    if db.query(User).filter(User.staff_id == staff_id).first():
        raise HTTPException(status_code=400, detail=f"Staff ID '{staff_id}' already exists.")
    username = make_unique_username(db, payload.username, staff_id, payload.email or "")
    raw_pwd = (payload.password or "Teacher@123").strip() or "Teacher@123"
    teacher = User(
        username=username,
        staff_id=staff_id,
        full_name=payload.full_name.strip(),
        email=(payload.email or "").strip().lower(),
        phone=(payload.phone or "").strip(),
        role="teacher",
        password_hash=hash_password(raw_pwd),
        is_active=True,
    )
    db.add(teacher)
    try:
        log_audit(db, admin.username, admin.role, "CREATE_TEACHER", f"Created teacher {teacher.full_name} ({staff_id})")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Could not create teacher due to duplicate record.")
    db.refresh(teacher)
    return {
        "message": f"Teacher '{teacher.full_name}' created.",
        "teacher": {
            "id": teacher.id,
            "username": teacher.username,
            "staff_id": teacher.staff_id,
            "full_name": teacher.full_name,
            "email": teacher.email,
            "phone": teacher.phone,
            "is_active": teacher.is_active,
            "default_password": raw_pwd,
        },
    }


@app.post("/api/admin/assignments")
def assign_teacher(payload: AssignmentCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    term = get_active_term(db, payload.term_id)
    if not db.query(User).filter(User.id == payload.teacher_id, User.role == "teacher").first():
        raise HTTPException(status_code=404, detail="Teacher not found.")
    if not db.query(SchoolClass).filter(SchoolClass.id == payload.class_id).first():
        raise HTTPException(status_code=404, detail="Class not found.")
    if not db.query(Subject).filter(Subject.id == payload.subject_id).first():
        raise HTTPException(status_code=404, detail="Subject not found.")
    dup = (
        db.query(TeacherAssignment)
        .filter(
            TeacherAssignment.teacher_id == payload.teacher_id,
            TeacherAssignment.class_id == payload.class_id,
            TeacherAssignment.subject_id == payload.subject_id,
            TeacherAssignment.term_id == term.id,
        )
        .first()
    )
    if dup:
        raise HTTPException(status_code=400, detail="This class & subject assignment already exists for the selected term.")
    assign = TeacherAssignment(
        teacher_id=payload.teacher_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        term_id=term.id,
    )
    db.add(assign)
    log_audit(db, admin.username, admin.role, "ASSIGN_TEACHER", f"Assigned teacher #{payload.teacher_id} in {term.label}")
    db.commit()
    db.refresh(assign)
    return {"id": assign.id, "message": "Class & subject assigned to teacher."}


@app.get("/api/teacher/assignments")
def get_my_assignments(
    term_id: Optional[int] = Query(default=None),
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    term = get_active_term(db, term_id)
    query = db.query(TeacherAssignment).filter(TeacherAssignment.term_id == term.id)
    if staff.role == "teacher":
        query = query.filter(TeacherAssignment.teacher_id == staff.id)
    assigns = query.all()
    classes = {c.id: c for c in db.query(SchoolClass).all()}
    subjects = {s.id: s for s in db.query(Subject).all()}
    teachers = {u.id: u.full_name for u in db.query(User).all()}
    items = []
    for a in assigns:
        c = classes.get(a.class_id)
        s = subjects.get(a.subject_id)
        items.append(
            {
                "id": a.id,
                "teacher_id": a.teacher_id,
                "teacher_name": teachers.get(a.teacher_id, ""),
                "class_id": a.class_id,
                "class_name": c.name if c else "",
                "subject_id": a.subject_id,
                "subject_name": s.name if s else "",
                "subject_code": s.code if s else "",
                "max_ca_score": s.max_ca_score if s else 40.0,
                "max_exam_score": s.max_exam_score if s else 60.0,
                "term_id": a.term_id,
                "term_label": term.label,
            }
        )
    return {"term": {"id": term.id, "label": term.label}, "assignments": items}


# ---------------- STUDENTS, BURSARY FEES & RECEIPTS ----------------
@app.get("/api/students")
def list_students(
    class_id: Optional[int] = Query(default=None),
    search: Optional[str] = Query(default=None),
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    q = db.query(Student)
    if class_id:
        q = q.filter(Student.class_id == class_id)
    if search and search.strip():
        needle = f"%{search.strip()}%"
        q = q.filter((Student.full_name.ilike(needle)) | (Student.admission_number.ilike(needle)))
    students = q.order_by(asc(Student.full_name)).all()
    classes = {c.id: c.name for c in db.query(SchoolClass).all()}
    return {
        "students": [
            {
                "id": st.id,
                "admission_number": st.admission_number,
                "full_name": st.full_name,
                "gender": st.gender,
                "guardian_name": st.guardian_name,
                "guardian_phone": st.guardian_phone,
                "class_id": st.class_id,
                "class_name": classes.get(st.class_id, ""),
                "total_fee_due": st.total_fee_due,
                "amount_paid": st.amount_paid,
                "fee_cleared": st.fee_cleared,
                "fee_balance": st.fee_balance,
                "days_present": st.days_present,
                "days_total": st.days_total,
            }
            for st in students
        ]
    }


@app.post("/api/admin/students")
def create_student(payload: StudentCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    if not db.query(SchoolClass).filter(SchoolClass.id == payload.class_id).first():
        raise HTTPException(status_code=404, detail="Class not found.")

    cleared = bool(payload.fee_cleared)
    bal = 0.0 if cleared else max(0.0, float(payload.fee_balance))
    due = float(payload.total_fee_due or (bal + float(payload.amount_paid or 0.0)))
    paid = float(payload.amount_paid or (max(0.0, due - bal)))

    st = Student(
        admission_number=payload.admission_number.strip().upper(),
        full_name=payload.full_name.strip(),
        gender=payload.gender.strip() or "Male",
        guardian_name=payload.guardian_name.strip(),
        guardian_phone=payload.guardian_phone.strip(),
        class_id=payload.class_id,
        total_fee_due=due,
        amount_paid=paid,
        fee_cleared=cleared,
        fee_balance=bal,
        days_present=max(0, int(payload.days_present)),
        days_total=max(0, int(payload.days_total)),
    )
    db.add(st)
    try:
        log_audit(db, admin.username, admin.role, "CREATE_STUDENT", f"Enrolled {st.full_name} ({st.admission_number})")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Admission number already exists.")
    db.refresh(st)
    return {"id": st.id, "admission_number": st.admission_number, "full_name": st.full_name, "fee_cleared": st.fee_cleared}


@app.post("/api/admin/students/bulk-import")
def bulk_import_students(payload: StudentBulkImport, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    classes_by_name = {c.name.strip().lower(): c.id for c in db.query(SchoolClass).all()}
    imported = 0
    skipped = []
    for row in payload.rows:
        adm = row.admission_number.strip().upper()
        cls_id = classes_by_name.get(row.class_name.strip().lower())
        if not adm or not row.full_name.strip() or not cls_id:
            skipped.append({"admission_number": adm, "reason": "Missing admission/name or unknown class"})
            continue
        if db.query(Student).filter(Student.admission_number == adm).first():
            skipped.append({"admission_number": adm, "reason": "Duplicate admission number"})
            continue
        cleared = bool(row.fee_cleared)
        bal = 0.0 if cleared else max(0.0, float(row.fee_balance))
        db.add(
            Student(
                admission_number=adm,
                full_name=row.full_name.strip(),
                gender=row.gender.strip() or "Male",
                guardian_name=row.guardian_name.strip(),
                guardian_phone=row.guardian_phone.strip(),
                class_id=cls_id,
                total_fee_due=bal,
                amount_paid=0.0 if not cleared else bal,
                fee_cleared=cleared,
                fee_balance=bal,
            )
        )
        imported += 1
    log_audit(db, admin.username, admin.role, "BULK_IMPORT_STUDENTS", f"Imported {imported}, skipped {len(skipped)}")
    db.commit()
    return {"imported": imported, "skipped": skipped}


@app.put("/api/admin/students/{student_id}/fee-status")
def update_student_fee_status(
    student_id: int,
    payload: StudentFeeUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    st = db.query(Student).filter(Student.id == student_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")
    st.fee_cleared = bool(payload.fee_cleared)
    st.fee_balance = 0.0 if payload.fee_cleared else max(0.0, float(payload.fee_balance))
    if payload.total_fee_due is not None:
        st.total_fee_due = float(payload.total_fee_due)
    if payload.amount_paid is not None:
        st.amount_paid = float(payload.amount_paid)
    log_audit(
        db,
        admin.username,
        admin.role,
        "UPDATE_FEE_STATUS",
        f"{st.admission_number}: cleared={st.fee_cleared}, balance={st.fee_balance}",
    )
    db.commit()
    return {
        "id": st.id,
        "admission_number": st.admission_number,
        "fee_cleared": st.fee_cleared,
        "fee_balance": st.fee_balance,
    }


@app.post("/api/admin/fees/payments")
def record_fee_payment(payload: FeePaymentCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    st = db.query(Student).filter(Student.id == payload.student_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")
    term = get_active_term(db, payload.term_id)
    amt = float(payload.amount)
    rcp = make_receipt_number("FEE")

    payment = FeePayment(
        student_id=st.id,
        term_id=term.id,
        amount=amt,
        payment_method=payload.payment_method.strip() or "Bank Transfer / Bursary",
        receipt_number=rcp,
        note=payload.note.strip(),
        recorded_by=admin.username,
    )
    db.add(payment)

    st.amount_paid = round(float(st.amount_paid or 0.0) + amt, 2)
    if st.fee_balance > 0:
        st.fee_balance = round(max(0.0, float(st.fee_balance) - amt), 2)
    if st.total_fee_due > 0:
        st.fee_balance = round(max(0.0, float(st.total_fee_due) - float(st.amount_paid)), 2)
    if st.fee_balance <= 0:
        st.fee_cleared = True

    log_audit(
        db,
        admin.username,
        admin.role,
        "RECORD_FEE_PAYMENT",
        f"{st.admission_number} paid ₦{amt:,.2f} ({rcp}), bal=₦{st.fee_balance:,.2f}",
    )
    db.commit()
    db.refresh(payment)

    return {
        "message": f"Payment of ₦{amt:,.2f} recorded. Receipt: {rcp}",
        "receipt": {
            "receipt_number": payment.receipt_number,
            "admission_number": st.admission_number,
            "student_name": st.full_name,
            "term": term.label,
            "amount": payment.amount,
            "payment_method": payment.payment_method,
            "remaining_balance": st.fee_balance,
            "fee_cleared": st.fee_cleared,
            "issued_at": payment.created_at.isoformat(),
        },
    }


@app.get("/api/admin/fees/payments")
def list_fee_payments(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    payments = db.query(FeePayment).order_by(desc(FeePayment.id)).limit(100).all()
    students = {s.id: s for s in db.query(Student).all()}
    terms = {t.id: t.label for t in db.query(AcademicTerm).all()}
    return {
        "payments": [
            {
                "id": p.id,
                "receipt_number": p.receipt_number,
                "admission_number": students[p.student_id].admission_number if p.student_id in students else "",
                "student_name": students[p.student_id].full_name if p.student_id in students else "",
                "term_label": terms.get(p.term_id, ""),
                "amount": p.amount,
                "payment_method": p.payment_method,
                "note": p.note,
                "recorded_by": p.recorded_by,
                "created_at": p.created_at.isoformat(),
            }
            for p in payments
        ]
    }


# ---------------- GRADING SCALE & LOCKING ----------------
@app.get("/api/grading-rules")
def list_grading_rules(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    settings = db.query(SchoolSettings).first()
    rules = db.query(GradingRule).order_by(asc(GradingRule.sort_order), desc(GradingRule.max_score)).all()
    return {
        "grading_locked": bool(settings.grading_locked) if settings else False,
        "rules": [
            {
                "id": r.id,
                "grade": r.grade,
                "min_score": r.min_score,
                "max_score": r.max_score,
                "remark": r.remark,
                "sort_order": r.sort_order,
            }
            for r in rules
        ],
    }


@app.post("/api/admin/grading-rules")
def create_grading_rule(payload: GradingRuleCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    settings = db.query(SchoolSettings).first()
    if settings and settings.grading_locked:
        raise HTTPException(status_code=400, detail="Grading scale is currently locked. Unlock it first to edit.")
    if payload.min_score > payload.max_score:
        raise HTTPException(status_code=400, detail="min_score cannot exceed max_score.")

    rule = GradingRule(
        grade=payload.grade.strip().upper(),
        min_score=float(payload.min_score),
        max_score=float(payload.max_score),
        remark=payload.remark.strip(),
        sort_order=payload.sort_order,
    )
    db.add(rule)
    try:
        log_audit(db, admin.username, admin.role, "CREATE_GRADING_RULE", f"Grade {rule.grade} ({rule.min_score}-{rule.max_score})")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Grade '{rule.grade}' already exists.")
    db.refresh(rule)
    return {"id": rule.id, "grade": rule.grade, "min_score": rule.min_score, "max_score": rule.max_score, "remark": rule.remark, "sort_order": rule.sort_order}


@app.put("/api/admin/grading-rules/{rule_id}")
def update_grading_rule(
    rule_id: int,
    payload: GradingRuleUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = db.query(SchoolSettings).first()
    if settings and settings.grading_locked:
        raise HTTPException(status_code=400, detail="Grading scale is locked. Unlock before editing.")
    rule = db.query(GradingRule).filter(GradingRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Grading rule not found.")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        if v is not None:
            setattr(rule, k, v.strip().upper() if k == "grade" and isinstance(v, str) else v)
    if rule.min_score > rule.max_score:
        raise HTTPException(status_code=400, detail="min_score cannot exceed max_score.")
    log_audit(db, admin.username, admin.role, "UPDATE_GRADING_RULE", f"Updated grade rule #{rule.id}")
    db.commit()
    db.refresh(rule)
    return {"id": rule.id, "grade": rule.grade, "min_score": rule.min_score, "max_score": rule.max_score, "remark": rule.remark, "sort_order": rule.sort_order}


@app.delete("/api/admin/grading-rules/{rule_id}")
def delete_grading_rule(rule_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    settings = db.query(SchoolSettings).first()
    if settings and settings.grading_locked:
        raise HTTPException(status_code=400, detail="Grading scale is locked. Unlock before deleting.")
    rule = db.query(GradingRule).filter(GradingRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Grading rule not found.")
    db.delete(rule)
    log_audit(db, admin.username, admin.role, "DELETE_GRADING_RULE", f"Deleted grade rule #{rule_id}")
    db.commit()
    return {"message": "Grading rule deleted."}


# ---------------- RESULT PINS (NON-NULL SERIAL + ROTATION + CSV) ----------------
@app.get("/api/admin/pins")
def list_pins(term_id: Optional[int] = Query(default=None), admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = db.query(ResultPin)
    if term_id:
        q = q.filter(ResultPin.term_id == term_id)
    pins = q.order_by(desc(ResultPin.id)).all()
    students = {s.id: s for s in db.query(Student).all()}
    terms = {t.id: t.label for t in db.query(AcademicTerm).all()}
    return {
        "pins": [
            {
                "id": p.id,
                "serial_number": p.serial_number,
                "pin_code": p.pin_code,
                "batch_code": p.batch_code,
                "student_id": p.student_id,
                "student_name": students[p.student_id].full_name if p.student_id in students else "Any Student in Term",
                "admission_number": students[p.student_id].admission_number if p.student_id in students else "-",
                "term_id": p.term_id,
                "term_label": terms.get(p.term_id, ""),
                "max_uses": p.max_uses,
                "uses_count": p.uses_count,
                "failed_attempts": p.failed_attempts,
                "is_active": p.is_active,
                "last_used_at": p.last_used_at.isoformat() if p.last_used_at else None,
            }
            for p in pins
        ]
    }


@app.post("/api/admin/pins/generate")
def generate_pins(payload: PinGenerateRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=True)
    term = get_active_term(db, payload.term_id)
    if payload.student_id is not None:
        if not db.query(Student).filter(Student.id == payload.student_id).first():
            raise HTTPException(status_code=404, detail="Assigned student not found.")
    batch = (payload.batch_code or f"BATCH-{datetime.utcnow().strftime('%Y%m%d')}").strip().upper()
    created = []
    for _ in range(payload.quantity):
        pin = ResultPin(
            serial_number=make_unique_serial(db),
            pin_code=make_unique_pin(db),
            batch_code=batch,
            student_id=payload.student_id,
            term_id=term.id,
            max_uses=payload.max_uses,
            uses_count=0,
            failed_attempts=0,
            is_active=True,
        )
        db.add(pin)
        db.flush()
        created.append(
            {
                "id": pin.id,
                "serial_number": pin.serial_number,
                "pin_code": pin.pin_code,
                "batch_code": pin.batch_code,
                "term_id": pin.term_id,
                "max_uses": pin.max_uses,
                "uses_count": pin.uses_count,
                "is_active": pin.is_active,
            }
        )
    log_audit(db, admin.username, admin.role, "GENERATE_PINS", f"Generated {len(created)} PINs in {batch} for {term.label}")
    db.commit()
    return {"message": f"Generated {len(created)} Result PIN(s).", "pins": created}


@app.post("/api/admin/pins/{pin_id}/rotate")
def rotate_pin(pin_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    pin = db.query(ResultPin).filter(ResultPin.id == pin_id).first()
    if not pin:
        raise HTTPException(status_code=404, detail="Result PIN not found.")
    old_pin = pin.pin_code
    pin.pin_code = make_unique_pin(db)
    pin.uses_count = 0
    pin.failed_attempts = 0
    pin.is_active = True
    log_audit(db, admin.username, admin.role, "ROTATE_PIN", f"Rotated PIN {old_pin} -> {pin.pin_code} ({pin.serial_number})")
    db.commit()
    db.refresh(pin)
    return {
        "message": "Result PIN rotated and usage counter reset.",
        "pin": {
            "id": pin.id,
            "serial_number": pin.serial_number,
            "pin_code": pin.pin_code,
            "uses_count": pin.uses_count,
            "max_uses": pin.max_uses,
            "is_active": pin.is_active,
        },
    }


@app.put("/api/admin/pins/{pin_id}/toggle")
def toggle_pin(pin_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    pin = db.query(ResultPin).filter(ResultPin.id == pin_id).first()
    if not pin:
        raise HTTPException(status_code=404, detail="Result PIN not found.")
    pin.is_active = not pin.is_active
    log_audit(db, admin.username, admin.role, "TOGGLE_PIN", f"{pin.serial_number} active={pin.is_active}")
    db.commit()
    return {"id": pin.id, "serial_number": pin.serial_number, "is_active": pin.is_active}


@app.get("/api/admin/pins/export.csv")
def export_pins_csv(term_id: Optional[int] = Query(default=None), admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = db.query(ResultPin)
    if term_id:
        q = q.filter(ResultPin.term_id == term_id)
    pins = q.order_by(asc(ResultPin.id)).all()
    terms = {t.id: t.label for t in db.query(AcademicTerm).all()}
    students = {s.id: s for s in db.query(Student).all()}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Serial Number", "PIN Code", "Batch", "Term", "Admission Number", "Student Name", "Uses", "Max Uses", "Active"])
    for p in pins:
        st = students.get(p.student_id) if p.student_id else None
        writer.writerow(
            [
                p.serial_number,
                p.pin_code,
                p.batch_code,
                terms.get(p.term_id, ""),
                st.admission_number if st else "ANY",
                st.full_name if st else "Any Student in Term",
                p.uses_count,
                p.max_uses,
                "ACTIVE" if p.is_active else "DISABLED",
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=al_hilal_result_pins.csv"},
    )


# ---------------- SCORES, BROADSHEET, POSITIONS & REMARKS ----------------
@app.get("/api/results/sheet")
def get_score_sheet(
    class_id: int = Query(...),
    subject_id: Optional[int] = Query(default=None),
    term_id: Optional[int] = Query(default=None),
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    term = get_active_term(db, term_id)
    students = db.query(Student).filter(Student.class_id == class_id).order_by(asc(Student.full_name)).all()
    subjects = db.query(Subject).order_by(asc(Subject.name)).all()
    if subject_id:
        subjects = [s for s in subjects if s.id == subject_id]

    results = db.query(StudentResult).filter(StudentResult.term_id == term.id).all()
    res_map = {(r.student_id, r.subject_id): r for r in results}
    remarks = {tr.student_id: tr for tr in db.query(TermRemark).filter(TermRemark.term_id == term.id).all()}

    rows = []
    for st in students:
        subj_scores = []
        total_sum = 0.0
        count_subj = 0
        for sub in subjects:
            rec = res_map.get((st.id, sub.id))
            ca = rec.ca_score if rec else 0.0
            ex = rec.exam_score if rec else 0.0
            tot = rec.total_score if rec else 0.0
            gr = rec.grade if rec else "-"
            rem = rec.remark if rec else "-"
            if rec:
                total_sum += tot
                count_subj += 1
            subj_scores.append(
                {
                    "subject_id": sub.id,
                    "subject_name": sub.name,
                    "subject_code": sub.code,
                    "max_ca_score": sub.max_ca_score,
                    "max_exam_score": sub.max_exam_score,
                    "ca_score": ca,
                    "exam_score": ex,
                    "total_score": tot,
                    "grade": gr,
                    "remark": rem,
                }
            )
        tr = remarks.get(st.id)
        avg = round(total_sum / count_subj, 1) if count_subj > 0 else 0.0
        rows.append(
            {
                "student_id": st.id,
                "admission_number": st.admission_number,
                "full_name": st.full_name,
                "fee_cleared": st.fee_cleared,
                "fee_balance": st.fee_balance,
                "average_score": avg,
                "total_marks": round(total_sum, 1),
                "teacher_remark": tr.teacher_remark if tr else "",
                "principal_remark": tr.principal_remark if tr else "",
                "punctuality_rating": tr.punctuality_rating if tr else 5,
                "neatness_rating": tr.neatness_rating if tr else 5,
                "conduct_rating": tr.conduct_rating if tr else 5,
                "subjects": subj_scores,
            }
        )

    ranked = sorted(rows, key=lambda r: r["average_score"], reverse=True)
    pos_map = {r["student_id"]: idx + 1 for idx, r in enumerate(ranked)}
    for r in rows:
        r["position"] = pos_map[r["student_id"]]

    return {"term": {"id": term.id, "label": term.label}, "rows": rows}


@app.post("/api/results/batch-save")
def save_scores_batch(payload: BatchScoreEntry, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=False)
    settings = db.query(SchoolSettings).first()
    if settings and settings.results_locked and staff.role != "admin":
        raise HTTPException(status_code=403, detail="Results are locked by School Administration.")

    saved_count = 0
    for item in payload.items:
        term = get_active_term(db, item.term_id)
        student = db.query(Student).filter(Student.id == item.student_id).first()
        subject = db.query(Subject).filter(Subject.id == item.subject_id).first()
        if not student or not subject:
            continue
        if item.ca_score > subject.max_ca_score:
            raise HTTPException(
                status_code=400,
                detail=f"CA score ({item.ca_score}) exceeds max ({subject.max_ca_score}) for {subject.name}.",
            )
        if item.exam_score > subject.max_exam_score:
            raise HTTPException(
                status_code=400,
                detail=f"Exam score ({item.exam_score}) exceeds max ({subject.max_exam_score}) for {subject.name}.",
            )

        total = round(float(item.ca_score) + float(item.exam_score), 1)
        grade, remark = compute_grade_and_remark(db, total)

        existing = (
            db.query(StudentResult)
            .filter(
                StudentResult.student_id == student.id,
                StudentResult.subject_id == subject.id,
                StudentResult.term_id == term.id,
            )
            .first()
        )
        if existing:
            existing.ca_score = float(item.ca_score)
            existing.exam_score = float(item.exam_score)
            existing.total_score = total
            existing.grade = grade
            existing.remark = remark
            existing.teacher_id = staff.id
            if item.teacher_remark:
                existing.teacher_remark = item.teacher_remark.strip()
            if item.principal_remark and staff.role == "admin":
                existing.principal_remark = item.principal_remark.strip()
            existing.updated_at = datetime.utcnow()
        else:
            db.add(
                StudentResult(
                    student_id=student.id,
                    subject_id=subject.id,
                    term_id=term.id,
                    teacher_id=staff.id,
                    ca_score=float(item.ca_score),
                    exam_score=float(item.exam_score),
                    total_score=total,
                    grade=grade,
                    remark=remark,
                    teacher_remark=item.teacher_remark.strip(),
                    principal_remark=item.principal_remark.strip() if staff.role == "admin" else "",
                )
            )
        saved_count += 1

    log_audit(db, staff.username, staff.role, "SAVE_SCORES", f"Saved {saved_count} subject score record(s)")
    db.commit()
    return {"message": f"Saved {saved_count} score record(s).", "saved_count": saved_count}


@app.post("/api/results/remarks")
def save_term_remarks(payload: TermRemarkUpdate, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    term = get_active_term(db, payload.term_id)
    if not db.query(Student).filter(Student.id == payload.student_id).first():
        raise HTTPException(status_code=404, detail="Student not found.")

    tr = (
        db.query(TermRemark)
        .filter(TermRemark.student_id == payload.student_id, TermRemark.term_id == term.id)
        .first()
    )
    if not tr:
        tr = TermRemark(student_id=payload.student_id, term_id=term.id)
        db.add(tr)

    if payload.teacher_remark is not None:
        tr.teacher_remark = payload.teacher_remark.strip()
    if payload.principal_remark is not None and staff.role == "admin":
        tr.principal_remark = payload.principal_remark.strip()
    if payload.punctuality_rating is not None:
        tr.punctuality_rating = payload.punctuality_rating
    if payload.neatness_rating is not None:
        tr.neatness_rating = payload.neatness_rating
    if payload.conduct_rating is not None:
        tr.conduct_rating = payload.conduct_rating
    tr.updated_at = datetime.utcnow()

    log_audit(db, staff.username, staff.role, "SAVE_REMARKS", f"Updated remarks & traits for student #{payload.student_id}")
    db.commit()
    return {"message": "Remarks and behavioral ratings saved."}


@app.get("/api/results/export.csv")
def export_results_csv(
    class_id: int = Query(...),
    term_id: Optional[int] = Query(default=None),
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    term = get_active_term(db, term_id)
    students = {s.id: s for s in db.query(Student).filter(Student.class_id == class_id).all()}
    subjects = {sub.id: sub for sub in db.query(Subject).all()}
    rows = db.query(StudentResult).filter(StudentResult.term_id == term.id).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Term", "Admission No", "Student Name", "Subject", "CA", "Exam", "Total", "Grade", "Remark"])
    for r in rows:
        st = students.get(r.student_id)
        if not st:
            continue
        sub = subjects.get(r.subject_id)
        writer.writerow(
            [
                term.label,
                st.admission_number,
                st.full_name,
                sub.name if sub else r.subject_id,
                r.ca_score,
                r.exam_score,
                r.total_score,
                r.grade,
                r.remark,
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=results_class_{class_id}.csv"},
    )


# ---------------- PARENT / STUDENT RESULT LOOKUP ----------------
@app.post("/api/public/result-lookup")
def lookup_student_result(payload: ResultLookupRequest, db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=False)
    settings = db.query(SchoolSettings).first()
    if settings and not settings.results_published:
        raise HTTPException(status_code=403, detail="Term results have not been published yet.")
    if settings and settings.results_locked:
        raise HTTPException(status_code=423, detail=settings.lock_message)

    adm = payload.admission_number.strip().upper()
    pin_str = payload.pin_code.strip().upper()
    term = db.query(AcademicTerm).filter(AcademicTerm.id == payload.term_id).first()
    if not term:
        raise HTTPException(status_code=404, detail="Selected term/session not found.")

    student = db.query(Student).filter(Student.admission_number == adm).first()
    if not student:
        raise HTTPException(status_code=404, detail="No student found with that Admission Number.")

    pin = db.query(ResultPin).filter(ResultPin.pin_code == pin_str, ResultPin.term_id == term.id).first()
    if not pin:
        raise HTTPException(status_code=400, detail="Invalid Result PIN for the selected term/session.")

    max_attempts = settings.max_pin_attempts if settings else 5
    if not pin.is_active or pin.failed_attempts >= max_attempts:
        raise HTTPException(status_code=403, detail="This Result PIN is inactive or locked due to repeated invalid attempts.")

    if pin.student_id is not None and pin.student_id != student.id:
        pin.failed_attempts += 1
        if pin.failed_attempts >= max_attempts:
            pin.is_active = False
        db.commit()
        raise HTTPException(status_code=403, detail="This Result PIN belongs to a different student.")

    if pin.uses_count >= pin.max_uses:
        pin.is_active = False
        db.commit()
        raise HTTPException(status_code=403, detail="This Result PIN has reached its maximum usage limit.")

    if settings and settings.enforce_fee_clearance and not student.fee_cleared:
        raise HTTPException(
            status_code=402,
            detail=f"Result withheld due to pending school fees balance (₦{student.fee_balance:,.2f}). Please contact the Bursar.",
        )

    pin.uses_count += 1
    pin.last_used_at = datetime.utcnow()
    if pin.student_id is None:
        pin.student_id = student.id

    school_class = db.query(SchoolClass).filter(SchoolClass.id == student.class_id).first()
    section = (
        db.query(SchoolSection).filter(SchoolSection.id == school_class.section_id).first()
        if school_class
        else None
    )
    subjects = {s.id: s for s in db.query(Subject).all()}
    recs = (
        db.query(StudentResult)
        .filter(StudentResult.student_id == student.id, StudentResult.term_id == term.id)
        .all()
    )
    tr = db.query(TermRemark).filter(TermRemark.student_id == student.id, TermRemark.term_id == term.id).first()
    rules = db.query(GradingRule).order_by(asc(GradingRule.sort_order), desc(GradingRule.max_score)).all()

    breakdown = []
    total_obtained = 0.0
    for r in recs:
        sub = subjects.get(r.subject_id)
        breakdown.append(
            {
                "subject_name": sub.name if sub else "Subject",
                "subject_code": sub.code if sub else "",
                "ca_score": r.ca_score,
                "exam_score": r.exam_score,
                "total_score": r.total_score,
                "grade": r.grade,
                "remark": r.remark,
            }
        )
        total_obtained += r.total_score

    avg_score = round(total_obtained / len(breakdown), 1) if breakdown else 0.0
    overall_grade, overall_remark = compute_grade_and_remark(db, avg_score)

    classmates = db.query(Student).filter(Student.class_id == student.class_id).all()
    class_averages = []
    for cm in classmates:
        cm_recs = db.query(StudentResult).filter(StudentResult.student_id == cm.id, StudentResult.term_id == term.id).all()
        if cm_recs:
            class_averages.append((cm.id, sum(x.total_score for x in cm_recs) / len(cm_recs)))
    class_averages.sort(key=lambda x: x[1], reverse=True)
    class_pos = next((idx + 1 for idx, item in enumerate(class_averages) if item[0] == student.id), 1)

    log_audit(db, student.admission_number, "parent_student", "RESULT_LOOKUP", f"Viewed {term.label} via {pin.serial_number}")
    db.commit()

    return {
        "school": {
            "name": settings.school_name if settings else "AL-HILAL MODEL ACADEMY",
            "motto": settings.motto if settings else "",
            "address": settings.address if settings else "",
            "contact_phone": settings.contact_phone if settings else "",
            "principal_name": settings.principal_name if settings else "",
            "next_term_resumption": settings.next_term_resumption if settings else "",
        },
        "verification_code": f"VER-{pin.serial_number}-{term.id}",
        "term_label": term.label,
        "student": {
            "admission_number": student.admission_number,
            "full_name": student.full_name,
            "gender": student.gender,
            "class_name": school_class.name if school_class else "",
            "section_name": section.name if section else "",
            "days_present": student.days_present,
            "days_total": student.days_total,
        },
        "summary": {
            "subjects_count": len(breakdown),
            "total_score": round(total_obtained, 1),
            "average_score": avg_score,
            "overall_grade": overall_grade,
            "overall_remark": overall_remark,
            "class_position": f"{class_pos} of {max(1, len(class_averages))}",
            "pin_uses_remaining": max(0, pin.max_uses - pin.uses_count),
        },
        "remarks": {
            "teacher_remark": tr.teacher_remark if tr else "Good steady progress.",
            "principal_remark": tr.principal_remark if tr else "Approved for official release.",
            "punctuality_rating": tr.punctuality_rating if tr else 5,
            "neatness_rating": tr.neatness_rating if tr else 5,
            "conduct_rating": tr.conduct_rating if tr else 5,
        },
        "grading_scale": [
            {"grade": r.grade, "min_score": r.min_score, "max_score": r.max_score, "remark": r.remark}
            for r in rules
        ],
        "subjects": breakdown,
    }


# ---------------- TEACHER SCHOOL & CLASSROOM SIGN-IN / SIGN-OUT ----------------
@app.post("/api/attendance/school/sign-in")
def school_sign_in(payload: SchoolSignInRequest, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=False)
    term = get_active_term(db, payload.term_id)
    today_str = datetime.utcnow().strftime("%Y-%m-%d")

    open_shift = (
        db.query(SchoolAttendanceLog)
        .filter(
            SchoolAttendanceLog.teacher_id == staff.id,
            SchoolAttendanceLog.sign_out_time.is_(None),
        )
        .order_by(desc(SchoolAttendanceLog.id))
        .first()
    )
    if open_shift:
        raise HTTPException(
            status_code=400,
            detail=f"You are already signed in to school since {open_shift.sign_in_time.strftime('%Y-%m-%d %H:%M')}. Sign out first.",
        )

    now = datetime.utcnow()
    status_label = "LATE" if now.hour >= 8 and now.minute > 15 else "ON_CAMPUS"
    log = SchoolAttendanceLog(
        teacher_id=staff.id,
        term_id=term.id,
        attendance_date=today_str,
        sign_in_time=now,
        sign_out_time=None,
        status=status_label,
        note=payload.note.strip(),
    )
    db.add(log)
    log_audit(db, staff.username, staff.role, "SCHOOL_SIGN_IN", f"Signed in to school ({status_label})")
    db.commit()
    db.refresh(log)
    return {
        "message": "Signed in to school.",
        "log": {
            "id": log.id,
            "attendance_date": log.attendance_date,
            "sign_in_time": log.sign_in_time.isoformat(),
            "sign_out_time": None,
            "status": log.status,
            "note": log.note,
        },
      }


@app.post("/api/attendance/school/sign-out")
def school_sign_out(payload: SchoolSignOutRequest, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    q = db.query(SchoolAttendanceLog).filter(
        SchoolAttendanceLog.teacher_id == staff.id,
        SchoolAttendanceLog.sign_out_time.is_(None),
    )
    if payload.log_id:
        q = q.filter(SchoolAttendanceLog.id == payload.log_id)
    open_shift = q.order_by(desc(SchoolAttendanceLog.id)).first()
    if not open_shift:
        raise HTTPException(status_code=404, detail="No active school sign-in found to sign out from.")

    open_shift.sign_out_time = datetime.utcnow()
    open_shift.status = "SIGNED_OUT"
    if payload.note and payload.note.strip():
        open_shift.note = payload.note.strip()
    log_audit(db, staff.username, staff.role, "SCHOOL_SIGN_OUT", f"Signed out of school log #{open_shift.id}")
    db.commit()
    db.refresh(open_shift)
    return {
        "message": "Signed out of school.",
        "log": {
            "id": open_shift.id,
            "attendance_date": open_shift.attendance_date,
            "sign_in_time": open_shift.sign_in_time.isoformat(),
            "sign_out_time": open_shift.sign_out_time.isoformat(),
            "status": open_shift.status,
            "note": open_shift.note,
        },
    }


@app.get("/api/attendance/school")
def list_school_attendance(staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    q = db.query(SchoolAttendanceLog)
    if staff.role == "teacher":
        q = q.filter(SchoolAttendanceLog.teacher_id == staff.id)
    logs = q.order_by(desc(SchoolAttendanceLog.id)).limit(100).all()
    users = {u.id: u for u in db.query(User).all()}
    terms = {t.id: t.label for t in db.query(AcademicTerm).all()}
    return {
        "logs": [
            {
                "id": l.id,
                "teacher_id": l.teacher_id,
                "teacher_name": users[l.teacher_id].full_name if l.teacher_id in users else "",
                "staff_id": users[l.teacher_id].staff_id if l.teacher_id in users else "",
                "term_label": terms.get(l.term_id, ""),
                "attendance_date": l.attendance_date,
                "sign_in_time": l.sign_in_time.isoformat(),
                "sign_out_time": l.sign_out_time.isoformat() if l.sign_out_time else None,
                "status": l.status,
                "note": l.note,
            }
            for l in logs
        ]
    }


@app.post("/api/attendance/class/sign-in")
def class_sign_in(payload: ClassSignInRequest, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    assert_subscription_active(db, allow_admin_manage=False)
    term = get_active_term(db, payload.term_id)
    if not db.query(SchoolClass).filter(SchoolClass.id == payload.class_id).first():
        raise HTTPException(status_code=404, detail="Class not found.")
    if not db.query(Subject).filter(Subject.id == payload.subject_id).first():
        raise HTTPException(status_code=404, detail="Subject not found.")

    active_class = (
        db.query(ClassAttendanceLog)
        .filter(
            ClassAttendanceLog.teacher_id == staff.id,
            ClassAttendanceLog.exited_at.is_(None),
        )
        .order_by(desc(ClassAttendanceLog.id))
        .first()
    )
    if active_class:
        raise HTTPException(
            status_code=400,
            detail="You are already signed into a classroom session. Sign out of the current class first.",
        )

    now = datetime.utcnow()
    clog = ClassAttendanceLog(
        teacher_id=staff.id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        term_id=term.id,
        period_label=payload.period_label.strip() or "Period 1",
        topic_note=payload.topic_note.strip(),
        entered_at=now,
        exited_at=None,
        status="IN_CLASS",
    )
    db.add(clog)
    log_audit(db, staff.username, staff.role, "CLASS_SIGN_IN", f"Entered class #{payload.class_id} ({clog.period_label})")
    db.commit()
    db.refresh(clog)
    return {
        "message": "Signed into classroom.",
        "log": {
            "id": clog.id,
            "class_id": clog.class_id,
            "subject_id": clog.subject_id,
            "period_label": clog.period_label,
            "topic_note": clog.topic_note,
            "entered_at": clog.entered_at.isoformat(),
            "exited_at": None,
            "status": clog.status,
        },
    }


@app.post("/api/attendance/class/sign-out")
def class_sign_out(payload: ClassSignOutRequest, staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    clog = db.query(ClassAttendanceLog).filter(ClassAttendanceLog.id == payload.log_id).first()
    if not clog:
        raise HTTPException(status_code=404, detail="Classroom attendance log not found.")
    if staff.role != "admin" and clog.teacher_id != staff.id:
        raise HTTPException(status_code=403, detail="Cannot sign out of another teacher's classroom session.")
    if clog.exited_at is not None:
        raise HTTPException(status_code=400, detail="Classroom session already signed out.")

    clog.exited_at = datetime.utcnow()
    clog.status = "COMPLETED"
    if payload.topic_note is not None and payload.topic_note.strip():
        clog.topic_note = payload.topic_note.strip()
    log_audit(db, staff.username, staff.role, "CLASS_SIGN_OUT", f"Exited classroom log #{clog.id}")
    db.commit()
    db.refresh(clog)
    return {
        "message": "Signed out of classroom.",
        "log": {
            "id": clog.id,
            "exited_at": clog.exited_at.isoformat(),
            "status": clog.status,
            "topic_note": clog.topic_note,
        },
    }


@app.get("/api/attendance/class")
def list_class_attendance(staff: User = Depends(require_staff), db: Session = Depends(get_db)):
    q = db.query(ClassAttendanceLog)
    if staff.role == "teacher":
        q = q.filter(ClassAttendanceLog.teacher_id == staff.id)
    logs = q.order_by(desc(ClassAttendanceLog.id)).limit(100).all()
    users = {u.id: u for u in db.query(User).all()}
    classes = {c.id: c.name for c in db.query(SchoolClass).all()}
    subjects = {s.id: s.name for s in db.query(Subject).all()}
    return {
        "logs": [
            {
                "id": l.id,
                "teacher_id": l.teacher_id,
                "teacher_name": users[l.teacher_id].full_name if l.teacher_id in users else "",
                "class_id": l.class_id,
                "class_name": classes.get(l.class_id, ""),
                "subject_id": l.subject_id,
                "subject_name": subjects.get(l.subject_id, ""),
                "period_label": l.period_label,
                "topic_note": l.topic_note,
                "entered_at": l.entered_at.isoformat(),
                "exited_at": l.exited_at.isoformat() if l.exited_at else None,
                "status": l.status,
            }
            for l in logs
        ]
    }


@app.get("/api/attendance/export.csv")
def export_attendance_csv(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    logs = db.query(SchoolAttendanceLog).order_by(desc(SchoolAttendanceLog.id)).limit(500).all()
    users = {u.id: u for u in db.query(User).all()}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Date", "Staff ID", "Teacher Name", "Sign In (UTC)", "Sign Out (UTC)", "Status", "Note"])
    for l in logs:
        u = users.get(l.teacher_id)
        writer.writerow(
            [
                l.attendance_date,
                u.staff_id if u else "",
                u.full_name if u else "",
                l.sign_in_time.isoformat(),
                l.sign_out_time.isoformat() if l.sign_out_time else "STILL ON CAMPUS",
                l.status,
                l.note,
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=al_hilal_teacher_attendance.csv"},
    )


@app.get("/api/admin/audit-logs")
def list_audit_logs(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    entries = db.query(AuditLog).order_by(desc(AuditLog.id)).limit(80).all()
    return {
        "logs": [
            {
                "id": e.id,
                "actor_username": e.actor_username,
                "actor_role": e.actor_role,
                "action": e.action,
                "detail": e.detail,
                "created_at": e.created_at.isoformat(),
            }
            for e in entries
        ]
    }


# ---------------- FRONTEND STATIC SERVING ----------------
FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
if os.path.isdir(FRONTEND_DIR):
    app.mount("/css", StaticFiles(directory=os.path.join(FRONTEND_DIR, "css")), name="css")
    app.mount("/js", StaticFiles(directory=os.path.join(FRONTEND_DIR, "js")), name="js")


@app.get("/")
def serve_index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))
