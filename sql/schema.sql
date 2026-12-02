-- Complete Multi-School Portal Schema (PostgreSQL & SQLite Compatible)
-- Supports: Multi-school tenancy, $300/yr & custom NGN/USD subscriptions,
-- Admin/VP/Teacher/Bursar/Parent/Student roles, custom teacher PINs,
-- Student lifecycle (active/inactive/graduated/transferred), self-service logo & passport,
-- Admin gate sign-in/out, classroom entry/exit tracking, timetable & period allocation,
-- Scheme of work & lesson notes, CBT (teacher-authored, admin activate/lock, class-wide access),
-- Bursar (fees, installments, carry-over, discounts, receipts, WhatsApp/SMS reminders),
-- Discipline logs, school calendar/notices, and audit trail.

CREATE TABLE IF NOT EXISTS schools (
    id SERIAL PRIMARY KEY,
    school_code VARCHAR(40) NOT NULL UNIQUE,
    name VARCHAR(180) NOT NULL,
    motto VARCHAR(255),
    address TEXT,
    phone VARCHAR(50),
    email VARCHAR(120),
    logo_data TEXT,
    primary_color VARCHAR(20) DEFAULT '#14532d',
    current_session VARCHAR(30) DEFAULT '2026/2027',
    current_term VARCHAR(30) DEFAULT 'First Term',
    closing_date VARCHAR(40),
    resumption_date VARCHAR(40),
    ca1_max INTEGER DEFAULT 20,
    ca2_max INTEGER DEFAULT 20,
    exam_max INTEGER DEFAULT 60,
    subscription_plan VARCHAR(40) DEFAULT 'Annual Pro',
    billing_currency VARCHAR(10) DEFAULT 'USD',
    annual_price_usd NUMERIC(10, 2) DEFAULT 300.00,
    annual_price_ngn NUMERIC(12, 2) DEFAULT 300000.00,
    ngn_per_usd NUMERIC(10, 2) DEFAULT 1360.00,
    license_status VARCHAR(25) DEFAULT 'ACTIVE',
    license_expires_at TIMESTAMP,
    whatsapp_reminder_template TEXT,
    sms_reminder_template TEXT,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS subscription_payments (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    amount NUMERIC(12, 2) NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'USD',
    billing_cycle VARCHAR(25) NOT NULL DEFAULT 'ANNUAL',
    payment_method VARCHAR(40) DEFAULT 'Bank Transfer',
    reference_code VARCHAR(100),
    days_added INTEGER DEFAULT 365,
    status VARCHAR(25) DEFAULT 'PAID',
    notes TEXT,
    recorded_by_user_id INTEGER,
    paid_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    full_name VARCHAR(150) NOT NULL,
    email VARCHAR(150),
    phone VARCHAR(40),
    staff_or_admission_code VARCHAR(60),
    role VARCHAR(25) NOT NULL, -- super_admin | admin | vp | teacher | bursar | parent
    custom_pin_code VARCHAR(40), -- Admin-entered custom PIN for teachers / portal access
    password_hash VARCHAR(255) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    is_deleted BOOLEAN DEFAULT FALSE,
    deleted_at TIMESTAMP,
    last_login_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS classes (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    name VARCHAR(80) NOT NULL,
    section VARCHAR(40) DEFAULT 'Secondary', -- Nursery | Primary | Junior Secondary | Senior Secondary
    form_teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    capacity INTEGER DEFAULT 40,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS subjects (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    class_id INTEGER REFERENCES classes(id) ON DELETE SET NULL,
    name VARCHAR(120) NOT NULL,
    code VARCHAR(30),
    teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    max_score INTEGER DEFAULT 100,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS students (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    class_id INTEGER REFERENCES classes(id) ON DELETE SET NULL,
    admission_number VARCHAR(60) NOT NULL,
    full_name VARCHAR(150) NOT NULL,
    gender VARCHAR(20),
    date_of_birth VARCHAR(30),
    passport_data TEXT,
    parent_name VARCHAR(150),
    parent_phone VARCHAR(40),
    parent_whatsapp VARCHAR(40),
    parent_email VARCHAR(150),
    result_pin VARCHAR(40),
    lifecycle_status VARCHAR(25) DEFAULT 'ACTIVE', -- ACTIVE | INACTIVE | GRADUATED | TRANSFERRED
    status_reason TEXT,
    status_changed_at TIMESTAMP,
    enrolled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (school_id, admission_number)
);

CREATE TABLE IF NOT EXISTS student_lifecycle_events (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    event_type VARCHAR(30) NOT NULL, -- ENROLLED | ACTIVATED | DEACTIVATED | PROMOTED | GRADUATED | TRANSFERRED
    from_class_id INTEGER REFERENCES classes(id) ON DELETE SET NULL,
    to_class_id INTEGER REFERENCES classes(id) ON DELETE SET NULL,
    session_label VARCHAR(30),
    term_label VARCHAR(30),
    remarks TEXT,
    actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Admin-Controlled Daily Gate Sign-In / Sign-Out (Prevents remote sign-in from home)
CREATE TABLE IF NOT EXISTS staff_gate_logs (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    staff_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recorded_by_admin_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    log_date VARCHAR(20) NOT NULL, -- YYYY-MM-DD
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    sign_in_time VARCHAR(20),
    sign_out_time VARCHAR(20),
    status VARCHAR(25) DEFAULT 'SIGNED_IN', -- SIGNED_IN | SIGNED_OUT | LATE
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Timetable & Period Allocation
CREATE TABLE IF NOT EXISTS timetable_slots (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
    teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    day_of_week VARCHAR(20) NOT NULL, -- Monday..Friday
    period_number INTEGER NOT NULL,
    period_label VARCHAR(60),
    start_time VARCHAR(15) NOT NULL, -- HH:MM
    end_time VARCHAR(15) NOT NULL,   -- HH:MM
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Classroom Entry / Exit Tracking (By Teacher, Time, Date, Class/Subject, Session, Term)
CREATE TABLE IF NOT EXISTS class_session_logs (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    subject_id INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
    timetable_slot_id INTEGER REFERENCES timetable_slots(id) ON DELETE SET NULL,
    logged_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    log_date VARCHAR(20) NOT NULL, -- YYYY-MM-DD
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    entered_at_time VARCHAR(20) NOT NULL,
    exited_at_time VARCHAR(20),
    topic_taught VARCHAR(255),
    punctuality_status VARCHAR(25) DEFAULT 'ON_TIME', -- ON_TIME | LATE | UNSCHEDULED | ADMIN_LOGGED
    is_open BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Scheme of Work & Lesson Notes (VP Review / Approval)
CREATE TABLE IF NOT EXISTS scheme_of_work_items (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    week_number INTEGER NOT NULL,
    topic VARCHAR(255) NOT NULL,
    subtopics TEXT,
    status VARCHAR(25) DEFAULT 'PENDING', -- PENDING | IN_PROGRESS | COMPLETED
    completed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS lesson_notes (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    scheme_item_id INTEGER REFERENCES scheme_of_work_items(id) ON DELETE SET NULL,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    week_number INTEGER DEFAULT 1,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    vp_status VARCHAR(25) DEFAULT 'SUBMITTED', -- DRAFT | SUBMITTED | APPROVED | REVISION_NEEDED
    vp_remark TEXT,
    reviewed_by_vp_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TIMESTAMP,
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Student Attendance & Scores
CREATE TABLE IF NOT EXISTS student_attendance (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    attendance_date VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL, -- PRESENT | ABSENT | LATE
    marked_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (school_id, student_id, attendance_date, term_label, session_label)
);

CREATE TABLE IF NOT EXISTS student_scores (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    ca1_score NUMERIC(6, 2) DEFAULT 0,
    ca2_score NUMERIC(6, 2) DEFAULT 0,
    exam_score NUMERIC(6, 2) DEFAULT 0,
    total_score NUMERIC(6, 2) DEFAULT 0,
    grade VARCHAR(5),
    remark VARCHAR(120),
    is_locked BOOLEAN DEFAULT FALSE,
    updated_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (school_id, student_id, subject_id, session_label, term_label)
);

-- Affective / Psychomotor Domains & Remarks for Report Card
CREATE TABLE IF NOT EXISTS student_domain_ratings (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    punctuality INTEGER DEFAULT 4,
    attendance_rating INTEGER DEFAULT 4,
    self_control INTEGER DEFAULT 4,
    neatness INTEGER DEFAULT 4,
    responsibility INTEGER DEFAULT 4,
    diligence INTEGER DEFAULT 4,
    attentiveness INTEGER DEFAULT 4,
    legibility INTEGER DEFAULT 4,
    accuracy INTEGER DEFAULT 4,
    sports_and_games INTEGER DEFAULT 4,
    teacher_remark TEXT,
    vp_remark TEXT,
    principal_remark TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (school_id, student_id, session_label, term_label)
);

-- Student Discipline & Conduct Logs (VP & Admin)
CREATE TABLE IF NOT EXISTS student_discipline_logs (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    reported_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    vp_reviewed_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    incident_date VARCHAR(20) NOT NULL,
    category VARCHAR(40) NOT NULL, -- CONDUCT | PUNCTUALITY | COMMENDATION | COUNSELING
    severity VARCHAR(20) DEFAULT 'MINOR', -- POSITIVE | MINOR | MODERATE | SEVERE
    description TEXT NOT NULL,
    action_taken TEXT,
    status VARCHAR(25) DEFAULT 'OPEN', -- OPEN | RESOLVED | ESCALATED
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- CBT (Teacher creates test & questions; Admin activates/deactivates & locks/unlocks; class students access)
CREATE TABLE IF NOT EXISTS cbt_tests (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    created_by_teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    exam_type VARCHAR(30) DEFAULT 'CA', -- CA | EXAM | PRACTICE
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    duration_minutes INTEGER DEFAULT 30,
    total_marks NUMERIC(7, 2) DEFAULT 0,
    sync_target VARCHAR(20) DEFAULT 'CA1', -- CA1 | CA2 | EXAM | NONE
    is_active BOOLEAN DEFAULT FALSE, -- Controlled by Admin
    is_locked BOOLEAN DEFAULT TRUE,  -- Controlled by Admin (unlocked during exam window, locked after)
    show_result_immediately BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS cbt_questions (
    id SERIAL PRIMARY KEY,
    cbt_test_id INTEGER NOT NULL REFERENCES cbt_tests(id) ON DELETE CASCADE,
    question_order INTEGER DEFAULT 1,
    question_text TEXT NOT NULL,
    option_a VARCHAR(500) NOT NULL,
    option_b VARCHAR(500) NOT NULL,
    option_c VARCHAR(500) NOT NULL,
    option_d VARCHAR(500) NOT NULL,
    correct_option VARCHAR(5) NOT NULL, -- A | B | C | D
    marks NUMERIC(6, 2) DEFAULT 1.00
);

CREATE TABLE IF NOT EXISTS cbt_attempts (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    cbt_test_id INTEGER NOT NULL REFERENCES cbt_tests(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    score_obtained NUMERIC(7, 2) DEFAULT 0,
    total_marks NUMERIC(7, 2) DEFAULT 0,
    percentage NUMERIC(6, 2) DEFAULT 0,
    status VARCHAR(25) DEFAULT 'IN_PROGRESS', -- IN_PROGRESS | SUBMITTED | AUTO_SUBMITTED
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    submitted_at TIMESTAMP,
    UNIQUE (cbt_test_id, student_id)
);

CREATE TABLE IF NOT EXISTS cbt_answers (
    id SERIAL PRIMARY KEY,
    attempt_id INTEGER NOT NULL REFERENCES cbt_attempts(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES cbt_questions(id) ON DELETE CASCADE,
    selected_option VARCHAR(5),
    is_correct BOOLEAN DEFAULT FALSE,
    marks_awarded NUMERIC(6, 2) DEFAULT 0.00,
    UNIQUE (attempt_id, question_id)
);

-- Bursar Section: Fee Structures, Balances, Payments, Receipts & WhatsApp/SMS Reminders
CREATE TABLE IF NOT EXISTS fee_structures (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    class_id INTEGER REFERENCES classes(id) ON DELETE CASCADE,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    tuition_fee NUMERIC(12, 2) DEFAULT 0,
    exam_fee NUMERIC(12, 2) DEFAULT 0,
    sport_wear_fee NUMERIC(12, 2) DEFAULT 0,
    lesson_fee NUMERIC(12, 2) DEFAULT 0,
    pta_and_other_fee NUMERIC(12, 2) DEFAULT 0,
    total_amount NUMERIC(12, 2) DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS student_fee_accounts (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    balance_brought_forward NUMERIC(12, 2) DEFAULT 0,
    current_term_bill NUMERIC(12, 2) DEFAULT 0,
    discount_amount NUMERIC(12, 2) DEFAULT 0,
    discount_reason VARCHAR(150),
    total_payable NUMERIC(12, 2) DEFAULT 0,
    amount_paid NUMERIC(12, 2) DEFAULT 0,
    balance_due NUMERIC(12, 2) DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (school_id, student_id, session_label, term_label)
);

CREATE TABLE IF NOT EXISTS fee_payments (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    fee_account_id INTEGER REFERENCES student_fee_accounts(id) ON DELETE SET NULL,
    receipt_number VARCHAR(60) NOT NULL UNIQUE,
    session_label VARCHAR(30) NOT NULL,
    term_label VARCHAR(30) NOT NULL,
    amount_paid NUMERIC(12, 2) NOT NULL,
    payment_method VARCHAR(40) DEFAULT 'Bank Transfer', -- Cash | Bank Transfer | POS | Cheque
    reference_code VARCHAR(100),
    notes TEXT,
    recorded_by_bursar_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    paid_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS fee_reminders (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    channel VARCHAR(20) NOT NULL, -- WHATSAPP | SMS
    recipient_phone VARCHAR(40) NOT NULL,
    balance_at_reminder NUMERIC(12, 2) DEFAULT 0,
    message_preview TEXT,
    delivery_status VARCHAR(25) DEFAULT 'DISPATCHED', -- DISPATCHED | LAUNCHED | SENT | FAILED
    sent_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- School Notices / Calendar & Audit Trail
CREATE TABLE IF NOT EXISTS school_notices (
    id SERIAL PRIMARY KEY,
    school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    body TEXT NOT NULL,
    audience VARCHAR(40) DEFAULT 'ALL', -- ALL | STAFF | PARENTS | STUDENTS
    event_date VARCHAR(30),
    created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id SERIAL PRIMARY KEY,
    school_id INTEGER REFERENCES schools(id) ON DELETE CASCADE,
    actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_role VARCHAR(30),
    action VARCHAR(80) NOT NULL,
    entity_type VARCHAR(60) NOT NULL,
    entity_id VARCHAR(60),
    details TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_school_role ON users(school_id, role);
CREATE INDEX IF NOT EXISTS idx_students_school_class ON students(school_id, class_id);
CREATE INDEX IF NOT EXISTS idx_gate_logs_school_date ON staff_gate_logs(school_id, log_date);
CREATE INDEX IF NOT EXISTS idx_class_logs_school_date_teacher ON class_session_logs(school_id, log_date, teacher_id);
CREATE INDEX IF NOT EXISTS idx_cbt_tests_school_class ON cbt_tests(school_id, class_id);
CREATE INDEX IF NOT EXISTS idx_fee_accounts_school_student ON student_fee_accounts(school_id, student_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_school_created ON audit_logs(school_id, created_at);