import csv, io
from datetime import date
import pdfplumber
from flask import Blueprint, abort, flash, redirect, render_template, request
from .models import db, User, Room, Exam, Allocation
from .routes import role, read_rows, import_students

ex = Blueprint("extra", __name__)
KEYS = ["register_no","name","department","password"]

def pdf_rows(file):
    try:
        with pdfplumber.open(file) as doc:
            cells = [[(c or "").strip() for c in r] for p in doc.pages for t in p.extract_tables() for r in t]
    except Exception:
        raise ValueError("Could not read that PDF")
    if not cells or [c.lower() for c in cells[0]] != KEYS:
        raise ValueError("The PDF needs a bordered table with headings: " + ", ".join(KEYS))
    return [dict(zip(KEYS, r)) for r in cells[1:] if [c.lower() for c in r] != KEYS]

def check(rows):
    taken = set(db.session.scalars(db.select(User.username)))
    out = []
    for r in rows:
        v = {k: (r.get(k) or "").strip() for k in KEYS}
        n = v["register_no"]
        error = ("Missing value" if not all(v.values()) else
                 "Department must be CSE or MECH" if v["department"] not in ("CSE","MECH") else
                 "Password under 8 characters" if len(v["password"]) < 8 else
                 "Register number too long" if len(n) > 30 else
                 "Duplicate register number" if n in taken else "")
        taken.add(n); out.append((v, error))
    return out

@ex.route("/admin/import", methods=["GET","POST"])
@role("admin")
def preview(user):
    checked, text = [], ""
    if request.method == "POST":
        try:
            if "data" in request.form:  # confirm step validates again
                flash(f"Imported {import_students(request.form['data'])} students.")
                return redirect("/admin/students")
            f = request.files["file"]
            checked = check(pdf_rows(f) if f.filename.lower().endswith(".pdf") else read_rows(f))
            buf = io.StringIO(); w = csv.DictWriter(buf, KEYS); w.writeheader(); w.writerows(v for v, _ in checked)
            text = buf.getvalue()
        except (ValueError, csv.Error) as e:
            db.session.rollback(); flash(str(e))
    return render_template("import.html", checked=checked, text=text, bad=sum(bool(e) for _, e in checked))

@ex.route("/admin/setup", methods=["GET","POST"])
@role("admin")
def setup(user):
    if request.method == "POST":
        f = request.form
        model = {"room": Room, "exam": Exam}.get(f.get("kind")) or abort(400)
        item = db.get_or_404(model, f.get("id", type=int))
        column = Allocation.room_id if model is Room else Allocation.exam_id
        seats = Allocation.query.filter(column == item.id)
        try:
            if f.get("action") == "delete":
                if model is Room and seats.first(): raise ValueError("This room has allotted seats. Delete or regenerate those exams first.")
                seats.delete(); db.session.delete(item)
            elif model is Room:
                number, building = f["number"].strip(), f["building"].strip()
                if not number or not building: raise ValueError("Fill in both fields")
                item.number, item.building = number, building
            else:
                subject, day, sess = f["subject"].strip(), date.fromisoformat(f["date"]), f["session"]
                if not subject or sess not in ("FN","AN"): raise ValueError("Invalid exam")
                if (day, sess) != (item.date, item.session): seats.delete()  # avoids room clashes
                item.subject, item.date, item.session = subject, day, sess
            db.session.commit(); flash("Saved.")
        except ValueError as e:
            db.session.rollback(); flash(str(e))
        except Exception:
            db.session.rollback(); flash("Could not save. Check for duplicates.")
        return redirect("/admin/setup")
    return render_template("setup.html", rooms=Room.query.order_by(Room.number).all(), exams=Exam.query.order_by(Exam.date).all())

@ex.get("/admin/dashboard")
@role("admin")
def dashboard(user):
    students = User.query.filter_by(role="student")
    stats = [("CSE students", students.filter_by(department="CSE").count()), ("MECH students", students.filter_by(department="MECH").count()),
             ("Rooms", Room.query.count()), ("Exams", Exam.query.count())]
    exams = [(e, Allocation.query.filter_by(exam_id=e.id).count()) for e in Exam.query.filter(Exam.date >= date.today()).order_by(Exam.date)]
    return render_template("dashboard.html", stats=stats, exams=exams)
