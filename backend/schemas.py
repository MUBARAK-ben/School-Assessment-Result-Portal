from typing import Optional, List
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class ParentLookupRequest(BaseModel):
    admission_no: str
    pin_code: str
    session_term: Optional[str] = None


class PortalSettingsUpdate(BaseModel):
    school_name: Optional[str] = None
    school_motto: Optional[str] = None
    school_address: Optional[str] = None
    school_contact: Optional[str] = None
    active_session_term: Optional[str] = None
    results_locked: Optional[bool] = None
    grading_locked: Optional[bool] = None
    lock_message: Optional[str] = None


class TermCreate(BaseModel):
    label: str
    set_active: bool = True


class GradingRuleItem(BaseModel):
    grade: str
    min_score: float = Field(ge=0, le=100)
    max_score: float = Field(ge=0, le=100)
    remark: str
    sort_order: int = 0


class GradingScaleUpdate(BaseModel):
    rules: List[GradingRuleItem]


class UserCreate(BaseModel):
    staff_id: str
    full_name: str
    role: str = "teacher"
    email: Optional[str] = None
    phone: Optional[str] = None
    password: str


class ClassCreate(BaseModel):
    section: str = "General"
    name: str


class SubjectCreate(BaseModel):
    name: str
    code: Optional[str] = None


class AssignmentCreate(BaseModel):
    teacher_id: int
    class_id: int
    subject: str


class StudentCreate(BaseModel):
    admission_no: str
    full_name: str
    gender: Optional[str] = "Male"
    guardian_name: Optional[str] = None
    guardian_phone: Optional[str] = None
    fee_cleared: bool = True
    class_id: int


class StudentFeeUpdate(BaseModel):
    fee_cleared: bool


class PinGenerateRequest(BaseModel):
    student_id: int
    session_term: Optional[str] = None
    max_uses: int = Field(default=10, ge=1, le=200)


class PinActionRequest(BaseModel):
    action: str  # "rotate", "revoke", "activate"


class ScoreItem(BaseModel):
    student_id: int
    ca1: float = Field(default=0, ge=0, le=20)
    ca2: float = Field(default=0, ge=0, le=20)
    exam: float = Field(default=0, ge=0, le=60)
    teacher_comment: Optional[str] = None


class BulkScoreSaveRequest(BaseModel):
    class_id: int
    subject: str
    session_term: Optional[str] = None
    scores: List[ScoreItem]


class TermRemarkSaveRequest(BaseModel):
    student_id: int
    session_term: Optional[str] = None
    form_teacher_remark: Optional[str] = None
    principal_remark: Optional[str] = None


class AttendanceSignInRequest(BaseModel):
    log_type: str  # "school" or "class"
    class_name: Optional[str] = None
    subject: Optional[str] = None
    note: Optional[str] = None