import json
import os
import secrets
import string
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from auth import (
    create_access_token,
    get_current_user,
    hash_secret,
    require_roles,
    verify_secret,
)
from database import get_db, init_db
from models import (
    AuditLog,
    CbtAnswer,
    CbtAttempt,
    CbtQuestion,
    CbtTest,
    ClassSessionLog,
    FeePayment,
    FeeReminder,
    FeeStructure,
    LessonNote,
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
from schemas import (
    CbtAdminControlRequest,
    CbtPinVerifyRequest,
    CbtQuestionCreateRequest,
    CbtSubmitRequest,
    CbtTestCreateRequest,
    ClassCreateRequest,
    ClassEntryRequest,
    ClassExitRequest,
    DisciplineLogCreateRequest,
    DomainRatingUpsertRequest,
    FeePaymentCreateRequest,
    FeeReminderDispatchRequest,
    FeeStructureCreateRequest,
    GateActionRequest,
    LessonNoteCreateRequest,
    LessonNoteReviewRequest,
    NoticeCreateRequest,
    SchemeItemCreateRequest,
    SchoolCreateRequest,
    ScoreLockRequest,
    ScoreUpsertRequest,
    StaffCreateRequest,
    StaffLoginRequest,
    StaffUpdateRequest,
    StudentCreateRequest,
    StudentFeeAccountUpsertRequest,
    StudentLifecycleRequest,
    StudentPortalLoginRequest,
    StudentUpdateRequest,
    SubjectCreateRequest,
    SubscriptionUpdateRequest,
    TimetableSlotCreateRequest,
)

DEFAULT_SCHOOL_NAME = "Al-Hilal Model Academy"
BASE_DIR = Path(__file__).resolve().parent
BILLING_CONFIG_PATH = BASE_DIR / "platform_billing_details.json"

DEFAULT_BILLING_DETAILS = {
    "company_name": "Katheer Tech Limited",
    "bank_name": "Update Bank Name (Super Admin)",
    "account_name": "Katheer Tech Limited",
    "account_number": "0000000000",
    "payment_note": "Use your School Code as the transfer narration and send receipt to Super Admin for instant renewal.",
    "support_contact": "Katheer Tech Limited Support",
    "updated_at": None,
}


# --- Owner, Billing & Subscription Schemas ---
class OwnerBrandingUpdateRequest(BaseModel):
    name: Optional[str] = None
    school_code: Optional[str] = None
    logo_data: Optional[str] = None
    motto: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    primary_color: Optional[str] = None
    is_active: Optional[bool] = None
    license_status: Optional[str] = None


class SchoolTermSettingsRequest(BaseModel):
    current_session: Optional[str] = None
    current_term: Optional[str] = None
    closing_date: Optional[str] = None
    resumption_date: Optional[str] = None


class SelfServiceRenewalRequest(BaseModel):
    days_to_add: int = 365
    payment_method: str = "SELF_SERVICE"
    reference_code: Optional[str] = None
    notes: Optional[str] = None


class PlatformBillingDetailsUpdateRequest(BaseModel):
    company_name: Optional[str] = None
    bank_name: Optional[str] = None
    account_name: Optional[str] = None
    account_number: Optional[str] = None
    payment_note: Optional[str] = None
    support_contact: Optional[str] = None


app = FastAPI(
    title="Katheer Complete School Portal API",
    version="2.2.0",
    description="Multi-school academic, CBT, Bursar, gate & classroom tracking, VP oversight, report card, and Super Admin subscription backend.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    init_db(hash_secret)
    if not BILLING_CONFIG_PATH.exists():
        save_platform_billing_details(DEFAULT_BILLING_DETAILS)


# --- Helpers ---
def load_platform_billing_details() -> dict:
    if BILLING_CONFIG_PATH.exists():
        try:
            data = json.loads(BILLING_CONFIG_PATH.read_text(encoding="utf-8"))
            merged = {**DEFAULT_BILLING_DETAILS, **data}
            return merged
        except Exception:
            return dict(DEFAULT_BILLING_DETAILS)
    return dict(DEFAULT_BILLING_DETAILS)


def save_platform_billing_details(data: dict) -> dict:
    clean = {**DEFAULT_BILLING_DETAILS, **data}
    BILLING_CONFIG_PATH.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    return clean


def now_wat_date() -> str:
    return (datetime.utcnow() + timedelta(hours=1)).strftime("%Y-%m-%d")


def now_wat_time() -> str:
    return (datetime.utcnow() + timedelta(hours=1)).strftime("%H:%M:%S")


def resolve_school_or_404(db: Session, school_id: int) -> School:
    school = db.query(School).filter(School.id == school_id).first()
    if not school:
        raise HTTPException(status_code=404, detail="School not found.")
    return school


def target_school_id(
    current_user: User,
    db: Session,
    requested_school_id: Optional[int] = None,
) -> int:
    if current_user.role == "super_admin" and requested_school_id:
        resolve_school_or_404(db, requested_school_id)
        return requested_school_id
    if not current_user.school_id:
        raise HTTPException(status_code=400, detail="User is not assigned to a school.")
    return current_user.school_id


def ensure_active_subscription(school: School, current_user: Optional[User] = None) -> None:
    if current_user and (current_user.role or "").lower() == "super_admin":
        return
    status_val = (school.license_status or "ACTIVE").upper()
    if not school.is_active or status_val == "SUSPENDED":
        raise HTTPException(
            status_code=403,
            detail="School subscription is currently SUSPENDED. Check Subscription Notice for payment details.",
        )
    if school.license_expires_at and school.license_expires_at <= datetime.utcnow():
        raise HTTPException(
            status_code=403,
            detail="School subscription has EXPIRED. Check Subscription Notice for renewal payment details.",
        )


def compute_grade_and_remark(total: Decimal) -> tuple[str, str]:
    val = float(total)
    if val >= 70:
        return "A", "Excellent"
    if val >= 60:
        return "B", "Very Good"
    if val >= 50:
        return "C", "Good"
    if val >= 45:
        return "D", "Fair"
    if val >= 40:
        return "E", "Pass"
    return "F", "Needs Improvement"


def log_audit(
    db: Session,
    school_id: Optional[int],
    actor: Optional[User],
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    details: Optional[str] = None,
):
    db.add(
        AuditLog(
            school_id=school_id,
            actor_user_id=actor.id if actor else None,
            actor_role=actor.role if actor else "system",
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            details=details,
        )
    )


def format_currency(amount: Decimal, school: School) -> str:
    if (school.billing_currency or "NGN").upper() == "USD":
        return f"${Decimal(amount or 0):,.2f}"
    return f"₦{Decimal(amount or 0):,.2f}"


def get_subscription_amount(school: School) -> tuple[str, float]:
    currency = (school.billing_currency or "NGN").upper()
    amount = (
        Decimal(school.annual_price_usd or 0)
        if currency == "USD"
        else Decimal(school.annual_price_ngn or 300000)
    )
    return currency, float(amount)


def build_subscription_summary(school: School, reminder_window_days: int = 30) -> dict:
    now = datetime.utcnow()
    expires_at = school.license_expires_at
    days_remaining: Optional[int] = None
    computed_status = (school.license_status or "ACTIVE").upper()
    is_expiring_soon = False
    is_expired = False

    if not school.is_active or computed_status == "SUSPENDED":
        computed_status = "SUSPENDED"
    elif expires_at:
        delta_seconds = (expires_at - now).total_seconds()
        days_remaining = int(delta_seconds // 86400)
        if delta_seconds <= 0:
            computed_status = "EXPIRED"
            is_expired = True
        else:
            computed_status = "ACTIVE"
            if days_remaining <= reminder_window_days:
                is_expiring_soon = True

    currency, subscription_amount = get_subscription_amount(school)
    formatted_amount = format_currency(Decimal(str(subscription_amount)), school)
    date_label = expires_at.strftime("%Y-%m-%d") if expires_at else "Not set"
    school_display_name = school.name or DEFAULT_SCHOOL_NAME
    billing_details = load_platform_billing_details()

    if computed_status == "SUSPENDED":
        reminder_message = (
            f"Subscription Notice ({school_display_name}): Status is SUSPENDED. "
            f"Renewal/Expiry Date: {date_label}. Subscription Amount: {formatted_amount}. "
            f"Pay using the account details below and contact Katheer Tech Limited / Super Admin."
        )
    elif is_expired:
        reminder_message = (
            f"Subscription Notice ({school_display_name}): Status is EXPIRED on {date_label}. "
            f"Subscription Amount: {formatted_amount}. Pay using the account details below to renew."
        )
    elif is_expiring_soon and expires_at is not None:
        reminder_message = (
            f"Subscription Notice ({school_display_name}): Active—expires in {days_remaining} day(s) "
            f"on {date_label}. Subscription Amount: {formatted_amount}."
        )
    else:
        reminder_message = (
            f"Subscription Notice ({school_display_name}): Status is {computed_status}. "
            f"Renewal/Expiry Date: {date_label}. Subscription Amount: {formatted_amount}."
        )

    return {
        "school_id": school.id,
        "school_code": school.school_code,
        "school_name": school_display_name,
        "subscription_plan": school.subscription_plan or "ANNUAL",
        "billing_currency": currency,
        "subscription_amount": subscription_amount,
        "formatted_amount": formatted_amount,
        "annual_price_ngn": float(school.annual_price_ngn or 300000),
        "annual_price_usd": float(school.annual_price_usd or 0),
        "license_status": computed_status,
        "license_expires_at": expires_at.isoformat() if expires_at else None,
        "days_remaining": days_remaining,
        "is_expiring_soon": is_expiring_soon,
        "is_expired": is_expired,
        "reminder_message": reminder_message,
        "read_only_for_school_admin": True,
        "billing_details": billing_details,
    }


def serialize_school(s: School) -> dict:
    sub = build_subscription_summary(s)
    return {
        "id": s.id,
        "school_code": s.school_code,
        "name": s.name or DEFAULT_SCHOOL_NAME,
        "motto": s.motto,
        "address": s.address,
        "phone": s.phone,
        "email": s.email,
        "logo_data": s.logo_data,
        "primary_color": s.primary_color,
        "current_session": s.current_session,
        "current_term": s.current_term,
        "closing_date": s.closing_date,
        "resumption_date": s.resumption_date,
        "ca1_max": s.ca1_max,
        "ca2_max": s.ca2_max,
        "exam_max": s.exam_max,
        "subscription_plan": s.subscription_plan,
        "billing_currency": s.billing_currency,
        "subscription_amount": sub["subscription_amount"],
        "formatted_amount": sub["formatted_amount"],
        "annual_price_usd": float(s.annual_price_usd),
        "annual_price_ngn": float(s.annual_price_ngn),
        "ngn_per_usd": float(s.ngn_per_usd),
        "license_status": sub["license_status"],
        "license_expires_at": s.license_expires_at.isoformat() if s.license_expires_at else None,
        "days_remaining": sub["days_remaining"],
        "is_expiring_soon": sub["is_expiring_soon"],
        "is_expired": sub["is_expired"],
        "reminder_message": sub["reminder_message"],
        "billing_details": sub["billing_details"],
        "whatsapp_reminder_template": s.whatsapp_reminder_template,
        "sms_reminder_template": s.sms_reminder_template,
        "is_active": s.is_active,
    }


# --- Health & Public School Info ---
@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "Katheer Complete School Portal",
        "default_school": DEFAULT_SCHOOL_NAME,
        "timestamp": datetime.utcnow().isoformat(),
    }


@app.get("/api/schools/public/{school_code}")
def get_public_school_info(school_code: str, db: Session = Depends(get_db)):
    school = (
        db.query(School)
        .filter(School.school_code == school_code.strip().upper(), School.is_active.is_(True))
        .first()
    )
    if not school:
        raise HTTPException(status_code=404, detail="School code not found.")
    return {
        "id": school.id,
        "school_code": school.school_code,
        "name": school.name or DEFAULT_SCHOOL_NAME,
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
        "license_status": school.license_status,
        "billing_currency": school.billing_currency,
        "annual_price_usd": float(school.annual_price_usd),
        "annual_price_ngn": float(school.annual_price_ngn),
    }


# --- Platform Billing / Payment Account Details (Super Admin Editable) ---
@app.get("/api/billing-details")
def get_platform_billing_details(
    current_user: User = Depends(get_current_user),
):
    return {
        **load_platform_billing_details(),
        "can_edit": (current_user.role or "").lower() == "super_admin",
    }


@app.put("/api/billing-details")
@app.put("/api/owner/billing-details")
def update_platform_billing_details(
    payload: PlatformBillingDetailsUpdateRequest,
    current_user: User = Depends(require_roles(["super_admin"])),
    db: Session = Depends(get_db),
):
    current = load_platform_billing_details()
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if v is not None:
            current[k] = v.strip() if isinstance(v, str) else v
    current["updated_at"] = datetime.utcnow().isoformat()
    saved = save_platform_billing_details(current)

    log_audit(
        db,
        current_user.school_id,
        current_user,
        "UPDATE_BILLING_DETAILS",
        "PlatformBilling",
        None,
        f"Updated payment account details ({saved.get('bank_name')} - {saved.get('account_number')})",
    )
    db.commit()
    return {**saved, "can_edit": True}


# --- Authentication ---
@app.post("/api/auth/login")
def staff_login(payload: StaffLoginRequest, db: Session = Depends(get_db)):
    school = (
        db.query(School)
        .filter(School.school_code == payload.school_code.strip().upper(), School.is_active.is_(True))
        .first()
    )
    if not school:
        raise HTTPException(status_code=404, detail="Invalid school code.")

    ident = payload.identifier.strip()
    user = (
        db.query(User)
        .filter(
            User.school_id == school.id,
            User.is_deleted.is_(False),
            or_(
                User.email == ident,
                User.staff_or_admission_code == ident,
                User.full_name.ilike(ident),
            ),
        )
        .first()
    )
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account not found or inactive.")

    pin_or_pw = payload.pin_or_password.strip()
    valid_custom_pin = bool(user.custom_pin_code and user.custom_pin_code.strip() == pin_or_pw)
    valid_hash = verify_secret(pin_or_pw, user.password_hash)

    if not (valid_custom_pin or valid_hash):
        raise HTTPException(status_code=401, detail="Invalid PIN or password.")

    user.last_login_at = datetime.utcnow()
    log_audit(db, school.id, user, "LOGIN", "User", user.id, f"Role {user.role} ({user.full_name}) logged in.")
    db.commit()

    token = create_access_token({"user_id": user.id, "school_id": school.id, "role": user.role})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "school_id": school.id,
            "full_name": user.full_name,
            "role": user.role,
            "staff_or_admission_code": user.staff_or_admission_code,
            "custom_pin_code": user.custom_pin_code,
        },
        "school": serialize_school(school),
    }


@app.post("/api/auth/logout")
def staff_logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    log_audit(
        db,
        current_user.school_id,
        current_user,
        "LOGOUT",
        "User",
        current_user.id,
        f"Role {current_user.role} ({current_user.full_name}) logged out.",
    )
    db.commit()
    return {"status": "ok"}


@app.post("/api/auth/student-portal")
def student_portal_access(payload: StudentPortalLoginRequest, db: Session = Depends(get_db)):
    school = (
        db.query(School)
        .filter(School.school_code == payload.school_code.strip().upper(), School.is_active.is_(True))
        .first()
    )
    if not school:
        raise HTTPException(status_code=404, detail="Invalid school code.")

    ensure_active_subscription(school)

    student = (
        db.query(Student)
        .filter(
            Student.school_id == school.id,
            Student.admission_number.ilike(payload.admission_number.strip()),
        )
        .first()
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student admission number not found.")
    if student.lifecycle_status == "INACTIVE":
        raise HTTPException(status_code=403, detail="This student record is currently deactivated.")

    if not student.result_pin_active:
        raise HTTPException(status_code=403, detail="Result PIN is currently inactive.")
    if not student.result_pin or not payload.result_pin or student.result_pin.strip() != payload.result_pin.strip():
        raise HTTPException(status_code=401, detail="Invalid result PIN.")

    token = create_access_token(
        {
            "student_id": student.id,
            "school_id": school.id,
            "role": "student_parent",
        }
    )
    cls = db.query(SchoolClass).filter(SchoolClass.id == student.class_id).first() if student.class_id else None
    return {
        "access_token": token,
        "token_type": "bearer",
        "student": {
            "id": student.id,
            "school_id": school.id,
            "admission_number": student.admission_number,
            "full_name": student.full_name,
            "class_id": student.class_id,
            "class_name": cls.name if cls else "Unassigned",
            "gender": student.gender,
            "date_of_birth": student.date_of_birth,
            "passport_data": student.passport_data,
            "parent_name": student.parent_name,
            "lifecycle_status": student.lifecycle_status,
        },
        "school": {
            "id": school.id,
            "school_code": school.school_code,
            "name": school.name or DEFAULT_SCHOOL_NAME,
            "motto": school.motto,
            "address": school.address,
            "phone": school.phone,
            "email": school.email,
            "logo_data": school.logo_data,
            "current_session": school.current_session,
            "current_term": school.current_term,
            "closing_date": school.closing_date,
            "resumption_date": school.resumption_date,
        },
    }


# --- Result & CBT PINs Router ---
pin_router = APIRouter(prefix="/api/pins", tags=["Result & CBT PINs"])


class PinGeneratePayload(BaseModel):
    school_id: Optional[int] = None
    class_id: Optional[int] = None
    student_ids: Optional[list[int]] = None
    target: str = Field(default="both", pattern="^(result|cbt|both)$")
    only_missing: bool = False
    activate: bool = True
    pin_length: int = Field(default=8, ge=6, le=16)


class PinTogglePayload(BaseModel):
    school_id: Optional[int] = None
    class_id: Optional[int] = None
    student_ids: Optional[list[int]] = None
    result_pin_active: Optional[bool] = None
    cbt_pin_active: Optional[bool] = None


def _make_pin(length: int = 8) -> str:
    clean = "".join(c for c in (string.ascii_uppercase + string.digits) if c not in {"O", "0", "I", "1"})
    return "".join(secrets.choice(clean) for _ in range(length))


def _resolve_pin_school_id(current_user: User, db: Session, requested_school_id: Optional[int]) -> int:
    role = (getattr(current_user, "role", "") or "").lower()
    if role in {"super_admin", "platform_owner"} and requested_school_id:
        resolve_school_or_404(db, requested_school_id)
        return int(requested_school_id)
    user_school_id = getattr(current_user, "school_id", None)
    if requested_school_id and user_school_id is not None and int(user_school_id) != int(requested_school_id):
        raise HTTPException(status_code=403, detail="Access denied for this school.")
    sid = requested_school_id or user_school_id
    if not sid:
        raise HTTPException(status_code=400, detail="Valid school_id is required.")
    return int(sid)


def _target_students(db: Session, school_id: int, class_id: Optional[int], student_ids: Optional[list[int]]):
    q = db.query(Student).filter(Student.school_id == school_id)
    if class_id is not None:
        q = q.filter(Student.class_id == class_id)
    if student_ids:
        q = q.filter(Student.id.in_(student_ids))
    return q.all()


@pin_router.post("/generate")
def generate_student_pins(
    payload: PinGeneratePayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles(["school_admin", "super_admin", "platform_owner", "admin", "owner", "vp", "bursar"])
    ),
):
    sid = _resolve_pin_school_id(current_user, db, payload.school_id)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)

    students = _target_students(db, sid, payload.class_id, payload.student_ids)
    if not students:
        return {
            "status": "ok",
            "matched": 0,
            "updated": 0,
            "message": "No students found in the selected scope.",
        }

    updated = 0
    for s in students:
        changed = False
        if payload.target in ("result", "both") and (not payload.only_missing or not s.result_pin):
            s.result_pin = _make_pin(payload.pin_length)
            if payload.activate:
                s.result_pin_active = True
            changed = True
        if payload.target in ("cbt", "both") and (not payload.only_missing or not s.cbt_pin):
            s.cbt_pin = _make_pin(payload.pin_length)
            if payload.activate:
                s.cbt_pin_active = True
            changed = True
        if changed:
            updated += 1

    log_audit(
        db,
        sid,
        current_user,
        "GENERATE_PINS",
        "StudentPin",
        payload.class_id or "ALL",
        f"Generated {payload.target.upper()} PINs for {updated}/{len(students)} student(s)",
    )
    db.commit()
    return {
        "status": "ok",
        "matched": len(students),
        "updated": updated,
        "message": f"Generated {payload.target.upper()} PINs for {updated} student(s).",
    }


@pin_router.post("/toggle")
def toggle_student_pins(
    payload: PinTogglePayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles(["school_admin", "super_admin", "platform_owner", "admin", "owner", "vp", "bursar"])
    ),
):
    sid = _resolve_pin_school_id(current_user, db, payload.school_id)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)

    if payload.result_pin_active is None and payload.cbt_pin_active is None:
        raise HTTPException(status_code=400, detail="Specify result_pin_active and/or cbt_pin_active.")

    students = _target_students(db, sid, payload.class_id, payload.student_ids)
    if not students:
        return {
            "status": "ok",
            "matched": 0,
            "updated": 0,
            "result_pin_active": payload.result_pin_active,
            "cbt_pin_active": payload.cbt_pin_active,
            "message": "No students found in the selected scope.",
        }

    for s in students:
        if payload.result_pin_active is not None:
            if payload.result_pin_active and not s.result_pin:
                s.result_pin = _make_pin(8)
            s.result_pin_active = payload.result_pin_active
        if payload.cbt_pin_active is not None:
            if payload.cbt_pin_active and not s.cbt_pin:
                s.cbt_pin = _make_pin(8)
            s.cbt_pin_active = payload.cbt_pin_active

    log_audit(
        db,
        sid,
        current_user,
        "TOGGLE_PINS",
        "StudentPin",
        payload.class_id or "ALL",
        f"Updated PIN states for {len(students)} student(s) (result={payload.result_pin_active}, cbt={payload.cbt_pin_active})",
    )
    db.commit()
    return {
        "status": "ok",
        "matched": len(students),
        "updated": len(students),
        "result_pin_active": payload.result_pin_active,
        "cbt_pin_active": payload.cbt_pin_active,
        "message": f"Updated PIN status for {len(students)} student(s).",
    }


@pin_router.get("/slips")
def list_pin_slips(
    school_id: Optional[int] = None,
    class_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles(["school_admin", "super_admin", "platform_owner", "admin", "owner", "vp", "bursar"])
    ),
):
    sid = _resolve_pin_school_id(current_user, db, school_id)
    students = _target_students(db, sid, class_id, None)
    classes_map = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == sid).all()}
    return [
        {
            "id": s.id,
            "full_name": s.full_name,
            "admission_number": s.admission_number,
            "class_id": s.class_id,
            "class_name": classes_map.get(s.class_id, "Unassigned"),
            "result_pin": s.result_pin,
            "result_pin_active": bool(s.result_pin_active),
            "cbt_pin": s.cbt_pin,
            "cbt_pin_active": bool(s.cbt_pin_active),
        }
        for s in students
    ]


app.include_router(pin_router)


# --- Super Admin / Owner Overview & Branding Lock ---
@app.get("/api/owner/overview")
def owner_overview(
    reminder_days: int = Query(default=30, ge=1, le=90),
    current_user: User = Depends(require_roles(["super_admin"])),
    db: Session = Depends(get_db),
):
    schools = db.query(School).order_by(School.id.asc()).all()
    payments = db.query(SubscriptionPayment).order_by(SubscriptionPayment.id.desc()).limit(100).all()
    schools_map = {s.id: s for s in schools}

    summaries = [build_subscription_summary(s, reminder_days) for s in schools]
    active_count = sum(1 for item in summaries if item["license_status"] == "ACTIVE" and not item["is_expiring_soon"])
    expiring_soon_count = sum(1 for item in summaries if item["is_expiring_soon"])
    expired_count = sum(1 for item in summaries if item["is_expired"])
    suspended_count = sum(1 for item in summaries if item["license_status"] == "SUSPENDED")

    return {
        "kpis": {
            "total_schools": len(schools),
            "active_schools": active_count,
            "expiring_soon": expiring_soon_count,
            "expired_schools": expired_count,
            "suspended_schools": suspended_count,
        },
        "billing_details": load_platform_billing_details(),
        "schools": [
            {
                **item,
                "logo_data": schools_map[item["school_id"]].logo_data,
                "current_session": schools_map[item["school_id"]].current_session,
                "current_term": schools_map[item["school_id"]].current_term,
                "is_active": schools_map[item["school_id"]].is_active,
            }
            for item in summaries
        ],
        "recent_payments": [
            {
                "id": p.id,
                "school_id": p.school_id,
                "school_name": schools_map[p.school_id].name if p.school_id in schools_map else DEFAULT_SCHOOL_NAME,
                "amount": float(p.amount),
                "currency": p.currency,
                "billing_cycle": p.billing_cycle,
                "payment_method": p.payment_method,
                "reference_code": p.reference_code,
                "days_added": p.days_added,
                "paid_at": p.paid_at.isoformat(),
            }
            for p in payments
        ],
    }


@app.put("/api/owner/schools/{school_id}/branding")
@app.put("/api/schools/{school_id}/branding")
def owner_update_school_branding(
    school_id: int,
    payload: OwnerBrandingUpdateRequest,
    current_user: User = Depends(require_roles(["super_admin"])),
    db: Session = Depends(get_db),
):
    school = resolve_school_or_404(db, school_id)
    updates = payload.model_dump(exclude_unset=True)

    if "school_code" in updates and updates["school_code"]:
        normalized_code = updates["school_code"].strip().upper()
        conflict = (
            db.query(School)
            .filter(School.school_code == normalized_code, School.id != school.id)
            .first()
        )
        if conflict:
            raise HTTPException(status_code=400, detail="School code already in use.")
        updates["school_code"] = normalized_code

    if "name" in updates and updates["name"]:
        updates["name"] = updates["name"].strip()

    for field, value in updates.items():
        setattr(school, field, value)

    if "is_active" in updates and not updates["is_active"] and "license_status" not in updates:
        school.license_status = "SUSPENDED"
    elif "is_active" in updates and updates["is_active"] and school.license_status == "SUSPENDED":
        school.license_status = "ACTIVE"

    log_audit(db, school.id, current_user, "OWNER_UPDATE_BRANDING", "School", school.id, "Super Admin updated branding/identity")
    db.commit()
    db.refresh(school)
    return serialize_school(school)


@app.put("/api/schools/{school_id}/term-settings")
def update_school_term_settings(
    school_id: int,
    payload: SchoolTermSettingsRequest,
    current_user: User = Depends(require_roles(["admin", "vp", "super_admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db, school_id)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(school, field, value)
    log_audit(db, school.id, current_user, "UPDATE_TERM_SETTINGS", "School", school.id, "Updated session/term dates")
    db.commit()
    return {
        "id": school.id,
        "current_session": school.current_session,
        "current_term": school.current_term,
        "closing_date": school.closing_date,
        "resumption_date": school.resumption_date,
    }


# --- Multi-School Provisioning & Subscription ---
@app.get("/api/schools")
def list_schools(
    current_user: User = Depends(require_roles(["super_admin", "admin"])),
    db: Session = Depends(get_db),
):
    if current_user.role == "super_admin":
        schools = db.query(School).order_by(School.id.asc()).all()
    else:
        schools = db.query(School).filter(School.id == current_user.school_id).all()

    return [serialize_school(s) for s in schools]


@app.post("/api/schools", status_code=status.HTTP_201_CREATED)
def create_school(
    payload: SchoolCreateRequest,
    current_user: User = Depends(require_roles(["super_admin"])),
    db: Session = Depends(get_db),
):
    code = payload.school_code.strip().upper()
    if db.query(School).filter(School.school_code == code).first():
        raise HTTPException(status_code=400, detail="School code already exists.")

    school = School(
        school_code=code,
        name=(payload.name or DEFAULT_SCHOOL_NAME).strip(),
        motto=payload.motto,
        address=payload.address,
        phone=payload.phone,
        email=payload.email,
        primary_color=payload.primary_color,
        current_session=payload.current_session,
        current_term=payload.current_term,
        subscription_plan=payload.subscription_plan,
        billing_currency=payload.billing_currency.upper(),
        annual_price_usd=payload.annual_price_usd,
        annual_price_ngn=payload.annual_price_ngn,
        ngn_per_usd=payload.ngn_per_usd,
        license_status="ACTIVE",
        license_expires_at=datetime.utcnow() + timedelta(days=payload.license_days),
        is_active=True,
    )
    db.add(school)
    db.flush()

    admin_user = User(
        school_id=school.id,
        full_name=payload.admin_name.strip(),
        email=payload.admin_email.strip(),
        staff_or_admission_code=f"{code}-ADM1",
        role="admin",
        custom_pin_code=payload.admin_pin.strip(),
        password_hash=hash_secret(payload.admin_pin.strip()),
        is_active=True,
    )
    db.add(admin_user)
    log_audit(db, school.id, current_user, "CREATE_SCHOOL", "School", school.id, f"Onboarded {school.name}")
    db.commit()
    db.refresh(school)
    return {"id": school.id, "school_code": school.school_code, "name": school.name, "school": serialize_school(school)}


@app.get("/api/schools/{school_id}/subscription/status")
def get_school_subscription_status(
    school_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db, school_id)
    school = resolve_school_or_404(db, sid)
    return build_subscription_summary(school)


@app.post("/api/schools/{school_id}/subscription/renew")
def school_self_service_renew(
    school_id: int,
    payload: SelfServiceRenewalRequest,
    current_user: User = Depends(require_roles(["super_admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db, school_id)
    school = resolve_school_or_404(db, sid)

    currency = (school.billing_currency or "NGN").upper()
    amount = (
        Decimal(school.annual_price_usd or 0)
        if currency == "USD"
        else Decimal(school.annual_price_ngn or 300000)
    )
    ref = payload.reference_code or f"REN-{school.school_code}-{secrets.token_hex(4).upper()}"
    days = max(1, payload.days_to_add)

    base_expiry = (
        school.license_expires_at
        if (school.license_expires_at and school.license_expires_at > datetime.utcnow())
        else datetime.utcnow()
    )
    school.license_expires_at = base_expiry + timedelta(days=days)
    school.license_status = "ACTIVE"
    school.is_active = True

    payment = SubscriptionPayment(
        school_id=school.id,
        amount=amount,
        currency=currency,
        billing_cycle="ANNUAL" if days >= 300 else "CUSTOM",
        payment_method=payload.payment_method,
        reference_code=ref,
        days_added=days,
        notes=payload.notes or "Subscription renewal recorded by Super Admin",
        recorded_by_user_id=current_user.id,
    )
    db.add(payment)
    db.flush()
    log_audit(db, school.id, current_user, "SUBSCRIPTION_RENEWAL", "SubscriptionPayment", payment.id, f"Ref {ref}, +{days} days")
    db.commit()
    return {
        "reference_code": ref,
        "amount_charged": float(amount),
        "currency": currency,
        "subscription": build_subscription_summary(school),
    }


@app.post("/api/schools/{school_id}/subscription")
def update_school_subscription(
    school_id: int,
    payload: SubscriptionUpdateRequest,
    current_user: User = Depends(require_roles(["super_admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db, school_id)
    school = resolve_school_or_404(db, sid)

    if payload.subscription_plan is not None:
        school.subscription_plan = payload.subscription_plan
    if payload.billing_currency is not None:
        school.billing_currency = payload.billing_currency.upper()
    if payload.annual_price_usd is not None:
        school.annual_price_usd = payload.annual_price_usd
    if payload.annual_price_ngn is not None:
        school.annual_price_ngn = payload.annual_price_ngn
    if payload.ngn_per_usd is not None:
        school.ngn_per_usd = payload.ngn_per_usd
    if payload.license_status is not None:
        school.license_status = payload.license_status.upper()

    base_expiry = (
        school.license_expires_at
        if (school.license_expires_at and school.license_expires_at > datetime.utcnow())
        else datetime.utcnow()
    )
    if payload.add_days > 0:
        school.license_expires_at = base_expiry + timedelta(days=payload.add_days)
        school.license_status = "ACTIVE"
        school.is_active = True

    if payload.payment_amount and payload.payment_amount > 0:
        db.add(
            SubscriptionPayment(
                school_id=school.id,
                amount=payload.payment_amount,
                currency=(school.billing_currency or "NGN").upper(),
                billing_cycle="ANNUAL" if payload.add_days >= 300 else "TERMLY",
                payment_method=payload.payment_method,
                reference_code=payload.reference_code or f"SUB-{secrets.token_hex(4).upper()}",
                days_added=payload.add_days,
                notes=payload.notes,
                recorded_by_user_id=current_user.id,
            )
        )

    log_audit(db, school.id, current_user, "UPDATE_SUBSCRIPTION", "School", school.id, f"Added {payload.add_days} days")
    db.commit()
    db.refresh(school)
    return serialize_school(school)


# --- Staff Management & Custom Admin-Entered PINs ---
@app.get("/api/staff")
def list_staff(
    school_id: Optional[int] = None,
    current_user: User = Depends(require_roles(["admin", "vp", "bursar"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db, school_id)
    q = db.query(User).filter(User.school_id == sid, User.is_deleted.is_(False))
    if (current_user.role or "").lower() != "super_admin":
        q = q.filter(User.role != "super_admin")
    rows = q.order_by(User.id.asc()).all()
    return [
        {
            "id": u.id,
            "school_id": u.school_id,
            "full_name": u.full_name,
            "email": u.email,
            "phone": u.phone,
            "staff_or_admission_code": u.staff_or_admission_code,
            "role": u.role,
            "custom_pin_code": u.custom_pin_code if current_user.role in ("admin", "super_admin") else None,
            "is_active": u.is_active,
        }
        for u in rows
    ]


@app.post("/api/staff", status_code=status.HTTP_201_CREATED)
def create_staff(
    payload: StaffCreateRequest,
    current_user: User = Depends(require_roles(["admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db, payload.school_id)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    if (payload.role or "").lower() == "super_admin" and (current_user.role or "").lower() != "super_admin":
        raise HTTPException(status_code=403, detail="Only Super Admin can create Super Admin accounts.")
    pin = payload.custom_pin_code.strip()

    user = User(
        school_id=sid,
        full_name=payload.full_name.strip(),
        email=payload.email.strip() if payload.email else None,
        phone=payload.phone.strip() if payload.phone else None,
        staff_or_admission_code=(
            payload.staff_or_admission_code.strip()
            if payload.staff_or_admission_code
            else f"{payload.role[:3].upper()}-{secrets.token_hex(2).upper()}"
        ),
        role=payload.role,
        custom_pin_code=pin,
        password_hash=hash_secret(pin),
        is_active=payload.is_active,
        is_deleted=False,
    )
    db.add(user)
    log_audit(db, sid, current_user, "CREATE_STAFF", "User", None, f"Added {user.role}: {user.full_name}")
    db.commit()
    db.refresh(user)
    return {
        "id": user.id,
        "full_name": user.full_name,
        "role": user.role,
        "custom_pin_code": user.custom_pin_code,
        "is_active": user.is_active,
    }


@app.put("/api/staff/{staff_id}")
def update_staff(
    staff_id: int,
    payload: StaffUpdateRequest,
    current_user: User = Depends(require_roles(["admin"])),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == staff_id, User.is_deleted.is_(False)).first()
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    if current_user.role != "super_admin" and user.school_id != current_user.school_id:
        raise HTTPException(status_code=403, detail="Cross-school access denied.")
    if (user.role or "").lower() == "super_admin" and (current_user.role or "").lower() != "super_admin":
        raise HTTPException(status_code=403, detail="Only Super Admin can modify Super Admin accounts.")

    updates = payload.model_dump(exclude_unset=True)
    if "custom_pin_code" in updates and updates["custom_pin_code"]:
        pin = updates["custom_pin_code"].strip()
        user.custom_pin_code = pin
        user.password_hash = hash_secret(pin)
        updates.pop("custom_pin_code")

    for k, v in updates.items():
        setattr(user, k, v)

    log_audit(db, user.school_id, current_user, "UPDATE_STAFF", "User", user.id, f"Updated {user.full_name}")
    db.commit()
    return {"id": user.id, "full_name": user.full_name, "role": user.role, "is_active": user.is_active}


@app.delete("/api/staff/{staff_id}")
def delete_staff(
    staff_id: int,
    current_user: User = Depends(require_roles(["admin"])),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == staff_id, User.is_deleted.is_(False)).first()
    if not user:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    if current_user.role != "super_admin" and user.school_id != current_user.school_id:
        raise HTTPException(status_code=403, detail="Cross-school access denied.")
    if (user.role or "").lower() == "super_admin" and (current_user.role or "").lower() != "super_admin":
        raise HTTPException(status_code=403, detail="Only Super Admin can delete Super Admin accounts.")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own active admin account.")

    user.is_deleted = True
    user.is_active = False
    user.deleted_at = datetime.utcnow()
    log_audit(db, user.school_id, current_user, "DELETE_STAFF", "User", user.id, f"Deleted {user.full_name}")
    db.commit()
    return {"deleted": True, "id": user.id}


# --- Classes & Subjects ---
@app.get("/api/classes")
def list_classes(
    school_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db, school_id)
    rows = db.query(SchoolClass).filter(SchoolClass.school_id == sid).order_by(SchoolClass.id.asc()).all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "section": c.section,
            "form_teacher_id": c.form_teacher_id,
            "capacity": c.capacity,
            "is_active": c.is_active,
        }
        for c in rows
    ]


@app.post("/api/classes", status_code=status.HTTP_201_CREATED)
def create_class(
    payload: ClassCreateRequest,
    current_user: User = Depends(require_roles(["admin", "vp"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    cls = SchoolClass(
        school_id=sid,
        name=payload.name.strip(),
        section=payload.section.strip(),
        form_teacher_id=payload.form_teacher_id,
        capacity=payload.capacity,
    )
    db.add(cls)
    db.commit()
    db.refresh(cls)
    return {"id": cls.id, "name": cls.name, "section": cls.section}


@app.get("/api/subjects")
def list_subjects(
    school_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db, school_id)
    rows = db.query(Subject).filter(Subject.school_id == sid).order_by(Subject.id.asc()).all()
    return [
        {
            "id": s.id,
            "class_id": s.class_id,
            "name": s.name,
            "code": s.code,
            "teacher_id": s.teacher_id,
            "max_score": s.max_score,
        }
        for s in rows
    ]


@app.post("/api/subjects", status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreateRequest,
    current_user: User = Depends(require_roles(["admin", "vp"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    subj = Subject(
        school_id=sid,
        class_id=payload.class_id,
        name=payload.name.strip(),
        code=payload.code.strip() if payload.code else None,
        teacher_id=payload.teacher_id,
        max_score=payload.max_score,
    )
    db.add(subj)
    db.commit()
    db.refresh(subj)
    return {"id": subj.id, "name": subj.name, "class_id": subj.class_id}


# --- Students, Lifecycle & Passports ---
@app.get("/api/students")
def list_students(
    class_id: Optional[int] = None,
    lifecycle_status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    q = db.query(Student).filter(Student.school_id == sid)
    if class_id:
        q = q.filter(Student.class_id == class_id)
    if lifecycle_status:
        q = q.filter(Student.lifecycle_status == lifecycle_status.upper())

    classes_map = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == sid).all()}
    students = q.order_by(Student.id.asc()).all()
    return [
        {
            "id": st.id,
            "admission_number": st.admission_number,
            "full_name": st.full_name,
            "class_id": st.class_id,
            "class_name": classes_map.get(st.class_id, "Unassigned"),
            "gender": st.gender,
            "date_of_birth": st.date_of_birth,
            "passport_data": st.passport_data,
            "parent_name": st.parent_name,
            "parent_phone": st.parent_phone,
            "parent_whatsapp": st.parent_whatsapp,
            "parent_email": st.parent_email,
            "result_pin": st.result_pin,
            "result_pin_active": st.result_pin_active,
            "cbt_pin": st.cbt_pin,
            "cbt_pin_active": st.cbt_pin_active,
            "lifecycle_status": st.lifecycle_status,
            "status_reason": st.status_reason,
        }
        for st in students
    ]


@app.post("/api/students", status_code=status.HTTP_201_CREATED)
def enroll_student(
    payload: StudentCreateRequest,
    current_user: User = Depends(require_roles(["admin", "vp", "bursar"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    adm = payload.admission_number.strip()

    if db.query(Student).filter(Student.school_id == sid, Student.admission_number == adm).first():
        raise HTTPException(status_code=400, detail="Admission number already exists in this school.")

    st = Student(
        school_id=sid,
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
        result_pin=payload.result_pin or _make_pin(8),
        result_pin_active=payload.result_pin_active if payload.result_pin_active is not None else False,
        cbt_pin=payload.cbt_pin,
        cbt_pin_active=payload.cbt_pin_active if payload.cbt_pin_active is not None else False,
        lifecycle_status=payload.lifecycle_status.upper(),
    )
    db.add(st)
    db.flush()

    db.add(
        StudentLifecycleEvent(
            school_id=sid,
            student_id=st.id,
            event_type="ENROLLED",
            to_class_id=st.class_id,
            session_label=school.current_session,
            term_label=school.current_term,
            remarks="Student enrolled",
            actor_user_id=current_user.id,
        )
    )
    log_audit(db, sid, current_user, "ENROLL_STUDENT", "Student", st.id, f"Enrolled {st.full_name} ({st.admission_number})")
    db.commit()
    db.refresh(st)
    return {"id": st.id, "admission_number": st.admission_number, "full_name": st.full_name}


@app.post("/api/students/{student_id}/pins/generate")
def generate_student_pin(
    student_id: int,
    pin_type: str = "both",
    activate: bool = True,
    current_user: User = Depends(require_roles(["admin", "vp", "bursar"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    st = db.query(Student).filter(Student.id == student_id, Student.school_id == sid).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")

    kind = pin_type.strip().lower()
    if kind in ("result", "both"):
        st.result_pin = _make_pin(8)
        st.result_pin_active = activate
    if kind in ("cbt", "both"):
        st.cbt_pin = _make_pin(8)
        st.cbt_pin_active = activate

    log_audit(db, sid, current_user, "GENERATE_STUDENT_PIN", "Student", st.id, f"Generated {kind} PIN for {st.full_name}")
    db.commit()
    db.refresh(st)
    return {
        "id": st.id,
        "result_pin": st.result_pin,
        "result_pin_active": st.result_pin_active,
        "cbt_pin": st.cbt_pin,
        "cbt_pin_active": st.cbt_pin_active,
    }


@app.patch("/api/students/{student_id}/pins/status")
def set_student_pin_status(
    student_id: int,
    result_pin_active: Optional[bool] = None,
    cbt_pin_active: Optional[bool] = None,
    current_user: User = Depends(require_roles(["admin", "vp", "bursar"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    st = db.query(Student).filter(Student.id == student_id, Student.school_id == sid).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")

    if result_pin_active is not None:
        if result_pin_active and not st.result_pin:
            st.result_pin = _make_pin(8)
        st.result_pin_active = result_pin_active
    if cbt_pin_active is not None:
        if cbt_pin_active and not st.cbt_pin:
            st.cbt_pin = _make_pin(8)
        st.cbt_pin_active = cbt_pin_active

    log_audit(db, sid, current_user, "TOGGLE_STUDENT_PIN", "Student", st.id, f"Updated PIN status for {st.full_name}")
    db.commit()
    db.refresh(st)
    return {
        "id": st.id,
        "result_pin": st.result_pin,
        "result_pin_active": st.result_pin_active,
        "cbt_pin": st.cbt_pin,
        "cbt_pin_active": st.cbt_pin_active,
    }


@app.put("/api/students/{student_id}")
def update_student(
    student_id: int,
    payload: StudentUpdateRequest,
    current_user: User = Depends(require_roles(["admin", "vp", "bursar"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    st = db.query(Student).filter(Student.id == student_id, Student.school_id == sid).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")

    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(st, k, v)

    log_audit(db, sid, current_user, "UPDATE_STUDENT", "Student", st.id, f"Updated {st.full_name}")
    db.commit()
    return {"id": st.id, "full_name": st.full_name, "lifecycle_status": st.lifecycle_status}


@app.post("/api/students/{student_id}/lifecycle")
def update_student_lifecycle(
    student_id: int,
    payload: StudentLifecycleRequest,
    current_user: User = Depends(require_roles(["admin", "vp"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    st = db.query(Student).filter(Student.id == student_id, Student.school_id == sid).first()
    if not st:
        raise HTTPException(status_code=404, detail="Student not found.")

    prev_class = st.class_id
    new_status = payload.lifecycle_status.upper()
    st.lifecycle_status = new_status
    st.status_reason = payload.remarks
    st.status_changed_at = datetime.utcnow()
    if payload.to_class_id:
        st.class_id = payload.to_class_id

    event_map = {
        "ACTIVE": "ACTIVATED",
        "INACTIVE": "DEACTIVATED",
        "GRADUATED": "GRADUATED",
        "TRANSFERRED": "TRANSFERRED",
    }
    db.add(
        StudentLifecycleEvent(
            school_id=sid,
            student_id=st.id,
            event_type=event_map.get(new_status, new_status),
            from_class_id=prev_class,
            to_class_id=st.class_id,
            session_label=school.current_session,
            term_label=school.current_term,
            remarks=payload.remarks,
            actor_user_id=current_user.id,
        )
    )
    log_audit(db, sid, current_user, "STUDENT_LIFECYCLE", "Student", st.id, f"Status -> {new_status}")
    db.commit()
    return {"id": st.id, "full_name": st.full_name, "lifecycle_status": st.lifecycle_status, "class_id": st.class_id}


# --- Admin Gate Sign-In / Sign-Out ---
@app.get("/api/gate-logs")
def list_gate_logs(
    log_date: Optional[str] = None,
    current_user: User = Depends(require_roles(["admin", "vp", "bursar", "teacher"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    target_date = log_date or now_wat_date()
    logs = (
        db.query(StaffGateLog)
        .filter(StaffGateLog.school_id == sid, StaffGateLog.log_date == target_date)
        .order_by(StaffGateLog.id.desc())
        .all()
    )
    users_map = {u.id: u for u in db.query(User).filter(User.school_id == sid).all()}
    return [
        {
            "id": l.id,
            "staff_user_id": l.staff_user_id,
            "staff_name": users_map[l.staff_user_id].full_name if l.staff_user_id in users_map else "Staff",
            "staff_role": users_map[l.staff_user_id].role if l.staff_user_id in users_map else "",
            "log_date": l.log_date,
            "session_label": l.session_label,
            "term_label": l.term_label,
            "sign_in_time": l.sign_in_time,
            "sign_out_time": l.sign_out_time,
            "status": l.status,
            "notes": l.notes,
        }
        for l in logs
    ]


@app.post("/api/gate-logs/action")
def admin_gate_sign_in_or_out(
    payload: GateActionRequest,
    current_user: User = Depends(require_roles(["admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    staff = db.query(User).filter(User.id == payload.staff_user_id, User.school_id == sid, User.is_deleted.is_(False)).first()
    if not staff or not staff.is_active:
        raise HTTPException(status_code=404, detail="Active staff account not found.")

    date_str = payload.log_date or now_wat_date()
    time_str = now_wat_time()
    sess = payload.session_label or school.current_session
    term = payload.term_label or school.current_term

    existing = (
        db.query(StaffGateLog)
        .filter(
            StaffGateLog.school_id == sid,
            StaffGateLog.staff_user_id == staff.id,
            StaffGateLog.log_date == date_str,
        )
        .order_by(StaffGateLog.id.desc())
        .first()
    )

    if payload.action == "SIGN_IN":
        if existing and not existing.sign_out_time:
            raise HTTPException(status_code=400, detail="Staff member is already signed in for today.")
        log = StaffGateLog(
            school_id=sid,
            staff_user_id=staff.id,
            recorded_by_admin_id=current_user.id,
            log_date=date_str,
            session_label=sess,
            term_label=term,
            sign_in_time=time_str,
            status="SIGNED_IN",
            notes=payload.notes,
        )
        db.add(log)
        db.flush()
        log_audit(db, sid, current_user, "GATE_SIGN_IN", "StaffGateLog", log.id, f"{staff.full_name} signed in at {time_str}")
        db.commit()
        return {"id": log.id, "status": log.status, "sign_in_time": log.sign_in_time, "log_date": log.log_date}

    if not existing:
        raise HTTPException(status_code=400, detail="No active sign-in found for this staff member today.")
    existing.sign_out_time = time_str
    existing.status = "SIGNED_OUT"
    if payload.notes:
        existing.notes = payload.notes
    log_audit(db, sid, current_user, "GATE_SIGN_OUT", "StaffGateLog", existing.id, f"{staff.full_name} signed out at {time_str}")
    db.commit()
    return {"id": existing.id, "status": existing.status, "sign_out_time": existing.sign_out_time, "log_date": existing.log_date}


# --- Classroom Entry / Exit Tracking ---
@app.get("/api/classroom-logs")
def list_classroom_logs(
    teacher_id: Optional[int] = None,
    log_date: Optional[str] = None,
    time_from: Optional[str] = None,
    time_to: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    q = db.query(ClassSessionLog).filter(ClassSessionLog.school_id == sid)
    if current_user.role == "teacher":
        q = q.filter(ClassSessionLog.teacher_id == current_user.id)
    elif teacher_id:
        q = q.filter(ClassSessionLog.teacher_id == teacher_id)
    if log_date:
        q = q.filter(ClassSessionLog.log_date == log_date)
    if time_from:
        q = q.filter(ClassSessionLog.entered_at_time >= time_from)
    if time_to:
        q = q.filter(ClassSessionLog.entered_at_time <= time_to)

    users_map = {u.id: u.full_name for u in db.query(User).filter(User.school_id == sid).all()}
    classes_map = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == sid).all()}
    subjects_map = {s.id: s.name for s in db.query(Subject).filter(Subject.school_id == sid).all()}

    rows = q.order_by(ClassSessionLog.log_date.desc(), ClassSessionLog.id.desc()).all()
    return [
        {
            "id": r.id,
            "teacher_id": r.teacher_id,
            "teacher_name": users_map.get(r.teacher_id, "Teacher"),
            "class_id": r.class_id,
            "class_name": classes_map.get(r.class_id, "Class"),
            "subject_id": r.subject_id,
            "subject_name": subjects_map.get(r.subject_id, "General"),
            "log_date": r.log_date,
            "session_label": r.session_label,
            "term_label": r.term_label,
            "entered_at_time": r.entered_at_time,
            "exited_at_time": r.exited_at_time,
            "topic_taught": r.topic_taught,
            "punctuality_status": r.punctuality_status,
            "is_open": r.is_open,
        }
        for r in rows
    ]


@app.post("/api/classroom-logs/enter", status_code=status.HTTP_201_CREATED)
def enter_classroom(
    payload: ClassEntryRequest,
    current_user: User = Depends(require_roles(["teacher", "admin", "vp"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    date_str = payload.log_date or now_wat_date()
    time_str = now_wat_time()

    effective_teacher_id = payload.teacher_id if (current_user.role in ("admin", "vp") and payload.teacher_id) else current_user.id

    if current_user.role == "teacher":
        gate = (
            db.query(StaffGateLog)
            .filter(
                StaffGateLog.school_id == sid,
                StaffGateLog.staff_user_id == effective_teacher_id,
                StaffGateLog.log_date == date_str,
            )
            .first()
        )
        if not gate or not gate.sign_in_time:
            raise HTTPException(
                status_code=403,
                detail="Admin gate sign-in required for today before entering a classroom.",
            )

    log = ClassSessionLog(
        school_id=sid,
        teacher_id=effective_teacher_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        timetable_slot_id=payload.timetable_slot_id,
        logged_by_user_id=current_user.id,
        log_date=date_str,
        session_label=payload.session_label or school.current_session,
        term_label=payload.term_label or school.current_term,
        entered_at_time=time_str,
        topic_taught=payload.topic_taught,
        punctuality_status="ADMIN_LOGGED" if current_user.role != "teacher" else "ON_TIME",
        is_open=True,
    )
    db.add(log)
    db.flush()
    log_audit(db, sid, current_user, "CLASS_ENTER", "ClassSessionLog", log.id, f"Entered class {payload.class_id} at {time_str}")
    db.commit()
    return {"id": log.id, "log_date": log.log_date, "entered_at_time": log.entered_at_time, "is_open": log.is_open}


@app.post("/api/classroom-logs/exit")
def exit_classroom(
    payload: ClassExitRequest,
    current_user: User = Depends(require_roles(["teacher", "admin", "vp"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    log = db.query(ClassSessionLog).filter(ClassSessionLog.id == payload.session_log_id, ClassSessionLog.school_id == sid).first()
    if not log:
        raise HTTPException(status_code=404, detail="Classroom session log not found.")
    if current_user.role == "teacher" and log.teacher_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only sign out of your own classroom session.")

    exit_time = now_wat_time()
    log.exited_at_time = exit_time
    log.is_open = False
    if payload.topic_taught:
        log.topic_taught = payload.topic_taught

    log_audit(db, sid, current_user, "CLASS_EXIT", "ClassSessionLog", log.id, f"Exited class at {exit_time}")
    db.commit()
    return {"id": log.id, "exited_at_time": log.exited_at_time, "is_open": log.is_open}


# --- Timetable, Scheme of Work & Lesson Notes ---
@app.get("/api/timetable")
def list_timetable(
    class_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    q = db.query(TimetableSlot).filter(TimetableSlot.school_id == sid)
    if class_id:
        q = q.filter(TimetableSlot.class_id == class_id)
    rows = q.order_by(TimetableSlot.id.asc()).all()
    return [
        {
            "id": r.id,
            "class_id": r.class_id,
            "subject_id": r.subject_id,
            "teacher_id": r.teacher_id,
            "day_of_week": r.day_of_week,
            "period_number": r.period_number,
            "period_label": r.period_label,
            "start_time": r.start_time,
            "end_time": r.end_time,
            "session_label": r.session_label,
            "term_label": r.term_label,
        }
        for r in rows
    ]


@app.post("/api/timetable", status_code=status.HTTP_201_CREATED)
def create_timetable_slot(
    payload: TimetableSlotCreateRequest,
    current_user: User = Depends(require_roles(["admin", "vp"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    slot = TimetableSlot(
        school_id=sid,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        teacher_id=payload.teacher_id,
        day_of_week=payload.day_of_week,
        period_number=payload.period_number,
        period_label=payload.period_label or f"Period {payload.period_number}",
        start_time=payload.start_time,
        end_time=payload.end_time,
        session_label=payload.session_label or school.current_session,
        term_label=payload.term_label or school.current_term,
    )
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return {"id": slot.id, "day_of_week": slot.day_of_week, "period_number": slot.period_number}


@app.get("/api/scheme-of-work")
def list_scheme(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    rows = db.query(SchemeOfWorkItem).filter(SchemeOfWorkItem.school_id == sid).order_by(SchemeOfWorkItem.week_number.asc()).all()
    return [
        {
            "id": r.id,
            "class_id": r.class_id,
            "subject_id": r.subject_id,
            "teacher_id": r.teacher_id,
            "week_number": r.week_number,
            "topic": r.topic,
            "subtopics": r.subtopics,
            "status": r.status,
            "session_label": r.session_label,
            "term_label": r.term_label,
        }
        for r in rows
    ]


@app.post("/api/scheme-of-work", status_code=status.HTTP_201_CREATED)
def create_scheme_item(
    payload: SchemeItemCreateRequest,
    current_user: User = Depends(require_roles(["teacher", "vp", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    item = SchemeOfWorkItem(
        school_id=sid,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        teacher_id=payload.teacher_id or current_user.id,
        session_label=payload.session_label or school.current_session,
        term_label=payload.term_label or school.current_term,
        week_number=payload.week_number,
        topic=payload.topic,
        subtopics=payload.subtopics,
        status=payload.status,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "topic": item.topic, "status": item.status}


@app.get("/api/lesson-notes")
def list_lesson_notes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    rows = db.query(LessonNote).filter(LessonNote.school_id == sid).order_by(LessonNote.id.desc()).all()
    return [
        {
            "id": r.id,
            "class_id": r.class_id,
            "subject_id": r.subject_id,
            "teacher_id": r.teacher_id,
            "week_number": r.week_number,
            "title": r.title,
            "content": r.content,
            "vp_status": r.vp_status,
            "vp_remark": r.vp_remark,
        }
        for r in rows
    ]


@app.post("/api/lesson-notes", status_code=status.HTTP_201_CREATED)
def submit_lesson_note(
    payload: LessonNoteCreateRequest,
    current_user: User = Depends(require_roles(["teacher", "vp", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    note = LessonNote(
        school_id=sid,
        scheme_item_id=payload.scheme_item_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        teacher_id=current_user.id,
        session_label=payload.session_label or school.current_session,
        term_label=payload.term_label or school.current_term,
        week_number=payload.week_number,
        title=payload.title,
        content=payload.content,
        vp_status="SUBMITTED",
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return {"id": note.id, "title": note.title, "vp_status": note.vp_status}


@app.post("/api/lesson-notes/{note_id}/review")
def vp_review_lesson_note(
    note_id: int,
    payload: LessonNoteReviewRequest,
    current_user: User = Depends(require_roles(["vp", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    note = db.query(LessonNote).filter(LessonNote.id == note_id, LessonNote.school_id == sid).first()
    if not note:
        raise HTTPException(status_code=404, detail="Lesson note not found.")
    note.vp_status = payload.vp_status
    note.vp_remark = payload.vp_remark
    note.reviewed_by_vp_id = current_user.id
    note.reviewed_at = datetime.utcnow()
    db.commit()
    return {"id": note.id, "vp_status": note.vp_status, "vp_remark": note.vp_remark}


# --- CBT ---
@app.get("/api/cbt/tests")
def list_cbt_tests(
    class_id: Optional[int] = None,
    student_view: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    q = db.query(CbtTest).filter(CbtTest.school_id == sid)
    if class_id:
        q = q.filter(CbtTest.class_id == class_id)
    if student_view:
        q = q.filter(CbtTest.is_active.is_(True), CbtTest.is_locked.is_(False))

    tests = q.order_by(CbtTest.id.desc()).all()
    result = []
    for t in tests:
        q_items = db.query(CbtQuestion).filter(CbtQuestion.cbt_test_id == t.id).order_by(CbtQuestion.question_order.asc()).all()
        result.append(
            {
                "id": t.id,
                "class_id": t.class_id,
                "subject_id": t.subject_id,
                "created_by_teacher_id": t.created_by_teacher_id,
                "title": t.title,
                "exam_type": t.exam_type,
                "session_label": t.session_label,
                "term_label": t.term_label,
                "duration_minutes": t.duration_minutes,
                "total_marks": float(t.total_marks),
                "sync_target": t.sync_target,
                "is_active": t.is_active,
                "is_locked": t.is_locked,
                "show_result_immediately": t.show_result_immediately,
                "question_count": len(q_items),
                "questions": [
                    {
                        "id": q.id,
                        "question_order": q.question_order,
                        "question_text": q.question_text,
                        "option_a": q.option_a,
                        "option_b": q.option_b,
                        "option_c": q.option_c,
                        "option_d": q.option_d,
                        "correct_option": None if student_view else q.correct_option,
                        "marks": float(q.marks),
                    }
                    for q in q_items
                ],
            }
        )
    return result


@app.post("/api/cbt/tests", status_code=status.HTTP_201_CREATED)
def create_cbt_test(
    payload: CbtTestCreateRequest,
    current_user: User = Depends(require_roles(["teacher", "vp", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    test = CbtTest(
        school_id=sid,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        created_by_teacher_id=current_user.id,
        title=payload.title.strip(),
        exam_type=payload.exam_type,
        session_label=payload.session_label or school.current_session,
        term_label=payload.term_label or school.current_term,
        duration_minutes=payload.duration_minutes,
        sync_target=payload.sync_target,
        show_result_immediately=payload.show_result_immediately,
        is_active=False,
        is_locked=True,
    )
    db.add(test)
    db.flush()
    log_audit(db, sid, current_user, "CREATE_CBT_TEST", "CbtTest", test.id, f"Created CBT '{test.title}'")
    db.commit()
    db.refresh(test)
    return {"id": test.id, "title": test.title, "is_active": test.is_active, "is_locked": test.is_locked}


@app.post("/api/cbt/tests/{test_id}/questions", status_code=status.HTTP_201_CREATED)
def add_cbt_question(
    test_id: int,
    payload: CbtQuestionCreateRequest,
    current_user: User = Depends(require_roles(["teacher", "vp", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    test = db.query(CbtTest).filter(CbtTest.id == test_id, CbtTest.school_id == sid).first()
    if not test:
        raise HTTPException(status_code=404, detail="CBT test not found.")

    q = CbtQuestion(
        cbt_test_id=test.id,
        question_order=payload.question_order,
        question_text=payload.question_text.strip(),
        option_a=payload.option_a.strip(),
        option_b=payload.option_b.strip(),
        option_c=payload.option_c.strip(),
        option_d=payload.option_d.strip(),
        correct_option=payload.correct_option.upper(),
        marks=payload.marks,
    )
    db.add(q)
    db.flush()

    all_qs = db.query(CbtQuestion).filter(CbtQuestion.cbt_test_id == test.id).all()
    test.total_marks = sum((Decimal(item.marks) for item in all_qs), Decimal("0.00"))
    db.commit()
    db.refresh(q)
    return {"id": q.id, "total_marks": float(test.total_marks)}


@app.post("/cbt/verify-pin")
@app.post("/api/cbt/verify-pin")
def verify_cbt_pin(payload: CbtPinVerifyRequest, db: Session = Depends(get_db)):
    admission_no = payload.admission_number.strip()
    pin_value = payload.cbt_pin.strip()

    target_sid = payload.school_id
    school: Optional[School] = None
    if payload.school_code and payload.school_code.strip():
        school = (
            db.query(School)
            .filter(School.school_code == payload.school_code.strip().upper())
            .first()
        )
        if not school:
            raise HTTPException(status_code=404, detail="School not found.")
        target_sid = school.id
    elif target_sid:
        school = resolve_school_or_404(db, target_sid)

    if not target_sid or not school:
        raise HTTPException(status_code=400, detail="school_code or school_id is required.")

    ensure_active_subscription(school)

    student = (
        db.query(Student)
        .filter(
            Student.school_id == target_sid,
            Student.admission_number.ilike(admission_no),
        )
        .first()
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student not found for this school.")

    if student.lifecycle_status != "ACTIVE":
        raise HTTPException(status_code=403, detail="Student account is not active.")

    if not student.cbt_pin_active or not student.cbt_pin or student.cbt_pin.strip() != pin_value:
        raise HTTPException(status_code=401, detail="Invalid or inactive CBT PIN.")

    tests_query = db.query(CbtTest).filter(
        CbtTest.school_id == student.school_id,
        CbtTest.class_id == student.class_id,
        CbtTest.is_active.is_(True),
        CbtTest.is_locked.is_(False),
    )
    if payload.test_id is not None:
        tests_query = tests_query.filter(CbtTest.id == payload.test_id)

    available_tests = tests_query.order_by(CbtTest.id.asc()).all()
    if not available_tests:
        raise HTTPException(
            status_code=404,
            detail="No active, unlocked CBT test is available for your class.",
        )

    selected_test = available_tests[0]

    attempt = (
        db.query(CbtAttempt)
        .filter(
            CbtAttempt.cbt_test_id == selected_test.id,
            CbtAttempt.student_id == student.id,
        )
        .first()
    )
    if attempt and attempt.status in ("SUBMITTED", "AUTO_SUBMITTED"):
        raise HTTPException(
            status_code=409,
            detail="You have already completed this CBT test.",
        )

    if not attempt:
        attempt = CbtAttempt(
            school_id=selected_test.school_id,
            cbt_test_id=selected_test.id,
            student_id=student.id,
            total_marks=selected_test.total_marks,
            status="IN_PROGRESS",
            started_at=datetime.utcnow(),
        )
        db.add(attempt)
        db.commit()
        db.refresh(attempt)

    questions = (
        db.query(CbtQuestion)
        .filter(CbtQuestion.cbt_test_id == selected_test.id)
        .order_by(CbtQuestion.question_order.asc(), CbtQuestion.id.asc())
        .all()
    )

    return {
        "verified": True,
        "attempt_id": attempt.id,
        "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
        "student": {
            "id": student.id,
            "school_id": student.school_id,
            "class_id": student.class_id,
            "admission_number": student.admission_number,
            "full_name": student.full_name,
        },
        "test": {
            "id": selected_test.id,
            "title": selected_test.title,
            "subject_id": selected_test.subject_id,
            "exam_type": selected_test.exam_type,
            "session_label": selected_test.session_label,
            "term_label": selected_test.term_label,
            "duration_minutes": selected_test.duration_minutes,
            "total_marks": float(selected_test.total_marks or 0),
            "show_result_immediately": selected_test.show_result_immediately,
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
                "marks": float(q.marks or 0),
            }
            for q in questions
        ],
    }


@app.post("/api/cbt/tests/{test_id}/admin-control")
def admin_control_cbt_test(
    test_id: int,
    payload: CbtAdminControlRequest,
    current_user: User = Depends(require_roles(["admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    test = db.query(CbtTest).filter(CbtTest.id == test_id, CbtTest.school_id == sid).first()
    if not test:
        raise HTTPException(status_code=404, detail="CBT test not found.")

    if payload.is_active is not None:
        test.is_active = payload.is_active
    if payload.is_locked is not None:
        test.is_locked = payload.is_locked

    log_audit(
        db,
        sid,
        current_user,
        "CBT_ADMIN_CONTROL",
        "CbtTest",
        test.id,
        f"is_active={test.is_active}, is_locked={test.is_locked}",
    )
    db.commit()
    return {"id": test.id, "is_active": test.is_active, "is_locked": test.is_locked}


@app.post("/api/cbt/tests/{test_id}/submit")
def submit_cbt_attempt(
    test_id: int,
    payload: CbtSubmitRequest,
    db: Session = Depends(get_db),
):
    test = db.query(CbtTest).filter(CbtTest.id == test_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="CBT test not found.")
    if not test.is_active or test.is_locked:
        raise HTTPException(status_code=403, detail="This CBT test is currently locked or inactive.")

    school = resolve_school_or_404(db, test.school_id)
    ensure_active_subscription(school)

    student = (
        db.query(Student)
        .filter(Student.id == payload.student_id, Student.school_id == test.school_id, Student.lifecycle_status == "ACTIVE")
        .first()
    )
    if not student:
        raise HTTPException(status_code=403, detail="Active student account required.")
    if not student.cbt_pin_active:
        raise HTTPException(status_code=403, detail="Student CBT PIN is inactive.")
    if student.class_id != test.class_id:
        raise HTTPException(status_code=403, detail="This CBT test is not assigned to your class.")

    questions = db.query(CbtQuestion).filter(CbtQuestion.cbt_test_id == test.id).all()
    answers_by_q = {item.question_id: (item.selected_option or "").upper() for item in payload.answers}

    total_marks = sum((Decimal(q.marks) for q in questions), Decimal("0.00"))
    earned = Decimal("0.00")

    attempt = (
        db.query(CbtAttempt)
        .filter(CbtAttempt.cbt_test_id == test.id, CbtAttempt.student_id == student.id)
        .first()
    )
    if attempt and attempt.status in ("SUBMITTED", "AUTO_SUBMITTED"):
        raise HTTPException(status_code=400, detail="You have already submitted this CBT test.")

    if not attempt:
        attempt = CbtAttempt(
            school_id=test.school_id,
            cbt_test_id=test.id,
            student_id=student.id,
            total_marks=total_marks,
        )
        db.add(attempt)
        db.flush()

    db.query(CbtAnswer).filter(CbtAnswer.attempt_id == attempt.id).delete()

    for q in questions:
        chosen = answers_by_q.get(q.id, "")
        is_right = chosen == (q.correct_option or "").upper()
        awarded = Decimal(q.marks) if is_right else Decimal("0.00")
        earned += awarded
        db.add(
            CbtAnswer(
                attempt_id=attempt.id,
                question_id=q.id,
                selected_option=chosen or None,
                is_correct=is_right,
                marks_awarded=awarded,
            )
        )

    attempt.score_obtained = earned
    attempt.total_marks = total_marks
    attempt.percentage = (earned / total_marks * Decimal("100")) if total_marks > 0 else Decimal("0.00")
    attempt.status = "SUBMITTED"
    attempt.submitted_at = datetime.utcnow()

    if test.sync_target in ("CA1", "CA2", "EXAM"):
        sc = (
            db.query(StudentScore)
            .filter(
                StudentScore.school_id == test.school_id,
                StudentScore.student_id == student.id,
                StudentScore.subject_id == test.subject_id,
                StudentScore.session_label == test.session_label,
                StudentScore.term_label == test.term_label,
            )
            .first()
        )
        if not sc:
            sc = StudentScore(
                school_id=test.school_id,
                student_id=student.id,
                class_id=test.class_id,
                subject_id=test.subject_id,
                session_label=test.session_label,
                term_label=test.term_label,
            )
            db.add(sc)
            db.flush()

        if not sc.is_locked:
            if test.sync_target == "CA1":
                sc.ca1_score = earned
            elif test.sync_target == "CA2":
                sc.ca2_score = earned
            elif test.sync_target == "EXAM":
                sc.exam_score = earned
            sc.total_score = Decimal(sc.ca1_score or 0) + Decimal(sc.ca2_score or 0) + Decimal(sc.exam_score or 0)
            sc.grade, sc.remark = compute_grade_and_remark(sc.total_score)

    db.commit()
    return {
        "attempt_id": attempt.id,
        "score_obtained": float(attempt.score_obtained),
        "total_marks": float(attempt.total_marks),
        "percentage": float(attempt.percentage),
        "show_result_immediately": test.show_result_immediately,
    }


# --- Scores, Domains & Discipline ---
@app.get("/api/scores")
def list_scores(
    class_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    q = db.query(StudentScore).filter(StudentScore.school_id == sid)
    if class_id:
        q = q.filter(StudentScore.class_id == class_id)
    if subject_id:
        q = q.filter(StudentScore.subject_id == subject_id)
    rows = q.order_by(StudentScore.id.asc()).all()
    return [
        {
            "id": r.id,
            "student_id": r.student_id,
            "class_id": r.class_id,
            "subject_id": r.subject_id,
            "session_label": r.session_label,
            "term_label": r.term_label,
            "ca1_score": float(r.ca1_score),
            "ca2_score": float(r.ca2_score),
            "exam_score": float(r.exam_score),
            "total_score": float(r.total_score),
            "grade": r.grade,
            "remark": r.remark,
            "is_locked": r.is_locked,
        }
        for r in rows
    ]


@app.post("/api/scores")
def upsert_score(
    payload: ScoreUpsertRequest,
    current_user: User = Depends(require_roles(["teacher", "vp", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    sess = payload.session_label or school.current_session
    term = payload.term_label or school.current_term

    sc = (
        db.query(StudentScore)
        .filter(
            StudentScore.school_id == sid,
            StudentScore.student_id == payload.student_id,
            StudentScore.subject_id == payload.subject_id,
            StudentScore.session_label == sess,
            StudentScore.term_label == term,
        )
        .first()
    )
    if sc and sc.is_locked and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="This score sheet is locked by Admin.")

    total = Decimal(payload.ca1_score) + Decimal(payload.ca2_score) + Decimal(payload.exam_score)
    grade, auto_remark = compute_grade_and_remark(total)

    if not sc:
        sc = StudentScore(
            school_id=sid,
            student_id=payload.student_id,
            class_id=payload.class_id,
            subject_id=payload.subject_id,
            session_label=sess,
            term_label=term,
        )
        db.add(sc)

    sc.ca1_score = payload.ca1_score
    sc.ca2_score = payload.ca2_score
    sc.exam_score = payload.exam_score
    sc.total_score = total
    sc.grade = grade
    sc.remark = payload.remark or auto_remark
    sc.updated_by_user_id = current_user.id

    db.commit()
    db.refresh(sc)
    return {
        "id": sc.id,
        "student_id": sc.student_id,
        "total_score": float(sc.total_score),
        "grade": sc.grade,
        "remark": sc.remark,
        "is_locked": sc.is_locked,
    }


@app.post("/api/scores/lock")
def lock_or_unlock_scores(
    payload: ScoreLockRequest,
    current_user: User = Depends(require_roles(["admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    q = db.query(StudentScore).filter(
        StudentScore.school_id == sid,
        StudentScore.class_id == payload.class_id,
        StudentScore.session_label == (payload.session_label or school.current_session),
        StudentScore.term_label == (payload.term_label or school.current_term),
    )
    if payload.subject_id:
        q = q.filter(StudentScore.subject_id == payload.subject_id)

    count = q.update({"is_locked": payload.is_locked}, synchronize_session=False)
    log_audit(db, sid, current_user, "SCORE_SHEET_LOCK", "StudentScore", payload.class_id, f"is_locked={payload.is_locked}, count={count}")
    db.commit()
    return {"updated_rows": count, "is_locked": payload.is_locked}


@app.post("/api/domains")
def upsert_domains(
    payload: DomainRatingUpsertRequest,
    current_user: User = Depends(require_roles(["teacher", "vp", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    sess = payload.session_label or school.current_session
    term = payload.term_label or school.current_term

    dom = (
        db.query(StudentDomainRating)
        .filter(
            StudentDomainRating.school_id == sid,
            StudentDomainRating.student_id == payload.student_id,
            StudentDomainRating.session_label == sess,
            StudentDomainRating.term_label == term,
        )
        .first()
    )
    if not dom:
        dom = StudentDomainRating(
            school_id=sid,
            student_id=payload.student_id,
            session_label=sess,
            term_label=term,
        )
        db.add(dom)

    for field in (
        "punctuality",
        "attendance_rating",
        "self_control",
        "neatness",
        "responsibility",
        "diligence",
        "attentiveness",
        "legibility",
        "accuracy",
        "sports_and_games",
        "teacher_remark",
        "vp_remark",
        "principal_remark",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(dom, field, val)

    db.commit()
    db.refresh(dom)
    return {"id": dom.id, "student_id": dom.student_id}


@app.get("/api/discipline")
def list_discipline_logs(
    current_user: User = Depends(require_roles(["admin", "vp", "teacher"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    rows = db.query(StudentDisciplineLog).filter(StudentDisciplineLog.school_id == sid).order_by(StudentDisciplineLog.id.desc()).all()
    return [
        {
            "id": r.id,
            "student_id": r.student_id,
            "incident_date": r.incident_date,
            "category": r.category,
            "severity": r.severity,
            "description": r.description,
            "action_taken": r.action_taken,
            "status": r.status,
            "session_label": r.session_label,
            "term_label": r.term_label,
        }
        for r in rows
    ]


@app.post("/api/discipline", status_code=status.HTTP_201_CREATED)
def create_discipline_log(
    payload: DisciplineLogCreateRequest,
    current_user: User = Depends(require_roles(["vp", "admin", "teacher"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    row = StudentDisciplineLog(
        school_id=sid,
        student_id=payload.student_id,
        reported_by_user_id=current_user.id,
        vp_reviewed_by_id=current_user.id if current_user.role == "vp" else None,
        session_label=payload.session_label or school.current_session,
        term_label=payload.term_label or school.current_term,
        incident_date=payload.incident_date or now_wat_date(),
        category=payload.category,
        severity=payload.severity,
        description=payload.description,
        action_taken=payload.action_taken,
        status=payload.status,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "category": row.category, "status": row.status}


# --- Bursar Section ---
@app.get("/api/bursar/overview")
def bursar_overview(
    current_user: User = Depends(require_roles(["bursar", "admin", "vp"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    structures = db.query(FeeStructure).filter(FeeStructure.school_id == sid).order_by(FeeStructure.id.desc()).all()
    accounts = db.query(StudentFeeAccount).filter(StudentFeeAccount.school_id == sid).order_by(StudentFeeAccount.id.desc()).all()
    payments = db.query(FeePayment).filter(FeePayment.school_id == sid).order_by(FeePayment.id.desc()).all()
    reminders = db.query(FeeReminder).filter(FeeReminder.school_id == sid).order_by(FeeReminder.id.desc()).all()

    students_map = {st.id: st for st in db.query(Student).filter(Student.school_id == sid).all()}
    classes_map = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == sid).all()}

    total_billed = sum((Decimal(a.total_payable or 0) for a in accounts), Decimal("0.00"))
    total_collected = sum((Decimal(p.amount_paid or 0) for p in payments), Decimal("0.00"))
    total_outstanding = sum((Decimal(a.balance_due or 0) for a in accounts if Decimal(a.balance_due or 0) > 0), Decimal("0.00"))

    return {
        "summary": {
            "total_billed": float(total_billed),
            "total_collected": float(total_collected),
            "total_outstanding": float(total_outstanding),
            "debtor_count": sum(1 for a in accounts if Decimal(a.balance_due or 0) > 0),
        },
        "fee_structures": [
            {
                "id": f.id,
                "class_id": f.class_id,
                "class_name": classes_map.get(f.class_id, "All Classes"),
                "session_label": f.session_label,
                "term_label": f.term_label,
                "tuition_fee": float(f.tuition_fee),
                "exam_fee": float(f.exam_fee),
                "sport_wear_fee": float(f.sport_wear_fee),
                "lesson_fee": float(f.lesson_fee),
                "pta_and_other_fee": float(f.pta_and_other_fee),
                "total_amount": float(f.total_amount),
            }
            for f in structures
        ],
        "accounts": [
            {
                "id": a.id,
                "student_id": a.student_id,
                "student_name": students_map[a.student_id].full_name if a.student_id in students_map else "Student",
                "admission_number": students_map[a.student_id].admission_number if a.student_id in students_map else "",
                "class_name": classes_map.get(students_map[a.student_id].class_id, "") if a.student_id in students_map else "",
                "parent_name": students_map[a.student_id].parent_name if a.student_id in students_map else "Parent",
                "parent_phone": students_map[a.student_id].parent_phone if a.student_id in students_map else "",
                "parent_whatsapp": students_map[a.student_id].parent_whatsapp if a.student_id in students_map else "",
                "session_label": a.session_label,
                "term_label": a.term_label,
                "balance_brought_forward": float(a.balance_brought_forward),
                "current_term_bill": float(a.current_term_bill),
                "discount_amount": float(a.discount_amount),
                "discount_reason": a.discount_reason,
                "total_payable": float(a.total_payable),
                "amount_paid": float(a.amount_paid),
                "balance_due": float(a.balance_due),
            }
            for a in accounts
        ],
        "payments": [
            {
                "id": p.id,
                "receipt_number": p.receipt_number,
                "student_id": p.student_id,
                "student_name": students_map[p.student_id].full_name if p.student_id in students_map else "Student",
                "admission_number": students_map[p.student_id].admission_number if p.student_id in students_map else "",
                "session_label": p.session_label,
                "term_label": p.term_label,
                "amount_paid": float(p.amount_paid),
                "payment_method": p.payment_method,
                "reference_code": p.reference_code,
                "notes": p.notes,
                "paid_at": p.paid_at.isoformat(),
            }
            for p in payments
        ],
        "reminders": [
            {
                "id": r.id,
                "student_id": r.student_id,
                "student_name": students_map[r.student_id].full_name if r.student_id in students_map else "Student",
                "channel": r.channel,
                "recipient_phone": r.recipient_phone,
                "balance_at_reminder": float(r.balance_at_reminder),
                "delivery_status": r.delivery_status,
                "sent_at": r.sent_at.isoformat(),
            }
            for r in reminders
        ],
        "school_templates": {
            "whatsapp": school.whatsapp_reminder_template,
            "sms": school.sms_reminder_template,
        },
    }


@app.post("/api/bursar/fee-structures", status_code=status.HTTP_201_CREATED)
def create_fee_structure(
    payload: FeeStructureCreateRequest,
    current_user: User = Depends(require_roles(["bursar", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    total = (
        Decimal(payload.tuition_fee)
        + Decimal(payload.exam_fee)
        + Decimal(payload.sport_wear_fee)
        + Decimal(payload.lesson_fee)
        + Decimal(payload.pta_and_other_fee)
    )
    fs = FeeStructure(
        school_id=sid,
        class_id=payload.class_id,
        session_label=payload.session_label or school.current_session,
        term_label=payload.term_label or school.current_term,
        tuition_fee=payload.tuition_fee,
        exam_fee=payload.exam_fee,
        sport_wear_fee=payload.sport_wear_fee,
        lesson_fee=payload.lesson_fee,
        pta_and_other_fee=payload.pta_and_other_fee,
        total_amount=total,
    )
    db.add(fs)
    db.commit()
    db.refresh(fs)
    return {"id": fs.id, "total_amount": float(fs.total_amount)}


@app.post("/api/bursar/accounts")
def upsert_student_fee_account(
    payload: StudentFeeAccountUpsertRequest,
    current_user: User = Depends(require_roles(["bursar", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    sess = payload.session_label or school.current_session
    term = payload.term_label or school.current_term

    acct = (
        db.query(StudentFeeAccount)
        .filter(
            StudentFeeAccount.school_id == sid,
            StudentFeeAccount.student_id == payload.student_id,
            StudentFeeAccount.session_label == sess,
            StudentFeeAccount.term_label == term,
        )
        .first()
    )
    if not acct:
        acct = StudentFeeAccount(
            school_id=sid,
            student_id=payload.student_id,
            session_label=sess,
            term_label=term,
            amount_paid=Decimal("0.00"),
        )
        db.add(acct)

    acct.balance_brought_forward = payload.balance_brought_forward
    acct.current_term_bill = payload.current_term_bill
    acct.discount_amount = payload.discount_amount
    acct.discount_reason = payload.discount_reason
    payable = max(
        Decimal("0.00"),
        Decimal(acct.balance_brought_forward) + Decimal(acct.current_term_bill) - Decimal(acct.discount_amount),
    )
    acct.total_payable = payable
    acct.balance_due = max(Decimal("0.00"), payable - Decimal(acct.amount_paid or 0))

    db.commit()
    db.refresh(acct)
    return {
        "id": acct.id,
        "total_payable": float(acct.total_payable),
        "amount_paid": float(acct.amount_paid),
        "balance_due": float(acct.balance_due),
    }


@app.post("/api/bursar/payments", status_code=status.HTTP_201_CREATED)
def record_fee_payment(
    payload: FeePaymentCreateRequest,
    current_user: User = Depends(require_roles(["bursar", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    sess = payload.session_label or school.current_session
    term = payload.term_label or school.current_term

    acct = (
        db.query(StudentFeeAccount)
        .filter(
            StudentFeeAccount.school_id == sid,
            StudentFeeAccount.student_id == payload.student_id,
            StudentFeeAccount.session_label == sess,
            StudentFeeAccount.term_label == term,
        )
        .first()
    )
    if not acct:
        acct = StudentFeeAccount(
            school_id=sid,
            student_id=payload.student_id,
            session_label=sess,
            term_label=term,
            total_payable=payload.amount_paid,
            amount_paid=Decimal("0.00"),
            balance_due=Decimal("0.00"),
        )
        db.add(acct)
        db.flush()

    acct.amount_paid = Decimal(acct.amount_paid or 0) + Decimal(payload.amount_paid)
    acct.balance_due = max(Decimal("0.00"), Decimal(acct.total_payable or 0) - Decimal(acct.amount_paid))

    receipt_no = f"RCP-{school.school_code}-{secrets.token_hex(3).upper()}"
    payment = FeePayment(
        school_id=sid,
        student_id=payload.student_id,
        fee_account_id=acct.id,
        receipt_number=receipt_no,
        session_label=sess,
        term_label=term,
        amount_paid=payload.amount_paid,
        payment_method=payload.payment_method,
        reference_code=payload.reference_code,
        notes=payload.notes,
        recorded_by_bursar_id=current_user.id,
    )
    db.add(payment)
    db.flush()
    log_audit(db, sid, current_user, "RECORD_PAYMENT", "FeePayment", payment.id, f"Receipt {receipt_no}: {payload.amount_paid}")
    db.commit()
    return {
        "id": payment.id,
        "receipt_number": receipt_no,
        "amount_paid": float(payment.amount_paid),
        "new_balance_due": float(acct.balance_due),
    }


@app.post("/api/bursar/reminders")
def log_and_build_fee_reminder(
    payload: FeeReminderDispatchRequest,
    current_user: User = Depends(require_roles(["bursar", "admin"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    student = db.query(Student).filter(Student.id == payload.student_id, Student.school_id == sid).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    cls = db.query(SchoolClass).filter(SchoolClass.id == student.class_id).first() if student.class_id else None
    acct = (
        db.query(StudentFeeAccount)
        .filter(
            StudentFeeAccount.school_id == sid,
            StudentFeeAccount.student_id == student.id,
            StudentFeeAccount.session_label == school.current_session,
            StudentFeeAccount.term_label == school.current_term,
        )
        .first()
    )
    bal = Decimal(acct.balance_due or 0) if acct else Decimal("0.00")
    bal_str = f"₦{bal:,.2f}"

    default_tpl = (
        school.whatsapp_reminder_template
        if payload.channel == "WHATSAPP"
        else school.sms_reminder_template
    ) or (
        "Dear {parent_name}, reminder from {school_name} for {student_name} ({class_name}) "
        "{term} {session} outstanding balance: {balance}."
    )

    msg = (payload.custom_message or default_tpl).format(
        parent_name=student.parent_name or "Parent/Guardian",
        school_name=school.name or DEFAULT_SCHOOL_NAME,
        student_name=student.full_name,
        class_name=cls.name if cls else "",
        term=school.current_term,
        session=school.current_session,
        balance=bal_str,
    )

    raw_phone = (student.parent_whatsapp if payload.channel == "WHATSAPP" else student.parent_phone) or student.parent_phone or ""
    digits = "".join(ch for ch in raw_phone if ch.isdigit())
    if digits.startswith("0") and len(digits) == 11:
        digits = "234" + digits[1:]

    wa_url = f"https://wa.me/{digits}?text={quote(msg)}" if digits else None
    sms_url = f"sms:+{digits}?body={quote(msg)}" if digits else None

    rem = FeeReminder(
        school_id=sid,
        student_id=student.id,
        channel=payload.channel,
        recipient_phone=digits or raw_phone,
        balance_at_reminder=bal,
        message_preview=msg,
        delivery_status="LAUNCHED",
        sent_by_user_id=current_user.id,
    )
    db.add(rem)
    db.commit()
    return {
        "reminder_id": rem.id,
        "channel": payload.channel,
        "recipient_phone": digits,
        "message": msg,
        "whatsapp_url": wa_url,
        "sms_url": sms_url,
    }


# --- Report Card Payload ---
@app.get("/api/report-card/{student_id}")
def get_report_card(
    student_id: int,
    session_label: Optional[str] = None,
    term_label: Optional[str] = None,
    db: Session = Depends(get_db),
):
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    school = resolve_school_or_404(db, student.school_id)
    sess = session_label or school.current_session
    term = term_label or school.current_term

    cls = db.query(SchoolClass).filter(SchoolClass.id == student.class_id).first() if student.class_id else None
    classmates = db.query(Student).filter(Student.school_id == school.id, Student.class_id == student.class_id).all() if student.class_id else [student]

    subjects_map = {s.id: s.name for s in db.query(Subject).filter(Subject.school_id == school.id).all()}
    scores = (
        db.query(StudentScore)
        .filter(
            StudentScore.school_id == school.id,
            StudentScore.student_id == student.id,
            StudentScore.session_label == sess,
            StudentScore.term_label == term,
        )
        .all()
    )

    subject_rows = [
        {
            "subject_name": subjects_map.get(sc.subject_id, "Subject"),
            "ca1": float(sc.ca1_score),
            "ca2": float(sc.ca2_score),
            "exam": float(sc.exam_score),
            "total": float(sc.total_score),
            "grade": sc.grade or "",
            "remark": sc.remark or "",
        }
        for sc in scores
    ]

    overall_total = sum((Decimal(r["total"]) for r in subject_rows), Decimal("0.00"))
    count_subj = len(subject_rows)
    average_val = (overall_total / Decimal(count_subj)) if count_subj > 0 else Decimal("0.00")

    att_records = (
        db.query(StudentAttendance)
        .filter(
            StudentAttendance.school_id == school.id,
            StudentAttendance.student_id == student.id,
            StudentAttendance.session_label == sess,
            StudentAttendance.term_label == term,
        )
        .all()
    )
    present_cnt = sum(1 for a in att_records if a.status == "PRESENT")
    absent_cnt = sum(1 for a in att_records if a.status == "ABSENT")
    opened_cnt = len(att_records)

    dom = (
        db.query(StudentDomainRating)
        .filter(
            StudentDomainRating.school_id == school.id,
            StudentDomainRating.student_id == student.id,
            StudentDomainRating.session_label == sess,
            StudentDomainRating.term_label == term,
        )
        .first()
    )

    fee_acct = (
        db.query(StudentFeeAccount)
        .filter(
            StudentFeeAccount.school_id == school.id,
            StudentFeeAccount.student_id == student.id,
            StudentFeeAccount.session_label == sess,
            StudentFeeAccount.term_label == term,
        )
        .first()
    )
    fee_struct = (
        db.query(FeeStructure)
        .filter(
            FeeStructure.school_id == school.id,
            FeeStructure.class_id == student.class_id,
            FeeStructure.session_label == sess,
            FeeStructure.term_label == term,
        )
        .first()
    )

    return {
        "school": {
            "name": school.name or DEFAULT_SCHOOL_NAME,
            "motto": school.motto,
            "address": school.address,
            "phone": school.phone,
            "email": school.email,
            "logo_data": school.logo_data,
            "closing_date": school.closing_date,
            "resumption_date": school.resumption_date,
        },
        "student": {
            "id": student.id,
            "admission_number": student.admission_number,
            "full_name": student.full_name,
            "gender": student.gender,
            "date_of_birth": student.date_of_birth,
            "passport_data": student.passport_data,
            "class_name": cls.name if cls else "",
            "number_in_class": len(classmates),
        },
        "term_summary": {
            "session": sess,
            "term": term,
            "times_opened": opened_cnt,
            "times_present": present_cnt,
            "times_absent": absent_cnt,
            "overall_total": float(overall_total),
            "average": round(float(average_val), 2),
            "percentage": f"{round(float(average_val), 1)}%",
        },
        "scores": subject_rows,
        "domains": {
            "punctuality": dom.punctuality if dom else 4,
            "attendance": dom.attendance_rating if dom else 4,
            "self_control": dom.self_control if dom else 4,
            "neatness": dom.neatness if dom else 4,
            "responsibility": dom.responsibility if dom else 4,
            "diligence": dom.diligence if dom else 4,
            "attentiveness": dom.attentiveness if dom else 4,
            "legibility": dom.legibility if dom else 4,
            "accuracy": dom.accuracy if dom else 4,
            "sports_and_games": dom.sports_and_games if dom else 4,
            "teacher_remark": dom.teacher_remark if dom else "",
            "vp_remark": dom.vp_remark if dom else "",
            "principal_remark": dom.principal_remark if dom else "",
        },
        "bill": {
            "tuition_fee": float(fee_struct.tuition_fee) if fee_struct else 0.0,
            "exam_fee": float(fee_struct.exam_fee) if fee_struct else 0.0,
            "sport_wear_fee": float(fee_struct.sport_wear_fee) if fee_struct else 0.0,
            "lesson_fee": float(fee_struct.lesson_fee) if fee_struct else 0.0,
            "pta_and_other_fee": float(fee_struct.pta_and_other_fee) if fee_struct else 0.0,
            "balance_brought_forward": float(fee_acct.balance_brought_forward) if fee_acct else 0.0,
            "amount_paid": float(fee_acct.amount_paid) if fee_acct else 0.0,
            "balance_due": float(fee_acct.balance_due) if fee_acct else 0.0,
            "total_bill": float(fee_acct.total_payable) if fee_acct else (float(fee_struct.total_amount) if fee_struct else 0.0),
        },
    }


# --- Notices & Audit Trail ---
@app.get("/api/notices")
def list_notices(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    rows = db.query(SchoolNotice).filter(SchoolNotice.school_id == sid).order_by(SchoolNotice.id.desc()).all()
    return [
        {
            "id": r.id,
            "title": r.title,
            "body": r.body,
            "audience": r.audience,
            "event_date": r.event_date,
        }
        for r in rows
    ]


@app.post("/api/notices", status_code=status.HTTP_201_CREATED)
def create_notice(
    payload: NoticeCreateRequest,
    current_user: User = Depends(require_roles(["admin", "vp", "bursar"])),
    db: Session = Depends(get_db),
):
    sid = target_school_id(current_user, db)
    school = resolve_school_or_404(db, sid)
    ensure_active_subscription(school, current_user)
    n = SchoolNotice(
        school_id=sid,
        title=payload.title,
        body=payload.body,
        audience=payload.audience,
        event_date=payload.event_date,
        created_by_user_id=current_user.id,
    )
    db.add(n)
    db.commit()
    db.refresh(n)
    return {"id": n.id, "title": n.title}


@app.get("/api/audit-logs")
def list_audit_logs(
    school_id: Optional[int] = None,
    role: Optional[str] = None,
    action: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(require_roles(["super_admin", "admin", "vp"])),
    db: Session = Depends(get_db),
):
    caller_role = (current_user.role or "").lower()
    query = db.query(AuditLog)

    if caller_role == "super_admin":
        # Super Admin sees ALL platform and school logs across the system (or filtered by a specific school)
        if school_id is not None:
            query = query.filter(AuditLog.school_id == school_id)
    else:
        # School Admin / VP only see their own school's logs and NEVER see super_admin actions
        sid = target_school_id(current_user, db)
        query = query.filter(
            AuditLog.school_id == sid,
            AuditLog.actor_role != "super_admin",
        )

if role and role.strip():
            requested_role = role.strip().lower()

            if caller_role != "super_admin" and requested_role == "super_admin":
                return []

            query = query.filter(
                AuditLog.actor_role.ilike(requested_role)
            )

            if action and action.strip():
            query = query.filter(
                AuditLog.action.ilike(f"%{action.strip()}%")
            )

        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    AuditLog.action.ilike(term),
                    AuditLog.details.ilike(term),
                    AuditLog.entity_type.ilike(term),
                )
            )

        rows = query.order_by(AuditLog.id.desc()).limit(limit).all()
    schools_map = {s.id: s.name for s in db.query(School).all()} if caller_role == "super_admin" else {} 
    return [
        {
            "id": r.id,
            "school_id": r.school_id,
            "school_name": schools_map.get(r.school_id, "Platform") if caller_role == "super_admin" else None,
            "actor_role": r.actor_role,
            "action": r.action,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "details": r.details,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"

if (FRONTEND_DIR / "css").exists():
    app.mount("/css", StaticFiles(directory=FRONTEND_DIR / "css"), name="css")

if (FRONTEND_DIR / "js").exists():
    app.mount("/js", StaticFiles(directory=FRONTEND_DIR / "js"), name="js")

@app.get("/", response_class=HTMLResponse)
def serve_frontend():
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return HTMLResponse("<h1>frontend/index.html not found</h1>", status_code=404)
