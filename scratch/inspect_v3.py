import sqlite3

conn = sqlite3.connect(r'a:\Proctor lite\proctorlite\proctorlite_v3.db')
c = conn.cursor()
c.execute("SELECT name FROM sqlite_master WHERE type='table';")
print('Tables in proctorlite_v3.db:', [r[0] for r in c.fetchall()])

c.execute("SELECT id, name, slug FROM tenants;")
print('Tenants:', c.fetchall())

c.execute("SELECT id, email, role, tenant_id, is_verified FROM users;")
print('Users:')
for u in c.fetchall():
    print('  ', u)

c.execute("SELECT id, user_id, verification_status, enrollment_id FROM student_profiles;")
print('Profiles:')
for p in c.fetchall():
    print('  ', p)

conn2 = sqlite3.connect(r'a:\Proctor lite\proctorlite\proctorlite.db')
c2 = conn2.cursor()
c2.execute("SELECT id, name, email, roll_number FROM students;")
print('Students in proctorlite.db:')
for s in c2.fetchall():
    print('  ', s)

import sys
sys.path.insert(0, r'a:\Proctor lite\proctorlite')
from backend.app.core.database import SessionLocal

from backend.app.models.user import User, StudentProfile
from backend.app.core.auth import get_current_user

db = SessionLocal()
owner = db.query(User).filter(User.role == "owner").first()
print('Owner in DB:', owner.id if owner else 'None', owner.role if owner else 'None')
base_query = db.query(StudentProfile).join(User, StudentProfile.user_id == User.id)
print('Base query count (all):', base_query.count())
for p in base_query.all():
    print('  p.id:', p.id, 'user.id:', p.user.id, 'status:', p.verification_status, 'user.tenant:', p.user.tenant_id)

super_admin = db.query(User).filter(User.role == "super_admin").first()
print('Super admin in DB:', super_admin.email, 'tenant:', super_admin.tenant_id)
sa_query = base_query.filter(User.tenant_id == super_admin.tenant_id)
print('SA query count:', sa_query.count())
for p in sa_query.all():
    print('  SA p.id:', p.id, 'user.email:', p.user.email, 'status:', p.verification_status)
