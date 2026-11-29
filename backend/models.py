from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, ForeignKey, UniqueConstraint
)
from sqlalchemy.orm import relationship
from .db import Base


class PortalSettings(Base):
    __tablename__ = "portal_settings"

    id = Column(Integer, primary_key=True, index=True)
    school_name = Column(String(160), default="AL-HILAL MODEL ACADEMY")
    school_motto = Column(String(200), default="Knowledge, Character & Excellence")
    school_address = Column(String(220), default="Zaria, Kaduna State, Nigeria")
    school_contact = Column(String(120), default="+234 800 000 0000 • info@alhilalacademy.edu.ng")
    active_session_term = Column(String(100), default="2026/2027 First Term")
    results_locked = Column(Boolean, default=False)
    grading_locked = Column(Boolean, default=False)
    lock_message = Column(
        String(255),
        default="Results are currently locked by School Administration. Please check back later."
    )


class AcademicTerm(Base):
    __tablename__ = "academic_terms"

    id = Column(Integer, primary_key=True, index=True)
    label = Column(String(100), unique=True, nullable=False)
    is_active = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class GradingRule(Base):
    __tablename__ = "grading_rules"

    id = Column(Integer, primary_key=True, index=True)
    grade = Column(String(10), unique=True, nullable=False)
    min_score = Column(Float, nullable=False)
    max_score = Column(Float, nullable=False)
    remark = Column(String(60), nullable=False)
    sort_order = Column(Integer, default=0)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    staff_id = Column(String(50), unique=True, index=True, nullable=False)
    full_name = Column(String(120), nullable=False)
    role = Column(String(20), nullable=False)  # "admin" or "teacher"
    email = Column(String(120), nullable=True)
    phone = Column(String(40), nullable=True)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    assignments = relationship("TeacherAssignment", back_populates="teacher", cascade="all, delete-orphan")
    attendance_logs = relationship("TeacherAttendance", back_populates="teacher", cascade="all, delete-orphan")


class SchoolClass(Base):
    __tablename__ = "school_classes"

    id = Column(Integer, primary_key=True, index=True)
    section = Column(String(60), default="General")  # Nursery, Primary, Junior Secondary, Senior Secondary
    name = Column(String(60), unique=True, nullable=False)

    students = relationship("Student", back_populates="school_class", cascade="all, delete-orphan")
    assignments = relationship("TeacherAssignment", back_populates="school_class", cascade="all, delete-orphan")


class SubjectItem(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(90), unique=True, nullable=False)
    code = Column(String(30), nullable=True)


class TeacherAssignment(Base):
    __tablename__ = "teacher_assignments"

    id = Column(Integer, primary_key=True, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    class_id = Column(Integer, ForeignKey("school_classes.id"), nullable=False)
    subject = Column(String(90), nullable=False)

    teacher = relationship("User", back_populates="assignments")
    school_class = relationship("SchoolClass", back_populates="assignments")

    __table_args__ = (
        UniqueConstraint("teacher_id", "class_id", "subject", name="uq_teacher_class_subject"),
    )


class Student(Base):
    __tablename__ = "students"

    id = Column(Integer, primary_key=True, index=True)
    admission_no = Column(String(50), unique=True, index=True, nullable=False)
    full_name = Column(String(120), nullable=False)
    gender = Column(String(15), default="Male")
    guardian_name = Column(String(120), nullable=True)
    guardian_phone = Column(String(40), nullable=True)
    fee_cleared = Column(Boolean, default=True)
    class_id = Column(Integer, ForeignKey("school_classes.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    school_class = relationship("SchoolClass", back_populates="students")
    scores = relationship("Score", back_populates="student", cascade="all, delete-orphan")
    pins = relationship("ResultPin", back_populates="student", cascade="all, delete-orphan")
    term_remarks = relationship("StudentTermRemark", back_populates="student", cascade="all, delete-orphan")


class ResultPin(Base):
    __tablename__ = "result_pins"

    id = Column(Integer, primary_key=True, index=True)
    pin_code = Column(String(24), unique=True, index=True, nullable=False)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    session_term = Column(String(100), nullable=False)
    max_uses = Column(Integer, default=10)
    uses_count = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    student = relationship("Student", back_populates="pins")


class Score(Base):
    __tablename__ = "scores"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    class_id = Column(Integer, ForeignKey("school_classes.id"), nullable=False)
    subject = Column(String(90), nullable=False)
    session_term = Column(String(100), nullable=False)
    ca1 = Column(Float, default=0.0)   # Max 20
    ca2 = Column(Float, default=0.0)   # Max 20
    exam = Column(Float, default=0.0)  # Max 60
    total = Column(Float, default=0.0) # Max 100
    grade = Column(String(10), default="F")
    remark = Column(String(60), default="Fail")
    teacher_comment = Column(String(200), nullable=True)
    updated_by = Column(String(120), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    student = relationship("Student", back_populates="scores")

    __table_args__ = (
        UniqueConstraint("student_id", "subject", "session_term", name="uq_student_subject_term"),
    )


class StudentTermRemark(Base):
    __tablename__ = "student_term_remarks"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    session_term = Column(String(100), nullable=False)
    form_teacher_remark = Column(String(240), nullable=True)
    principal_remark = Column(String(240), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    student = relationship("Student", back_populates="term_remarks")

    __table_args__ = (
        UniqueConstraint("student_id", "session_term", name="uq_student_term_remark"),
    )


class TeacherAttendance(Base):
    __tablename__ = "teacher_attendance"

    id = Column(Integer, primary_key=True, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    log_type = Column(String(20), nullable=False)  # "school" or "class"
    class_name = Column(String(60), nullable=True)
    subject = Column(String(90), nullable=True)
    sign_in_time = Column(DateTime, default=datetime.utcnow, nullable=False)
    sign_out_time = Column(DateTime, nullable=True)
    note = Column(String(200), nullable=True)

    teacher = relationship("User", back_populates="attendance_logs")