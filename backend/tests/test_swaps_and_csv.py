"""Unit and integration tests for lecture swapping and CSV bulk imports."""
import json
import io
from datetime import date
from app.models.timetable import TimetableEntry, LectureSwap
from app.models.user import User, StudentProfile, FacultyProfile


def login(client, email, password):
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    return resp.json["data"]["access_token"]


def test_lecture_swap_workflow(client, init_database):
    """Verifies that faculty can request a lecture swap, colleague accepts, and colleague can take attendance."""
    # Login as Faculty 1 (Prof. Turing)
    f1_token = login(client, "faculty1@test.edu", "Faculty@123")
    f1_headers = {"Authorization": f"Bearer {f1_token}"}

    # Login as Faculty 2 (Prof. Hopper)
    f2_token = login(client, "faculty2@test.edu", "Faculty@123")
    f2_headers = {"Authorization": f"Bearer {f2_token}"}

    # Find Faculty 1's timetable entry
    t_entry = TimetableEntry.query.filter_by(day_of_week="Monday").first()
    assert t_entry is not None
    fac2 = FacultyProfile.query.filter_by(faculty_id="FAC002").first()
    assert fac2 is not None

    # Step 1: Faculty 1 requests swap for next Monday
    # Target date that is a Monday (e.g. 2026-10-26)
    target_date = "2026-10-26"  # 2026-10-26 is a Monday
    req_res = client.post(
        "/api/v1/faculty/swaps",
        headers=f1_headers,
        json={
            "timetable_entry_id": t_entry.id,
            "substitute_faculty_id": fac2.id,
            "target_date": target_date,
            "reason": "Attending CS Conference",
            "notes": "Please cover Chapter 4",
        },
    )
    assert req_res.status_code == 201
    swap_id = req_res.json["data"]["swap"]["id"]

    # Step 2: Faculty 2 checks incoming swaps
    swaps_res = client.get("/api/v1/faculty/swaps", headers=f2_headers)
    assert swaps_res.status_code == 200
    incoming = swaps_res.json["data"]["incoming"]
    assert any(s["id"] == swap_id and s["status"] == "PENDING" for s in incoming)

    # Step 3: Faculty 2 accepts swap
    respond_res = client.put(
        f"/api/v1/faculty/swaps/{swap_id}/respond",
        headers=f2_headers,
        json={"action": "ACCEPT", "notes": "Happy to cover!"},
    )
    assert respond_res.status_code == 200
    assert respond_res.json["data"]["swap"]["status"] == "ACCEPTED"

    # Step 4: Faculty 2 is authorized to load student roster for that lecture on target_date
    roster_res = client.get(
        f"/api/v1/faculty/lectures/{t_entry.id}/students?date={target_date}",
        headers=f2_headers,
    )
    assert roster_res.status_code == 200
    assert "students" in roster_res.json["data"]

    # Step 5: Faculty 2 submits attendance for that lecture on target_date
    att_res = client.post(
        f"/api/v1/faculty/lectures/{t_entry.id}/attendance",
        headers=f2_headers,
        json={
            "date": target_date,
            "absent_student_ids": [],
            "notes": "Conducted by substitute Prof. Hopper",
        },
    )
    assert att_res.status_code == 201


def test_lecture_swap_updates_subject_and_student_timetable(client, init_database):
    """
    Verifies that when Faculty 1 (CS301) swaps with Faculty 2 (CS302),
    accepting updates the subject to CS302 across faculty timetable,
    student timetable, and student subject-wise attendance.
    """
    from datetime import timedelta
    from app.extensions import db
    from app.models.academic import Subject, FacultySubjectAssignment, AcademicYear

    f1_token = login(client, "faculty1@test.edu", "Faculty@123")
    f1_headers = {"Authorization": f"Bearer {f1_token}"}
    f2_token = login(client, "faculty2@test.edu", "Faculty@123")
    f2_headers = {"Authorization": f"Bearer {f2_token}"}
    s1_token = login(client, "student1@test.edu", "Student@123")
    s1_headers = {"Authorization": f"Bearer {s1_token}"}

    # Find Faculty 1's Monday CS301 entry and Faculty 2's CS302 subject
    mon_entry = TimetableEntry.query.filter_by(day_of_week="Monday").first()
    fac2 = FacultyProfile.query.filter_by(faculty_id="FAC002").first()
    sub2 = Subject.query.filter_by(code="CS302").first()
    ay = AcademicYear.query.first()

    # Assign CS302 to Faculty 2 for CS-3A so colleagues endpoint & auto-resolve know their subject
    db.session.add(FacultySubjectAssignment(
        faculty_id=fac2.id,
        subject_id=sub2.id,
        class_id=mon_entry.class_id,
        academic_year_id=ay.id,
        is_active=True,
    ))
    db.session.commit()

    # Pick Monday of the current week (or upcoming Monday if today is Sunday)
    today = date.today()
    if today.weekday() == 6:
        target_monday = today + timedelta(days=1)
    else:
        target_monday = today - timedelta(days=today.weekday())
    target_date_str = target_monday.isoformat()

    # Colleagues endpoint should list Faculty 2's subjects
    col_res = client.get("/api/v1/faculty/colleagues", headers=f1_headers)
    assert col_res.status_code == 200
    fac2_data = next(c for c in col_res.json["data"]["colleagues"] if c["id"] == fac2.id)
    assert any(s["code"] == "CS302" for s in fac2_data["subjects"])

    # Faculty 1 requests swap without explicit substitute_subject_id -> auto-resolves to CS302
    req_res = client.post(
        "/api/v1/faculty/swaps",
        headers=f1_headers,
        json={
            "timetable_entry_id": mon_entry.id,
            "substitute_faculty_id": fac2.id,
            "target_date": target_date_str,
            "reason": "Workshop",
        },
    )
    assert req_res.status_code == 201
    swap_data = req_res.json["data"]["swap"]
    assert swap_data["substitute_subject_code"] == "CS302"
    swap_id = swap_data["id"]

    # Faculty 2 accepts
    acc_res = client.put(
        f"/api/v1/faculty/swaps/{swap_id}/respond",
        headers=f2_headers,
        json={"action": "ACCEPT"},
    )
    assert acc_res.status_code == 200
    assert acc_res.json["data"]["swap"]["status"] == "ACCEPTED"

    # Student timetable for this week must show CS302 & Prof. Hopper on Monday instead of CS301
    stu_tt = client.get("/api/v1/student/timetable?week_offset=0", headers=s1_headers)
    assert stu_tt.status_code == 200
    mon_slot = next(item for item in stu_tt.json["data"]["timetable"] if item["id"] == mon_entry.id)
    assert mon_slot["is_swapped"] is True
    assert mon_slot["subject_code"] == "CS302"
    assert mon_slot["subject_name"] == "Database Systems"
    assert mon_slot["faculty_name"] == "Prof. Hopper"
    assert mon_slot["original_subject_code"] == "CS301"
    assert mon_slot["original_faculty_name"] == "Prof. Turing"

    # Faculty 2's timetable shows the swapped-in Monday slot with CS302
    fac2_tt = client.get("/api/v1/faculty/timetable?week_offset=0", headers=f2_headers)
    assert fac2_tt.status_code == 200
    swapped_in = next(item for item in fac2_tt.json["data"]["timetable"] if item["id"] == mon_entry.id)
    assert swapped_in["is_substituted"] is True
    assert swapped_in["subject_code"] == "CS302"

    # Faculty 2 takes attendance -> counted under CS302, not CS301
    roster_res = client.get(
        f"/api/v1/faculty/lectures/{mon_entry.id}/students?date={target_date_str}",
        headers=f2_headers,
    )
    assert roster_res.status_code == 200
    assert roster_res.json["data"]["lecture"]["subject_code"] == "CS302"

    att_res = client.post(
        f"/api/v1/faculty/lectures/{mon_entry.id}/attendance",
        headers=f2_headers,
        json={"date": target_date_str, "absent_student_ids": []},
    )
    assert att_res.status_code == 201
    assert att_res.json["data"]["attendance_session"]["subject_code"] == "CS302"

    summary_res = client.get("/api/v1/student/attendance/summary", headers=s1_headers)
    assert summary_res.status_code == 200
    subjects = summary_res.json["data"]["summary"]["subjects"]
    assert any(s["subject_code"] == "CS302" and s["conducted"] == 1 for s in subjects)
    assert not any(s["subject_code"] == "CS301" for s in subjects)


def test_bulk_csv_student_import(client, init_database):
    """Verifies that administrator can bulk import students from a CSV string."""
    admin_token = login(client, "admin@test.edu", "Admin@123")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    csv_data = """full_name,email,roll_number,student_id,class_code,password
Devan Patel,202501100091@test.edu,CS-191,202501100091,CS-3A,Student@123
Priya Joshi,202501100092@test.edu,CS-192,202501100092,CS-3A,Student@123
"""
    data = {
        "file": (io.BytesIO(csv_data.encode("utf-8")), "students.csv"),
    }

    res = client.post(
        "/api/v1/admin/students/import-csv",
        headers=admin_headers,
        data=data,
        content_type="multipart/form-data",
    )
    assert res.status_code == 201
    assert res.json["data"]["imported_count"] == 2

    # Verify database
    u1 = User.query.filter_by(email="202501100091@test.edu").first()
    assert u1 is not None
    assert u1.role == "student"
    assert u1.student_profile is not None
    assert u1.student_profile.roll_number == "CS-191"


def test_bulk_csv_faculty_import(client, init_database):
    """Verifies that administrator can bulk import faculty from CSV."""
    admin_token = login(client, "admin@test.edu", "Admin@123")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    csv_data = """full_name,email,faculty_id,department,designation,phone,password
Dr. Raman Kumar,rkumar@test.edu,FAC099,Computer Science,Associate Professor,9988776655,Faculty@123
"""
    data = {
        "file": (io.BytesIO(csv_data.encode("utf-8")), "faculty.csv"),
    }

    res = client.post(
        "/api/v1/admin/faculty/import-csv",
        headers=admin_headers,
        data=data,
        content_type="multipart/form-data",
    )
    assert res.status_code == 201
    assert res.json["data"]["imported_count"] == 1

    u = User.query.filter_by(email="rkumar@test.edu").first()
    assert u is not None
    assert u.role == "faculty"
    assert u.faculty_profile.faculty_id == "FAC099"
