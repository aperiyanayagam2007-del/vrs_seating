from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
db = SQLAlchemy()
C, I, S = db.Column, db.Integer, db.String

class User(db.Model):
    __tablename__ = "users"
    id = C(I, primary_key=True)
    username = C(S(30), unique=True, nullable=False)  # register number for students
    password_hash = C(S(255), nullable=False)
    role = C(S(10), nullable=False)
    name = C(S(100)); department = C(S(10), index=True)
    def set_password(self, p): self.password_hash = generate_password_hash(p)
    def check_password(self, p): return check_password_hash(self.password_hash, p)

class Room(db.Model):
    id = C(I, primary_key=True)
    number = C(S(20), unique=True, nullable=False)
    building = C(S(80), nullable=False)

class Exam(db.Model):
    id = C(I, primary_key=True)
    subject = C(S(120), nullable=False)
    date = C(db.Date, nullable=False)
    session = C(S(2), nullable=False)

class Allocation(db.Model):
    id = C(I, primary_key=True)
    exam_id = C(db.ForeignKey("exam.id"), nullable=False, index=True)
    student_id = C(db.ForeignKey("users.id"), nullable=False, index=True)
    room_id = C(db.ForeignKey("room.id"), nullable=False)
    block = C(S(5), nullable=False); seat = C(I, nullable=False)
    exam = db.relationship(Exam); student = db.relationship(User); room = db.relationship(Room)
    __table_args__ = (db.UniqueConstraint("exam_id","student_id"),
                      db.UniqueConstraint("exam_id","room_id","block","seat"))
