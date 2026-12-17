import os, tempfile, unittest
from app import app, init_db

class EcoTrackSmokeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        app.config.update(TESTING=True, WTF_CSRF_ENABLED=False,
                          DATABASE=os.path.join(self.tmp.name, 'test.db'),
                          UPLOAD_FOLDER=os.path.join(self.tmp.name, 'uploads'),
                          SECRET_KEY='test-secret')
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        init_db()
        self.client = app.test_client()
        with app.app_context():
            from app import get_db
            from werkzeug.security import generate_password_hash
            with get_db() as db:
                db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                           ('Test Admin','admin@test.local',generate_password_hash('password123'),'admin'))
                db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                           ('Test User','user@test.local',generate_password_hash('password123'),'user'))

    def tearDown(self): self.tmp.cleanup()

    def login(self, email):
        return self.client.post('/login', data={'email':email,'password':'password123'}, follow_redirects=True)

    def test_home_and_recycling_pages(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/recycling').status_code, 200)

    def test_register_and_login(self):
        response = self.client.post('/register', data={'name':'New User','email':'new@test.local','password':'password123'}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Account created', response.data)

    def test_user_report_and_admin_status_update(self):
        self.login('user@test.local')
        response = self.client.post('/report', data={'title':'Street litter','description':'Plastic litter on sidewalk','category':'Plastic','location':'Demo Street, Bengaluru'}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.client.post('/logout')
        self.login('admin@test.local')
        with app.app_context():
            from app import get_db
            with get_db() as db: complaint_id = db.execute('SELECT id FROM waste_complaints').fetchone()['id']
        response = self.client.post(f'/admin/complaints/{complaint_id}', data={'status':'Resolved'}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        with app.app_context():
            from app import get_db
            with get_db() as db: self.assertEqual(db.execute('SELECT status FROM waste_complaints WHERE id=?',(complaint_id,)).fetchone()['status'],'Resolved')

    def test_role_protection(self):
        self.login('user@test.local')
        self.assertEqual(self.client.get('/admin').status_code, 403)

if __name__ == '__main__': unittest.main()
