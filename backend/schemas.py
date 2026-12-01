from typing import List, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class UserOut(BaseModel):
    id: int
    username: str
    staff_id: str
    full_name: str
    email: str
    phone: str
    role: str
    is_active: bool

    class Config:
        from_attributes = True


class TeacherCreate(BaseModel):
    full_name: str = Field(..., min_length=2)
    staff_id: str = Field(..., min_length=2)
    username: Optional[str] = None
    email: Optional[str] = ""
    phone: Optional[str] = ""
    password: Optional[str] = "Teacher@123"


class SettingsUpdate(BaseModel):
    school_code: Optional[str] = None
    school_name: Optional[str] = None
    motto: Optional[str] = None
    address: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    primary_color: Optional[str] = None
    accent_color: Optional[str] = None
    principal_name: Optional[str] = None
    next_term_resumption: Optional[str] = None
    results_published: Optional[bool] = None
    results_locked: Optional[bool] = None
    grading_locked: Optional[bool] = None
    enforce_fee_clearance: Optional[bool] = None
    max_pin_attempts: Optional[int] = Field(default=None, ge=1, le=25)
    lock_message: Optional[str] = None
    license_tier: Optional[str] = None
    subscription_plan: Optional[str] = None
    annual_fee_amount: Optional[float] = Field(default=None, ge=0)
    grace_period_days: Optional[int] = Field(default=None, ge=0, le=180)
    enforce_subscription: Optional[bool] = None
    demo_mode_enabled: Optional[bool] = None


class AnnualRenewalRequest(BaseModel):
    years: int = Field(default=1, ge=1, le=5)
    amount_paid: float = Field(default=250000.0, ge=0)
    plan_name: Optional[str] = None
    payment_ref: Optional[str] = None
    notes: str = ""


class SessionCreate(BaseModel):
    name: str = Field(..., min_length=3)
    set_current: bool = True


class PromoteClassRequest(BaseModel):
    from_class_id: int
    to_class_id: int
    carry_over_balance: bool = True


class TermCreate(BaseModel):
    session_id: int
    name: str = Field(..., min_length=2)
    set_active: bool = True


class SectionCreate(BaseModel):
    name: str = Field(..., min_length=2)
    code: str = Field(..., min_length=2)
    description: str = ""
    sort_order: int = 0


class ClassCreate(BaseModel):
    section_id: int
    name: str = Field(..., min_length=2)
    level_order: int = 0


class SubjectCreate(BaseModel):
    name: str = Field(..., min_length=2)
    code: str = Field(..., min_length=2)
    max_ca_score: float = Field(40.0, gt=0)
    max_exam_score: float = Field(60.0, gt=0)


class AssignmentCreate(BaseModel):
    teacher_id: int
    class_id: int
    subject_id: int
    term_id: Optional[int] = None


class StudentCreate(BaseModel):
    admission_number: str = Field(..., min_length=2)
    full_name: str = Field(..., min_length=2)
    gender: str = "Male"
    guardian_name: str = ""
    guardian_phone: str = ""
    class_id: int
    total_fee_due: float = 0.0
    amount_paid: float = 0.0
    fee_cleared: bool = True
    fee_balance: float = 0.0
    days_present: int = 0
    days_total: int = 0


class StudentBulkItem(BaseModel):
    admission_number: str
    full_name: str
    gender: str = "Male"
    guardian_name: str = ""
    guardian_phone: str = ""
    class_name: str
    fee_cleared: bool = True
    fee_balance: float = 0.0


class StudentBulkImport(BaseModel):
    rows: List[StudentBulkItem]


class StudentFeeUpdate(BaseModel):
    fee_cleared: bool
    fee_balance: float = 0.0
    total_fee_due: Optional[float] = None
    amount_paid: Optional[float] = None


class FeePaymentCreate(BaseModel):
    student_id: int
    term_id: Optional[int] = None
    amount: float = Field(..., gt=0)
    payment_method: str = "Bank Transfer / Bursary"
    note: str = ""


class GradingRuleCreate(BaseModel):
    grade: str = Field(..., min_length=1, max_length=16)
    min_score: float = Field(..., ge=0, le=100)
    max_score: float = Field(..., ge=0, le=100)
    remark: str = Field(..., min_length=1, max_length=80)
    sort_order: int = 0


class GradingRuleUpdate(BaseModel):
    grade: Optional[str] = None
    min_score: Optional[float] = Field(default=None, ge=0, le=100)
    max_score: Optional[float] = Field(default=None, ge=0, le=100)
    remark: Optional[str] = None
    sort_order: Optional[int] = None


class PinGenerateRequest(BaseModel):
    term_id: Optional[int] = None
    student_id: Optional[int] = None
    quantity: int = Field(10, ge=1, le=200)
    max_uses: int = Field(5, ge=1, le=100)
    batch_code: Optional[str] = None


class ScoreEntryItem(BaseModel):
    student_id: int
    subject_id: int
    term_id: Optional[int] = None
    ca_score: float = Field(..., ge=0)
    exam_score: float = Field(..., ge=0)
    teacher_remark: str = ""
    principal_remark: str = ""


class BatchScoreEntry(BaseModel):
    items: List[ScoreEntryItem]


class TermRemarkUpdate(BaseModel):
    student_id: int
    term_id: Optional[int] = None
    teacher_remark: Optional[str] = None
    principal_remark: Optional[str] = None
    punctuality_rating: Optional[int] = Field(default=None, ge=1, le=5)
    neatness_rating: Optional[int] = Field(default=None, ge=1, le=5)
    conduct_rating: Optional[int] = Field(default=None, ge=1, le=5)


class ResultLookupRequest(BaseModel):
    admission_number: str = Field(..., min_length=1)
    pin_code: str = Field(..., min_length=1)
    term_id: int


class SchoolSignInRequest(BaseModel):
    term_id: Optional[int] = None
    note: str = ""


class SchoolSignOutRequest(BaseModel):
    log_id: Optional[int] = None
    note: str = ""


class ClassSignInRequest(BaseModel):
    class_id: int
    subject_id: int
    term_id: Optional[int] = None
    period_label: str = "Period 1"
    topic_note: str = ""


class ClassSignOutRequest(BaseModel):
    log_id: int
    topic_note: Optional[str] = None