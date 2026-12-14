from datetime import datetime
from decimal import Decimal
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class School(Base):
    __tablename__ = "schools"

    id = Column(Integer, primary_key=True, index=True)
    school_code = Column(String(40), unique=True, nullable=False, index=True)
    name = Column(String(180), nullable=False)
    motto = Column(String(255), nullable=True)
    address = Column(Text, nullable=True)
    phone = Column(String(50), nullable=True)
    email = Column(String(120), nullable=True)
    logo_data = Column(Text, nullable=True)
    primary_color = Column(String(20), default="#2563EB", nullable=False)
    current_session = Column(String(30), default="2026/2027", nullable=False)
    current_term = Column(String(30), default="First Term", nullable=False)
    closing_date = Column(String(40), nullable=True)
    resumption_date = Column(String(40), nullable=True)
    ca1_max = Column(Integer, default=20, nullable=False)
    ca2_max = Column(Integer, default=20, nullable=False)
    exam_max = Column(Integer, default=60, nullable=False)
    subscription_plan = Column(String(40), default="Annual Pro", nullable=False)
    billing_currency = Column(String(10), default="USD", nullable=False)
    annual_price_usd = Column(Numeric(10, 2), default=Decimal("300.00"), nullable=False)
    annual_price_ngn = Column(Numeric(12, 2), default=Decimal("300000.00"), nullable=False)
    ngn_per_usd = Column(Numeric(10, 2), default=Decimal("1360.00"), nullable=False)
    license_status = Column(String(25), default="ACTIVE", nullable=False)
    license_expires_at = Column(DateTime, nullable=True)
    whatsapp_reminder_template = Column(Text, nullable=True)
    sms_reminder_template = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    users = relationship("User", back_populates="school", cascade="all, delete-orphan")
    classes = relationship("SchoolClass", back_populates="school", cascade="all, delete-orphan")
    students = relationship("Student", back_populates="school", cascade="all, delete-orphan")
    subscription_payments = relationship("SubscriptionPayment", cascade="all, delete-orphan")


class SubscriptionPayment(Base):
    __tablename__ = "subscription_payments"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(10), default="USD", nullable=False)
    billing_cycle = Column(String(25), default="ANNUAL", nullable=False)
    payment_method = Column(String(40), default="Bank Transfer", nullable=False)
    reference_code = Column(String(100), nullable=True)
    days_added = Column(Integer, default=365, nullable=False)
    status = Column(String(25), default="PAID", nullable=False)
    notes = Column(Text, nullable=True)
    recorded_by_user_id = Column(Integer, nullable=True)
    paid_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    full_name = Column(String(150), nullable=False)
    email = Column(String(150), nullable=True, index=True)
    phone = Column(String(40), nullable=True)
    staff_or_admission_code = Column(String(60), nullable=True)
    role = Column(String(25), nullable=False)
    custom_pin_code = Column(String(40), nullable=True)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_deleted = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime, nullable=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    school = relationship("School", back_populates="users")


class SchoolClass(Base):
    __tablename__ = "classes"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    section = Column(String(40), default="JSS", nullable=False)
    form_teacher_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    capacity = Column(Integer, default=40, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    school = relationship("School", back_populates="classes")
    students = relationship("Student", back_populates="school_class")


class Subject(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(120), nullable=False)
    code = Column(String(30), nullable=True)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    max_score = Column(Integer, default=100, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (UniqueConstraint("school_id", "admission_number", name="uq_school_admission_no"),)

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="SET NULL"), nullable=True, index=True)
    admission_number = Column(String(60), nullable=False)
    full_name = Column(String(150), nullable=False)
    gender = Column(String(20), nullable=True)
    date_of_birth = Column(String(30), nullable=True)
    passport_data = Column(Text, nullable=True)
    parent_name = Column(String(150), nullable=True)
    parent_phone = Column(String(40), nullable=True)
    parent_whatsapp = Column(String(40), nullable=True)
    parent_email = Column(String(150), nullable=True)
    result_pin = Column(String(40), nullable=True)
    result_pin_active = Column(Boolean, nullable=False, default=False)
    cbt_pin = Column(String(40), nullable=True)
    cbt_pin_active = Column(Boolean, nullable=False, default=False)
    report_card_locked = Column(Boolean, nullable=False, default=False)
    lifecycle_status = Column(String(25), default="ACTIVE", nullable=False)
    status_reason = Column(Text, nullable=True)
    status_changed_at = Column(DateTime, nullable=True)
    enrolled_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    school = relationship("School", back_populates="students")
    school_class = relationship("SchoolClass", back_populates="students")


class ReportCardLock(Base):
    __tablename__ = "report_card_locks"
    __table_args__ = (
        UniqueConstraint("school_id", "student_id", "session_label", "term_label", name="uq_rc_lock_student_term"),
    )

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    is_locked = Column(Boolean, default=True, nullable=False)
    reason = Column(String(255), nullable=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class StudentLifecycleEvent(Base):
    __tablename__ = "student_lifecycle_events"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(30), nullable=False)
    from_class_id = Column(Integer, ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    to_class_id = Column(Integer, ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    session_label = Column(String(30), nullable=True)
    term_label = Column(String(30), nullable=True)
    remarks = Column(Text, nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class StaffGateLog(Base):
    __tablename__ = "staff_gate_logs"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    staff_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    recorded_by_admin_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    log_date = Column(String(20), nullable=False, index=True)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    sign_in_time = Column(String(20), nullable=True)
    sign_out_time = Column(String(20), nullable=True)
    status = Column(String(25), default="SIGNED_IN", nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class TimetableSlot(Base):
    __tablename__ = "timetable_slots"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    day_of_week = Column(String(20), nullable=False)
    period_number = Column(Integer, nullable=False)
    period_label = Column(String(60), nullable=True)
    start_time = Column(String(15), nullable=False)
    end_time = Column(String(15), nullable=False)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ClassSessionLog(Base):
    __tablename__ = "class_session_logs"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True)
    timetable_slot_id = Column(Integer, ForeignKey("timetable_slots.id", ondelete="SET NULL"), nullable=True)
    logged_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    log_date = Column(String(20), nullable=False, index=True)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    entered_at_time = Column(String(20), nullable=False)
    exited_at_time = Column(String(20), nullable=True)
    topic_taught = Column(String(255), nullable=True)
    punctuality_status = Column(String(25), default="ON_TIME", nullable=False)
    is_open = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class SchemeOfWorkItem(Base):
    __tablename__ = "scheme_of_work_items"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    week_number = Column(Integer, nullable=False)
    topic = Column(String(255), nullable=False)
    subtopics = Column(Text, nullable=True)
    status = Column(String(25), default="PENDING", nullable=False)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class LessonNote(Base):
    __tablename__ = "lesson_notes"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    scheme_item_id = Column(Integer, ForeignKey("scheme_of_work_items.id", ondelete="SET NULL"), nullable=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    teacher_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    week_number = Column(Integer, default=1, nullable=False)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    vp_status = Column(String(25), default="SUBMITTED", nullable=False)
    vp_remark = Column(Text, nullable=True)
    reviewed_by_vp_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class StudentAttendance(Base):
    __tablename__ = "student_attendance"
    __table_args__ = (
        UniqueConstraint("school_id", "student_id", "attendance_date", "term_label", "session_label", name="uq_student_att"),
    )

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    attendance_date = Column(String(20), nullable=False)
    status = Column(String(20), nullable=False)
    marked_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class StudentScore(Base):
    __tablename__ = "student_scores"
    __table_args__ = (
        UniqueConstraint("school_id", "student_id", "subject_id", "session_label", "term_label", name="uq_student_score"),
    )

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    ca1_score = Column(Numeric(6, 2), default=Decimal("0.00"), nullable=False)
    ca2_score = Column(Numeric(6, 2), default=Decimal("0.00"), nullable=False)
    exam_score = Column(Numeric(6, 2), default=Decimal("0.00"), nullable=False)
    total_score = Column(Numeric(6, 2), default=Decimal("0.00"), nullable=False)
    grade = Column(String(5), nullable=True)
    remark = Column(String(120), nullable=True)
    is_locked = Column(Boolean, default=False, nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class StudentDomainRating(Base):
    __tablename__ = "student_domain_ratings"
    __table_args__ = (
        UniqueConstraint("school_id", "student_id", "session_label", "term_label", name="uq_student_domains"),
    )

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    punctuality = Column(Integer, default=4, nullable=False)
    attendance_rating = Column(Integer, default=4, nullable=False)
    self_control = Column(Integer, default=4, nullable=False)
    neatness = Column(Integer, default=4, nullable=False)
    responsibility = Column(Integer, default=4, nullable=False)
    diligence = Column(Integer, default=4, nullable=False)
    attentiveness = Column(Integer, default=4, nullable=False)
    legibility = Column(Integer, default=4, nullable=False)
    accuracy = Column(Integer, default=4, nullable=False)
    sports_and_games = Column(Integer, default=4, nullable=False)
    teacher_remark = Column(Text, nullable=True)
    vp_remark = Column(Text, nullable=True)
    principal_remark = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class StudentDisciplineLog(Base):
    __tablename__ = "student_discipline_logs"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    reported_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    vp_reviewed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    incident_date = Column(String(20), nullable=False)
    category = Column(String(40), nullable=False)
    severity = Column(String(20), default="MINOR", nullable=False)
    description = Column(Text, nullable=False)
    action_taken = Column(Text, nullable=True)
    status = Column(String(25), default="OPEN", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class CbtTest(Base):
    __tablename__ = "cbt_tests"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    created_by_teacher_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(200), nullable=False)
    exam_type = Column(String(30), default="CA", nullable=False)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    duration_minutes = Column(Integer, default=30, nullable=False)
    total_marks = Column(Numeric(7, 2), default=Decimal("0.00"), nullable=False)
    sync_target = Column(String(20), default="CA1", nullable=False)
    is_active = Column(Boolean, default=False, nullable=False)
    is_locked = Column(Boolean, default=True, nullable=False)
    show_result_immediately = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    questions = relationship("CbtQuestion", back_populates="test", cascade="all, delete-orphan")


class CbtQuestion(Base):
    __tablename__ = "cbt_questions"

    id = Column(Integer, primary_key=True, index=True)
    cbt_test_id = Column(Integer, ForeignKey("cbt_tests.id", ondelete="CASCADE"), nullable=False, index=True)
    question_order = Column(Integer, default=1, nullable=False)
    question_text = Column(Text, nullable=False)
    option_a = Column(String(500), nullable=False)
    option_b = Column(String(500), nullable=False)
    option_c = Column(String(500), nullable=False)
    option_d = Column(String(500), nullable=False)
    correct_option = Column(String(5), nullable=False)
    marks = Column(Numeric(6, 2), default=Decimal("1.00"), nullable=False)

    test = relationship("CbtTest", back_populates="questions")


class CbtAttempt(Base):
    __tablename__ = "cbt_attempts"
    __table_args__ = (UniqueConstraint("cbt_test_id", "student_id", name="uq_cbt_test_student"),)

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    cbt_test_id = Column(Integer, ForeignKey("cbt_tests.id", ondelete="CASCADE"), nullable=False)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    score_obtained = Column(Numeric(7, 2), default=Decimal("0.00"), nullable=False)
    total_marks = Column(Numeric(7, 2), default=Decimal("0.00"), nullable=False)
    percentage = Column(Numeric(6, 2), default=Decimal("0.00"), nullable=False)
    status = Column(String(25), default="IN_PROGRESS", nullable=False)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    submitted_at = Column(DateTime, nullable=True)

    answers = relationship("CbtAnswer", back_populates="attempt", cascade="all, delete-orphan")


class CbtAnswer(Base):
    __tablename__ = "cbt_answers"
    __table_args__ = (UniqueConstraint("attempt_id", "question_id", name="uq_attempt_question"),)

    id = Column(Integer, primary_key=True, index=True)
    attempt_id = Column(Integer, ForeignKey("cbt_attempts.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("cbt_questions.id", ondelete="CASCADE"), nullable=False)
    selected_option = Column(String(5), nullable=True)
    is_correct = Column(Boolean, default=False, nullable=False)
    marks_awarded = Column(Numeric(6, 2), default=Decimal("0.00"), nullable=False)

    attempt = relationship("CbtAttempt", back_populates="answers")


class FeeStructure(Base):
    __tablename__ = "fee_structures"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=True)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    tuition_fee = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    exam_fee = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    sport_wear_fee = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    lesson_fee = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    pta_and_other_fee = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class StudentFeeAccount(Base):
    __tablename__ = "student_fee_accounts"
    __table_args__ = (
        UniqueConstraint("school_id", "student_id", "session_label", "term_label", name="uq_student_fee_acct"),
    )

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    balance_brought_forward = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    current_term_bill = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    discount_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    discount_reason = Column(String(150), nullable=True)
    total_payable = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    amount_paid = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    balance_due = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class FeePayment(Base):
    __tablename__ = "fee_payments"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    fee_account_id = Column(Integer, ForeignKey("student_fee_accounts.id", ondelete="SET NULL"), nullable=True)
    receipt_number = Column(String(60), unique=True, nullable=False)
    session_label = Column(String(30), nullable=False)
    term_label = Column(String(30), nullable=False)
    amount_paid = Column(Numeric(12, 2), nullable=False)
    payment_method = Column(String(40), default="Bank Transfer", nullable=False)
    reference_code = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    recorded_by_bursar_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    paid_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class FeeReminder(Base):
    __tablename__ = "fee_reminders"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    channel = Column(String(20), nullable=False)
    recipient_phone = Column(String(40), nullable=False)
    balance_at_reminder = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    message_preview = Column(Text, nullable=True)
    delivery_status = Column(String(25), default="DISPATCHED", nullable=False)
    sent_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sent_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class SchoolNotice(Base):
    __tablename__ = "school_notices"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=False)
    audience = Column(String(40), default="ALL", nullable=False)
    event_date = Column(String(30), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id", ondelete="CASCADE"), nullable=True, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_role = Column(String(30), nullable=True)
    action = Column(String(80), nullable=False)
    entity_type = Column(String(60), nullable=False)
    entity_id = Column(String(60), nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)