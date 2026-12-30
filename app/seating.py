import re
from math import ceil
from .models import db, User, Room, Exam, Allocation

def natural(s): return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]

def plan(students, rooms, pattern):
    """students: {dept: [items in order]}. Returns (room, block, seat, item)."""
    if sum(n for *_, n in pattern) > 25: raise ValueError("Pattern exceeds 25 seats")
    per = {}
    for _, d, n in pattern: per[d] = per.get(d, 0) + n
    need = max((ceil(len(v) / per[d]) for d, v in students.items() if v), default=0)
    if need > len(rooms): raise ValueError(f"Need {need} rooms, only {len(rooms)} free")
    queue = {d: iter(v) for d, v in students.items()}
    return [(room, block, seat, item)
            for room in rooms[:need] for block, d, n in pattern
            for seat, item in zip(range(1, n + 1), queue.get(d, iter(())))]

def allocate(exam_id, pattern):
    try:
        # row locks serialise concurrent runs on PostgreSQL
        rooms = db.session.scalars(db.select(Room).order_by(Room.number).with_for_update()).all()
        exam = db.session.get(Exam, exam_id)
        if not exam: raise ValueError("Exam not found")
        busy = set(db.session.scalars(db.select(Allocation.room_id).join(Exam).where(
            Exam.date == exam.date, Exam.session == exam.session, Exam.id != exam.id)))
        students = {d: sorted(User.query.filter_by(role="student", department=d),
                    key=lambda u: natural(u.username)) for d in {p[1] for p in pattern}}
        rows = plan(students, [r for r in rooms if r.id not in busy], pattern)
        Allocation.query.filter_by(exam_id=exam.id).delete()
        db.session.add_all(Allocation(exam=exam, room=r, block=b, seat=s, student=u) for r,b,s,u in rows)
        db.session.commit()
        return len(rows)
    except Exception:
        db.session.rollback(); raise
