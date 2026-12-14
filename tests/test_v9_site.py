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
import server  # noqa: E402
from site_config import Plan  # noqa: E402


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
        for slug in ("merge-pdf", "compress-pdf", "edit-pdf", "pricing", "privacy", "terms", "refund-policy", "login", "signup"):
            self.assertEqual(self.client.get(f"/{slug}").status_code, 200, slug)
        self.assertEqual(self.client.get("/no-such-page").status_code, 404)
        self.assertIn("/merge-pdf", self.client.get("/sitemap.xml").text)
        self.assertIn("Disallow: /api/", self.client.get("/robots.txt").text)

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


if __name__ == "__main__":
    unittest.main()
