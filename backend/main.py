import os
import secrets
import string
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from .db import Base, engine, get_db, SessionLocal
from .models import (
    PortalSettings, AcademicTerm, GradingRule, User, SchoolClass,
    SubjectItem, TeacherAssignment, Student, ResultPin, Score,
    StudentTermRemark, TeacherAttendance
)
from .schemas import (
    LoginRequest, ParentLookupRequest, PortalSettingsUpdate, TermCreate,
    GradingScaleUpdate, UserCreate, ClassCreate, SubjectCreate,
    AssignmentCreate, StudentCreate, StudentFeeUpdate, PinGenerateRequest,
    PinActionRequest, BulkScoreSaveRequest, TermRemarkSaveRequest,
    AttendanceSignInRequest
)
from .auth import hash_password, verify_password, create_access_token, get_current_user, require_admin

from contextlib import asynccontextmanager
import logging

def ensure_schema_columns():
    """Safely adds any newer columns if upgrading an existing database."""
    inspector = inspect(engine)
    with engine.begin() as conn:
        if "portal_settings" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("portal_settings")}
            if "school_motto" not in cols:
                conn.execute(text("ALTER TABLE portal_settings ADD COLUMN school_motto VARCHAR(200) DEFAULT 'Knowledge, Character & Excellence'"))
            if "school_address" not in cols:
                conn.execute(text("ALTER TABLE portal_settings ADD COLUMN school_address VARCHAR(220) DEFAULT 'Zaria, Kaduna State, Nigeria'"))
            if "school_contact" not in cols:
                conn.execute(text("ALTER TABLE portal_settings ADD COLUMN school_contact VARCHAR(120) DEFAULT '+234 800 000 0000'"))
            if "grading_locked" not in cols:
                conn.execute(text("ALTER TABLE portal_settings ADD COLUMN grading_locked BOOLEAN DEFAULT FALSE"))

        if "school_classes" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("school_classes")}
            if "section" not in cols:
                conn.execute(text("ALTER TABLE school_classes ADD COLUMN section VARCHAR(60) DEFAULT 'General'"))

        if "students" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("students")}
            if "fee_cleared" not in cols:
                conn.execute(text("ALTER TABLE students ADD COLUMN fee_cleared BOOLEAN DEFAULT TRUE"))

        if "scores" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("scores")}
            if "teacher_comment" not in cols:
                conn.execute(text("ALTER TABLE scores ADD COLUMN teacher_comment VARCHAR(200)"))
        if "users" in inspector.get_table_names():
            user_cols = {c["name"] for c in inspector.get_columns("users")}
            if "staff_id" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN staff_id VARCHAR"))
logger = logging.getLogger("uvicorn.error")  
def init_database() -> None:
    try:
        Base.metadata.create_all(bind=engine)
        ensure_schema_columns()
        logger.info("Database tables and columns verified.")
    except Exception as exc:
        logger.error("Database initialization failed during startup: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield


app = FastAPI(
    title="EduPulse Assessment & Result Portal",
    version="3.0.0",
    lifespan=lifespan,
)        

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_active_term_label(db: Session, settings: PortalSettings | None) -> str:
    active_term = db.query(AcademicTerm).filter(AcademicTerm.is_active == True).first()
    if active_term:
        return active_term.label
    if settings is None:
        return "2026/2027 First Term"
    return getattr(settings, "active_session_term", None) or "2026/2027 First Term"

def get_grading_rules(db: Session):
    return db.query(GradingRule).order_by(GradingRule.sort_order.asc(), GradingRule.min_score.desc()).all()


def apply_grading_scale(total: float, rules):
    for r in rules:
        if r.min_score <= total <= r.max_score:
            return r.grade, r.remark
    if total >= 70:
        return "A", "Excellent"
    elif total >= 60:
        return "B", "Very Good"
    elif total >= 50:
        return "C", "Good"
    elif total >= 40:
        return "D", "Pass"
    return "F", "Fail"


def generate_pin_code(length: int = 10) -> str:
    alphabet = string.ascii_uppercase + string.digits
    raw = "".join(secrets.choice(alphabet) for _ in range(length))
    return f"{raw[:5]}-{raw[5:]}"


def ordinal_label(rank: int) -> str:
    if 10 <= (rank % 100) <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(rank % 10, "th")
    return f"{rank}{suffix}"

@app.on_event("startup")
def seed_initial_data():
    db = SessionLocal()
    try:
        ensure_schema_columns()
        settings = db.query(PortalSettings).first()
        if not settings:
            settings = PortalSettings(
                school_name="AL-HILAL MODEL ACADEMY",
                school_motto="Knowledge, Character & Excellence",
                school_address="Zaria, Kaduna State, Nigeria",
                school_contact="+234 800 000 0000 • info@alhilalacademy.edu.ng",
                active_session_term="2026/2027 First Term",
                results_locked=False,
                grading_locked=False,
            )
            db.add(settings)
            db.flush()

        default_terms = [
            ("2026/2027 First Term", True),
            ("2026/2027 Second Term", False),
            ("2026/2027 Third Term", False),
        ]
        if db.query(AcademicTerm).count() == 0:
            for label, is_act in default_terms:
                db.add(AcademicTerm(label=label, is_active=is_act))

        if db.query(GradingRule).count() == 0:
            defaults = [
                ("A1", 75.0, 100.0, "Distinction", 1),
                ("B2", 70.0, 74.99, "Very Good", 2),
                ("B3", 65.0, 69.99, "Good", 3),
                ("C4", 60.0, 64.99, "Credit", 4),
                ("C5", 55.0, 59.99, "Credit", 5),
                ("C6", 50.0, 54.99, "Credit", 6),
                ("D7", 45.0, 49.99, "Pass", 7),
                ("E8", 40.0, 44.99, "Fair Pass", 8),
                ("F9", 0.0, 39.99, "Fail", 9),
            ]
            for g, lo, hi, rem, order in defaults:
                db.add(GradingRule(grade=g, min_score=lo, max_score=hi, remark=rem, sort_order=order))

        if db.query(SubjectItem).count() == 0:
            for sname, scode in [
                ("Mathematics", "MTH"),
                ("English Language", "ENG"),
                ("Arabic Language", "ARB"),
                ("Islamic Studies", "IRS"),
                ("Basic Science", "BSC"),
                ("Civic Education", "CIV"),
            ]:
                db.add(SubjectItem(name=sname, code=scode))

        if db.query(SchoolClass).count() == 0:
            for sec, cname in [
                ("Junior Secondary", "JSS 1A"),
                ("Junior Secondary", "JSS 2A"),
                ("Junior Secondary", "JSS 3A"),
                ("Senior Secondary", "SS 1A"),
                ("Senior Secondary", "SS 2A"),
                ("Senior Secondary", "SS 3A"),
            ]:
                db.add(SchoolClass(section=sec, name=cname))

        admin = db.query(User).filter(User.staff_id == "admin").first()
        if not admin:
            admin = User(
                staff_id="admin",
                full_name="Portal Administrator",
                role="admin",
                email="admin@alhilalacademy.edu.ng",
                password_hash=hash_password("admin123"),
            )
            db.add(admin)

        db.commit()
    finally:
        db.close()


# -------------------- PUBLIC & AUTH ENDPOINTS --------------------

@app.get("/api/portal/info")
def get_portal_info(db: Session = Depends(get_db)):
    settings = db.query(PortalSettings).first()
    active_term = get_active_term_label(db, settings)
    terms = [t.label for t in db.query(AcademicTerm).all()]
    if active_term and active_term not in terms:
        terms.insert(0, active_term)

    rules = [
        {"grade": r.grade, "min_score": r.min_score, "max_score": r.max_score}
        for r in get_grading_rules(db)
    ]

    return {
        "school_name": settings.school_name if settings else "EduPulse Portal",
        "school_motto": settings.school_motto if settings else "",
        "school_address": settings.school_address if settings else "",
        "school_contact": settings.school_contact if settings else "",
        "session_term": active_term,
        "terms": terms,
        "results_locked": settings.results_locked if settings else False,
        "grading_locked": settings.grading_locked if settings else False,
        "lock_message": settings.lock_message if settings else "",
        "grading_scale": rules,
    }


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    username = payload.username.strip()
    user = db.query(User).filter(User.staff_id.ilike(username)).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Staff ID / Username or Password.",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled.")

    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "staff_id": user.staff_id,
            "full_name": user.full_name,
            "role": user.role,
            "email": user.email,
            "phone": user.phone,
        },
    }


@app.get("/api/auth/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "staff_id": current_user.staff_id,
        "full_name": current_user.full_name,
        "role": current_user.role,
        "email": current_user.email,
        "phone": current_user.phone,
    }


# -------------------- PARENT / STUDENT RESULT ENDPOINT --------------------

@app.post("/api/parent/check-result")
def parent_check_result(payload: ParentLookupRequest, db: Session = Depends(get_db)):
    settings = db.query(PortalSettings).first()
    if settings.results_locked:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=settings.lock_message or "Results are currently locked by School Administration.",
        )

    adm = payload.admission_no.strip().upper()
    pin_str = payload.pin_code.strip().upper()
    target_term = (payload.session_term or "").strip() or get_active_term_label(db, settings)

    student = db.query(Student).filter(Student.admission_no.ilike(adm)).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student Admission Number not found.")

    if not student.fee_cleared:
        raise HTTPException(
            status_code=403,
            detail="Result access is currently withheld pending fee/subscription clearance. Contact school administration.",
        )

    pin_rec = (
        db.query(ResultPin)
        .filter(
            ResultPin.pin_code == pin_str,
            ResultPin.student_id == student.id,
            ResultPin.is_active == True,
        )
        .first()
    )
    if not pin_rec:
        raise HTTPException(status_code=401, detail="Invalid or inactive Result PIN for this student.")

    if pin_rec.uses_count >= pin_rec.max_uses:
        raise HTTPException(
            status_code=403,
            detail="This Result PIN has reached its maximum usage limit. Request a new or rotated PIN from Admin.",
        )

    pin_rec.uses_count += 1
    db.commit()

    scores = (
        db.query(Score)
        .filter(Score.student_id == student.id, Score.session_term == target_term)
        .order_by(Score.subject.asc())
        .all()
    )

    # Calculate class rank/position for this term
    class_students = db.query(Student).filter(Student.class_id == student.class_id).all()
    totals_by_student = []
    for cs in class_students:
        c_scores = db.query(Score).filter(Score.student_id == cs.id, Score.session_term == target_term).all()
        c_sum = round(sum(x.total for x in c_scores), 2)
        totals_by_student.append((cs.id, c_sum))
    totals_by_student.sort(key=lambda pair: pair[1], reverse=True)

    position_label = "-"
    for idx, (sid, _) in enumerate(totals_by_student, start=1):
        if sid == student.id and scores:
            position_label = f"{ordinal_label(idx)} of {len(totals_by_student)}"
            break

    grand_total = round(sum(s.total for s in scores), 2)
    average = round(grand_total / len(scores), 2) if scores else 0.0
    rules = get_grading_rules(db)
    overall_grade, overall_remark = apply_grading_scale(average, rules) if scores else ("-", "No Scores Yet")

    term_remark_rec = (
        db.query(StudentTermRemark)
        .filter(StudentTermRemark.student_id == student.id, StudentTermRemark.session_term == target_term)
        .first()
    )

    return {
        "school": {
            "name": settings.school_name,
            "motto": settings.school_motto,
            "address": settings.school_address,
            "contact": settings.school_contact,
        },
        "session_term": target_term,
        "pin_remaining_uses": pin_rec.max_uses - pin_rec.uses_count,
        "student": {
            "admission_no": student.admission_no,
            "full_name": student.full_name,
            "gender": student.gender,
            "section": student.school_class.section if student.school_class else "",
            "class_name": student.school_class.name if student.school_class else "",
            "guardian_name": student.guardian_name,
        },
        "summary": {
            "subjects_count": len(scores),
            "grand_total": grand_total,
            "average": average,
            "position": position_label,
            "overall_grade": overall_grade,
            "overall_remark": overall_remark,
            "form_teacher_remark": term_remark_rec.form_teacher_remark if term_remark_rec else "",
            "principal_remark": term_remark_rec.principal_remark if term_remark_rec else "",
        },
        "grading_scale": [
            {"grade": r.grade, "min_score": r.min_score, "max_score": r.max_score, "remark": r.remark}
            for r in rules
        ],
        "scores": [
            {
                "subject": s.subject,
                "ca1": s.ca1,
                "ca2": s.ca2,
                "exam": s.exam,
                "total": s.total,
                "grade": s.grade,
                "remark": s.remark,
                "teacher_comment": s.teacher_comment or "",
            }
            for s in scores
        ],
    }


# -------------------- ADMIN ENDPOINTS --------------------

@app.get("/api/admin/overview")
def admin_overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    settings = db.query(PortalSettings).first()
    active_term = get_active_term_label(db, settings)
    terms = [{"id": t.id, "label": t.label, "is_active": t.is_active} for t in db.query(AcademicTerm).order_by(AcademicTerm.id.asc()).all()]

    return {
        "settings": {
            "school_name": settings.school_name,
            "school_motto": settings.school_motto,
            "school_address": settings.school_address,
            "school_contact": settings.school_contact,
            "session_term": active_term,
            "results_locked": settings.results_locked,
            "grading_locked": settings.grading_locked,
            "lock_message": settings.lock_message,
        },
        "terms": terms,
        "grading_scale": [
            {"id": r.id, "grade": r.grade, "min_score": r.min_score, "max_score": r.max_score, "remark": r.remark, "sort_order": r.sort_order}
            for r in get_grading_rules(db)
        ],
        "counts": {
            "teachers": db.query(User).filter(User.role == "teacher").count(),
            "students": db.query(Student).count(),
            "classes": db.query(SchoolClass).count(),
            "subjects": db.query(SubjectItem).count(),
            "active_pins": db.query(ResultPin).filter(ResultPin.is_active == True).count(),
        },
    }


@app.put("/api/admin/settings")
def update_portal_settings(
    payload: PortalSettingsUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = db.query(PortalSettings).first()
    if payload.school_name is not None:
        settings.school_name = payload.school_name.strip()
    if payload.school_motto is not None:
        settings.school_motto = payload.school_motto.strip()
    if payload.school_address is not None:
        settings.school_address = payload.school_address.strip()
    if payload.school_contact is not None:
        settings.school_contact = payload.school_contact.strip()
    if payload.results_locked is not None:
        settings.results_locked = payload.results_locked
    if payload.grading_locked is not None:
        settings.grading_locked = payload.grading_locked
    if payload.lock_message is not None:
        settings.lock_message = payload.lock_message.strip()
    if payload.active_session_term is not None:
        label = payload.active_session_term.strip()
        settings.active_session_term = label
        db.query(AcademicTerm).update({AcademicTerm.is_active: False})
        term_obj = db.query(AcademicTerm).filter(AcademicTerm.label == label).first()
        if not term_obj:
            term_obj = AcademicTerm(label=label, is_active=True)
            db.add(term_obj)
        else:
            term_obj.is_active = True

    db.commit()
    return {"message": "Portal settings updated."}


@app.post("/api/admin/terms")
def create_term(payload: TermCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    label = payload.label.strip()
    if not label:
        raise HTTPException(status_code=400, detail="Session & Term label cannot be empty.")

    existing = db.query(AcademicTerm).filter(AcademicTerm.label.ilike(label)).first()
    if payload.set_active:
        db.query(AcademicTerm).update({AcademicTerm.is_active: False})
        settings = db.query(PortalSettings).first()
        settings.active_session_term = label

    if existing:
        if payload.set_active:
            existing.is_active = True
        db.commit()
        return {"message": f"Session/Term '{existing.label}' activated."}

    new_term = AcademicTerm(label=label, is_active=payload.set_active)
    db.add(new_term)
    db.commit()
    return {"message": f"Session/Term '{label}' added."}


@app.put("/api/admin/grading-scale")
def update_grading_scale(
    payload: GradingScaleUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = db.query(PortalSettings).first()
    if settings.grading_locked:
        raise HTTPException(
            status_code=403,
            detail="Grading Scale is currently locked. Unlock the grading scale first before editing.",
        )
    if not payload.rules:
        raise HTTPException(status_code=400, detail="At least one grading rule is required.")

    db.query(GradingRule).delete()
    for idx, item in enumerate(payload.rules, start=1):
        db.add(
            GradingRule(
                grade=item.grade.strip().upper(),
                min_score=float(item.min_score),
                max_score=float(item.max_score),
                remark=item.remark.strip(),
                sort_order=item.sort_order or idx,
            )
        )
    db.commit()
    return {"message": "Grading scale updated successfully."}


@app.get("/api/admin/teachers")
def list_teachers(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    teachers = db.query(User).filter(User.role == "teacher").order_by(User.created_at.desc()).all()
    return [
        {
            "id": t.id,
            "staff_id": t.staff_id,
            "full_name": t.full_name,
            "email": t.email,
            "phone": t.phone,
            "is_active": t.is_active,
            "assignments": [
                {"id": a.id, "class_name": a.school_class.name, "subject": a.subject}
                for a in t.assignments
            ],
        }
        for t in teachers
    ]


@app.post("/api/admin/teachers")
def create_teacher(payload: UserCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    staff_id = payload.staff_id.strip().upper()
    if db.query(User).filter(User.staff_id.ilike(staff_id)).first():
        raise HTTPException(status_code=400, detail="Staff ID already exists.")

    email_prefix = payload.email.split("@")[0] if payload.email else ""
    base_username = (getattr(payload, "username", None) or staff_id or email_prefix or "teacher").strip().lower()
    username = base_username
    counter = 1
    while db.query(User).filter(User.username == username).first():
        username = f"{base_username}_{counter}"
        counter += 1

    teacher = User(
        username=username,
        staff_id=staff_id,
        full_name=payload.full_name.strip(),
        role="teacher",
        email=payload.email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
    )
    db.add(teacher)
    db.commit()
    db.refresh(teacher)
    return {"message": f"Teacher {teacher.full_name} ({teacher.staff_id}) added.", "id": teacher.id}

@app.delete("/api/admin/teachers/{teacher_id}")
def delete_teacher(teacher_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    teacher = db.query(User).filter(User.id == teacher_id, User.role == "teacher").first()
    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher not found.")
    db.delete(teacher)
    db.commit()
    return {"message": "Teacher removed."}


@app.get("/api/admin/classes")
def list_classes(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    classes = db.query(SchoolClass).order_by(SchoolClass.section.asc(), SchoolClass.name.asc()).all()
    return [
        {
            "id": c.id,
            "section": c.section,
            "name": c.name,
            "student_count": len(c.students),
        }
        for c in classes
    ]


@app.post("/api/admin/classes")
def create_class(payload: ClassCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    cname = payload.name.strip().upper()
    sec = (payload.section or "General").strip()
    if db.query(SchoolClass).filter(SchoolClass.name.ilike(cname)).first():
        raise HTTPException(status_code=400, detail="Class already exists.")
    sc = SchoolClass(section=sec, name=cname)
    db.add(sc)
    db.commit()
    db.refresh(sc)
    return {"message": f"Class {sc.name} ({sc.section}) added.", "id": sc.id}


@app.get("/api/admin/subjects")
def list_subjects(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    subs = db.query(SubjectItem).order_by(SubjectItem.name.asc()).all()
    return [{"id": s.id, "name": s.name, "code": s.code or ""} for s in subs]


@app.post("/api/admin/subjects")
def create_subject(payload: SubjectCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sname = payload.name.strip().title()
    if not sname:
        raise HTTPException(status_code=400, detail="Subject name is required.")
    if db.query(SubjectItem).filter(SubjectItem.name.ilike(sname)).first():
        raise HTTPException(status_code=400, detail="Subject already exists.")
    sub = SubjectItem(name=sname, code=(payload.code or "").strip().upper() or None)
    db.add(sub)
    db.commit()
    return {"message": f"Subject '{sub.name}' added."}


@app.get("/api/admin/assignments")
def list_assignments(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(TeacherAssignment).all()
    return [
        {
            "id": r.id,
            "teacher_id": r.teacher_id,
            "teacher_name": r.teacher.full_name,
            "staff_id": r.teacher.staff_id,
            "class_id": r.class_id,
            "class_name": r.school_class.name,
            "section": r.school_class.section,
            "subject": r.subject,
        }
        for r in rows
    ]


@app.post("/api/admin/assignments")
def assign_teacher(
    payload: AssignmentCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    subj = payload.subject.strip().title()
    exists = (
        db.query(TeacherAssignment)
        .filter(
            TeacherAssignment.teacher_id == payload.teacher_id,
            TeacherAssignment.class_id == payload.class_id,
            TeacherAssignment.subject.ilike(subj),
        )
        .first()
    )
    if exists:
        raise HTTPException(status_code=400, detail="Teacher is already assigned to this class and subject.")

    if not db.query(SubjectItem).filter(SubjectItem.name.ilike(subj)).first():
        db.add(SubjectItem(name=subj))

    assign = TeacherAssignment(
        teacher_id=payload.teacher_id,
        class_id=payload.class_id,
        subject=subj,
    )
    db.add(assign)
    db.commit()
    return {"message": f"Assigned {subj} to class."}


@app.delete("/api/admin/assignments/{assignment_id}")
def remove_assignment(assignment_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.query(TeacherAssignment).filter(TeacherAssignment.id == assignment_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    db.delete(row)
    db.commit()
    return {"message": "Assignment removed."}


@app.get("/api/admin/students")
def list_students(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    students = db.query(Student).order_by(Student.created_at.desc()).all()
    return [
        {
            "id": s.id,
            "admission_no": s.admission_no,
            "full_name": s.full_name,
            "gender": s.gender,
            "class_id": s.class_id,
            "section": s.school_class.section if s.school_class else "",
            "class_name": s.school_class.name if s.school_class else "",
            "guardian_name": s.guardian_name,
            "guardian_phone": s.guardian_phone,
            "fee_cleared": s.fee_cleared,
        }
        for s in students
    ]


@app.post("/api/admin/students")
def create_student(payload: StudentCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    adm = payload.admission_no.strip().upper()
    if db.query(Student).filter(Student.admission_no.ilike(adm)).first():
        raise HTTPException(status_code=400, detail="Admission Number already exists.")

    st = Student(
        admission_no=adm,
        full_name=payload.full_name.strip(),
        gender=payload.gender or "Male",
        guardian_name=payload.guardian_name,
        guardian_phone=payload.guardian_phone,
        fee_cleared=payload.fee_cleared,
        class_id=payload.class_id,
    )
    db.add(st)
    db.commit()
    db.refresh(st)
    return {"message": f"Student {st.full_name} ({st.admission_no}) enrolled.", "id": st.id}


@app.patch("/api/admin/students/{student_id}/fee")
def update_student_fee(
    student_id: int,
    payload: StudentFeeUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    st = db.query(Student).filter(Student.id == student_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")
    st.fee_cleared = payload.fee_cleared
    db.commit()
    return {"message": f"Fee clearance updated for {st.full_name}."}


@app.delete("/api/admin/students/{student_id}")
def delete_student(student_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    st = db.query(Student).filter(Student.id == student_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")
    db.delete(st)
    db.commit()
    return {"message": "Student deleted."}


@app.get("/api/admin/pins")
def list_pins(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    pins = db.query(ResultPin).order_by(ResultPin.created_at.desc()).all()
    return [
        {
            "id": p.id,
            "pin_code": p.pin_code,
            "student_id": p.student_id,
            "student_name": p.student.full_name,
            "admission_no": p.student.admission_no,
            "class_name": p.student.school_class.name if p.student.school_class else "",
            "session_term": p.session_term,
            "uses_count": p.uses_count,
            "max_uses": p.max_uses,
            "is_active": p.is_active,
            "created_at": p.created_at.isoformat(),
        }
        for p in pins
    ]


@app.post("/api/admin/pins")
def generate_student_pin(
    payload: PinGenerateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    student = db.query(Student).filter(Student.id == payload.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    settings = db.query(PortalSettings).first()
    term_label = (payload.session_term or "").strip() or get_active_term_label(db, settings)

    code = generate_pin_code()
    while db.query(ResultPin).filter(ResultPin.pin_code == code).first():
        code = generate_pin_code()

    pin = ResultPin(
        pin_code=code,
        student_id=student.id,
        session_term=term_label,
        max_uses=payload.max_uses,
    )
    db.add(pin)
    db.commit()
    db.refresh(pin)
    return {
        "message": f"Result PIN generated for {student.full_name}.",
        "pin_code": pin.pin_code,
        "admission_no": student.admission_no,
        "student_name": student.full_name,
        "session_term": pin.session_term,
    }


@app.post("/api/admin/pins/{pin_id}/action")
def pin_lifecycle_action(
    pin_id: int,
    payload: PinActionRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    pin = db.query(ResultPin).filter(ResultPin.id == pin_id).first()
    if not pin:
        raise HTTPException(status_code=404, detail="PIN not found.")

    act = payload.action.lower().strip()
    if act == "revoke":
        pin.is_active = False
        db.commit()
        return {"message": f"PIN {pin.pin_code} revoked."}
    elif act == "activate":
        pin.is_active = True
        db.commit()
        return {"message": f"PIN {pin.pin_code} activated."}
    elif act == "rotate":
        new_code = generate_pin_code()
        while db.query(ResultPin).filter(ResultPin.pin_code == new_code).first():
            new_code = generate_pin_code()
        pin.pin_code = new_code
        pin.uses_count = 0
        pin.is_active = True
        db.commit()
        return {"message": f"PIN rotated to {new_code} (usage reset to 0).", "new_pin": new_code}
    else:
        raise HTTPException(status_code=400, detail="Invalid PIN action.")


@app.get("/api/admin/results-review")
def admin_results_review(
    class_id: int,
    subject: str,
    session_term: Optional[str] = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = db.query(PortalSettings).first()
    term_label = (session_term or "").strip() or get_active_term_label(db, settings)
    students = db.query(Student).filter(Student.class_id == class_id).order_by(Student.full_name.asc()).all()
    existing = (
        db.query(Score)
        .filter(Score.class_id == class_id, Score.subject.ilike(subject.strip()), Score.session_term == term_label)
        .all()
    )
    score_map = {s.student_id: s for s in existing}
    rows = []
    for st in students:
        sc = score_map.get(st.id)
        rows.append({
            "student_id": st.id,
            "admission_no": st.admission_no,
            "full_name": st.full_name,
            "ca1": sc.ca1 if sc else 0.0,
            "ca2": sc.ca2 if sc else 0.0,
            "exam": sc.exam if sc else 0.0,
            "total": sc.total if sc else 0.0,
            "grade": sc.grade if sc else "-",
            "remark": sc.remark if sc else "-",
            "teacher_comment": sc.teacher_comment if sc else "",
        })
    return {"session_term": term_label, "rows": rows}


@app.post("/api/admin/term-remarks")
def save_term_remarks(
    payload: TermRemarkSaveRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = db.query(PortalSettings).first()
    term_label = (payload.session_term or "").strip() or get_active_term_label(db, settings)
    rec = (
        db.query(StudentTermRemark)
        .filter(StudentTermRemark.student_id == payload.student_id, StudentTermRemark.session_term == term_label)
        .first()
    )
    if rec:
        if payload.form_teacher_remark is not None:
            rec.form_teacher_remark = payload.form_teacher_remark.strip()
        if payload.principal_remark is not None:
            rec.principal_remark = payload.principal_remark.strip()
    else:
        rec = StudentTermRemark(
            student_id=payload.student_id,
            session_term=term_label,
            form_teacher_remark=(payload.form_teacher_remark or "").strip(),
            principal_remark=(payload.principal_remark or "").strip(),
        )
        db.add(rec)
    db.commit()
    return {"message": "Term remarks saved."}


@app.get("/api/admin/attendance")
def admin_view_attendance(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    logs = db.query(TeacherAttendance).order_by(TeacherAttendance.sign_in_time.desc()).limit(150).all()
    return [
        {
            "id": l.id,
            "teacher_name": l.teacher.full_name,
            "staff_id": l.teacher.staff_id,
            "log_type": l.log_type,
            "class_name": l.class_name,
            "subject": l.subject,
            "sign_in_time": l.sign_in_time.isoformat(),
            "sign_out_time": l.sign_out_time.isoformat() if l.sign_out_time else None,
            "note": l.note,
        }
        for l in logs
    ]


# -------------------- TEACHER ENDPOINTS --------------------

@app.get("/api/teacher/dashboard")
def teacher_dashboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    settings = db.query(PortalSettings).first()
    active_term = get_active_term_label(db, settings)
    assignments = db.query(TeacherAssignment).filter(TeacherAssignment.teacher_id == current_user.id).all()
    logs = (
        db.query(TeacherAttendance)
        .filter(TeacherAttendance.teacher_id == current_user.id)
        .order_by(TeacherAttendance.sign_in_time.desc())
        .limit(40)
        .all()
    )

    active_school_log = (
        db.query(TeacherAttendance)
        .filter(
            TeacherAttendance.teacher_id == current_user.id,
            TeacherAttendance.log_type == "school",
            TeacherAttendance.sign_out_time == None,
        )
        .first()
    )
    active_class_log = (
        db.query(TeacherAttendance)
        .filter(
            TeacherAttendance.teacher_id == current_user.id,
            TeacherAttendance.log_type == "class",
            TeacherAttendance.sign_out_time == None,
        )
        .first()
    )

    return {
        "session_term": active_term,
        "results_locked": settings.results_locked,
        "grading_scale": [
            {"grade": r.grade, "min_score": r.min_score, "max_score": r.max_score, "remark": r.remark}
            for r in get_grading_rules(db)
        ],
        "assignments": [
            {
                "id": a.id,
                "class_id": a.class_id,
                "class_name": a.school_class.name,
                "section": a.school_class.section,
                "subject": a.subject,
                "student_count": len(a.school_class.students),
            }
            for a in assignments
        ],
        "active_school_session": {
            "id": active_school_log.id,
            "sign_in_time": active_school_log.sign_in_time.isoformat(),
        } if active_school_log else None,
        "active_class_session": {
            "id": active_class_log.id,
            "class_name": active_class_log.class_name,
            "subject": active_class_log.subject,
            "sign_in_time": active_class_log.sign_in_time.isoformat(),
        } if active_class_log else None,
        "attendance_logs": [
            {
                "id": l.id,
                "log_type": l.log_type,
                "class_name": l.class_name,
                "subject": l.subject,
                "sign_in_time": l.sign_in_time.isoformat(),
                "sign_out_time": l.sign_out_time.isoformat() if l.sign_out_time else None,
                "note": l.note,
            }
            for l in logs
        ],
    }


@app.post("/api/teacher/attendance/sign-in")
def teacher_sign_in(
    payload: AttendanceSignInRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ltype = payload.log_type.lower().strip()
    if ltype not in ("school", "class"):
        raise HTTPException(status_code=400, detail="Invalid sign-in type.")

    open_log = (
        db.query(TeacherAttendance)
        .filter(
            TeacherAttendance.teacher_id == current_user.id,
            TeacherAttendance.log_type == ltype,
            TeacherAttendance.sign_out_time == None,
        )
        .first()
    )
    if open_log:
        raise HTTPException(
            status_code=400,
            detail=f"You already have an active {ltype} sign-in. Please sign out first.",
        )

    log = TeacherAttendance(
        teacher_id=current_user.id,
        log_type=ltype,
        class_name=payload.class_name,
        subject=payload.subject,
        note=payload.note,
        sign_in_time=datetime.utcnow(),
    )
    db.add(log)
    db.commit()
    return {"message": f"Signed in ({ltype}) recorded."}


@app.post("/api/teacher/attendance/{log_id}/sign-out")
def teacher_sign_out(
    log_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    log = (
        db.query(TeacherAttendance)
        .filter(
            TeacherAttendance.id == log_id,
            TeacherAttendance.teacher_id == current_user.id,
        )
        .first()
    )
    if not log:
        raise HTTPException(status_code=404, detail="Attendance log not found.")
    if log.sign_out_time is not None:
        raise HTTPException(status_code=400, detail="Already signed out.")

    log.sign_out_time = datetime.utcnow()
    db.commit()
    return {"message": f"Signed out ({log.log_type}) recorded."}


@app.get("/api/teacher/class-scores")
def get_class_scores(
    class_id: int,
    subject: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role == "teacher":
        allowed = (
            db.query(TeacherAssignment)
            .filter(
                TeacherAssignment.teacher_id == current_user.id,
                TeacherAssignment.class_id == class_id,
                TeacherAssignment.subject.ilike(subject.strip()),
            )
            .first()
        )
        if not allowed:
            raise HTTPException(status_code=403, detail="You are not assigned to this class and subject.")

    settings = db.query(PortalSettings).first()
    term_label = get_active_term_label(db, settings)
    students = db.query(Student).filter(Student.class_id == class_id).order_by(Student.full_name.asc()).all()
    existing_scores = (
        db.query(Score)
        .filter(
            Score.class_id == class_id,
            Score.subject.ilike(subject.strip()),
            Score.session_term == term_label,
        )
        .all()
    )
    score_map = {s.student_id: s for s in existing_scores}

    rows = []
    for st in students:
        sc = score_map.get(st.id)
        rows.append({
            "student_id": st.id,
            "admission_no": st.admission_no,
            "full_name": st.full_name,
            "ca1": sc.ca1 if sc else 0.0,
            "ca2": sc.ca2 if sc else 0.0,
            "exam": sc.exam if sc else 0.0,
            "total": sc.total if sc else 0.0,
            "grade": sc.grade if sc else "-",
            "remark": sc.remark if sc else "-",
            "teacher_comment": sc.teacher_comment if sc else "",
        })
    return {"session_term": term_label, "students": rows}


@app.post("/api/teacher/class-scores")
def save_class_scores(
    payload: BulkScoreSaveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = db.query(PortalSettings).first()
    if settings.results_locked and current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Results are currently LOCKED by Administration. Scores cannot be modified while locked.",
        )

    subj = payload.subject.strip().title()
    term_label = (payload.session_term or "").strip() or get_active_term_label(db, settings)

    if current_user.role == "teacher":
        allowed = (
            db.query(TeacherAssignment)
            .filter(
                TeacherAssignment.teacher_id == current_user.id,
                TeacherAssignment.class_id == payload.class_id,
                TeacherAssignment.subject.ilike(subj),
            )
            .first()
        )
        if not allowed:
            raise HTTPException(status_code=403, detail="Not authorized for this class/subject.")

    rules = get_grading_rules(db)
    for item in payload.scores:
        total = round(item.ca1 + item.ca2 + item.exam, 2)
        grade, remark = apply_grading_scale(total, rules)

        sc = (
            db.query(Score)
            .filter(
                Score.student_id == item.student_id,
                Score.subject.ilike(subj),
                Score.session_term == term_label,
            )
            .first()
        )
        if sc:
            sc.ca1 = item.ca1
            sc.ca2 = item.ca2
            sc.exam = item.exam
            sc.total = total
            sc.grade = grade
            sc.remark = remark
            sc.teacher_comment = (item.teacher_comment or "").strip()
            sc.updated_by = current_user.full_name
        else:
            sc = Score(
                student_id=item.student_id,
                class_id=payload.class_id,
                subject=subj,
                session_term=term_label,
                ca1=item.ca1,
                ca2=item.ca2,
                exam=item.exam,
                total=total,
                grade=grade,
                remark=remark,
                teacher_comment=(item.teacher_comment or "").strip(),
                updated_by=current_user.full_name,
            )
            db.add(sc)

    db.commit()
    return {"message": f"{subj} scores & remarks saved for {term_label}."}


# -------------------- SERVE FRONTEND STATIC FILES --------------------

FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))

if os.path.isdir(FRONTEND_DIR):
    app.mount("/css", StaticFiles(directory=os.path.join(FRONTEND_DIR, "css")), name="css")
    app.mount("/js", StaticFiles(directory=os.path.join(FRONTEND_DIR, "js")), name="js")

    @app.get("/")
    def serve_index():
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))