"""End-to-end API tests for Cognivelle Command Center unified backend."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


class UnifiedBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_unified.sqlite3"
        os.environ["COGNIVELLE_DB_PATH"] = str(self.db_path)
        os.environ["DISABLE_BACKGROUND_POLLER"] = "1"

        from backend.src.app import app
        from backend.src.db import init_unified_db

        init_unified_db(self.db_path)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        os.environ.pop("COGNIVELLE_DB_PATH", None)
        self._tmp.cleanup()

    def test_health_and_overview(self) -> None:
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

        ov = self.client.get("/api/overview")
        self.assertEqual(ov.status_code, 200)
        data = ov.json()
        self.assertEqual(data["workspace_mode"], "solo")
        self.assertIn("kpis", data)

    def test_solo_and_team_mode_round_robin(self) -> None:
        # Start in solo mode
        s = self.client.get("/api/settings").json()
        self.assertEqual(s["workspace_mode"], "solo")

        # Switch to team mode
        r = self.client.patch("/api/settings", json={"workspace_mode": "team"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["workspace_mode"], "team")

        # Add two team members
        m1 = self.client.post("/api/team", json={"name": "Alice", "contact_number": "+10001", "role": "sales"}).json()
        m2 = self.client.post("/api/team", json={"name": "Bob", "contact_number": "+10002", "role": "sales"}).json()

        # Creating businesses auto-assigns round-robin
        b1 = self.client.post("/api/crm/businesses", json={"name": "Acme Alpha", "location": "Remote"}).json()
        b2 = self.client.post("/api/crm/businesses", json={"name": "Beta Labs", "location": "London"}).json()
        self.assertEqual(b1["assigned_member_id"], m1["id"])
        self.assertEqual(b2["assigned_member_id"], m2["id"])

        # Switch back to solo mode cleanly
        r2 = self.client.patch("/api/settings", json={"workspace_mode": "solo"})
        self.assertEqual(r2.json()["workspace_mode"], "solo")

    def test_jobs_manual_screen_and_draft_queue(self) -> None:
        created = self.client.post(
            "/api/jobs",
            json={
                "company": "NeuralFlow",
                "role": "Junior AI Engineer",
                "contact_email": "jobs@neuralflow.example",
                "location": "Remote worldwide",
                "notes": "Python, PyTorch, LangGraph, RAG systems",
            },
        )
        self.assertEqual(created.status_code, 200)
        job = created.json()
        self.assertEqual(job["cv"], "ai_ml")
        self.assertGreaterEqual(job["fit"], 58)
        self.assertEqual(job["status"], "Qualified")

        draft = self.client.post(f"/api/jobs/{job['id']}/draft", json={}).json()
        self.assertEqual(draft["status"], "Pending review")
        self.assertIn("NeuralFlow", draft["subject"])

        queue = self.client.get("/api/outreach/queue").json()
        self.assertEqual(len(queue["job_emails"]), 1)

        approved = self.client.patch(
            f"/api/outreach/job-emails/{draft['id']}",
            json={"status": "Sent"},
        ).json()
        self.assertEqual(approved["status"], "Sent")
        self.assertIsNotNone(approved["sent_at"])

    def test_social_import_and_route_both_tracks(self) -> None:
        p1 = self.client.post(
            "/api/social/import",
            json={
                "platform": "facebook",
                "community": "SaaS Founders Group",
                "title": "Need a developer to build a React + FastAPI MVP",
                "body": "Looking to hire ASAP, paid project $3000 budget.",
                "author": "Founder Joe",
            },
        ).json()
        self.assertEqual(p1["intent_label"], "high_intent")

        routed_client = self.client.post(f"/api/social/posts/{p1['id']}/route", json={"target": "client"}).json()
        self.assertEqual(routed_client["routed_to"], "client")
        self.assertEqual(routed_client["business"]["source"], "facebook")

        p2 = self.client.post(
            "/api/social/import",
            json={
                "platform": "reddit",
                "community": "r/remotejs",
                "title": "[Hiring] Full stack TypeScript engineer (remote)",
                "body": "Remote worldwide role using React and Node.",
                "author": "recruiter_1",
            },
        ).json()
        routed_job = self.client.post(f"/api/social/posts/{p2['id']}/route", json={"target": "job"}).json()
        self.assertEqual(routed_job["routed_to"], "job")
        self.assertEqual(routed_job["job"]["source"], "reddit")

    def test_suppression_and_legacy_import(self) -> None:
        # Suppression CRUD
        self.client.post("/api/outreach/suppression", json={"value": "spam.example", "reason": "Opt out"})
        q = self.client.get("/api/outreach/queue").json()
        self.assertEqual(len(q["suppression"]), 1)
        self.client.delete("/api/outreach/suppression/spam.example")
        q2 = self.client.get("/api/outreach/queue").json()
        self.assertEqual(len(q2["suppression"]), 0)

        # Synthetic legacy outreach.db import
        legacy_db = Path(self._tmp.name) / "legacy.db"
        conn = sqlite3.connect(legacy_db)
        conn.executescript(
            """
            CREATE TABLE leads (id TEXT PRIMARY KEY, domain TEXT, company TEXT, role TEXT, source TEXT, hash TEXT, status TEXT, fit INTEGER, cv TEXT, created_at TEXT);
            CREATE TABLE job_observations (source TEXT, external_id TEXT, lead_id TEXT, canonical_link TEXT, signature TEXT, payload_json TEXT, first_seen INTEGER, last_seen INTEGER, expires_at INTEGER);
            CREATE TABLE lead_assessments (lead_id TEXT PRIMARY KEY, score_reason TEXT, cv_reason TEXT, company_text TEXT, is_remote INTEGER, assessed_at TEXT);
            INSERT INTO leads VALUES ('l1', 'example.com', 'LegacyCo', 'ML Engineer', 'remoteok', 'h1', 'Qualified', 80, 'ai_ml', '2026-01-01');
            INSERT INTO leads VALUES ('s1', 'startup.io', 'FreshStart', 'Launch', 'show_hn', 'h2', 'New', NULL, NULL, '2026-01-02');
            """
        )
        conn.commit()
        conn.close()

        prev = self.client.get(f"/api/import/legacy/preview?path={legacy_db}").json()
        self.assertTrue(prev["exists"])
        self.assertEqual(prev["counts"]["leads"], 2)

        imp = self.client.post("/api/import/legacy", json={"path": str(legacy_db)}).json()
        self.assertEqual(imp["imported"]["leads"], 2)
        self.assertEqual(imp["imported"]["startups_triaged"], 1)

        startups = self.client.get("/api/startups").json()
        self.assertEqual(len(startups["items"]), 1)
        self.assertEqual(startups["items"][0]["company"], "FreshStart")

    def test_enrichment_scoring_followups_and_exports(self) -> None:
        # Business scoring & enrichment (no website -> greenfield score)
        biz = self.client.post(
            "/api/crm/businesses",
            json={"name": "Bright Smile Dental Clinic", "email": "hi@brightsmile.test", "phone": "+1555123456"},
        ).json()
        scored = self.client.post(f"/api/crm/businesses/{biz['id']}/enrich").json()
        self.assertGreaterEqual(scored["scoring"]["score"], 50)
        self.assertIn("dental", scored["scoring"]["reasons"][0].lower())

        # Follow-ups CRUD
        fu = self.client.post(
            f"/api/crm/businesses/{biz['id']}/followups",
            json={"channel": "whatsapp", "notes": "Send demo video"},
        ).json()
        listed = self.client.get("/api/followups?status=pending").json()
        self.assertEqual(len(listed), 1)
        done = self.client.patch(f"/api/followups/{fu['id']}", json={"status": "completed"}).json()
        self.assertEqual(done["status"], "completed")
        self.client.delete(f"/api/followups/{fu['id']}")
        self.assertEqual(len(self.client.get("/api/followups").json()), 0)

        # Job batch draft + follow-up draft + delete
        job = self.client.post(
            "/api/jobs",
            json={"company": "VectorAI", "role": "AI Engineer", "contact_email": "jobs@vector.test", "notes": "Python PyTorch RAG"},
        ).json()
        batch = self.client.post("/api/jobs/batch-draft", json={"limit": 5, "use_ai": False}).json()
        self.assertEqual(batch["drafted"], 1)
        q = self.client.get("/api/outreach/queue").json()
        self.assertEqual(len(q["job_emails"]), 1)
        fu_email = self.client.post(f"/api/outreach/job-emails/{q['job_emails'][0]['id']}/followup").json()
        self.assertEqual(fu_email["kind"], "followup")
        self.assertTrue(fu_email["subject"].lower().startswith("re:"))

        # CSV export
        csv_res = self.client.get("/api/export/jobs")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("VectorAI", csv_res.text)

        csv_clients = self.client.get("/api/export/clients")
        self.assertEqual(csv_clients.status_code, 200)
        self.assertIn("Bright Smile Dental Clinic", csv_clients.text)

        # Delete job cleanly
        self.client.delete(f"/api/jobs/{job['id']}")
        self.assertEqual(self.client.get("/api/jobs").json()["total"], 0)

    def test_live_send_gracefully_reports_unconfigured(self) -> None:
        biz = self.client.post("/api/crm/businesses", json={"name": "NoSmtp Co", "email": "hi@nosmtp.test"}).json()
        draft = self.client.post(
            "/api/outreach/client-emails",
            json={"business_id": biz["id"], "recipient": "hi@nosmtp.test", "subject": "Hello", "body": "Testing"},
        ).json()
        res = self.client.post(f"/api/outreach/client-emails/{draft['id']}/send")
        # Must fail honestly when SMTP isn't configured (never fake a send)
        self.assertIn(res.status_code, (400,))
        self.assertIn("SMTP", res.json()["detail"])

    def test_cv_pdf_validation(self) -> None:
        bad = self.client.post(
            "/api/profiles/ai_ml/pdf",
            files={"file": ("not_a_pdf.txt", b"hello world", "text/plain")},
        )
        self.assertEqual(bad.status_code, 400)

    def test_social_groq_post_filter_and_bd_metrics(self) -> None:
        # Without Groq key, gracefully falls back to heuristic and records classified_by
        post = self.client.post(
            "/api/social/import",
            json={
                "platform": "reddit",
                "community": "r/forhire",
                "title": "[Hiring] Need AI automation developer paid project",
                "body": "Budget $2500 to automate lead routing.",
                "author": "founder_x",
            },
        ).json()
        self.assertIn(post["classified_by"], ("groq", "heuristic"))

        # Classify-pending endpoint works cleanly
        batch = self.client.post("/api/social/classify-pending", json={"limit": 5}).json()
        self.assertIn("groq_classified", batch)
        self.assertIn("heuristic_fallback", batch)

        # Enterprise solo BD fields: deal_value, priority, next_action -> reflected in overview
        biz = self.client.post(
            "/api/crm/businesses",
            json={
                "name": "Apex SaaS",
                "deal_value": 4500,
                "priority": "P1",
                "next_action": "Send tailored Loom walkthrough",
                "outreach_status": "Qualified",
            },
        ).json()
        self.assertEqual(biz["deal_value"], 4500)
        self.assertEqual(biz["priority"], "P1")

        ov = self.client.get("/api/overview").json()
        self.assertGreaterEqual(ov["kpis"]["pipeline_value"], 4500)
        self.assertTrue(any(c["name"] == "Apex SaaS" for c in ov["p1_clients"]))

    def test_personal_vs_cognivelle_job_classification(self) -> None:
        ft = self.client.post(
            "/api/jobs",
            json={
                "company": "StripeLike",
                "role": "Full-Time Python Backend Engineer",
                "source": "hn",
                "location": "Remote",
                "notes": "Salaried W-2 role with equity and benefits.",
                "contact_email": "jobs@stripelike.test",
            },
        ).json()
        self.assertEqual(ft["apply_channel"], "personal")
        self.assertEqual(ft["engagement_type"], "full_time")

        ct = self.client.post(
            "/api/jobs",
            json={
                "company": "StartupXYZ",
                "role": "Contract AI Engineer to build an MVP",
                "source": "hn",
                "location": "Remote",
                "notes": "Looking for a freelance contractor or small agency for a 6-week MVP project.",
                "contact_email": "founder@startupxyz.test",
            },
        ).json()
        self.assertEqual(ct["apply_channel"], "cognivelle")
        self.assertIn(ct["engagement_type"], ("contract", "freelance", "agency_project"))

        # Draft for Cognivelle lead pitches the studio
        draft = self.client.post(f"/api/jobs/{ct['id']}/draft", json={"use_ai": False}).json()
        self.assertIn("Cognivelle", draft["subject"])

        # Filter endpoint works
        filtered = self.client.get("/api/jobs?apply_channel=cognivelle").json()
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["company"], "StartupXYZ")

    def test_strict_entry_level_ai_ml_dev_filter(self) -> None:
        # Senior AI title -> must be rejected
        sr = self.client.post(
            "/api/jobs",
            json={
                "company": "CrowdStrike",
                "role": "Sr. Data Scientist II, Applied AI/ML (Remote)",
                "source": "remoteok",
                "location": "Remote",
                "notes": "Senior role building ML models.",
            },
        ).json()
        self.assertLess(sr["fit"], 58)
        self.assertIn("senior", sr["score_reason"].lower())

        # Non-dev role -> must be rejected
        sales = self.client.post(
            "/api/jobs",
            json={
                "company": "SaaSCo",
                "role": "Account Executive (Remote)",
                "source": "remoteok",
                "location": "Remote",
                "notes": "Sell SaaS subscriptions.",
            },
        ).json()
        self.assertLess(sales["fit"], 58)
        self.assertIn("non-development", sales["score_reason"].lower())

        # 5+ YOE requirement in description -> must be rejected
        yoe = self.client.post(
            "/api/jobs",
            json={
                "company": "BigTech",
                "role": "Python Developer",
                "source": "remoteok",
                "location": "Remote",
                "notes": "Requires 5+ years of experience in Python and FastAPI.",
            },
        ).json()
        self.assertLess(yoe["fit"], 58)
        self.assertIn("3+ years", yoe["score_reason"].lower())

        # Junior / entry-level AI/ML role -> must pass!
        jr = self.client.post(
            "/api/jobs",
            json={
                "company": "StartupAI",
                "role": "Junior AI/ML Engineer",
                "source": "remoteok",
                "location": "Remote worldwide",
                "notes": "Python, PyTorch, RAG, LangGraph. 0-1 years experience welcome.",
                "contact_email": "jobs@startupai.test",
            },
        ).json()
        self.assertGreaterEqual(jr["fit"], 58)
        self.assertEqual(jr["status"], "Qualified")
        self.assertEqual(jr["cv"], "ai_ml")

    def test_poller_status_endpoint(self) -> None:
        r = self.client.get("/api/social/poller")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIn("running", data)
        self.assertIn("reddit", data)
        self.assertIn("facebook", data)

    def test_unified_pipeline_and_safe_reset(self) -> None:
        # Seed a qualified job and verify pipeline screens + auto-drafts + records telemetry
        self.client.post(
            "/api/jobs",
            json={
                "company": "PipeCo",
                "role": "Junior ML Engineer",
                "contact_email": "hiring@pipeco.test",
                "location": "Remote",
                "notes": "Python, PyTorch, RAG",
            },
        )
        run = self.client.post(
            "/api/pipeline/run",
            json={
                "poll_jobs": False,
                "screen_jobs": True,
                "auto_draft": True,
                "include_reddit": False,
                "include_facebook": False,
            },
        ).json()
        self.assertEqual(run["status"], "ok")
        self.assertEqual(run["stages"]["auto_draft"]["drafted"], 1)

        runs = self.client.get("/api/pipeline/runs").json()
        self.assertEqual(len(runs), 1)

        # Reset requires confirm=true
        denied = self.client.post("/api/db/reset", json={})
        self.assertEqual(denied.status_code, 400)

        wiped = self.client.post("/api/db/reset", json={"confirm": True}).json()
        self.assertGreaterEqual(wiped["cleared"]["oa_leads"], 1)
        self.assertEqual(self.client.get("/api/jobs").json()["total"], 0)

    def test_reddit_oauth_parsing(self) -> None:
        from unittest.mock import MagicMock, patch
        from backend.src import social_search

        fake_listing = {
            "data": {
                "children": [
                    {
                        "data": {
                            "id": "abc123",
                            "title": "[Hiring] Need a React & FastAPI developer",
                            "selftext": "Paid remote contract, budget $2000.",
                            "author": "founder_bob",
                            "subreddit_name_prefixed": "r/Entrepreneur",
                            "permalink": "/r/Entrepreneur/comments/abc123/hiring_dev/",
                            "created_utc": 1735200000,
                        }
                    }
                ]
            }
        }
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = fake_listing
        mock_resp.raise_for_status.return_value = None

        with patch.object(social_search, "_get_reddit_oauth_token", return_value=("fake_tok", "test-ua")):
            with patch("httpx.Client.get", return_value=mock_resp):
                items = social_search._search_reddit_oauth(["Entrepreneur"], ["hiring", "react", "fastapi"], "", "new", 5)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["community"], "r/Entrepreneur")
        self.assertEqual(items[0]["author"], "founder_bob")
        self.assertEqual(items[0]["intent_label"], "high_intent")
        self.assertIn("https://www.reddit.com/r/Entrepreneur/comments/abc123/", items[0]["url"])

    def test_agent_reach_rdt_cli_parsing(self) -> None:
        from unittest.mock import MagicMock, patch
        from backend.src import social_search

        fake_proc = MagicMock()
        fake_proc.returncode = 0
        fake_proc.stdout = (
            '{"ok":true,"schema_version":"1","data":{"posts":['
            '{"id":"rdt1","title":"[Hiring] Remote AI Engineer","body":"Paid project $3000",'
            '"author":"alice","subreddit":"forhire","permalink":"/r/forhire/comments/rdt1/ai/"}]}}'
        )
        with patch("shutil.which", return_value="/usr/local/bin/rdt"):
            with patch("subprocess.run", return_value=fake_proc):
                items = social_search._search_reddit_via_rdt_cli(["forhire"], ["hiring", "ai"], "", 5)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["community"], "r/forhire")
        self.assertEqual(items[0]["author"], "alice")
        self.assertEqual(items[0]["intent_label"], "high_intent")


if __name__ == "__main__":
    unittest.main()
