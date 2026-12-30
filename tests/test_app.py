import os, pytest
from datetime import date
from app import create_app
from app.models import db, User, Room, Exam, Allocation
from app.seating import allocate, plan
from app.routes import import_students

@pytest.fixture
def app():
    a = create_app({"TESTING":True, "SECRET_KEY":"t", "WTF_CSRF_ENABLED":False,
        "SQLALCHEMY_DATABASE_URI":os.getenv("TEST_DATABASE_URL","sqlite://")})
    with a.app_context():
        db.create_all(); yield a; db.session.remove(); db.drop_all()

def seed(cse=26, mech=24):
    rows = [f"CS{i:03},A,CSE,password1" for i in range(cse,0,-1)] + [f"ME{i:03},B,MECH,password1" for i in range(1,mech+1)]
    import_students("register_no,name,department,password\n" + "\n".join(rows))
    db.session.add_all([Room(number=n, building="A") for n in ("101","102")])
    e = Exam(subject="X", date=date(2027,1,5), session="FN"); db.session.add(e); db.session.commit()
    return e.id

def test_pattern_order_and_rerun(app):
    e, p = seed(), app.config["SEAT_PATTERN"]
    assert allocate(e,p) == 50 and allocate(e,p) == 50 and Allocation.query.count() == 50
    first = Allocation.query.join(User).filter(User.username=="CS008").one()
    assert (first.room.number, first.block, first.seat) == ("101","C3",1)

def test_not_enough_rooms(app):
    with pytest.raises(ValueError): plan({"CSE":list(range(14))}, ["r"], app.config["SEAT_PATTERN"])

def test_permissions_and_login(app):
    seed(1,1); c = app.test_client()
    assert c.get("/admin").status_code == 302
    c.post("/", data={"username":"CS001","password":"password1"})
    assert c.get("/student").status_code == 200 and c.get("/admin").status_code == 403

def test_csrf_and_rate_limit(app):
    c = app.test_client()
    codes = [c.post("/", data={"username":"x","password":"y"}).status_code for _ in range(8)]
    assert 429 in codes
    app.config["WTF_CSRF_ENABLED"] = True
    assert c.post("/logout").status_code == 400

def test_reports_slip_swap_and_students(app):
    e = seed(2, 2); allocate(e, app.config["SEAT_PATTERN"])
    db.session.add(User(username="adm", role="admin", password_hash="x")); db.session.commit()
    ids = {u.username: u.id for u in User.query}
    c = app.test_client()
    def as_user(n):
        with c.session_transaction() as s: s["uid"] = ids[n]
    as_user("CS001")
    assert c.get(f"/student/slip/{e}.pdf").data.startswith(b"%PDF")
    assert c.get(f"/admin/report/{e}.pdf").status_code == 403
    as_user("adm")
    assert c.get(f"/admin/report/{e}.pdf").data.startswith(b"%PDF")
    assert c.get(f"/admin/report/{e}.xlsx").data.startswith(b"PK")
    assert b"CS001" in c.get("/admin/students?q=CS001").data
    before = Allocation.query.filter_by(student_id=ids["CS001"]).one().seat
    c.post(f"/admin/swap/{e}", data={"a":"CS001","b":"CS002"})
    assert Allocation.query.filter_by(student_id=ids["CS002"]).one().seat == before
    c.post(f"/admin/students/{ids['CS001']}", data={"action":"delete"})
    assert db.session.get(User, ids["CS001"]) is None

def test_pdf_preview_and_setup(app):
    import io
    from reportlab.platypus import SimpleDocTemplate, Table
    u = User(username="adm", role="admin", password_hash="x"); db.session.add(u); db.session.commit()
    c = app.test_client()
    with c.session_transaction() as s: s["uid"] = u.id
    head = ["register_no","name","department","password"]
    buf = io.BytesIO()
    SimpleDocTemplate(buf).build([Table([head, ["CS001","A","CSE","password1"]], style=[("GRID",(0,0),(-1,-1),1,"black")])])
    buf.seek(0)
    r = c.post("/admin/import", data={"file": (buf, "s.pdf")})
    assert b"CS001" in r.data and User.query.count() == 1
    c.post("/admin/import", data={"data": ",".join(head) + "\nCS001,A,CSE,password1\n"})
    assert User.query.count() == 2
    e = seed(0, 1); allocate(e, app.config["SEAT_PATTERN"])
    room = Allocation.query.first().room_id
    c.post("/admin/setup", data={"kind":"room","id":room,"action":"delete"})
    assert db.session.get(Room, room)
    c.post("/admin/setup", data={"kind":"exam","id":e,"action":"delete"})
    assert Allocation.query.count() == 0 and db.session.get(Exam, e) is None

def test_dashboard(app):
    u = User(username="adm", role="admin", password_hash="x"); db.session.add(u); db.session.commit()
    c = app.test_client()
    with c.session_transaction() as s: s["uid"] = u.id
    assert b"CSE students" in c.get("/admin/dashboard").data

def test_move_and_student_report(app):
    e = seed(2, 2); allocate(e, app.config["SEAT_PATTERN"])
    u = User(username="adm", role="admin", password_hash="x"); db.session.add(u); db.session.commit()
    c = app.test_client()
    with c.session_transaction() as s: s["uid"] = u.id
    def seat_of():
        a = Allocation.query.join(User).filter(User.username=="CS001").one(); return (a.room.number, a.block, a.seat)
    def move(block, seat): c.post(f"/admin/move/{e}", data={"reg":"CS001","room":"102","block":block,"seat":seat})
    move("C2", 1); move("C1", 8)
    assert seat_of() == ("101","C1",1)
    move("C3", 2)
    assert seat_of() == ("102","C3",2)
    assert c.get("/admin/report/student?reg=CS001").data.startswith(b"%PDF")
