"""Timetable conflict detection and scheduling service."""
from datetime import time, datetime, date, timedelta
from app.models.timetable import TimetableEntry, LectureSwap


class TimetableService:
    @staticmethod
    def parse_time(time_val):
        """Helper to parse time string HH:MM into a time object."""
        if isinstance(time_val, time):
            return time_val
        if isinstance(time_val, str):
            parts = time_val.split(":")
            return time(int(parts[0]), int(parts[1]))
        return None

    @staticmethod
    def check_conflict(
        day_of_week: str,
        start_time_val,
        end_time_val,
        class_id: int,
        faculty_id: int,
        room_number: str = None,
        exclude_entry_id: int = None
    ):
        """
        Validates whether adding or modifying a timetable entry creates any schedule conflicts:
        1. Class conflict (Class already has a lecture during this time on this day)
        2. Faculty conflict (Faculty is already teaching another lecture during this time on this day)
        3. Room conflict (Room is already occupied during this time on this day)
        """
        start = TimetableService.parse_time(start_time_val)
        end = TimetableService.parse_time(end_time_val)

        if not start or not end:
            return False, "Invalid start or end time format."

        if start >= end:
            return False, "Lecture start time must be before end time."

        query = TimetableEntry.query.filter(
            TimetableEntry.day_of_week == day_of_week,
            TimetableEntry.is_active == True
        )
        if exclude_entry_id:
            query = query.filter(TimetableEntry.id != exclude_entry_id)

        entries = query.all()

        for entry in entries:
            # Check time overlap: (start < entry.end_time) and (end > entry.start_time)
            if start < entry.end_time and end > entry.start_time:
                # 1. Class conflict
                if entry.class_id == class_id:
                    return False, (
                        f"Class schedule conflict: Class {entry.class_ref.code if entry.class_ref else ''} "
                        f"already has '{entry.subject.name if entry.subject else 'a lecture'}' scheduled "
                        f"on {day_of_week} between {entry.start_time.strftime('%H:%M')} and {entry.end_time.strftime('%H:%M')}."
                    )

                # 2. Faculty conflict
                if entry.faculty_id == faculty_id:
                    fac_name = entry.faculty.user.full_name if entry.faculty and entry.faculty.user else "Faculty"
                    return False, (
                        f"Faculty schedule conflict: {fac_name} is already teaching "
                        f"'{entry.subject.name if entry.subject else 'another class'}' for "
                        f"{entry.class_ref.code if entry.class_ref else ''} on {day_of_week} "
                        f"between {entry.start_time.strftime('%H:%M')} and {entry.end_time.strftime('%H:%M')}."
                    )

                # 3. Room conflict (if room is assigned and non-empty)
                if room_number and entry.room_number and room_number.strip().lower() == entry.room_number.strip().lower():
                    return False, (
                        f"Room conflict: Room '{room_number}' is already reserved on {day_of_week} "
                        f"between {entry.start_time.strftime('%H:%M')} and {entry.end_time.strftime('%H:%M')} "
                        f"for {entry.class_ref.code if entry.class_ref else 'another class'}."
                    )

        return True, None

    @staticmethod
    def generate_timetable(
        class_id: int,
        academic_year_id: int = None,
        days: list = None,
        time_slots: list = None,
        default_room: str = "Room 101",
        save_as_draft: bool = True
    ):
        """
        Constraint-based automated timetable generator for a given class.
        Allocates weekly subject lectures based on faculty assignments, avoiding
        all faculty, class, and room conflicts.
        """
        from app.models.academic import FacultySubjectAssignment, Class, AcademicYear
        from app.extensions import db

        cls = Class.query.get(class_id)
        if not cls:
            return None, "Class not found."

        if not academic_year_id:
            ay = AcademicYear.query.filter_by(is_current=True).first()
            academic_year_id = ay.id if ay else None

        days = days or ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        time_slots = time_slots or [
            ("09:00", "10:00"),
            ("10:00", "11:00"),
            ("11:15", "12:15"),
            ("13:00", "14:00"),
            ("14:00", "15:00"),
        ]

        # Get faculty-subject assignments for this class
        assignments = FacultySubjectAssignment.query.filter_by(
            class_id=class_id,
            is_active=True
        ).all()

        if not assignments:
            return None, f"No active faculty-subject assignments found for class {cls.code}."

        # Compute weekly periods per assignment based on subject credits
        periods_needed = []
        for a in assignments:
            credits = a.subject.credits if a.subject and a.subject.credits else 3
            count = max(2, min(credits, 4))
            for _ in range(count):
                periods_needed.append(a)

        generated_entries = []
        daily_subject_count = {}

        for day in days:
            for start_str, end_str in time_slots:
                if not periods_needed:
                    break

                assigned = False
                for i, assignment in enumerate(periods_needed):
                    sub_id = assignment.subject_id
                    fac_id = assignment.faculty_id
                    day_sub_key = (day, sub_id)

                    if daily_subject_count.get(day_sub_key, 0) >= 1:
                        continue

                    valid, _ = TimetableService.check_conflict(
                        day_of_week=day,
                        start_time_val=start_str,
                        end_time_val=end_str,
                        class_id=class_id,
                        faculty_id=fac_id,
                        room_number=default_room,
                    )
                    if valid:
                        entry = TimetableEntry(
                            class_id=class_id,
                            subject_id=sub_id,
                            faculty_id=fac_id,
                            day_of_week=day,
                            start_time=TimetableService.parse_time(start_str),
                            end_time=TimetableService.parse_time(end_str),
                            room_number=default_room,
                            academic_year_id=academic_year_id,
                            status="draft" if save_as_draft else "published",
                            is_active=True,
                        )
                        db.session.add(entry)
                        db.session.flush()
                        generated_entries.append(entry)
                        daily_subject_count[day_sub_key] = daily_subject_count.get(day_sub_key, 0) + 1
                        periods_needed.pop(i)
                        assigned = True
                        break

        db.session.commit()
        return generated_entries, None

    @staticmethod
    def _is_lab_subject(subject) -> bool:
        if not subject:
            return False
        code = (subject.code or "").strip().upper()
        name = (subject.name or "").strip().lower()
        return code.endswith("L") or code.endswith("-L") or "lab" in name

    @staticmethod
    def get_faculty_subjects(faculty_id: int) -> list:
        """Returns unique active subjects taught by a faculty member (theory first, then lab)."""
        from app.models.academic import FacultySubjectAssignment, Subject

        subjects_by_id = {}
        assignments = FacultySubjectAssignment.query.filter_by(
            faculty_id=faculty_id, is_active=True
        ).all()
        for a in assignments:
            if a.subject and a.subject.is_active:
                subjects_by_id[a.subject.id] = a.subject

        entries = TimetableEntry.query.filter_by(
            faculty_id=faculty_id, is_active=True
        ).all()
        for e in entries:
            if e.subject and e.subject.is_active and e.subject.id not in subjects_by_id:
                subjects_by_id[e.subject.id] = e.subject

        return sorted(
            [
                {
                    "id": s.id,
                    "code": s.code,
                    "name": s.name,
                    "is_lab": TimetableService._is_lab_subject(s),
                }
                for s in subjects_by_id.values()
            ],
            key=lambda item: (1 if item["is_lab"] else 0, item["code"] or ""),
        )

    @staticmethod
    def resolve_substitute_subject_id(
        substitute_faculty_id: int,
        class_id: int = None,
        explicit_subject_id: int = None,
        original_subject=None,
    ):
        """
        Resolves the subject taught by the substitute faculty, preferring explicit choice,
        then matching theory/lab type in the same class, then any assigned subject.
        """
        from app.models.academic import FacultySubjectAssignment, Subject

        if explicit_subject_id:
            sub = Subject.query.get(explicit_subject_id)
            if sub:
                return sub.id

        want_lab = TimetableService._is_lab_subject(original_subject) if original_subject else None

        candidates = []
        if class_id:
            for a in FacultySubjectAssignment.query.filter_by(
                faculty_id=substitute_faculty_id, class_id=class_id, is_active=True
            ).all():
                if a.subject and a.subject.is_active:
                    candidates.append(a.subject)
            for e in TimetableEntry.query.filter_by(
                faculty_id=substitute_faculty_id, class_id=class_id, is_active=True
            ).all():
                if e.subject and e.subject.is_active:
                    candidates.append(e.subject)

        for a in FacultySubjectAssignment.query.filter_by(
            faculty_id=substitute_faculty_id, is_active=True
        ).all():
            if a.subject and a.subject.is_active:
                candidates.append(a.subject)

        for e in TimetableEntry.query.filter_by(
            faculty_id=substitute_faculty_id, is_active=True
        ).all():
            if e.subject and e.subject.is_active:
                candidates.append(e.subject)

        if not candidates:
            return None

        if want_lab is not None:
            for subj in candidates:
                if TimetableService._is_lab_subject(subj) == want_lab:
                    return subj.id

        return candidates[0].id

    @staticmethod
    def get_week_dates(week_offset: int = 0, ref_date: date = None):
        """Returns mapping of Monday..Saturday day names to dates for the requested week."""
        today = ref_date or date.today()
        # On Sunday with default offset 0, show the upcoming Mon-Sat week.
        if today.weekday() == 6 and week_offset == 0:
            monday = today + timedelta(days=1)
        else:
            monday = today - timedelta(days=today.weekday()) + timedelta(weeks=week_offset)

        day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
        week_dates = {
            day_name: monday + timedelta(days=idx)
            for idx, day_name in enumerate(day_names)
        }
        return week_dates, monday, week_dates["Saturday"]

    @staticmethod
    def get_accepted_swap_for_entry_date(timetable_entry_id: int, target_date: date):
        """Returns the accepted LectureSwap for a given timetable entry and date, if any."""
        return (
            LectureSwap.query.filter_by(
                timetable_entry_id=timetable_entry_id,
                target_date=target_date,
                status="ACCEPTED",
            )
            .order_by(LectureSwap.id.desc())
            .first()
        )

    @staticmethod
    def resolve_effective_swap_subject(swap: LectureSwap):
        """Returns the replacement Subject for a swap, resolving dynamically if substitute_subject_id is None."""
        from app.models.academic import Subject

        if swap.substitute_subject:
            return swap.substitute_subject
        entry = swap.timetable_entry
        resolved_id = TimetableService.resolve_substitute_subject_id(
            substitute_faculty_id=swap.substitute_faculty_id,
            class_id=entry.class_id if entry else None,
            original_subject=entry.subject if entry else None,
        )
        if resolved_id:
            return Subject.query.get(resolved_id)
        return entry.subject if entry else None

    @staticmethod
    def apply_swap_to_entry_dict(entry_dict: dict, entry: TimetableEntry, swap: LectureSwap) -> dict:
        """Applies an accepted LectureSwap's faculty and subject onto a serialized TimetableEntry dict."""
        orig_sub_name = entry.subject.name if entry.subject else None
        orig_sub_code = entry.subject.code if entry.subject else None
        orig_fac_name = entry.faculty.user.full_name if entry.faculty and entry.faculty.user else None

        eff_subject = TimetableService.resolve_effective_swap_subject(swap) or entry.subject
        eff_faculty = swap.substitute_faculty or entry.faculty
        eff_sub_name = eff_subject.name if eff_subject else entry_dict.get("subject_name")
        eff_sub_code = eff_subject.code if eff_subject else entry_dict.get("subject_code")
        eff_fac_name = eff_faculty.user.full_name if eff_faculty and eff_faculty.user else entry_dict.get("faculty_name")

        entry_dict.update({
            "subject_id": eff_subject.id if eff_subject else entry.subject_id,
            "subject_code": eff_sub_code,
            "subject_name": eff_sub_name,
            "faculty_id": eff_faculty.id if eff_faculty else entry.faculty_id,
            "faculty_name": eff_fac_name,
            "is_swapped": True,
            "swap_id": swap.id,
            "swap_date": swap.target_date.isoformat() if swap.target_date else None,
            "original_subject_id": entry.subject_id,
            "original_subject_code": orig_sub_code,
            "original_subject_name": orig_sub_name,
            "original_faculty_id": entry.faculty_id,
            "original_faculty_name": orig_fac_name,
            "swap_notice": (
                f"{eff_fac_name} ({eff_sub_name}) in place of "
                f"{orig_fac_name} ({orig_sub_name})"
            ),
        })
        return entry_dict

    @staticmethod
    def get_effective_class_timetable(class_id: int, week_offset: int = 0):
        """
        Returns weekly timetable entries for a class with accepted lecture swaps
        applied to the corresponding dates in that week, plus upcoming swaps.
        """
        entries = (
            TimetableEntry.query
            .filter_by(class_id=class_id, is_active=True)
            .order_by(TimetableEntry.day_of_week, TimetableEntry.start_time)
            .all()
        )
        week_dates, monday, saturday = TimetableService.get_week_dates(week_offset=week_offset)
        entry_ids = [e.id for e in entries]

        swap_by_key = {}
        upcoming_swaps = []
        if entry_ids:
            week_swaps = (
                LectureSwap.query
                .filter(
                    LectureSwap.timetable_entry_id.in_(entry_ids),
                    LectureSwap.status == "ACCEPTED",
                    LectureSwap.target_date >= monday,
                    LectureSwap.target_date <= saturday,
                )
                .order_by(LectureSwap.id.asc())
                .all()
            )
            for s in week_swaps:
                swap_by_key[(s.timetable_entry_id, s.target_date)] = s

            today = date.today()
            upcoming_rows = (
                LectureSwap.query
                .filter(
                    LectureSwap.timetable_entry_id.in_(entry_ids),
                    LectureSwap.status == "ACCEPTED",
                    LectureSwap.target_date >= today,
                )
                .order_by(LectureSwap.target_date.asc(), LectureSwap.id.asc())
                .all()
            )
            for s in upcoming_rows:
                e = s.timetable_entry
                eff_sub = TimetableService.resolve_effective_swap_subject(s)
                sub_fac_name = s.substitute_faculty.user.full_name if s.substitute_faculty and s.substitute_faculty.user else None
                req_fac_name = s.requesting_faculty.user.full_name if s.requesting_faculty and s.requesting_faculty.user else None
                upcoming_swaps.append({
                    "id": s.id,
                    "target_date": s.target_date.isoformat(),
                    "day_of_week": e.day_of_week if e else None,
                    "start_time": e.start_time.strftime("%H:%M") if e and e.start_time else None,
                    "end_time": e.end_time.strftime("%H:%M") if e and e.end_time else None,
                    "room_number": e.room_number if e else None,
                    "original_subject_code": e.subject.code if e and e.subject else None,
                    "original_subject_name": e.subject.name if e and e.subject else None,
                    "original_faculty_name": req_fac_name,
                    "new_subject_code": eff_sub.code if eff_sub else None,
                    "new_subject_name": eff_sub.name if eff_sub else None,
                    "new_faculty_name": sub_fac_name,
                })

        result = []
        for entry in entries:
            item = entry.to_dict()
            slot_date = week_dates.get(entry.day_of_week)
            item["date"] = slot_date.isoformat() if slot_date else None
            item["is_swapped"] = False
            swap = swap_by_key.get((entry.id, slot_date)) if slot_date else None
            if swap:
                TimetableService.apply_swap_to_entry_dict(item, entry, swap)
            result.append(item)

        week_dates_iso = {day: d.isoformat() for day, d in week_dates.items()}
        return result, week_dates_iso, upcoming_swaps
