import csv, io
from datetime import date
from functools import wraps
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf import CSRFProtect
from openpyxl import load_workbook
from .models import db, User, Room, Exam, Allocation
from .seating import allocate

bp = Blueprint("main", __name__)
limiter = Limiter(get_remote_address, storage_uri="memory://")
csrf = CSRFProtect()

def role(name):
    def deco(f):
        @wraps(f)
        def inner(*a, **k):
            u = db.session.get(User, session.get("uid", 0))
            if not u: return redirect("/")
            if u.role != name: abort(403)
            return f(u, *a, **k)
        return inner
    return deco

@bp.route("/", methods=["GET","POST"])
@limiter.limit("5/minute", methods=["POST"])
def login():
    if request.method == "POST":
        u = User.query.filter_by(username=request.form.get("username","").strip()).first()
        if u and u.check_password(request.form.get("password","")):
            session.clear(); session["uid"] = u.id; session.permanent = True
            return redirect("/admin/dashboard" if u.role == "admin" else "/student")
        flash("Wrong username or password.")
    return render_template("login.html")

@bp.post("/logout")
def logout():
    session.clear(); return redirect("/")

def read_rows(file):
    if not file.filename.lower().endswith(".xlsx"):
        return csv.DictReader(io.StringIO(file.read().decode("utf-8-sig")))
    try:
        it = load_workbook(file, read_only=True, data_only=True).active.iter_rows(values_only=True)
        head = [str(h).strip() for h in next(it)]
    except Exception:
        raise ValueError("Could not read that Excel file")
    return [dict(zip(head, ("" if c is None else str(c) for c in row))) for row in it]

def import_students(text):
    rows, errors, seen = [], [], set()
    source = csv.DictReader(io.StringIO(text)) if isinstance(text, str) else text
    for i, r in enumerate(source, 2):
        v = {k: (r.get(k) or "").strip() for k in ("register_no","name","department","password")}
        n = v["register_no"]
        if not all(v.values()) or v["department"] not in ("CSE","MECH") or len(v["password"]) < 8 \
           or len(n) > 30 or n in seen or User.query.filter_by(username=n).first():
            errors.append(i); continue
        seen.add(n)
        u = User(username=n, name=v["name"][:100], department=v["department"], role="student")
        u.set_password(v["password"]); rows.append(u)
    if errors: raise ValueError(f"Nothing imported. Fix CSV lines: {errors[:20]}")
    db.session.add_all(rows); db.session.commit()
    return len(rows)

@bp.route("/admin", methods=["GET","POST"])
@role("admin")
def admin(user):
    if request.method == "POST":
        f = request.form
        try:
            act = f.get("action")
            if act == "import":
                flash(f"Imported {import_students(read_rows(request.files['file']))} students.")
            elif act == "room":
                if not f["number"].strip() or not f["building"].strip(): raise ValueError("Fill in both fields")
                db.session.add(Room(number=f["number"].strip(), building=f["building"].strip())); db.session.commit(); flash("Room added.")
            elif act == "exam":
                if not f["subject"].strip() or f["session"] not in ("FN","AN"): raise ValueError("Invalid exam")
                db.session.add(Exam(subject=f["subject"].strip(), date=date.fromisoformat(f["date"]), session=f["session"])); db.session.commit(); flash("Exam added.")
            elif act == "allocate":
                flash(f"Seated {allocate(int(f['exam_id']), current_app.config['SEAT_PATTERN'])} students.")
        except ValueError as e:
            db.session.rollback(); flash(str(e))
        except Exception:
            db.session.rollback(); current_app.logger.exception("admin action"); flash("Could not save. Check for duplicates.")
        return redirect(request.full_path)
    exam_id = request.args.get("exam", type=int)
    halls = {}
    for a in Allocation.query.filter_by(exam_id=exam_id).join(Room).order_by(Room.number, Allocation.block, Allocation.seat):
        halls.setdefault(a.room, {}).setdefault(a.block, []).append(a)
    return render_template("admin.html", exams=Exam.query.order_by(Exam.date).all(), halls=halls, exam_id=exam_id)

@bp.get("/student")
@role("student")
def student(user):
    return render_template("student.html", user=user, rows=Allocation.query.filter_by(student_id=user.id).join(Exam).order_by(Exam.date).all())
