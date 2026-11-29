# Lumen LMS

A learning management system for a university Deep Learning course. Teachers create courses, enroll students, publish assignments with reference files, review and preview submissions, and grade them with marks and feedback. Students find and enroll in courses (directly or with an enrollment code), see the work for their courses, submit PDF or DOCX files, and get their grades and feedback back.

This is the **foundation** of the project "AI-Powered LMS with Assignment Similarity Detection". It has **no AI, ML or similarity features** on purpose. The submission pipeline is built so those can be added later (see [Future AI integration](#future-ai-integration)).

| Layer    | Technology |
|----------|------------|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 3, React Router 6, Lucide icons |
| Backend  | Python 3.11+, FastAPI, SQLAlchemy 2, Pydantic 2, Alembic |
| Database | SQLite (one file, `backend/data/lms.db`) |
| Auth     | Argon2id password hashes, server-side sessions in httpOnly cookies |

---

## Quick start (Windows)

**Easiest:** unzip the project and double-click `start-windows.bat`. It checks for Python and Node.js, installs packages, creates the database (adding demo accounts on the first run and printing their passwords), starts both servers in their own windows and opens http://localhost:5173. Run it again any time to restart. The manual steps below do the same thing.

You need **Python 3.11 or newer** and **Node.js 20 or newer**. Check with `python --version` and `node --version`.

### 1. Backend (PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
copy .env.example .env
python -m app.cli init-db            # creates backend\data\lms.db
python -m app.cli create-teacher     # optional: teachers can also register at /teacher/register
uvicorn app.main:app --reload --port 8000
```

The API runs at http://127.0.0.1:8000. Interactive API docs are at http://127.0.0.1:8000/api/docs.

### 2. Frontend (second terminal)

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. The dev server forwards `/api` to the backend, so the browser sees a single site and the session cookie just works.

### Signing in

| Who | URL | How the account is created |
|---|---|---|
| Student | http://localhost:5173/login | Self-registration at http://localhost:5173/register |
| Teacher | http://localhost:5173/teacher/login | Self-registration at http://localhost:5173/teacher/register (**Teacher** tab → **Register as Teacher**). `create-teacher.bat` still works for creating one from the command line |

The sign-in and registration pages have a **Student / Teacher** switch, and each portal is a real route. The account's role is set by which registration form was used (`/api/auth/register` always creates a student, `/api/auth/register/teacher` always creates a teacher); any `role` sent in a request body is ignored, and the role can't be changed later through the profile. The server checks the account's stored role against the portal. A student account is refused on Teacher sign in (and the reverse) even with the right password, and no session is created. The role a user gets always comes from the database, never from the browser.

### Optional: demo data

```powershell
python -m app.cli seed-demo
```

This adds one demo teacher (`dr.imran.malik@faculty.example.edu`), a course **CS-471 Deep Learning** with three enrolled students, and four published assignments. **Random passwords are printed once in the terminal.** Skip this step if you want an empty system.

### macOS / Linux

Same steps. Activate the environment with `source .venv/bin/activate` and use `cp` instead of `copy`.

---

## Features

### Students
- Register (full name, email, password and confirmation, with validation and duplicate email check)
- Sign in and sign out; forgot and reset password; change password
- Dashboard: available, pending, submitted and missed counts, upcoming deadlines, recent grades, recent activity. A student who isn't in any course yet sees a notice instead of an empty list
- **Explore courses**: search courses open for enrollment by name, code or instructor, see the description, instructor, department, student and assignment counts, and **enroll** directly, or with the **enrollment code** from the instructor when the course requires one
- **My courses**: every course they're enrolled in, with how much is still to do; each course page lists its assignments. The dashboard shows the same courses
- **Unenroll** from the three-dot menu on My courses or the dashboard, or the button on the course page, after a confirmation (*Cancel* / *Confirm Unenrollment*). Past submissions, grades and feedback are kept and stay viewable (read-only); new submissions are refused. They can enroll again later if the course is still open (with the code, if it needs one)
- Sees only **published** assignments from courses they are **enrolled** in
- Assignment list with filters (All, To do, Submitted, Missed), search, course code and marks
- Assignment detail: course, description, detailed instructions, maximum marks, accepted file types, deadline in local time, reference files to preview or download, status, own submission history, and the grade card once released
- Upload a file of the types the teacher allowed for that assignment (PDF and/or DOCX; drag and drop or browse). Confirmation screen shows the stored details
- Resubmit before the deadline (up to 5 attempts). Every attempt is kept and the latest one counts. Resubmission locks once the work is graded
- **Grades** page: released marks, percentage and teacher feedback for every graded assignment, with an average
- My submissions: full history, filter to the latest attempt per assignment, download own files
- Profile: view and update name and email

### Teachers
- Dedicated **Teacher sign in** at `/teacher/login`. Signing out or an expired session returns teachers there
- **Register as Teacher** at `/teacher/register`: full name, email, password and confirmation, and an optional department. No approval or invitation is needed. The new teacher lands on the Teacher Dashboard. Forgot password and reset work from the Teacher sign in page and return there afterwards. `create-teacher.bat` remains as a command-line alternative
- Dashboard: students, courses, work that **needs grading**, drafts, recent submissions, upcoming deadlines and quick actions
- **Courses**: create, edit and delete courses (code, name, description) with **Enrollment Settings**: *Allow students to enroll* (on by default; when off the course is hidden from Explore Courses) and *Require enrollment code* (off by default; when on the teacher sets a code such as `DSA2026`, case-insensitive, 4–32 letters, numbers, `-` or `_`). The code can be changed any time; it's stored as an Argon2id hash, so it is never shown again, even to the teacher. Course pages show the enrollment status and how many students are enrolled. Students who unenroll or are removed move to a **No longer enrolled** list on the course page, with the date; they don't count toward the enrolled total, and their work and grades stay on each assignment's roster (marked *no longer enrolled*). Teachers can also add students to a course **by the email they registered with** (paste several at once), or pick from students already in your other classes, and remove them from the roster. A course with assignments can't be deleted until they are moved or removed
- **Assignments**: course, title, description, detailed instructions, due date and time, maximum marks (1–1000), accepted file types (PDF, DOCX), accept late submissions, and up to 5 optional reference files (PDF, DOCX, PPTX, XLSX, ZIP). Creation and publish dates are recorded
- **Draft / publish / unpublish**: drafts and unpublished assignments are invisible to students (the server returns 404 to them). Edit and delete with confirmation; deleting removes submissions, grades and stored files
- **Assignment page with roster**: every enrolled student with their state (**Submitted, Late, Not submitted, Missing, Graded**), filters for Needs grading, Graded, Not submitted and Late, completion progress and an average mark
- **Grading**: preview PDFs in the browser or download, enter marks out of the maximum and written feedback, then **Save as in review** (hidden from the student) or **Release grade** (visible to the student). Grades can be edited later. The server rejects marks above the maximum and lowering an assignment's maximum below an existing grade
- Submissions: filter by assignment, latest attempt or all attempts, search, download, grade column
- Submission detail: student, file, size, type, attempt, on-time or late timing, SHA-256 hash, all attempts by that student, preview button and grading panel
- **Students**: the students in your classes (enrolled in one of your courses or who submitted to you), with course tags. Because anyone can register as a teacher, teachers never see the full list of registered students; a student page with completion and performance across your assignments (submitted, missing, graded, average), and enroll into a course from there
- Profile and change password

### Access rules (enforced on the server)
- Every `/api/student/*` route requires a signed-in **student**, and every `/api/teacher/*` route requires a **teacher**. A wrong role gets `403` and no session gets `401`
- Teachers only see and change **their own** courses, assignments, attachments, grades and the submissions to them. Another teacher's IDs return `404`
- A teacher can only grade a student who is enrolled in the course or who has submitted
- Students only see published assignments in courses they are enrolled in, only **their own** files and grades, and only grades that have been released
- Every rule above is checked on each API request, so typing a URL directly or calling the API by hand does not get around it (covered by the tests)
- Frontend route guards redirect for convenience, but security does not depend on them

---

## Project structure

```
backend/
  app/
    main.py              FastAPI app, middleware, error format, /api/config
    cli.py               init-db, create-teacher, seed-demo
    core/
      config.py          Settings from environment / .env
      database.py        Engine, session, SQLite pragmas (foreign keys, WAL)
      security.py        Argon2id hashing, random tokens, token hashing
      deps.py            Current session/user, role guards
      time.py            UTC helpers
    models/              SQLAlchemy models (users, assignments, submissions, auth)
    schemas/             Pydantic request/response models and validation rules
    routers/
      auth.py            register, login, logout, me, forgot/reset password
      users.py           profile update, change password
      student.py         student dashboard, assignments, submissions, downloads
      teacher.py         teacher dashboard, assignment CRUD, submissions, students
    services/
      storage.py         File validation and disk storage
      submissions.py     Submission rules (deadline, attempts) + extension hook
      email.py           SMTP delivery
  alembic/               Database migrations
  tests/                 pytest suite (auth, permissions, uploads, CRUD)
frontend/
  src/
    lib/api.ts           Central API client (all HTTP calls live here)
    lib/auth.tsx         Session state, login/logout, 401 handling
    lib/config.tsx       Limits loaded from /api/config
    components/ui/       Design system: buttons, fields, badges, tables, dialogs, toasts
    components/layout/   App shell (sidebar, mobile drawer), auth layout, route guards
    pages/auth|student|teacher|shared/
```

---

## Database

SQLite with foreign keys on. Every timestamp is stored in UTC, and the frontend shows it in the viewer's local time zone.

| Table | Purpose | Key columns and constraints |
|---|---|---|
| `users` | Students and teachers | `email` unique (stored lower-case), `role` in (`student`, `teacher`), `password_hash` (Argon2id), `department` (optional, teachers), `is_active`, `created_at`, `updated_at` |
| `courses` | A teacher's class | `teacher_id` → `users.id` (CASCADE), `code`, `name`, `description`, unique (`teacher_id`, `code`) |
| `courses` (enrollment) | Self-enrollment settings | `enrollment_open` (bool), `enrollment_code_hash` (Argon2id, never returned by the API) |
| `enrollment_attempts` | Wrong enrollment codes, for throttling | `course_id`, `student_id`, `created_at` |
| `course_enrollments` | Students in a course (self-enrolled or added by the teacher). `status` in (`active`, `left`, `removed`), `ended_at`. Leaving only changes the status; enrolling again reactivates the same row, so there's one record per student and course | `course_id` (CASCADE), `student_id` (CASCADE), unique (`course_id`, `student_id`), `enrolled_at` |
| `assignments` | Work set by a teacher | `teacher_id` → `users.id` (RESTRICT), `course_id` → `courses.id` (RESTRICT), `title` (3–200 chars), `description`, `instructions`, `deadline`, `max_marks` (1–1000), `allowed_file_types` (`pdf,docx`), `allow_late_submissions`, `is_published`, `published_at`, `created_at` |
| `assignment_attachments` | Reference files | `assignment_id` (CASCADE), `file_name`, `file_path`, `file_size`, `content_type` |
| `grades` | One grade per student per assignment | `assignment_id` (CASCADE), `student_id` (CASCADE), unique pair, `submission_id` (SET NULL), `marks`, `feedback`, `status` in (`in_review`, `graded`), `graded_by_id`, `graded_at`, `released_at` |
| `submissions` | One row per uploaded attempt | `student_id` → `users.id` (CASCADE), `assignment_id` → `assignments.id` (CASCADE), `attempt` ≥ 1, unique (`student_id`, `assignment_id`, `attempt`), `file_name` (original), `file_path` (unique, relative to upload dir), `file_size` > 0, `content_type`, `sha256`, `status` in (`submitted`, `late`), `submitted_at` |
| `password_reset_tokens` | Reset links | `token_hash` (SHA-256, unique), `expires_at`, `used_at` |
| `auth_sessions` | Login sessions | `token_hash` (SHA-256, unique), `expires_at`, `revoked_at`, `last_used_at`, `user_agent` |
| `login_attempts` | Failed sign-ins for throttling | `email`, `ip_address`, `created_at` |
| `registration_attempts` | New accounts, for sign-up throttling | `ip_address`, `created_at` |

**Changes from the suggested schema**

- `auth_sessions.refresh_token_hash` is named `token_hash`. The design uses one opaque session token instead of JWT access and refresh tokens. That keeps it simple and lets sign-out and password changes revoke a session immediately on the server.
- `submissions` has extra columns. `attempt` keeps resubmissions as history instead of overwriting. `file_size`, `content_type` and `sha256` let a future analysis service process files without opening the upload request again. The `sha256` column also detects byte-identical files.
- `assignments.allow_late_submissions` lets a teacher keep an assignment open after its deadline. Those submissions are stored with status `late`.
- `users.is_active` makes it possible to disable an account without deleting its history.
- `login_attempts` is new. It supports brute-force throttling.

**Files** are saved under `backend/data/uploads/assignment_<id>/<random>.pdf|docx`. The database keeps only the path and metadata, never the file contents. Original file names are only shown to users and are never used as paths.

**Migrations.** `python -m app.cli init-db` runs `alembic upgrade head` (`start-windows.bat` does this on every start). Migration `0002_courses_grading` upgrades an existing database in place: for each teacher it creates a course **GEN · General**, moves their existing assignments into it, marks those assignments published, and enrolls all existing students, so nothing disappears for anyone. Migration `0003_teacher_signup` adds `users.department` and the `registration_attempts` table. Migration `0004_course_self_enrollment` adds the enrollment settings; **existing courses start with enrollment closed**, so a teacher opens them from Enrollment settings when ready. Migration `0005_enrollment_status` adds the enrollment status; every existing enrollment becomes `active`. After changing a model, create a migration:

```powershell
alembic revision --autogenerate -m "describe change"
python -m app.cli init-db
```

**Persistence.** Data lives in `backend/data/` and survives restarts. To start over, stop the server, delete `backend/data/`, and run `init-db` again.

---

## Authentication and security

- **Passwords** are hashed with Argon2id (`argon2-cffi`, RFC 9106 defaults). Rules: 8 to 128 characters, with at least one letter and one number. The frontend and backend check the same rules.
- **Sessions.** Signing in creates 256 bits of random token, stored only as a SHA-256 hash in `auth_sessions`. The browser keeps it in an `httpOnly`, `SameSite=Lax` cookie, which JavaScript can't read. Sessions last `SESSION_DAYS` (7 by default). Sign-out revokes the session on the server.
- **CSRF.** On top of `SameSite=Lax`, every POST, PUT or DELETE to `/api` must carry the header `X-Requested-With: XMLHttpRequest`. Browsers won't send that header from another site.
- **Brute force.** After 5 failed sign-ins for an email within 15 minutes, further attempts get `429`. Unknown emails and wrong passwords return the same message, and a dummy hash keeps response times similar.
- **Password reset tokens** are random, stored hashed, expire after `RESET_TOKEN_MINUTES` (30), and work only once. Asking for a new link cancels older ones. A successful reset signs the user out on every device.
- **Changing your password** needs the current one and signs out all other devices.
- **Uploads** must have a `.pdf` or `.docx` extension, **and** the content must match. A PDF must start with `%PDF-`, and a DOCX must be a ZIP that contains `word/document.xml`. Size is checked while the file streams in. Files are stored under random names, and downloads re-check who owns them.
- **Secrets and config** come from environment variables (`backend/.env`). Nothing secret is in the code. Session tokens are random, so there is no signing key to manage.
- Security headers: `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `Cache-Control: no-store` on auth responses.

### Password reset email

| Setup | What the user sees |
|---|---|
| `SMTP_HOST` and `SMTP_FROM` set | "If an account exists for that email, we've sent a link…" and the email is really sent |
| No SMTP, `RESET_LINK_CONSOLE_FALLBACK=true`, not production | The page says email isn't configured and that the link was **printed in the backend console**. For local development only |
| No SMTP and no fallback | The page says plainly that reset emails aren't set up and **nothing was sent**, and to contact the administrator |

The app never claims an email was sent when it wasn't. The answer is the same whether or not the address has an account, so the page can't be used to discover accounts.

To use Gmail, set `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USERNAME` to your address, `SMTP_PASSWORD` to a Google **App Password**, and `SMTP_FROM` to your address.

---

## Upload limit

The limit is set in one place, `MAX_UPLOAD_MB` in `backend/.env` (default **10 MB**). The backend enforces it, and the frontend reads it from `GET /api/config`, so the upload screen always shows and checks the same number. Submissions accept PDF and DOCX (each assignment picks which). Reference files also accept PPTX, XLSX and ZIP. Every file is checked by its content, not only its extension.

---

## Environment variables

See `backend/.env.example`, which has a comment on each variable. The main ones:

| Variable | Default | Meaning |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` hides the API docs and turns off the console reset fallback |
| `DATABASE_URL` | `sqlite:///backend/data/lms.db` | SQLAlchemy URL |
| `UPLOAD_DIR` | `data/uploads` | Where submission files are stored |
| `MAX_UPLOAD_MB` | `10` | Upload size limit |
| `FRONTEND_URL` | `http://localhost:5173` | Used for CORS and for reset links |
| `SESSION_DAYS` | `7` | How long a sign-in lasts |
| `COOKIE_SECURE` | `false` | Set `true` when served over HTTPS |
| `RESET_TOKEN_MINUTES` | `30` | How long a reset link is valid |
| `RESET_LINK_CONSOLE_FALLBACK` | `false` | Dev only: print reset links when SMTP is off (`.env.example` turns it on) |
| `SMTP_*` | empty | Email delivery |

`frontend/.env.example` covers the two optional frontend variables.

---

## API overview

All routes are under `/api`. Errors come back as `{"detail": "message", "errors": {"field": "message"}}`.

| Method | Path | Who |
|---|---|---|
| GET | `/config`, `/health` | public |
| POST | `/auth/register` (student), `/auth/register/teacher` (teacher), `/auth/login`, `/auth/logout` | public |
| GET | `/auth/me` | signed in |
| POST | `/auth/forgot-password`, `/auth/reset-password` | public |
| GET | `/auth/reset-password/validate?token=` | public |
| PUT | `/users/me` | signed in |
| POST | `/users/me/password` | signed in |
| GET | `/student/dashboard`, `/student/assignments`, `/student/assignments/{id}`, `/student/grades` | student |
| GET | `/student/courses?q=` (Explore), `/student/courses/mine` (My courses) | student |
| GET | `/student/courses/{id}` | student (enrolled, or course open for enrollment) |
| GET | `/student/courses/{id}/assignments` | student (enrolled) |
| POST | `/student/courses/{id}/enroll` `{"code": "..."}` | student; checks open enrollment, the code, duplicates |
| DELETE | `/student/courses/{id}/enroll` | student; only ever their own enrollment |
| GET | `/student/assignments/{id}/attachments/{file_id}` | student (enrolled) |
| GET / POST | `/student/assignments/{id}/submissions` | student (enrolled) |
| GET | `/student/submissions`, `/student/submissions/{id}/file?inline=` | student (owner) |
| GET | `/teacher/dashboard`, `/teacher/students`, `/teacher/students/{id}` | teacher |
| GET / POST | `/teacher/courses` | teacher |
| GET / PUT / DELETE | `/teacher/courses/{id}` | teacher (owner) |
| GET / POST | `/teacher/courses/{id}/students?status=active\|former` | teacher (owner) |
| DELETE | `/teacher/courses/{id}/students/{student_id}` | teacher (owner) |
| GET / POST | `/teacher/assignments?course_id=` | teacher |
| GET / PUT / DELETE | `/teacher/assignments/{id}` | teacher (owner) |
| POST | `/teacher/assignments/{id}/publish`, `/teacher/assignments/{id}/unpublish` | teacher (owner) |
| GET / POST | `/teacher/assignments/{id}/attachments` | teacher (owner) |
| GET / DELETE | `/teacher/assignments/{id}/attachments/{file_id}` | teacher (owner) |
| GET | `/teacher/assignments/{id}/roster` | teacher (owner) |
| PUT | `/teacher/assignments/{id}/grades/{student_id}` | teacher (owner) |
| GET | `/teacher/submissions?assignment_id=&student_id=&latest_only=` | teacher |
| GET | `/teacher/submissions/{id}`, `/teacher/submissions/{id}/file?inline=` | teacher (owner) |

---

## Text similarity engine (Module A)

The engine in `backend/app/engine` needs extra packages. It supports **Python 3.10–3.13** (the versions its pinned packages support). The main LMS app still requires Python 3.11 or newer, so use **3.11–3.13** to run both in one environment.

From the `backend` folder, with the virtual environment active:

```powershell
pip install -r requirements-engine.txt
```

`requirements-dev.txt` already includes these packages, so you don't need this step if you installed it.

### Clough dataset

Put the Clough dataset in `backend/data/engine/clough`. Subfolders are fine. This folder is ignored by Git, so each person adds their own copy. It needs:

- the answer files (`*_task[a-e].txt`)
- the source files (`orig_task[a-e].txt`)
- a plain-text `file_information*` file that gives each answer's file name and category (`non`, `heavy`, `light` or `cut`) on one line. If yours is a spreadsheet, export it as tab-separated text

### Run the experiments

Run both from the `backend` folder:

```powershell
# TF-IDF baseline on MRPC
python -m app.engine.evaluation.tfidf_baseline

# Text-cleaning ablation on Clough
python -m app.engine.evaluation.clough_ablation
```

The first TF-IDF run needs internet access to download MRPC to `backend/data/engine/mrpc`. The experiments overwrite `tfidf_baseline.json` and `clough_cleaning_ablation.csv` in `backend/results/`.

---

## Testing

```powershell
cd backend
pip install -r requirements-dev.txt
python -m pytest
```

The 54 backend tests cover:
- registration validation, duplicate emails, Argon2id hashing
- teacher self-registration: teacher role assigned, `role` field ignored, validation, duplicates across roles, rate limiting, password reset, and no way to change role through the profile
- unenrollment: history kept (submissions, grades, feedback), read-only access to own past work, submitting refused, counts updated, re-enrolling reuses the single record, code and closed-course rules on rejoin, teacher removal recorded, and only the student themselves can unenroll
- course self-enrollment: open course, code-protected course (wrong code refused, case-insensitive match), codes never in any API response and stored hashed, wrong-code throttling, closed courses hidden and refused, duplicates refused, teachers changing codes and settings, and only students able to enroll
- sign-in portal checks (a student refused on the teacher portal and the reverse), sign-in throttling, sign-out revoking the session on the server, the CSRF header check
- change password, profile updates
- reset tokens: single use, expiry, newer links cancelling older ones, and "unavailable" mode
- role restrictions both ways, and teachers isolated from each other's assignments
- assignment CRUD and validation
- courses and enrollment, teachers isolated from each other's courses and rosters
- drafts and unpublished work hidden from students, unenrolled students locked out
- per-assignment file types, reference attachments, inline PDF preview
- grading: in review vs released, marks above the maximum rejected, resubmission locked after grading, missing work, students only seeing their own released grades
- uploads: wrong type, fake PDF or DOCX, empty file, too large, late and closed deadlines, resubmissions
- downloads only by the owner, and cascading deletes that remove the files too

The frontend passes `npm run build`, which includes the TypeScript check. It was also tested end to end in a real browser. That run registered a student, submitted, resubmitted and made a late submission, edited the profile, changed and reset the password, and signed out. It then signed in as a teacher, created, edited and deleted an assignment, reviewed and downloaded submissions, and checked the students list. A second browser run used a new teacher created with the CLI and two separately registered students: it created a course, enrolled both students, saved a draft with a reference file, published it, submitted as one student, filtered the roster, previewed the PDF, saved a grade in review and then released it, and checked that the other student could see neither the grade nor the file. A third run registered a teacher through **Register as Teacher**, signed out and back in, was refused on Student sign in, reset the password from the teacher portal, and enrolled a newly registered student by email. A fourth run covered self-enrollment: a teacher created an open course, a code-protected course and a closed one; a student searched, enrolled directly in the open course, was refused with a wrong code and then enrolled with the right one; a second student's direct API attempts without a code, with a wrong code or on the closed course were all refused; the teacher changed the code and then closed enrollment. A fifth run followed the unenroll workflow: explore, enroll, submit and get graded, unenroll with a confirmation, check the count and the teacher's view, check the work and grade were kept, and enroll again. Mobile layouts were checked as well.

---

## Production build (optional)

```powershell
cd frontend
npm run build      # outputs frontend/dist
npm run preview    # serves dist on :5173 and proxies /api to the backend
```

For a real deployment, put both behind one reverse proxy on HTTPS: `/` serves `frontend/dist` and `/api` goes to uvicorn. Then set `COOKIE_SECURE=true`, `ENVIRONMENT=production` and SMTP credentials. Nothing is deployed by this project.

---

## Future AI integration

There is no AI code in the project yet. These parts are ready for it:

- **One hook for new submissions.** `app/services/submissions.py → on_submission_created()` runs after a submission is saved, and does nothing today. A similarity service can queue work from there without changing the upload endpoint.
- **Submissions are self-contained.** Each row has the stored file path, content type, size and SHA-256, so a background worker can find and read files without involving the API.
- **Storage is separate.** `services/storage.py` owns file paths, so moving to object storage or adding text extraction is a change in one place.
- **Results get their own table.** A future `similarity_reports` table (`submission_id` → `submissions.id`) can hold analysis output, with no changes to existing tables. A teacher page such as `/teacher/submissions/:id/report` fits next to the existing submission detail page.
- **The frontend isn't tied to a model.** It only talks to `lib/api.ts`. A future report endpoint gets one new function there and one new page.

---

## Limitations and next steps

- **Enrollment history** keeps the latest stint only: re-enrolling resets the enrollment date, and earlier leave dates aren't kept.
- **Codes can't be shown again.** Because only a hash is stored, a teacher who forgets a code sets a new one.
- **One grade per student per assignment.** There are no rubrics, grade export (CSV) or weighted course totals yet.
- **No in-app notifications or emails** when work is published or graded.
- **Preview** opens PDFs in the browser. DOCX files are downloaded.
- **Email** needs SMTP credentials. Without them, reset links work only through the development console fallback.
- **Anyone can register as a teacher.** That is the intended setup for this project. A teacher only sees students they enroll by email or who submit to them, and only their own courses and assignments. There is no admin interface or teacher verification; add email verification or an approval step before running this on the public internet.
- **Throttling**: failed sign-ins are limited per email address, and new accounts to 30 per IP address per hour (`REGISTER_MAX_PER_IP`, `REGISTER_WINDOW_MINUTES`), and wrong enrollment codes to 5 per student per course per 15 minutes (`ENROLL_CODE_MAX_ATTEMPTS`, `ENROLL_CODE_WINDOW_MINUTES`). That is enough for a course project but not hardened for the public internet.
- **No virus scanning** of uploads. Only the type, structure and size are checked.
- **SQLite** suits a single server. For many concurrent users, switch `DATABASE_URL` to PostgreSQL (the models are compatible; check the migration first).
- **Light theme only.**
