-- AL-HILAL MODEL ACADEMY Commercial School Management & Result Portal (v4.0.0)
-- PostgreSQL Schema aligned with backend/models.py

CREATE TABLE IF NOT EXISTS school_settings (
    id SERIAL PRIMARY KEY,
    school_code VARCHAR(40) NOT NULL DEFAULT 'AHMA-NG',
    school_name VARCHAR(200) NOT NULL DEFAULT 'AL-HILAL MODEL ACADEMY',
    motto VARCHAR(255) NOT NULL DEFAULT 'Excellence in Knowledge, Character & Discipline',
    address VARCHAR(255) NOT NULL DEFAULT 'Plot 14 Crescent Road, Zaria / Kaduna & Kogi Corridor',
    contact_email VARCHAR(160) NOT NULL DEFAULT 'admissions@alhilalmodel.edu.ng',
    contact_phone VARCHAR(60) NOT NULL DEFAULT '+234 800 000 0000',
    primary_color VARCHAR(20) NOT NULL DEFAULT '#0f5132',
    accent_color VARCHAR(20) NOT NULL DEFAULT '#c59b27',
    principal_name VARCHAR(160) NOT NULL DEFAULT 'Alhaji M. Bello (Principal)',
    next_term_resumption VARCHAR(100) NOT NULL DEFAULT 'January 12, 2027',
    results_published BOOLEAN NOT NULL DEFAULT TRUE,
    results_locked BOOLEAN NOT NULL DEFAULT FALSE,
    grading_locked BOOLEAN NOT NULL DEFAULT FALSE,
    enforce_fee_clearance BOOLEAN NOT NULL DEFAULT TRUE,
    max_pin_attempts INTEGER NOT NULL DEFAULT 5,
    lock_message VARCHAR(255) NOT NULL DEFAULT 'Official results are currently locked by School Administration.',
    license_tier VARCHAR(60) NOT NULL DEFAULT 'Commercial Pro Annual',
    license_status VARCHAR(40) NOT NULL DEFAULT 'ACTIVE',
    subscription_plan VARCHAR(80) NOT NULL DEFAULT 'Annual Commercial License',
    annual_fee_amount FLOAT NOT NULL DEFAULT 250000.0,
    subscription_started_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
    subscription_expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (NOW() + INTERVAL '365 days'),
    grace_period_days INTEGER NOT NULL DEFAULT 14,
    enforce_subscription BOOLEAN NOT NULL DEFAULT TRUE,
    last_renewal_ref VARCHAR(100) NOT NULL DEFAULT 'INIT-ANNUAL-2026',
    demo_mode_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS subscription_renewals (
    id SERIAL PRIMARY KEY,
    school_code VARCHAR(40) NOT NULL DEFAULT 'AHMA-NG',
    plan_name VARCHAR(80) NOT NULL,
    amount_paid FLOAT NOT NULL DEFAULT 0.0,
    receipt_ref VARCHAR(100) NOT NULL UNIQUE,
    previous_expiry TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    new_expiry TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    renewed_by VARCHAR(120) NOT NULL DEFAULT 'admin',
    notes VARCHAR(255) NOT NULL DEFAULT '',
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS academic_sessions (
    id SERIAL PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE,
    is_current BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS academic_terms (
    id SERIAL PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES academic_sessions(id) ON DELETE CASCADE,
    name VARCHAR(80) NOT NULL,
    label VARCHAR(140) NOT NULL UNIQUE,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_session_term_name UNIQUE (session_id, name)
);

CREATE TABLE IF NOT EXISTS school_sections (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    code VARCHAR(30) NOT NULL UNIQUE,
    description VARCHAR(255) NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS school_classes (
    id SERIAL PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES school_sections(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL UNIQUE,
    level_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS subjects (
    id SERIAL PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    code VARCHAR(40) NOT NULL UNIQUE,
    max_ca_score FLOAT NOT NULL DEFAULT 40.0,
    max_exam_score FLOAT NOT NULL DEFAULT 60.0
);

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(120) NOT NULL UNIQUE,
    staff_id VARCHAR(60) NOT NULL UNIQUE,
    full_name VARCHAR(160) NOT NULL,
    email VARCHAR(160) NOT NULL DEFAULT '',
    phone VARCHAR(60) NOT NULL DEFAULT '',
    role VARCHAR(30) NOT NULL DEFAULT 'teacher',
    password_hash VARCHAR(255) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS teacher_assignments (
    id SERIAL PRIMARY KEY,
    teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    term_id INTEGER NOT NULL REFERENCES academic_terms(id) ON DELETE CASCADE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_teacher_class_subj_term UNIQUE (teacher_id, class_id, subject_id, term_id)
);

CREATE TABLE IF NOT EXISTS students (
    id SERIAL PRIMARY KEY,
    admission_number VARCHAR(80) NOT NULL UNIQUE,
    full_name VARCHAR(160) NOT NULL,
    gender VARCHAR(20) NOT NULL DEFAULT 'Male',
    guardian_name VARCHAR(160) NOT NULL DEFAULT '',
    guardian_phone VARCHAR(60) NOT NULL DEFAULT '',
    class_id INTEGER NOT NULL REFERENCES school_classes(id) ON DELETE RESTRICT,
    total_fee_due FLOAT NOT NULL DEFAULT 0.0,
    amount_paid FLOAT NOT NULL DEFAULT 0.0,
    fee_cleared BOOLEAN NOT NULL DEFAULT TRUE,
    fee_balance FLOAT NOT NULL DEFAULT 0.0,
    days_present INTEGER NOT NULL DEFAULT 0,
    days_total INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fee_payments (
    id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    term_id INTEGER NOT NULL REFERENCES academic_terms(id) ON DELETE CASCADE,
    amount FLOAT NOT NULL,
    payment_method VARCHAR(60) NOT NULL DEFAULT 'Bank Transfer / Bursary',
    receipt_number VARCHAR(80) NOT NULL UNIQUE,
    note VARCHAR(255) NOT NULL DEFAULT '',
    recorded_by VARCHAR(120) NOT NULL DEFAULT 'admin',
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS grading_rules (
    id SERIAL PRIMARY KEY,
    grade VARCHAR(16) NOT NULL UNIQUE,
    min_score FLOAT NOT NULL,
    max_score FLOAT NOT NULL,
    remark VARCHAR(80) NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS result_pins (
    id SERIAL PRIMARY KEY,
    serial_number VARCHAR(64) NOT NULL UNIQUE,
    pin_code VARCHAR(32) NOT NULL UNIQUE,
    batch_code VARCHAR(40) NOT NULL DEFAULT 'BATCH-01',
    student_id INTEGER REFERENCES students(id) ON DELETE SET NULL,
    term_id INTEGER NOT NULL REFERENCES academic_terms(id) ON DELETE CASCADE,
    max_uses INTEGER NOT NULL DEFAULT 5,
    uses_count INTEGER NOT NULL DEFAULT 0,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_used_at TIMESTAMP WITHOUT TIME ZONE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS student_results (
    id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    term_id INTEGER NOT NULL REFERENCES academic_terms(id) ON DELETE CASCADE,
    teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    ca_score FLOAT NOT NULL DEFAULT 0.0,
    exam_score FLOAT NOT NULL DEFAULT 0.0,
    total_score FLOAT NOT NULL DEFAULT 0.0,
    grade VARCHAR(16) NOT NULL DEFAULT 'F',
    remark VARCHAR(100) NOT NULL DEFAULT 'Needs Improvement',
    teacher_remark VARCHAR(255) NOT NULL DEFAULT '',
    principal_remark VARCHAR(255) NOT NULL DEFAULT '',
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_student_subject_term UNIQUE (student_id, subject_id, term_id)
);

CREATE TABLE IF NOT EXISTS term_remarks (
    id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    term_id INTEGER NOT NULL REFERENCES academic_terms(id) ON DELETE CASCADE,
    teacher_remark VARCHAR(300) NOT NULL DEFAULT '',
    principal_remark VARCHAR(300) NOT NULL DEFAULT '',
    punctuality_rating INTEGER NOT NULL DEFAULT 5,
    neatness_rating INTEGER NOT NULL DEFAULT 5,
    conduct_rating INTEGER NOT NULL DEFAULT 5,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_term_remarks_student_term_v2 UNIQUE (student_id, term_id)
);

CREATE TABLE IF NOT EXISTS school_attendance_logs (
    id SERIAL PRIMARY KEY,
    teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    term_id INTEGER NOT NULL REFERENCES academic_terms(id) ON DELETE CASCADE,
    attendance_date VARCHAR(20) NOT NULL,
    sign_in_time TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
    sign_out_time TIMESTAMP WITHOUT TIME ZONE,
    status VARCHAR(30) NOT NULL DEFAULT 'ON_CAMPUS',
    note VARCHAR(255) NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS class_attendance_logs (
    id SERIAL PRIMARY KEY,
    teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    term_id INTEGER NOT NULL REFERENCES academic_terms(id) ON DELETE CASCADE,
    period_label VARCHAR(80) NOT NULL DEFAULT 'Period 1',
    topic_note VARCHAR(255) NOT NULL DEFAULT '',
    entered_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
    exited_at TIMESTAMP WITHOUT TIME ZONE,
    status VARCHAR(30) NOT NULL DEFAULT 'IN_CLASS'
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id SERIAL PRIMARY KEY,
    actor_username VARCHAR(120) NOT NULL DEFAULT 'system',
    actor_role VARCHAR(30) NOT NULL DEFAULT 'system',
    action VARCHAR(120) NOT NULL,
    detail VARCHAR(300) NOT NULL DEFAULT '',
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_students_class ON students(class_id);
CREATE INDEX IF NOT EXISTS idx_pins_term ON result_pins(term_id);
CREATE INDEX IF NOT EXISTS idx_results_student_term ON student_results(student_id, term_id);
CREATE INDEX IF NOT EXISTS idx_school_att_teacher_date ON school_attendance_logs(teacher_id, attendance_date);
CREATE INDEX IF NOT EXISTS idx_class_att_teacher ON class_attendance_logs(teacher_id, term_id);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);