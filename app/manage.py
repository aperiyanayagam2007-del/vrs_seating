import io
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table
from .models import db, User, Exam, Room, Allocation
from .routes import role

mg = Blueprint("manage", __name__)
HEAD = ["Exam","Date","Session","Room","Building","Block","Seat","Register no","Name","Department"]

def data(query, by="room"):
    keys = {"room": lambda a: (a.room.number, a.block, a.seat),
            "department": lambda a: (a.student.department, a.student.username)}
    return [[a.exam.subject, str(a.exam.date), a.exam.session, a.room.number, a.room.building,
             a.block, a.seat, a.student.username, a.student.name, a.student.department]
            for a in sorted(query.all(), key=keys.get(by, keys["room"]))]

def pdf(title, rows, name):
    buf = io.BytesIO()
    table = Table(rows, repeatRows=1, style=[("GRID",(0,0),(-1,-1),.5,colors.grey),("FONTSIZE",(0,0),(-1,-1),8)])
    SimpleDocTemplate(buf).build([Paragraph(title, getSampleStyleSheet()["Title"]), table])
    buf.seek(0); return send_file(buf, as_attachment=True, download_name=name, mimetype="application/pdf")

@mg.get("/admin/report/<int:eid>.<kind>")
@role("admin")
def report(user, eid, kind):
    rows = data(Allocation.query.filter_by(exam_id=eid), request.args.get("by"))
    if not rows or kind not in ("pdf","xlsx"): abort(404)
    if kind == "pdf":
        return pdf("VRS College Seating", [["Room","Block","Seat","Register no","Dept"]] + [[r[3],r[5],r[6],r[7],r[9]] for r in rows], "seating.pdf")
    wb = Workbook(); ws = wb.active; ws.append(HEAD)
    for r in rows:
        ws.append(r)
        for c in ws[ws.max_row]:
            if isinstance(c.value, str): c.data_type = "s"  # no formula injection
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="seating.xlsx")

@mg.get("/student/slip/<int:eid>.pdf")
@role("student")
def slip(user, eid):
    rows = data(Allocation.query.filter_by(exam_id=eid, student_id=user.id))
    if not rows: abort(404)
    return pdf("VRS College Examination Seating Slip", [list(x) for x in zip(HEAD, rows[0])], "slip.pdf")

@mg.get("/admin/students")
@role("admin")
def students(user):
    q = request.args.get("q","").strip()
    query = User.query.filter_by(role="student")
    if q: query = query.filter(db.or_(User.username.icontains(q, autoescape=True), User.name.icontains(q, autoescape=True), User.department == q.upper()))
    return render_template("students.html", q=q, page=query.order_by(User.username).paginate(per_page=20, error_out=False))

@mg.post("/admin/students/<int:sid>")
@role("admin")
def change(user, sid):
    s = db.get_or_404(User, sid)
    if s.role != "student": abort(404)
    f = request.form
    if f.get("action") == "delete":
        Allocation.query.filter_by(student_id=sid).delete(); db.session.delete(s); msg = "Student deleted. Regenerate affected exams."
    else:
        name = f.get("name","").strip()
        if not name or f.get("department") not in ("CSE","MECH"): abort(400)
        if s.department != f["department"]: Allocation.query.filter_by(student_id=sid).delete()
        s.name, s.department = name[:100], f["department"]; msg = "Student saved."
    db.session.commit(); flash(msg); return redirect("/admin/students")

@mg.post("/admin/swap/<int:eid>")
@role("admin")
def swap(user, eid):
    pair = [Allocation.query.join(User).filter(Allocation.exam_id == eid, User.username == request.form.get(k,"").strip()).first() for k in ("a","b")]
    a, b = pair
    if not a or not b or a.student.department != b.student.department:
        flash("Enter two seated register numbers from the same department.")
    else:
        x, y = a.student, b.student
        # delete and re-add so the unique (exam, student) rule is never broken mid-update
        seats = [(a.room_id,a.block,a.seat,y), (b.room_id,b.block,b.seat,x)] if a.id != b.id else []
        if seats:
            db.session.delete(a); db.session.delete(b); db.session.flush()
            db.session.add_all(Allocation(exam_id=eid, room_id=r, block=k, seat=n, student=s) for r,k,n,s in seats)
            db.session.commit(); flash("Seats swapped.")
    return redirect(f"/admin?exam={eid}")

@mg.get("/admin/report/student")
@role("admin")
def student_report(user):
    reg = request.args.get("reg","").strip()
    rows = data(Allocation.query.join(User).filter(User.username == reg))
    if not rows:
        flash("No seating found for that register number."); return redirect("/admin")
    return pdf("VRS College Student Seating Report", [["Date","Session","Room","Block","Seat","Exam"]] + [[r[1],r[2],r[3],r[5],r[6],r[0][:40]] for r in sorted(rows, key=lambda r: r[1:3])], "student.pdf")

@mg.post("/admin/move/<int:eid>")
@role("admin")
def move(user, eid):
    f = request.form
    exam = db.get_or_404(Exam, eid)
    # same row lock as allocation, so two changes cannot claim one seat
    rooms = db.session.scalars(db.select(Room).order_by(Room.number).with_for_update()).all()
    room = next((r for r in rooms if r.number == f.get("room","").strip()), None)
    a = Allocation.query.join(User).filter(Allocation.exam_id == eid, User.username == f.get("reg","").strip()).first()
    block, seat = f.get("block",""), f.get("seat", type=int)
    size = {b: (d, n) for b, d, n in current_app.config["SEAT_PATTERN"]}.get(block)
    error = None
    if not a or not room: error = "Student or room not found for this exam."
    elif not size or size[0] != a.student.department or not seat or not 1 <= seat <= size[1]: error = "That block or seat is not valid for this student's department."
    elif Allocation.query.join(Exam).filter(Allocation.room_id == room.id, Exam.id != eid, Exam.date == exam.date, Exam.session == exam.session).first(): error = "That room is used by another exam in this session."
    elif Allocation.query.filter_by(exam_id=eid, room_id=room.id, block=block, seat=seat).first(): error = "That seat is taken. Use swap instead."
    if error:
        db.session.rollback(); flash(error)
    else:
        a.room_id, a.block, a.seat = room.id, block, seat
        db.session.commit(); flash("Student moved.")
    return redirect(f"/admin?exam={eid}")
