"""V9 public-site checks: pages, accounts, file ownership and upload limits."""
import secrets
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import accounts  # noqa: E402
import activity  # noqa: E402
import admin  # noqa: E402
import server  # noqa: E402
from site_config import Plan, settings  # noqa: E402


def wait_job(client, jid, loops=400):
    for _ in range(loops):
        d = client.get(f"/api/jobs/{jid}").json()
        if d.get("state") in {"done", "error"}:
            return d
        time.sleep(0.05)
    raise AssertionError("job did not finish")


class SiteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)
        self.email = f"test_{secrets.token_hex(4)}@example.com"

    def tearDown(self):
        with accounts._db_lock:
            accounts._conn.execute("DELETE FROM users WHERE email=?", (self.email,))
            accounts._conn.commit()

    def test_pages_render(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Do more with every PDF", r.text)
        for slug in ("merge-pdf", "compress-pdf", "edit-pdf", "pricing", "privacy", "about", "login", "signup"):
            self.assertEqual(self.client.get(f"/{slug}").status_code, 200, slug)
        self.assertEqual(self.client.get("/no-such-page").status_code, 404)
        self.assertIn("/merge-pdf", self.client.get("/sitemap.xml").text)
        self.assertIn("Disallow: /api/", self.client.get("/robots.txt").text)

    @unittest.skipIf(settings.inhouse_mode, "accounts are off in in-house mode")
    def test_signup_login_logout(self):
        r = self.client.post("/api/auth/signup", json={"email": self.email, "password": "password123", "name": "T"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.client.get("/api/auth/me").json()["user"]["email"], self.email)
        self.assertEqual(self.client.get("/account").status_code, 200)
        self.client.post("/api/auth/logout")
        self.assertIsNone(self.client.get("/api/auth/me").json()["user"])
        bad = self.client.post("/api/auth/login", json={"email": self.email, "password": "wrong-password"})
        self.assertEqual(bad.status_code, 400)
        ok = self.client.post("/api/auth/login", json={"email": self.email, "password": "password123"})
        self.assertEqual(ok.status_code, 200)

    def test_jobs_belong_to_the_browser_that_created_them(self):
        jid = self.client.post("/api/tools/text-pdf", data={"text": "hello"}).json()["job_id"]
        self.assertEqual(wait_job(self.client, jid)["state"], "done")
        self.assertEqual(self.client.get(f"/api/jobs/{jid}/download").status_code, 200)
        other = TestClient(server.app)
        self.assertEqual(other.get(f"/api/jobs/{jid}").status_code, 404)
        self.assertEqual(other.get(f"/api/jobs/{jid}/download").status_code, 404)

    def test_upload_limit(self):
        tiny = Plan("free", max_file_mb=1, max_video_mb=1, max_files_per_job=2, jobs_per_hour=99, concurrent_jobs=9, show_ads=True)
        original = accounts.plan_for
        accounts.plan_for = lambda user: tiny
        try:
            big = b"%PDF-1.4\n" + b"0" * (2 * 1024 * 1024)
            r = self.client.post("/api/tools/split", files={"file": ("big.pdf", big, "application/pdf")}, data={"spec": "1"})
            self.assertEqual(r.status_code, 413, r.text)
            with server._lock:
                stuck = [j for j in server._jobs.values() if j.get("state") == "queued" and j.get("filename") == "big.pdf"]
            self.assertEqual(stuck, [])
        finally:
            accounts.plan_for = original


class InhouseAndAdminTests(unittest.TestCase):
    @unittest.skipUnless(settings.inhouse_mode, "in-house mode only")
    def test_inhouse_hides_premium(self):
        c = TestClient(server.app)
        self.assertNotIn('href="/pricing"', c.get("/").text)
        self.assertEqual(c.post("/api/auth/signup", json={"email": "a@b.co", "password": "password123"}).status_code, 404)

    def test_activity_is_logged_with_name_and_admin_can_see_it(self):
        c = TestClient(server.app)
        name = f"Tester {secrets.token_hex(3)}"
        c.cookies.set("sv_name", name)
        jid = c.post("/api/tools/text-pdf", data={"text": "hello"}, headers={"X-Sashova-Tool": "text-to-pdf"}).json()["job_id"]
        self.assertEqual(wait_job(c, jid)["state"], "done")
        f = admin._filters({"period": "today", "person": name})
        rows, total = activity.rows(f)
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["tool"], "Text to PDF")
        if accounts.admin_exists():
            # Never touch a real admin password; the report query above is enough.
            with accounts._db_lock:
                accounts._conn.execute("DELETE FROM activity WHERE person=?", (name,))
                accounts._conn.commit()
            return
        # Admin page: setup only from the server PC, then login required
        original = admin._is_local
        admin._is_local = lambda request: True
        try:
            pw = "admin-" + secrets.token_hex(4)
            self.assertEqual(c.post("/admin/setup", data={"password": pw, "confirm": pw}, follow_redirects=False).status_code, 303)
            page = c.get("/admin?period=today")
            self.assertIn("Activity report", page.text)
            self.assertIn(name, page.text)
            self.assertIn(name, c.get("/admin/export.csv?period=today").text)
        finally:
            admin._is_local = original
        other = TestClient(server.app)
        self.assertNotIn("Activity report", other.get("/admin").text)
        self.assertEqual(other.post("/admin/setup", data={"password": "x" * 9, "confirm": "x" * 9}).status_code, 200)
        self.assertNotIn("Activity report", other.get("/admin").text)
        with accounts._db_lock:
            accounts._conn.execute("DELETE FROM activity WHERE person=?", (name,))
            accounts._conn.execute("DELETE FROM users WHERE email=?", (accounts.ADMIN_EMAIL,))
            accounts._conn.commit()


if __name__ == "__main__":
    unittest.main()
