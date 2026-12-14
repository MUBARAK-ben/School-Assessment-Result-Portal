from pydantic import ConfigDict
from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


# --- Auth & Multi-School ---
class StaffLoginRequest(BaseModel):
    school_code: str = Field(..., min_length=1)
    identifier: str = Field(..., min_length=1)  # email, staff code, or full name
    pin_or_password: str = Field(..., min_length=1)


class StudentPortalLoginRequest(BaseModel):
    school_code: str = Field(..., min_length=1)
    admission_number: str = Field(..., min_length=1)
    result_pin: Optional[str] = None


class SchoolCreateRequest(BaseModel):
    school_code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=180)
    motto: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    primary_color: str = "#2563EB"
    current_session: str = "2026/2027"
    current_term: str = "First Term"
    subscription_plan: str = "Annual Pro"
    billing_currency: str = "USD"
    annual_price_usd: Decimal = Field(default=Decimal("300.00"), ge=0)
    annual_price_ngn: Decimal = Field(default=Decimal("300000.00"), ge=0)
    ngn_per_usd: Decimal = Field(default=Decimal("1360.00"), gt=0)
    license_days: int = Field(default=365, ge=1)
    admin_name: str = "School Principal"
    admin_email: str = "admin@school.edu.ng"
    admin_pin: str = "1234"


class SchoolBrandingUpdateRequest(BaseModel):
    name: Optional[str] = None
    motto: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    logo_data: Optional[str] = None  # Base64 data URL or image URL uploaded self-service
    primary_color: Optional[str] = None
    current_session: Optional[str] = None
    current_term: Optional[str] = None
    closing_date: Optional[str] = None
    resumption_date: Optional[str] = None
    ca1_max: Optional[int] = Field(default=None, ge=0)
    ca2_max: Optional[int] = Field(default=None, ge=0)
    exam_max: Optional[int] = Field(default=None, ge=0)
    whatsapp_reminder_template: Optional[str] = None
    sms_reminder_template: Optional[str] = None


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
    days_to_add: int = Field(default=365, ge=1)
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


class SubscriptionUpdateRequest(BaseModel):
    subscription_plan: Optional[str] = None
    billing_currency: Optional[str] = None
    annual_price_usd: Optional[Decimal] = Field(default=None, ge=0)
    annual_price_ngn: Optional[Decimal] = Field(default=None, ge=0)
    ngn_per_usd: Optional[Decimal] = Field(default=None, gt=0)
    license_status: Optional[str] = None
    add_days: int = Field(default=365, ge=0)
    payment_amount: Optional[Decimal] = Field(default=None, ge=0)
    payment_method: str = "Bank Transfer"
    reference_code: Optional[str] = None
    notes: Optional[str] = None


# --- Staff & Custom PINs ---
class StaffCreateRequest(BaseModel):
    school_id: Optional[int] = None
    full_name: str = Field(..., min_length=2)
    role: str = Field(..., pattern="^(admin|vp|teacher|bursar|parent)$")
    custom_pin_code: str = Field(..., min_length=3, max_length=40)  # Admin-entered custom PIN
    email: Optional[str] = None
    phone: Optional[str] = None
    staff_or_admission_code: Optional[str] = None
    is_active: bool = True


class StaffUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    custom_pin_code: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    staff_or_admission_code: Optional[str] = None
    is_active: Optional[bool] = None


# --- Classes, Subjects & Students ---
class ClassCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    section: str = "Secondary"
    form_teacher_id: Optional[int] = None
    capacity: int = Field(default=40, ge=1)


class SubjectCreateRequest(BaseModel):
    class_id: Optional[int] = None
    name: str = Field(..., min_length=1)
    code: Optional[str] = None
    teacher_id: Optional[int] = None
    max_score: int = Field(default=100, ge=1)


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
    passport_data: Optional[str] = None  # Self-service student passport upload
    parent_name: Optional[str] = None
    parent_phone: Optional[str] = None
    parent_whatsapp: Optional[str] = None
    parent_email: Optional[str] = None
    result_pin: Optional[str] = None
    lifecycle_status: str = "ACTIVE"
    result_pin_active: Optional[bool] = None
    cbt_pin: Optional[str] = None
    cbt_pin_active: Optional[bool] = None


class StudentUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    class_id: Optional[int] = None
    gender: Optional[str] = None
    date_of_birth: Optional[str] = None
    passport_data: Optional[str] = None
    parent_name: Optional[str] = None
    parent_phone: Optional[str] = None
    result_pin_active: Optional[bool] = None
    cbt_pin: Optional[str] = None
    cbt_pin_active: Optional[bool] = None
    parent_whatsapp: Optional[str] = None
    parent_email: Optional[str] = None
    result_pin: Optional[str] = None


class StudentLifecycleRequest(BaseModel):
    lifecycle_status: str = Field(..., pattern="^(ACTIVE|INACTIVE|GRADUATED|TRANSFERRED)$")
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


# --- Admin Gate Sign-In/Out & Classroom Tracking ---
class GateActionRequest(BaseModel):
    staff_user_id: int
    action: str = Field(..., pattern="^(SIGN_IN|SIGN_OUT)$")
    log_date: Optional[str] = None
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    notes: Optional[str] = None


class ClassEntryRequest(BaseModel):
    class_id: int
    subject_id: Optional[int] = None
    timetable_slot_id: Optional[int] = None
    teacher_id: Optional[int] = None  # Used when Admin logs on behalf of a teacher
    log_date: Optional[str] = None
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    topic_taught: Optional[str] = None


class ClassExitRequest(BaseModel):
    session_log_id: int
    topic_taught: Optional[str] = None


# --- Timetable, Scheme of Work & Lesson Notes ---
class TimetableSlotCreateRequest(BaseModel):
    class_id: int
    subject_id: Optional[int] = None
    teacher_id: Optional[int] = None
    day_of_week: str
    period_number: int = Field(default=1, ge=1)
    period_label: Optional[str] = None
    start_time: str
    end_time: str
    session_label: Optional[str] = None
    term_label: Optional[str] = None


class SchemeItemCreateRequest(BaseModel):
    class_id: int
    subject_id: int
    teacher_id: Optional[int] = None
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    week_number: int = Field(default=1, ge=1)
    topic: str
    subtopics: Optional[str] = None
    status: str = "PENDING"


class LessonNoteCreateRequest(BaseModel):
    scheme_item_id: Optional[int] = None
    class_id: int
    subject_id: int
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    week_number: int = Field(default=1, ge=1)
    title: str
    content: str


class LessonNoteReviewRequest(BaseModel):
    vp_status: str = Field(..., pattern="^(APPROVED|REVISION_NEEDED|SUBMITTED)$")
    vp_remark: Optional[str] = None


# --- Scores, Domains & Discipline ---
class ScoreUpsertRequest(BaseModel):
    student_id: int
    class_id: int
    subject_id: int
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    ca1_score: Decimal = Field(default=Decimal("0"), ge=0)
    ca2_score: Decimal = Field(default=Decimal("0"), ge=0)
    exam_score: Decimal = Field(default=Decimal("0"), ge=0)
    remark: Optional[str] = None


class ScoreLockRequest(BaseModel):
    class_id: int
    subject_id: Optional[int] = None
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    is_locked: bool


class DomainRatingUpsertRequest(BaseModel):
    student_id: int
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    punctuality: int = Field(default=4, ge=1, le=5)
    attendance_rating: int = Field(default=4, ge=1, le=5)
    self_control: int = Field(default=4, ge=1, le=5)
    neatness: int = Field(default=4, ge=1, le=5)
    responsibility: int = Field(default=4, ge=1, le=5)
    diligence: int = Field(default=4, ge=1, le=5)
    attentiveness: int = Field(default=4, ge=1, le=5)
    legibility: int = Field(default=4, ge=1, le=5)
    accuracy: int = Field(default=4, ge=1, le=5)
    sports_and_games: int = Field(default=4, ge=1, le=5)
    teacher_remark: Optional[str] = None
    vp_remark: Optional[str] = None
    principal_remark: Optional[str] = None


class DisciplineLogCreateRequest(BaseModel):
    student_id: int
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    incident_date: Optional[str] = None
    category: str = "CONDUCT"
    severity: str = "MINOR"
    description: str
    action_taken: Optional[str] = None
    status: str = "OPEN"


# --- CBT ---
class CbtTestCreateRequest(BaseModel):
    class_id: int
    subject_id: int
    title: str
    exam_type: str = "CA"
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    duration_minutes: int = Field(default=30, ge=1)
    sync_target: str = "CA1"
    show_result_immediately: bool = True


class CbtQuestionCreateRequest(BaseModel):
    question_order: int = Field(default=1, ge=1)
    question_text: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    correct_option: str = Field(..., pattern="^(A|B|C|D)$")
    marks: Decimal = Field(default=Decimal("1.00"), gt=0)


class CbtAdminControlRequest(BaseModel):
    is_active: Optional[bool] = None
    is_locked: Optional[bool] = None


class CbtAnswerItem(BaseModel):
    question_id: int
    selected_option: Optional[str] = None

    @field_validator("selected_option")
    @classmethod
    def normalize_option(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip().upper()
        if cleaned not in {"A", "B", "C", "D"}:
            raise ValueError("selected_option must be A, B, C, or D")
        return cleaned


class CbtSubmitRequest(BaseModel):
    student_id: int
    answers: List[CbtAnswerItem]


class CbtPinVerifyRequest(BaseModel):
    school_code: Optional[str] = None
    school_id: Optional[int] = None
    admission_number: str = Field(..., min_length=1)
    cbt_pin: str = Field(..., min_length=1)
    test_id: Optional[int] = None


# --- Bursar & Fee Reminders ---
class FeeStructureCreateRequest(BaseModel):
    class_id: Optional[int] = None
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    tuition_fee: Decimal = Field(default=Decimal("0"), ge=0)
    exam_fee: Decimal = Field(default=Decimal("0"), ge=0)
    sport_wear_fee: Decimal = Field(default=Decimal("0"), ge=0)
    lesson_fee: Decimal = Field(default=Decimal("0"), ge=0)
    pta_and_other_fee: Decimal = Field(default=Decimal("0"), ge=0)


class StudentFeeAccountUpsertRequest(BaseModel):
    student_id: int
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    balance_brought_forward: Decimal = Field(default=Decimal("0"), ge=0)
    current_term_bill: Decimal = Field(default=Decimal("0"), ge=0)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    discount_reason: Optional[str] = None


class FeePaymentCreateRequest(BaseModel):
    student_id: int
    session_label: Optional[str] = None
    term_label: Optional[str] = None
    amount_paid: Decimal = Field(..., gt=0)
    payment_method: str = "Bank Transfer"
    reference_code: Optional[str] = None
    notes: Optional[str] = None


class FeeReminderDispatchRequest(BaseModel):
    student_id: int
    channel: str = Field(..., pattern="^(WHATSAPP|SMS)$")
    custom_message: Optional[str] = None


# --- Notices ---
class NoticeCreateRequest(BaseModel):
    title: str
    body: str
    audience: str = "ALL"
    event_date: Optional[str] = None
class AssignmentCreate(BaseModel):
    class_id: int
    subject: Optional[str] = None
    title: str
    instructions: str
    due_date: Optional[datetime] = None
    is_published: bool = True


class AssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    class_id: int
    teacher_user_id: Optional[int] = None
    subject: Optional[str] = None
    title: str
    instructions: str
    due_date: Optional[datetime] = None
    is_published: bool
    created_at: datetime
    completed: bool = False


class AssignmentCompleteToggle(BaseModel):
    student_id: int
    completed: bool = True


