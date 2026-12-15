"""Comprehensive tests for absent-first attendance, atomicity, duplicate prevention, and calculations."""
from tests.conftest import get_token_for
from app.models.user import StudentProfile
from app.models.timetable import TimetableEntry
from app.models.attendance import AttendanceSession, AttendanceRecord
from app.services.attendance_service import AttendanceService
from app.extensions import db


def test_absent_first_attendance_submission(client, init_database):
    """
    CRITICAL TEST:
    Class has 20 eligible students.
    Faculty submits 3 absent student IDs.
    Verifies:
      - 3 students recorded as ABSENT in PostgreSQL/SQLite
      - 17 students recorded as PRESENT in PostgreSQL/SQLite
      - Exactly 20 attendance records created
      - Attendance percentage is 85%
      - Verified against database records directly.
    """
    token = get_token_for(client, "faculty1@test.edu", "Faculty@123")
    
    # Get entry 1 (taught by faculty 1)
    entry = TimetableEntry.query.filter_by(day_of_week="Monday").first()
    assert entry is not None

    # Get first 3 students to mark absent
    students = StudentProfile.query.filter_by(class_id=entry.class_id).all()
    assert len(students) == 20

    absent_ids = [students[0].id, students[1].id, students[2].id]

    payload = {
        "date": "2025-10-13",
        "absent_student_ids": absent_ids,
        "notes": "Regular lecture on Algorithms"
    }

    res = client.post(
        f"/api/v1/faculty/lectures/{entry.id}/attendance",
        json=payload,
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 201
    data = res.get_json()["data"]["attendance_session"]

    # 1. Check API response values
    assert data["total_students"] == 20
    assert data["absent_count"] == 3
    assert data["present_count"] == 17
    assert data["attendance_percentage"] == 85.0

    # 2. Directly verify database records
    session = AttendanceSession.query.filter_by(timetable_entry_id=entry.id, lecture_date="2025-10-13").first()
    assert session is not None
    assert session.status == "FINALIZED"

    records = AttendanceRecord.query.filter_by(session_id=session.id).all()
    assert len(records) == 20

    absent_records = [r for r in records if r.status == "ABSENT"]
    present_records = [r for r in records if r.status == "PRESENT"]

    assert len(absent_records) == 3
    assert len(present_records) == 17

    db_absent_student_ids = {r.student_id for r in absent_records}
    assert db_absent_student_ids == set(absent_ids)


def test_prevent_duplicate_attendance_submission(client, init_database):
    """Submitting attendance twice for the same scheduled lecture date must fail with 409 Conflict."""
    token = get_token_for(client, "faculty1@test.edu", "Faculty@123")
    entry = TimetableEntry.query.filter_by(day_of_week="Monday").first()

    payload = {"date": "2025-10-13", "absent_student_ids": []}

    # First submission -> 201 Created
    res1 = client.post(f"/api/v1/faculty/lectures/{entry.id}/attendance", json=payload, headers={"Authorization": f"Bearer {token}"})
    assert res1.status_code == 201

    # Second submission for same lecture & date -> 409 Conflict
    res2 = client.post(f"/api/v1/faculty/lectures/{entry.id}/attendance", json=payload, headers={"Authorization": f"Bearer {token}"})
    assert res2.status_code == 409
    assert "already been submitted" in res2.get_json()["message"]


def test_unauthorized_faculty_cannot_mark_attendance(client, init_database):
    """Faculty 2 cannot submit attendance for Faculty 1's scheduled lecture."""
    # Log in as Faculty 2
    token_f2 = get_token_for(client, "faculty2@test.edu", "Faculty@123")
    
    # Entry 1 belongs to Faculty 1
    entry_f1 = TimetableEntry.query.filter_by(day_of_week="Monday").first()

    payload = {"date": "2025-10-13", "absent_student_ids": []}
    res = client.post(
        f"/api/v1/faculty/lectures/{entry_f1.id}/attendance",
        json=payload,
        headers={"Authorization": f"Bearer {token_f2}"}
    )
    assert res.status_code == 403
    assert "not assigned" in res.get_json()["message"].lower()


def test_invalid_student_id_rejected(client, init_database):
    """Submitting an absent ID that does not belong to the class must be rejected with 400."""
    token = get_token_for(client, "faculty1@test.edu", "Faculty@123")
    entry = TimetableEntry.query.filter_by(day_of_week="Monday").first()

    # Pass invalid student ID (e.g. 99999)
    payload = {"date": "2025-10-13", "absent_student_ids": [99999]}
    res = client.post(
        f"/api/v1/faculty/lectures/{entry.id}/attendance",
        json=payload,
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 400
    assert "Invalid student IDs" in res.get_json()["message"]


def test_attendance_shortage_calculation_math():
    """
    Verifies attendance shortage calculator formula:
    (P + x) / (T + x) >= R  ==> x = ceil((R*T - P) / (1 - R))
    """
    # Example 1: Total = 10, Present = 6 (60%). Target = 75% (0.75).
    # Numerator: 0.75*10 - 6 = 7.5 - 6 = 1.5
    # Denominator: 1 - 0.75 = 0.25
    # x = 1.5 / 0.25 = 6 classes needed!
    # Verification: (6 + 6) / (10 + 6) = 12 / 16 = 75% exactly!
    calc = AttendanceService.calculate_shortage(present=6, total=10, target_threshold=75.0)
    assert calc["classes_needed"] == 6
    assert calc["already_satisfied"] is False

    # Example 2: Total = 20, Present = 18 (90%). Target = 75%.
    # Already above threshold -> 0 classes needed
    calc2 = AttendanceService.calculate_shortage(present=18, total=20, target_threshold=75.0)
    assert calc2["classes_needed"] == 0
    assert calc2["already_satisfied"] is True


def test_students_sorted_serially_by_numeric_roll_number(client, init_database):
    """Verifies students are sorted numerically (1, 2, ..., 10, 11, 12) instead of lexicographically."""
    from app.extensions import db

    students = StudentProfile.query.order_by(StudentProfile.id.asc()).all()
    # Reassign first 12 students roll numbers "12" down to "1" in reverse DB ID order
    for idx, stu in enumerate(students[:12]):
        stu.roll_number = str(12 - idx)
    db.session.commit()

    admin_token = get_token_for(client, "admin@test.edu", "Admin@123")
    admin_res = client.get(
        "/api/v1/admin/students",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_res.status_code == 200
    admin_rolls = [s["roll_number"] for s in admin_res.get_json()["data"]["students"][:12]]
    assert admin_rolls == [str(i) for i in range(1, 13)]

    fac_token = get_token_for(client, "faculty1@test.edu", "Faculty@123")
    entry = TimetableEntry.query.filter_by(day_of_week="Monday").first()
    roster_res = client.get(
        f"/api/v1/faculty/lectures/{entry.id}/students?date=2026-10-26",
        headers={"Authorization": f"Bearer {fac_token}"},
    )
    assert roster_res.status_code == 200
    roster_rolls = [s["roll_number"] for s in roster_res.get_json()["data"]["students"][:12]]
    assert roster_rolls == [str(i) for i in range(1, 13)]


def test_edit_marked_attendance_and_history_missed_dates(client, init_database):
    """
    Verifies:
    1) Faculty history lists both NOT_MARKED past dates and MARKED dates.
    2) Faculty can mark a forgotten past date afterwards.
    3) Faculty can edit already marked attendance via PUT.
    """
    token = get_token_for(client, "faculty1@test.edu", "Faculty@123")
    headers = {"Authorization": f"Bearer {token}"}
    entry = TimetableEntry.query.filter_by(day_of_week="Monday").first()
    students = StudentProfile.query.order_by(*StudentProfile.roll_sort_clauses()).all()

    # Check history over last 14 days -> Monday slot(s) should appear as NOT_MARKED / PENDING
    hist_res = client.get("/api/v1/faculty/history?days=14", headers=headers)
    assert hist_res.status_code == 200
    hist_data = hist_res.get_json()["data"]
    assert hist_data["summary"]["not_marked_count"] >= 1
    unmarked_item = next(
        item for item in hist_data["schedule_log"]
        if item["timetable_entry_id"] == entry.id and not item["is_marked"]
    )
    past_date = unmarked_item["lecture_date"]

    # Mark forgotten attendance for that past date
    mark_res = client.post(
        f"/api/v1/faculty/lectures/{entry.id}/attendance",
        headers=headers,
        json={
            "date": past_date,
            "absent_student_ids": [students[0].id],
            "notes": "Marked later",
        },
    )
    assert mark_res.status_code == 201
    assert mark_res.get_json()["data"]["attendance_session"]["absent_count"] == 1

    # History now shows that exact date as MARKED
    hist_res2 = client.get("/api/v1/faculty/history?days=14", headers=headers)
    assert hist_res2.status_code == 200
    marked_item = next(
        item for item in hist_res2.get_json()["data"]["schedule_log"]
        if item["timetable_entry_id"] == entry.id and item["lecture_date"] == past_date
    )
    assert marked_item["is_marked"] is True
    assert marked_item["mark_status"] == "MARKED"

    # Edit the already marked attendance (switch absent from student 0 to students 1 & 2)
    edit_res = client.put(
        f"/api/v1/faculty/lectures/{entry.id}/attendance",
        headers=headers,
        json={
            "date": past_date,
            "absent_student_ids": [students[1].id, students[2].id],
            "notes": "Updated after correction",
        },
    )
    assert edit_res.status_code == 200
    updated_sess = edit_res.get_json()["data"]["attendance_session"]
    assert updated_sess["absent_count"] == 2
    assert updated_sess["present_count"] == len(students) - 2
    assert updated_sess["submission_notes"] == "Updated after correction"

    # Student 0 is now PRESENT, Student 1 is ABSENT
    rec_map = {r["student_id"]: r["status"] for r in updated_sess["records"]}
    assert rec_map[students[0].id] == "PRESENT"
    assert rec_map[students[1].id] == "ABSENT"
    assert rec_map[students[2].id] == "ABSENT"
