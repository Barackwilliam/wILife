import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from core.agent import channels, whatsapp
from core.models import ApprovalRequest


def _response(status, payload):
    r = mock.Mock()
    r.status_code = status
    r.json.return_value = payload
    r.text = json.dumps(payload)
    return r


ALL_CHANNELS = dict(
    AGENT_ENABLED=True,
    AGENT_SELF_CHANNEL="all",
    EMAIL_CHANNEL_ENABLED=True,
    RESEND_API_KEY="re_test",
    AGENT_EMAIL_FROM="wILife <agent@example.com>",
    AGENT_EMAIL_TO="owner@example.com",
    TELEGRAM_ENABLED=True,
    TELEGRAM_BOT_TOKEN="123:abc",
    AGENT_TELEGRAM_CHAT_ID="42",
    WHATSAPP_ENABLED=True,
    WHATSAPP_PROVIDER="baileys",
    WHATSAPP_BRIDGE_URL="http://bridge.test",
    WHATSAPP_BRIDGE_KEY="bridge-key",
    AGENT_DEFAULT_RECIPIENT="0712345678",
    AGENT_DEFAULT_COUNTRY_CODE="255",
)


def _fake_post(url, json=None, headers=None, timeout=None):
    if "resend" in url:
        return _response(200, {"id": "email-1"})
    if "telegram" in url:
        return _response(200, {"result": {"message_id": 7}})
    if url.startswith("http://bridge.test"):
        return _response(200, {"success": True, "id": "wa-1"})
    raise AssertionError(f"unexpected URL {url}")


@override_settings(**ALL_CHANNELS)
class SendToSelfAllChannelsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")

    def test_sends_on_every_configured_channel(self):
        with mock.patch("requests.post", side_effect=_fake_post) as post:
            result = channels.send_to_self(self.user, "*Kumbusho* test")

        self.assertEqual(result, {"email": "email-1", "telegram": 7, "whatsapp": "wa-1"})
        urls = [c.args[0] for c in post.call_args_list]
        self.assertEqual(len(urls), 3)

        bridge_call = next(c for c in post.call_args_list if c.args[0].startswith("http://bridge.test"))
        self.assertEqual(bridge_call.args[0], "http://bridge.test/send")
        self.assertEqual(bridge_call.kwargs["json"]["to"], "255712345678")
        self.assertTrue(bridge_call.kwargs["json"]["text"].startswith("*Kumbusho* test\n━"))
        self.assertEqual(bridge_call.kwargs["headers"]["X-Bridge-Key"], "bridge-key")

    def test_one_failing_channel_does_not_stop_the_others(self):
        def post(url, **kw):
            if "telegram" in url:
                return _response(401, {"description": "Unauthorized"})
            return _fake_post(url, **kw)

        with mock.patch("requests.post", side_effect=post):
            result = channels.send_to_self(self.user, "hello")

        self.assertEqual(set(result), {"email", "whatsapp"})

    def test_raises_when_every_channel_fails(self):
        with mock.patch("requests.post", return_value=_response(401, {})):
            with self.assertRaises(channels.DeliveryError):
                channels.send_to_self(self.user, "hello")

    @override_settings(TELEGRAM_ENABLED=False, WHATSAPP_BRIDGE_URL="")
    def test_skips_unconfigured_channels(self):
        self.assertEqual(channels.ready_channels(self.user), ["email"])
        with mock.patch("requests.post", side_effect=_fake_post):
            self.assertEqual(channels.send_to_self(self.user, "hi"), {"email": "email-1"})

    @override_settings(AGENT_SELF_CHANNEL="telegram")
    def test_single_channel_mode_still_uses_one_channel(self):
        with mock.patch("requests.post", side_effect=_fake_post) as post:
            self.assertEqual(channels.send_to_self(self.user, "hi"), 7)
        self.assertEqual(post.call_count, 1)


@override_settings(**ALL_CHANNELS)
class BriefRecipientTests(TestCase):
    def test_brief_goes_to_lowest_pk_active_user(self):
        from core.agent.brief import _brief_recipients

        owner = User.objects.create_user("owner", password="x")
        User.objects.create_user("other", password="x")
        # Updating a row moves it to the end of the Postgres heap, so an
        # unordered query would now return "other" first.
        owner.last_login = timezone.now()
        owner.save(update_fields=["last_login"])

        for channel in ("email", "telegram", "all"):
            with override_settings(AGENT_SELF_CHANNEL=channel):
                recipients = _brief_recipients()
            self.assertEqual(len(recipients), 1)
            self.assertEqual(recipients[0][0], owner)


@override_settings(**ALL_CHANNELS)
class BaileysSendTests(TestCase):
    def test_retries_while_bridge_reconnects(self):
        responses = [_response(503, {"error": "not connected"}), _response(200, {"id": "wa-9"})]
        with mock.patch("requests.post", side_effect=responses), mock.patch("time.sleep"):
            self.assertEqual(whatsapp.send_whatsapp("0712345678", "hi"), "wa-9")

    def test_unknown_number_is_a_permanent_failure(self):
        with mock.patch("requests.post", return_value=_response(404, {"error": "not on WhatsApp"})) as post:
            with self.assertRaises(whatsapp.WhatsAppError):
                whatsapp.send_whatsapp("0712345678", "hi")
        self.assertEqual(post.call_count, 1)

    @override_settings(WHATSAPP_BRIDGE_KEY="")
    def test_not_ready_without_bridge_key(self):
        self.assertFalse(whatsapp.configured())


@override_settings(**ALL_CHANNELS)
class BaileysIncomingTests(TestCase):
    url = "/agent/whatsapp/baileys/"

    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")
        self.approval = ApprovalRequest.objects.create(
            user=self.user, tool="draft_client_message", code="1234",
            recipient_name="Client", recipient_number="255700000001",
            body="Habari", expires_at=timezone.now() + timezone.timedelta(hours=1),
        )

    def post(self, data, key="bridge-key"):
        return self.client.post(self.url, json.dumps(data), content_type="application/json",
                                HTTP_X_BRIDGE_KEY=key)

    def test_rejects_wrong_key(self):
        self.assertEqual(self.post({"phone": "255712345678", "message": "OK 1234"}, key="nope").status_code, 403)

    def test_owner_can_approve_and_gets_reply(self):
        with mock.patch("requests.post", side_effect=_fake_post) as post:
            r = self.post({"phone": "255712345678", "message": "OK 1234"})

        self.assertEqual(r.status_code, 200)
        self.assertIn("Imetumwa", r.json()["reply"])
        self.approval.refresh_from_db()
        self.assertEqual(self.approval.status, "sent")
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent, {"to": "255700000001", "text": "Habari"})

    def test_stranger_is_ignored(self):
        with mock.patch("requests.post") as post:
            r = self.post({"phone": "255799999999", "message": "OK 1234"})
        self.assertEqual(r.json()["reply"], "")
        post.assert_not_called()
        self.approval.refresh_from_db()
        self.assertEqual(self.approval.status, "pending")

    def test_ordinary_chat_is_ignored(self):
        r = self.post({"phone": "255712345678", "message": "habari yako"})
        self.assertEqual(r.json()["reply"], "")


class ExportTests(TestCase):
    def setUp(self):
        from core.models import Income, Schedule
        self.user = User.objects.create_user("owner", password="x")
        self.client.force_login(self.user)
        today = timezone.localdate()
        Income.objects.create(user=self.user, amount=1000, source="Salary", date=today)
        start = timezone.make_aware(timezone.datetime(2026, 10, 2, 9, 30))
        Schedule.objects.create(user=self.user, title="Kikao", start_datetime=start,
                                end_datetime=start + timezone.timedelta(hours=1))

    def test_excel_export_with_schedules(self):
        import io
        import pandas as pd

        r = self.client.get("/export/excel/")
        self.assertEqual(r.status_code, 200)
        sheets = pd.read_excel(io.BytesIO(r.content), sheet_name=None)
        self.assertEqual(sheets["Incomes"]["source"].tolist(), ["Salary"])
        # Stored in UTC, written in local (Dar es Salaam) time.
        self.assertEqual(str(sheets["Schedule"]["start_datetime"][0]), "2026-10-02 09:30:00")

    def test_pdf_export(self):
        r = self.client.get("/export/pdf/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))


@override_settings(**ALL_CHANNELS)
class WhatsAppQrPageTests(TestCase):
    url = "/agent/whatsapp/qr/"

    def test_requires_staff(self):
        user = User.objects.create_user("plain", password="x")
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_staff_sees_bridge_page_without_key_in_html(self):
        admin = User.objects.create_user("admin", password="x", is_staff=True)
        self.client.force_login(admin)
        bridge = mock.Mock(status_code=200, content=b"<h2>Scan with WhatsApp</h2>",
                           headers={"Content-Type": "text/html"})
        with mock.patch("requests.get", return_value=bridge) as get:
            r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Scan with WhatsApp", r.content)
        self.assertNotIn(b"bridge-key", r.content)
        self.assertEqual(get.call_args.kwargs["params"], {"key": "bridge-key"})


@override_settings(**ALL_CHANNELS)
class ScheduleReminderJobTests(TestCase):
    def test_due_reminder_is_sent_and_marked(self):
        from core.agent.jobs import run_schedule_reminders
        from core.models import Profile, Schedule

        user = User.objects.create_user("owner", password="x")
        Profile.objects.get_or_create(user=user)
        now = timezone.now()
        schedule = Schedule.objects.create(
            user=user, title="Kikao", start_datetime=now + timezone.timedelta(minutes=30),
            end_datetime=now + timezone.timedelta(hours=1), reminder_datetime=now - timezone.timedelta(minutes=1),
        )
        with mock.patch("requests.post", side_effect=_fake_post):
            result = run_schedule_reminders(now=now)

        self.assertEqual((result["sent"], result["failed"]), (1, 0))
        schedule.refresh_from_db()
        self.assertTrue(schedule.reminder_sent)


class UiFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")
        self.client.force_login(self.user)

    def test_home_redirects_signed_in_users_to_dashboard(self):
        self.assertRedirects(self.client.get("/app/"), "/dashboard/")

    def test_task_toggle_flips_status(self):
        from core.models import Task
        task = Task.objects.create(user=self.user, title="T", date=timezone.localdate())
        self.client.post(f"/task/{task.pk}/toggle/")
        task.refresh_from_db()
        self.assertEqual(task.status, "done")
        self.client.post(f"/task/{task.pk}/toggle/")
        task.refresh_from_db()
        self.assertEqual(task.status, "pending")

    def test_task_toggle_rejects_get_and_other_users(self):
        from core.models import Task
        other = User.objects.create_user("other", password="x")
        task = Task.objects.create(user=other, title="T", date=timezone.localdate())
        self.assertEqual(self.client.get(f"/task/{task.pk}/toggle/").status_code, 405)
        self.assertEqual(self.client.post(f"/task/{task.pk}/toggle/").status_code, 404)

    def test_dashboard_prefs_reach_js_as_valid_json(self):
        from core.models import DashboardPreference
        DashboardPreference.objects.create(user=self.user, hidden_widgets='{"goals": true}')
        r = self.client.get("/dashboard/")
        self.assertContains(r, '<script id="hidden-widgets" type="application/json">{"goals": true}</script>', html=False)

    def test_cycle_calendar_requires_login_and_escapes_text(self):
        from core.models import MenstrualCycleRecord
        MenstrualCycleRecord.objects.create(user=self.user, start_date=timezone.localdate(),
                                            end_date=timezone.localdate(), symptoms="it's </script>")
        r = self.client.get("/period")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "it's </script>")
        self.client.logout()
        self.assertEqual(self.client.get("/period").status_code, 302)

    def test_calendar_includes_tasks_and_events(self):
        from core.models import Schedule, Task
        Task.objects.create(user=self.user, title="Pay rent", date=timezone.localdate(), priority="high")
        now = timezone.now()
        Schedule.objects.create(user=self.user, title="Dentist", start_datetime=now, end_datetime=now)
        r = self.client.get("/calendar/")
        self.assertContains(r, "Pay rent")
        self.assertContains(r, "task-high")
        self.assertContains(r, "Dentist")

    def test_profile_saves_whatsapp_number(self):
        self.client.post("/profile/", {"username": "owner", "email": "o@x.com", "whatsapp_number": "0712345678"})
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.whatsapp_number, "0712345678")


class MessageFormatTests(TestCase):
    BRIEF = (
        "☀️ *Habari za asubuhi, William*\n_Jumamosi_\n\n📅 *Ratiba ya leo*\n  09:00  Kikao\n\n"
        "✅ *Vipaumbele*\n  🔴 Invoice\n  Kupiga simu\n\n💰 *Mwezi huu*\n  Mapato:   TZS 1,000\n"
    )
    APPROVAL = (
        "✍️ *Rasimu inasubiri idhini*\n\n*Kwenda kwa:* Asha\n────────────\nHabari <b>Asha</b>\n────────────\n\n"
        "Soma: https://example.com/r/\nJibu *OK 1234* kutuma\nJibu *NO 1234* kufuta\n"
    )

    def test_parse_reads_the_message_structure(self):
        from core.agent.message_format import parse
        emoji, title, blocks = parse(self.BRIEF)
        self.assertEqual((emoji, title), ("☀️", "Habari za asubuhi, William"))
        kinds = [k for k, _ in blocks if k != "space"]
        self.assertEqual(kinds, ["note", "section", "item", "section", "item", "item", "section", "kv"])
        self.assertIn(("kv", ("Mapato", "TZS 1,000")), blocks)

        _, _, blocks = parse(self.APPROVAL)
        self.assertIn(("label", {"label": "Kwenda kwa", "value": "Asha"}), blocks)
        self.assertIn(("quote", ["Habari <b>Asha</b>"]), blocks)
        self.assertIn(("link", ("Soma", "https://example.com/r/")), blocks)
        self.assertEqual(blocks[-1], ("replies", [("OK", "1234", "kutuma"), ("NO", "1234", "kufuta")]))

    def test_email_html_is_designed_and_escaped(self):
        from core.agent.email_channel import to_html
        out = to_html(self.APPROVAL)
        self.assertIn("Rasimu inasubiri idhini", out)
        self.assertIn('href="https://example.com/r/"', out)
        self.assertIn("OK 1234", out)
        self.assertIn("&lt;b&gt;Asha&lt;/b&gt;", out)
        self.assertNotIn("<b>Asha</b>", out)

    def test_chat_version_adds_rule_bullets_and_signature(self):
        from core.agent.message_format import CHAT_RULE, for_chat
        out = for_chat(self.BRIEF)
        lines = out.splitlines()
        self.assertEqual(lines[1], CHAT_RULE)
        self.assertIn("  • 09:00  Kikao", lines)
        self.assertIn("  🔴 Invoice", lines)
        self.assertIn("  • Kupiga simu", lines)
        self.assertTrue(out.endswith("_— wILife_"))
        numbered = for_chat("📰 *Rasimu*\n\n1. [Dunia] A\n2. [Afrika] B")
        self.assertIn("1. [Dunia] A", numbered)

    @override_settings(**{**ALL_CHANNELS, "EMAIL_CHANNEL_ENABLED": False, "TELEGRAM_ENABLED": False})
    def test_messages_to_william_use_the_chat_format_but_messages_to_clients_do_not(self):
        from core.agent import channels
        with mock.patch("requests.post", side_effect=_fake_post) as post:
            channels.send_to_self(None, "⏰ *Kumbusho*\n\nKikao")
            channels.send_to_other("255700000009", "Habari Asha")
        texts = [c.kwargs["json"]["text"] for c in post.call_args_list if c.args[0].endswith("/send")]
        self.assertTrue(texts[0].startswith("⏰ *Kumbusho*\n━"))
        self.assertEqual(texts[1], "Habari Asha")

    def test_site_paths_become_absolute_links(self):
        from core.agent.message_format import email_html
        text = "📰 *Rasimu*\n\nSoma/hariri: /habari-admin/rasimu/\nMwezi huu (tangu 01/10)"
        with override_settings(SITE_URL="https://www.wlife.online"):
            out = email_html(text)
        self.assertIn('href="https://www.wlife.online/habari-admin/rasimu/"', out)
        self.assertIn("01/10", out)  # a date is not mistaken for a link
        with override_settings(SITE_URL=""):
            self.assertNotIn('href="/habari-admin', email_html(text))


class MonthlySavingsTests(TestCase):
    """The example from the design: Oct overspends, Nov pays it back and reaches, Dec misses."""

    def setUp(self):
        from datetime import date
        from core.models import Expense, Goal, Income
        self.D = date
        self.user = User.objects.create_user("w", password="x")
        self.goal = Goal.objects.create(user=self.user, title="Akiba ya kila mwezi", kind="monthly_savings",
                                        target_value=300000, start_date=date(2026, 10, 1), target_date=date(2026, 10, 31))
        for d, amount in [(date(2026, 10, 3), 900000), (date(2026, 11, 3), 1000000), (date(2026, 12, 3), 800000)]:
            Income.objects.create(user=self.user, amount=amount, source="kazi", date=d)
        for d, amount in [(date(2026, 10, 9), 980000), (date(2026, 11, 9), 620000), (date(2026, 12, 9), 650000)]:
            Expense.objects.create(user=self.user, amount=amount, category="bills", date=d)
        # Money moved to savings is not spending.
        Expense.objects.create(user=self.user, amount=100000, category="savings", date=date(2026, 12, 20))

    def test_ledger_carries_only_real_deficits(self):
        from core.savings import ledger
        oct_, nov, dec = ledger(self.goal, today=self.D(2026, 12, 28))
        self.assertEqual((oct_.saved, oct_.debt_out, oct_.status), (-80000, 80000, "deficit"))
        self.assertEqual((nov.debt_in, nov.debt_paid, nov.toward_goal, nov.status), (80000, 80000, 300000, "reached"))
        self.assertEqual((dec.debt_in, dec.toward_goal, dec.shortfall, dec.status), (0, 150000, 150000, "in_progress"))

    def test_editing_a_closed_month_recomputes_the_chain(self):
        from core.models import Income
        from core.savings import ledger
        Income.objects.create(user=self.user, amount=100000, source="ziada", date=self.D(2026, 10, 30))
        oct_, nov, _ = ledger(self.goal, today=self.D(2026, 12, 28))
        self.assertEqual((oct_.debt_out, nov.debt_in, nov.surplus), (0, 0, 80000))

    def test_current_value_follows_income_and_expenses(self):
        from core.models import Expense
        from core.savings import sync
        with mock.patch("django.utils.timezone.localdate", return_value=self.D(2026, 11, 20)):
            sync(self.goal)
            self.goal.refresh_from_db()
            self.assertEqual(self.goal.current_value, 300000)
            Expense.objects.create(user=self.user, amount=50000, category="food", date=self.D(2026, 11, 21))
            self.goal.refresh_from_db()
            self.assertEqual(self.goal.current_value, 250000)  # updated by the signal
            self.assertEqual(self.goal.target_date, self.D(2026, 11, 30))

    def test_goal_pages_show_debt_first_and_history(self):
        self.client.force_login(self.user)
        with mock.patch("django.utils.timezone.localdate", return_value=self.D(2026, 11, 5)):
            r = self.client.get("/goals/")
            self.assertContains(r, "Pay back Oktoba 2026")
            r = self.client.get(f"/goals/{self.goal.pk}/")
            self.assertContains(r, "Month by month")
            self.assertContains(r, "80,000 carried over")

    def test_form_creates_a_monthly_goal_without_dates(self):
        from core.models import Goal
        self.client.force_login(self.user)
        r = self.client.post("/goals/add/", {"title": "Akiba", "kind": "monthly_savings", "target_value": "200000",
                                             "status": "active", "start_date": "2026-10-15", "category": "personal"})
        self.assertEqual(r.status_code, 302)
        g = Goal.objects.get(title="Akiba")
        self.assertEqual((g.kind, g.category, g.start_date.day), ("monthly_savings", "finance", 1))
        r = self.client.post("/goals/add/", {"title": "Bila tarehe", "kind": "manual", "target_value": "5",
                                             "status": "active", "start_date": "2026-10-15", "category": "personal"})
        self.assertEqual(r.status_code, 200)  # a manual goal still needs a target date

    def test_brief_and_month_end_report(self):
        from core.savings import brief_lines, run_watch
        lines = "\n".join(brief_lines(self.user, today=self.D(2026, 11, 5)))
        self.assertIn("Deni la mwezi uliopita", lines)
        now = timezone.make_aware(timezone.datetime(2026, 11, 1, 7, 0))
        with mock.patch("core.agent.channels.send_to_self") as send:
            first = run_watch(now=now)
            second = run_watch(now=now)
        self.assertEqual((first["sent"], second["sent"]), (1, 0))  # once per month
        self.assertIn("Mwezi umeisha hasi kwa TZS 80,000", send.call_args.args[1])

    def test_overspend_warning_is_sent_once(self):
        from core.models import Expense
        from core.savings import run_watch
        Expense.objects.create(user=self.user, amount=2000000, category="bills", date=self.D(2026, 12, 10))
        now = timezone.make_aware(timezone.datetime(2026, 12, 12, 9, 0))
        with mock.patch("core.agent.channels.send_to_self") as send:
            run_watch(now=now)
            run_watch(now=now)
        warnings = [c for c in send.call_args_list if "uko hasi" in c.args[1]]
        self.assertEqual(len(warnings), 1)


@override_settings(JAMIITEK_URL="https://jamiitek.test", JAMIITEK_TOKEN="team-secret")
class JamiiTekTeamTests(TestCase):
    """The link to the JamiiTek AI team: reports in, drafts in, decisions out."""

    H = {"HTTP_X_WORKERS_TOKEN": "team-secret"}

    def setUp(self):
        self.user = User.objects.create_user("william", "w@example.com", "x")

    def post(self, payload, **headers):
        return self.client.post("/agent/jamiitek/", data=json.dumps(payload),
                                content_type="application/json", **(headers or self.H))

    def remote(self, body, status=200):
        response = mock.Mock(status_code=status)
        response.json.return_value = body
        return mock.patch("core.agent.jamiitek_team.requests.request", return_value=response)

    def test_inbox_needs_token(self):
        self.assertEqual(self.post({"kind": "report", "text": "x"}, HTTP_X_WORKERS_TOKEN="bad").status_code, 403)

    def test_report_is_delivered_to_owner(self):
        with mock.patch("core.agent.channels.send_to_self") as sent:
            r = self.post({"kind": "report", "text": "👔 *William — Mpango wa leo*\n\nHabari"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(sent.call_args[0][0], self.user)
        self.assertIn("Mpango wa leo", sent.call_args[0][1])

    def test_report_delivery_failure_tells_jamiitek(self):
        with mock.patch("core.agent.channels.send_to_self", side_effect=channels.DeliveryError("down")):
            r = self.post({"kind": "report", "text": "x"})
        self.assertEqual(r.status_code, 502)

    def approval(self):
        with mock.patch("core.agent.approvals.send_to_self") as preview:
            r = self.post({"kind": "approval", "task_id": 42, "worker": "diana",
                           "title": "Invoice INV-1 imechelewa", "context": "Diana (Fedha na ofisi) · Email",
                           "recipient_name": "Asha", "recipient": "asha@example.com",
                           "subject": "Ukumbusho", "body": "Habari Asha, tafadhali lipa."})
        self.assertEqual(r.status_code, 200)
        return r.json()["code"], preview

    def test_draft_becomes_approval_request_once(self):
        code, preview = self.approval()
        approval = ApprovalRequest.objects.get(code=code)
        self.assertEqual(approval.tool, "jamiitek_task")
        self.assertEqual(approval.external_ref, "42")
        self.assertIn("Habari Asha", approval.body)
        self.assertIn(f"OK {code}", preview.call_args[0][1])
        again, _ = self.approval()
        self.assertEqual(again, code)
        self.assertEqual(ApprovalRequest.objects.count(), 1)

    def test_ok_asks_jamiitek_to_send(self):
        from core.agent import approvals
        code, _ = self.approval()
        with self.remote({"ok": True, "message": "Email imetumwa kwa asha@example.com."}) as call:
            ok, reply = approvals.approve(code, user=self.user)
        self.assertTrue(ok)
        self.assertIn("Email imetumwa", reply)
        method, url = call.call_args[0]
        self.assertEqual((method, url), ("POST", "https://jamiitek.test/wafanyakazi/api/kazi/42/idhinisha/"))
        self.assertEqual(call.call_args[1]["headers"]["X-Workers-Token"], "team-secret")
        self.assertEqual(ApprovalRequest.objects.get(code=code).status, "sent")

    def test_ok_when_jamiitek_is_down_points_to_panel(self):
        import requests
        from core.agent import approvals
        code, _ = self.approval()
        with mock.patch("core.agent.jamiitek_team.requests.request", side_effect=requests.ConnectionError()):
            ok, reply = approvals.approve(code, user=self.user)
        self.assertFalse(ok)
        self.assertIn("/manage/wafanyakazi/", reply)
        self.assertEqual(ApprovalRequest.objects.get(code=code).status, "failed")

    def test_no_tells_jamiitek_to_drop_it(self):
        from core.agent import approvals
        code, _ = self.approval()
        with self.remote({"ok": True, "message": "Kazi imeachwa."}) as call:
            ok, reply = approvals.reject(code, user=self.user)
        self.assertTrue(ok)
        self.assertTrue(call.call_args[0][1].endswith("/wafanyakazi/api/kazi/42/kataa/"))
        self.assertEqual(ApprovalRequest.objects.get(code=code).status, "rejected")

    def test_team_command(self):
        from core.agent import jamiitek_team
        self.assertTrue(jamiitek_team.is_team_command(" Timu? "))
        self.assertFalse(jamiitek_team.is_team_command("timu ya mpira ilishinda"))
        status = {"ok": True, "team": [
            {"slug": "william", "name": "William", "role": "Kiongozi mkuu", "open": 0, "awaiting": 0, "stale": 0},
            {"slug": "diana", "name": "Diana", "role": "Fedha na ofisi", "open": 1, "awaiting": 2, "stale": 1}],
            "awaiting": [{"worker_name": "Diana", "title": "Invoice INV-1", "wilife_code": "4821"}]}
        with self.remote(status):
            text = jamiitek_team.status_text()
        self.assertIn("*Diana* (Fedha na ofisi): kazi wazi 1 · 2 zinasubiri idhini, 1 zimekwama", text)
        self.assertIn("*OK 4821*", text)


class ChannelsStatusPageTests(TestCase):
    """/agent/channels/ — kwa nini WhatsApp haimfikii William, bila Render Shell."""

    url = "/agent/channels/"

    def setUp(self):
        self.staff = User.objects.create_user("william", password="x", is_staff=True)

    def test_staff_only(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    @override_settings(AGENT_SELF_CHANNEL="email", WHATSAPP_BRIDGE_KEY="", WHATSAPP_BRIDGE_URL="",
                       AGENT_DEFAULT_RECIPIENT="")
    def test_default_setup_explains_why_no_whatsapp_arrives(self):
        self.client.force_login(self.staff)
        page = self.client.get(self.url).content.decode()
        self.assertIn("Sasa ni &#x27;email&#x27;", page)
        self.assertIn("AGENT_SELF_CHANNEL=all", page)
        self.assertIn("Bila key hii bridge haiwashwi", page)
        self.assertIn("AGENT_DEFAULT_RECIPIENT", page)

    @override_settings(**ALL_CHANNELS)
    def test_everything_ready_and_test_message_reaches_the_bridge(self):
        self.client.force_login(self.staff)
        status = mock.Mock(status_code=200)
        status.json.return_value = {"connected": True}
        sent = mock.Mock(status_code=200)
        sent.json.return_value = {"id": "wa-9"}
        with mock.patch("core.agent.whatsapp.requests.get", return_value=status), \
                mock.patch("core.agent.whatsapp.requests.post", return_value=sent) as post:
            page = self.client.get(self.url).content.decode()
            self.assertNotIn("❌", page)
            r = self.client.post(self.url, {"action": "test"})
        self.assertContains(r, "Imetumwa kwa 255712345678 (id=wa-9)")
        self.assertEqual(post.call_args.args[0], "http://bridge.test/send")
        self.assertEqual(post.call_args.kwargs["json"]["to"], "255712345678")

    @override_settings(**ALL_CHANNELS)
    def test_unlinked_bridge_shows_the_real_error(self):
        self.client.force_login(self.staff)
        status = mock.Mock(status_code=200)
        status.json.return_value = {"connected": False, "status": "qr"}
        refused = mock.Mock(status_code=503, text='{"error":"not connected (qr)"}')
        with mock.patch("core.agent.whatsapp.requests.get", return_value=status), \
                mock.patch("core.agent.whatsapp.requests.post", return_value=refused), \
                mock.patch("core.agent.whatsapp.time.sleep"):
            r = self.client.post(self.url, {"action": "test"})
        page = r.content.decode()
        self.assertIn("uscan QR", page)
        self.assertIn("Imeshindwa: bridge HTTP 503", page)


class MonthlyStatementTests(TestCase):
    def setUp(self):
        from datetime import date
        from core.models import Expense, Income
        self.user = User.objects.create_user("mwezi", password="pass12345")
        self.today = date(2026, 12, 16)
        Income.objects.create(user=self.user, amount=500000, source="Mteja", date=date(2026, 12, 1))
        Income.objects.create(user=self.user, amount=100000, source="Mteja", date=date(2026, 12, 31))
        Expense.objects.create(user=self.user, amount=200000, category="food", date=date(2026, 12, 10))
        Expense.objects.create(user=self.user, amount=50000, category="savings", date=date(2026, 12, 20))
        Income.objects.create(user=self.user, amount=300000, source="Mteja", date=date(2026, 10, 5))
        Expense.objects.create(user=self.user, amount=400000, category="bills", date=date(2026, 10, 30))
        Income.objects.create(user=self.user, amount=1, source="zamani", date=date(2025, 1, 1))
        other = User.objects.create_user("mwingine", password="pass12345")
        Income.objects.create(user=other, amount=999999, source="x", date=date(2026, 12, 5))

    def test_whole_months_newest_first(self):
        from decimal import Decimal
        from core.savings import monthly_statement
        st = monthly_statement(self.user, today=self.today)
        rows = st["rows"]
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["label"], "Desemba 2026")
        self.assertTrue(rows[0]["is_current"])
        self.assertEqual(rows[0]["period"], "1 – 31 Des")
        self.assertEqual(rows[0]["income"], Decimal("600000"))      # tarehe 1 na 31 zote ndani
        self.assertEqual(rows[0]["spending"], Decimal("200000"))    # akiba haihesabiwi
        self.assertEqual(rows[0]["saved"], Decimal("50000"))
        self.assertEqual(rows[0]["net"], Decimal("350000"))
        self.assertEqual(rows[0]["spend_pct"], 33)
        self.assertEqual(rows[1]["income"], 0)                       # Novemba tupu
        self.assertIsNone(rows[1]["spend_pct"])
        self.assertEqual(rows[2]["label"], "Oktoba 2026")
        self.assertEqual(rows[2]["net"], Decimal("-100000"))
        self.assertTrue(st["more"])                                   # 2025 iko nje ya miezi 12
        self.assertEqual(st["totals"]["income"], Decimal("900000"))

    def test_all_months(self):
        from core.savings import monthly_statement
        st = monthly_statement(self.user, today=self.today, months=None)
        self.assertEqual(st["rows"][-1]["label"], "Januari 2025")
        self.assertEqual(len(st["rows"]), 24)
        self.assertFalse(st["more"])

    def test_empty_user(self):
        from core.savings import monthly_statement
        u = User.objects.create_user("tupu", password="pass12345")
        self.assertEqual(monthly_statement(u, today=self.today)["rows"], [])

    def test_dashboard_shows_table(self):
        self.client.login(username="mwezi", password="pass12345")
        r = self.client.get("/dashboard/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Taarifa ya Mapato na Matumizi ya Kila Mwezi")
        self.assertContains(r, "monthly-table")
        r = self.client.get("/dashboard/?miezi=zote")
        self.assertContains(r, "Januari 2025")


class MoneyLedgerTests(TestCase):
    """Jedwali moja la mapato na matumizi ya mwezi (/money/) likiwa na rekodi nyingi."""

    def setUp(self):
        from datetime import date
        from core.models import Expense, Income
        self.user = User.objects.create_user("daftari", password="pass12345")
        incomes = [Income(user=self.user, amount=1000 + i, source=f"Mteja {i}", date=date(2026, 11, 1 + i % 30))
                   for i in range(150)]
        incomes.append(Income(user=self.user, amount=777777, source="Kazi ya JamiiTek", notes="website ya duka",
                              date=date(2026, 11, 15)))
        Income.objects.bulk_create(incomes)
        cats = ["food", "transport", "bills", "savings"]
        Expense.objects.bulk_create([Expense(user=self.user, amount=500 + i, category=cats[i % 4],
                                             notes=f"rekodi {i}", date=date(2026, 11, 1 + i % 30))
                                     for i in range(200)])
        Income.objects.create(user=self.user, amount=5, source="Oktoba", date=date(2026, 10, 31))
        other = User.objects.create_user("jirani", password="pass12345")
        Income.objects.create(user=other, amount=999999, source="Mteja 1", date=date(2026, 11, 3))
        self.client.login(username="daftari", password="pass12345")

    def test_month_totals_and_pages(self):
        from decimal import Decimal
        from core import ledger
        from core.models import Expense, Income
        data = ledger.month_ledger(self.user, ledger.parse_month("2026-11", timezone.localdate()))
        self.assertEqual(data["rows"].count(), 351)
        inc = sum(1000 + i for i in range(150)) + 777777
        self.assertEqual(data["month"]["income"], Decimal(inc))
        spend = sum(500 + i for i in range(200) if i % 4 != 3)
        self.assertEqual(data["month"]["spending"], Decimal(spend))
        self.assertEqual(data["month"]["saved"], Decimal(sum(500 + i for i in range(200) if i % 4 == 3)))
        r = self.client.get("/money/?mwezi=2026-11")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["entries"]), 50)
        self.assertEqual(r.context["page"].paginator.num_pages, 8)
        self.assertContains(r, "Novemba 2026")
        self.assertNotContains(r, "999,999")                         # mtumiaji mwingine haonekani
        dates = [e["date"] for e in r.context["entries"]]
        self.assertEqual(dates, sorted(dates, reverse=True))         # mpya kwanza
        r = self.client.get("/money/?mwezi=2026-11&ukurasa=8")
        self.assertEqual(len(r.context["entries"]), 1)
        self.assertEqual(Income.objects.count() + Expense.objects.count(), 353)

    def test_filters_search_sort(self):
        r = self.client.get("/money/?mwezi=2026-11&aina=mapato")
        self.assertEqual(r.context["page"].paginator.count, 151)
        self.assertTrue(all(e["is_income"] for e in r.context["entries"]))
        r = self.client.get("/money/?mwezi=2026-11&aina=akiba")
        self.assertEqual(r.context["page"].paginator.count, 50)
        r = self.client.get("/money/?mwezi=2026-11&aina=matumizi")
        self.assertEqual(r.context["page"].paginator.count, 150)
        r = self.client.get("/money/?mwezi=2026-11&kundi=transport")
        self.assertEqual(r.context["page"].paginator.count, 50)
        r = self.client.get("/money/?mwezi=2026-11&q=duka")             # maelezo ya mapato
        self.assertEqual([e["title"] for e in r.context["entries"]], ["Kazi ya JamiiTek"])
        self.assertEqual(r.context["found"]["income"], 777777)
        r = self.client.get("/money/?mwezi=2026-11&q=usafiri")          # jina la kundi kwa Kiswahili
        self.assertEqual(r.context["page"].paginator.count, 50)
        r = self.client.get("/money/?mwezi=2026-11&panga=kubwa")
        self.assertEqual(r.context["entries"][0]["amount"], 777777)
        r = self.client.get("/money/?mwezi=2026-11&panga=ndogo")
        self.assertEqual(r.context["entries"][0]["amount"], 500)

    def test_bad_month_falls_back_and_nav(self):
        r = self.client.get("/money/?mwezi=mbaya")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context["nav"]["is_current"])
        self.assertIsNone(r.context["nav"]["next"])
        r = self.client.get("/money/?mwezi=2026-10")
        self.assertEqual(r.context["page"].paginator.count, 1)
        self.assertEqual(r.context["nav"]["prev"].month, 9)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get("/money/").status_code, 302)

    def test_income_and_expense_lists_are_paged(self):
        r = self.client.get("/expense/")
        self.assertEqual(len(r.context["expenses"]), 50)
        self.assertEqual(r.context["count"], 200)
        r = self.client.get("/expense/?q=rekodi 199")
        self.assertEqual(r.context["page"].paginator.count, 1)
        r = self.client.get("/income/?q=jamiitek")
        self.assertEqual(r.context["page"].paginator.count, 1)
        r = self.client.get("/income/?page=4")
        self.assertEqual(r.context["page"].number, 4)

    def test_statement_by_year(self):
        from datetime import date
        from core.savings import monthly_statement
        st = monthly_statement(self.user, today=date(2026, 12, 16), year=2026)
        self.assertEqual(st["years"], [2026])
        self.assertEqual(st["rows"][0]["label"], "Desemba 2026")
        self.assertEqual(st["rows"][-1]["label"], "Oktoba 2026")
        r = self.client.get("/dashboard/?mwaka=2026")
        self.assertContains(r, "year-chips")
        self.assertContains(r, "/money/?mwezi=2026-11")
