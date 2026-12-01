from datetime import datetime, timedelta
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from database import Base


def default_expiry():
    return datetime.utcnow() + timedelta(days=365)


class SchoolSettings(Base):
    __tablename__ = "school_settings"

    id = Column(Integer, primary_key=True, index=True)
    school_code = Column(String(40), nullable=False, default="AHMA-NG")
    school_name = Column(String(200), nullable=False, default="AL-HILAL MODEL ACADEMY")
    motto = Column(String(255), nullable=False, default="Excellence in Knowledge, Character & Discipline")
    address = Column(String(255), nullable=False, default="Plot 14 Crescent Road, Zaria / Kaduna & Kogi Corridor")
    contact_email = Column(String(160), nullable=False, default="admissions@alhilalmodel.edu.ng")
    contact_phone = Column(String(60), nullable=False, default="+234 800 000 0000")
    primary_color = Column(String(20), nullable=False, default="#0f5132")
    accent_color = Column(String(20), nullable=False, default="#c59b27")
    principal_name = Column(String(160), nullable=False, default="Alhaji M. Bello (Principal)")
    next_term_resumption = Column(String(100), nullable=False, default="January 12, 2027")

    results_published = Column(Boolean, nullable=False, default=True)
    results_locked = Column(Boolean, nullable=False, default=False)
    grading_locked = Column(Boolean, nullable=False, default=False)
    enforce_fee_clearance = Column(Boolean, nullable=False, default=True)
    max_pin_attempts = Column(Integer, nullable=False, default=5)
    lock_message = Column(
        String(255),
        nullable=False,
        default="Official results are currently locked by School Administration.",
    )

    license_tier = Column(String(60), nullable=False, default="Commercial Pro Annual")
    license_status = Column(String(40), nullable=False, default="ACTIVE")
    subscription_plan = Column(String(80), nullable=False, default="Annual Commercial License")
    annual_fee_amount = Column(Float, nullable=False, default=250000.0)
    subscription_started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    subscription_expires_at = Column(DateTime, nullable=False, default=default_expiry)
    grace_period_days = Column(Integer, nullable=False, default=14)
    enforce_subscription = Column(Boolean, nullable=False, default=True)
    last_renewal_ref = Column(String(100), nullable=False, default="INIT-ANNUAL-2026")

    demo_mode_enabled = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class SubscriptionRenewal(Base):
    __tablename__ = "subscription_renewals"

    id = Column(Integer, primary_key=True, index=True)
    school_code = Column(String(40), nullable=False, default="AHMA-NG")
    plan_name = Column(String(80), nullable=False)
    amount_paid = Column(Float, nullable=False, default=0.0)
    receipt_ref = Column(String(100), unique=True, nullable=False)
    previous_expiry = Column(DateTime, nullable=False)
    new_expiry = Column(DateTime, nullable=False)
    renewed_by = Column(String(120), nullable=False, default="admin")
    notes = Column(String(255), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class AcademicSession(Base):
    __tablename__ = "academic_sessions"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(80), unique=True, nullable=False)
    is_current = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    terms = relationship("AcademicTerm", back_populates="session", cascade="all, delete-orphan")


class AcademicTerm(Base):
    __tablename__ = "academic_terms"
    __table_args__ = (UniqueConstraint("session_id", "name", name="uq_session_term_name"),)

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("academic_sessions.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(80), nullable=False)
    label = Column(String(140), unique=True, nullable=False)
    is_active = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    session = relationship("AcademicSession", back_populates="terms")


class SchoolSection(Base):
    __tablename__ = "school_sections"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    code = Column(String(30), unique=True, nullable=False)
    description = Column(String(255), nullable=False, default="")
    sort_order = Column(Integer, nullable=False, default=0)
    classes = relationship("SchoolClass", back_populates="section", cascade="all, delete-orphan")


class SchoolClass(Base):
    __tablename__ = "school_classes"

    id = Column(Integer, primary_key=True, index=True)
    section_id = Column(Integer, ForeignKey("school_sections.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(100), unique=True, nullable=False)
    level_order = Column(Integer, nullable=False, default=0)
    section = relationship("SchoolSection", back_populates="classes")
    students = relationship("Student", back_populates="school_class")


class Subject(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    code = Column(String(40), unique=True, nullable=False)
    max_ca_score = Column(Float, nullable=False, default=40.0)
    max_exam_score = Column(Float, nullable=False, default=60.0)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(120), unique=True, nullable=False, index=True)
    staff_id = Column(String(60), unique=True, nullable=False, index=True)
    full_name = Column(String(160), nullable=False)
    email = Column(String(160), nullable=False, default="")
    phone = Column(String(60), nullable=False, default="")
    role = Column(String(30), nullable=False, default="teacher")
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class TeacherAssignment(Base):
    __tablename__ = "teacher_assignments"
    __table_args__ = (
        UniqueConstraint("teacher_id", "class_id", "subject_id", "term_id", name="uq_teacher_class_subj_term"),
    )

    id = Column(Integer, primary_key=True, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    class_id = Column(Integer, ForeignKey("school_classes.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    term_id = Column(Integer, ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class Student(Base):
    __tablename__ = "students"

    id = Column(Integer, primary_key=True, index=True)
    admission_number = Column(String(80), unique=True, nullable=False, index=True)
    full_name = Column(String(160), nullable=False)
    gender = Column(String(20), nullable=False, default="Male")
    guardian_name = Column(String(160), nullable=False, default="")
    guardian_phone = Column(String(60), nullable=False, default="")
    class_id = Column(Integer, ForeignKey("school_classes.id", ondelete="RESTRICT"), nullable=False)
    total_fee_due = Column(Float, nullable=False, default=0.0)
    amount_paid = Column(Float, nullable=False, default=0.0)
    fee_cleared = Column(Boolean, nullable=False, default=True)
    fee_balance = Column(Float, nullable=False, default=0.0)
    days_present = Column(Integer, nullable=False, default=0)
    days_total = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    school_class = relationship("SchoolClass", back_populates="students")


class FeePayment(Base):
    __tablename__ = "fee_payments"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    term_id = Column(Integer, ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    amount = Column(Float, nullable=False)
    payment_method = Column(String(60), nullable=False, default="Bank Transfer / Bursary")
    receipt_number = Column(String(80), unique=True, nullable=False)
    note = Column(String(255), nullable=False, default="")
    recorded_by = Column(String(120), nullable=False, default="admin")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class GradingRule(Base):
    __tablename__ = "grading_rules"

    id = Column(Integer, primary_key=True, index=True)
    grade = Column(String(16), unique=True, nullable=False)
    min_score = Column(Float, nullable=False)
    max_score = Column(Float, nullable=False)
    remark = Column(String(80), nullable=False)
    sort_order = Column(Integer, nullable=False, default=0)


class ResultPin(Base):
    __tablename__ = "result_pins"

    id = Column(Integer, primary_key=True, index=True)
    serial_number = Column(String(64), unique=True, nullable=False, index=True)
    pin_code = Column(String(32), unique=True, nullable=False, index=True)
    batch_code = Column(String(40), nullable=False, default="BATCH-01")
    student_id = Column(Integer, ForeignKey("students.id", ondelete="SET NULL"), nullable=True)
    term_id = Column(Integer, ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    max_uses = Column(Integer, nullable=False, default=5)
    uses_count = Column(Integer, nullable=False, default=0)
    failed_attempts = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class StudentResult(Base):
    __tablename__ = "student_results"
    __table_args__ = (
        UniqueConstraint("student_id", "subject_id", "term_id", name="uq_student_subject_term"),
    )

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    term_id = Column(Integer, ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    ca_score = Column(Float, nullable=False, default=0.0)
    exam_score = Column(Float, nullable=False, default=0.0)
    total_score = Column(Float, nullable=False, default=0.0)
    grade = Column(String(16), nullable=False, default="F")
    remark = Column(String(100), nullable=False, default="Needs Improvement")
    teacher_remark = Column(String(255), nullable=False, default="")
    principal_remark = Column(String(255), nullable=False, default="")
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class TermRemark(Base):
    __tablename__ = "term_remarks"
    __table_args__ = (
        UniqueConstraint("student_id", "term_id", name="uq_term_remarks_student_term_v2"),
    )

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    term_id = Column(Integer, ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    teacher_remark = Column(String(300), nullable=False, default="")
    principal_remark = Column(String(300), nullable=False, default="")
    punctuality_rating = Column(Integer, nullable=False, default=5)
    neatness_rating = Column(Integer, nullable=False, default=5)
    conduct_rating = Column(Integer, nullable=False, default=5)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class SchoolAttendanceLog(Base):
    __tablename__ = "school_attendance_logs"

    id = Column(Integer, primary_key=True, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    term_id = Column(Integer, ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    attendance_date = Column(String(20), nullable=False)
    sign_in_time = Column(DateTime, nullable=False, default=datetime.utcnow)
    sign_out_time = Column(DateTime, nullable=True)
    status = Column(String(30), nullable=False, default="ON_CAMPUS")
    note = Column(String(255), nullable=False, default="")


class ClassAttendanceLog(Base):
    __tablename__ = "class_attendance_logs"

    id = Column(Integer, primary_key=True, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    class_id = Column(Integer, ForeignKey("school_classes.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    term_id = Column(Integer, ForeignKey("academic_terms.id", ondelete="CASCADE"), nullable=False)
    period_label = Column(String(80), nullable=False, default="Period 1")
    topic_note = Column(String(255), nullable=False, default="")
    entered_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    exited_at = Column(DateTime, nullable=True)
    status = Column(String(30), nullable=False, default="IN_CLASS")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor_username = Column(String(120), nullable=False, default="system")
    actor_role = Column(String(30), nullable=False, default="system")
    action = Column(String(120), nullable=False)
    detail = Column(String(300), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)