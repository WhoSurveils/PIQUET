"""Discord and Telegram bots (piquet/chatbots.py): setup, linking, uniqueness, the copied-install hold, sending with
caps and the Wormhole fallback, dossier destinations, and read-only commands. The services are stood in for; nothing
goes out to the network."""
import json, time, unittest
from unittest import mock

from test_piquet import intel
import test_prose
from piquet import chatbots as C
from piquet import notify as N

TG_TOKEN = "123456789:" + "A" * 35
DC_TOKEN = "M" * 24 + "." + "x" * 6 + "." + "y" * 27


def setUpModule():
    test_prose.setUpModule()


# No module teardown: this module runs before test_piquet, and removing the shared copy here took every later
# check's database with it. test_prose and test_stack, which run after, remove it.


class FakeServices:
    """Answers chat_call as Discord and Telegram would, and keeps what was sent."""

    def __init__(self, note=""):
        self.sent, self.note = [], note

    def __call__(self, platform, token, method, path, body=None, files=None, timeout=60):
        self.sent.append((platform, method, path, body, files))
        if platform == "telegram":
            if path == "getMe":
                return {"id": 123456789, "username": "piquet_test_bot", "can_join_groups": True}
            if path == "getMyShortDescription":
                return {"short_description": self.note}
            if path.startswith("getChat"):
                return {"id": -100555, "title": "Ops room", "type": "supergroup"}
            if path.startswith("getUpdates"):
                return [{"update_id": 7, "message": {"chat": {"id": 42, "first_name": "Jo", "type": "private"}, "text": "hi"}}]
            return True
        if path == "/users/@me":
            return {"id": "900000000000000001", "username": "PiquetBot"}
        if path == "/applications/@me" and method == "GET":
            return {"id": "900000000000000001", "description": self.note}
        if path.startswith("/channels/") and method == "GET":
            return {"id": path.split("/")[2], "name": "briefs"}
        return {}


class Base(unittest.TestCase):
    def setUp(self):
        intel.kv_set("chatbots", [])
        intel.kv_set("dossiers", [])
        C.CHAT_LAST.clear()
        C.CHAT_HOLD.clear()
        self.svc = FakeServices()
        p = mock.patch.object(C, "chat_call", self.svc)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(C, "CHAT_GAP", {"discord": 0, "telegram": 0, "telegram_group": 0})
        q.start()
        self.addCleanup(q.stop)

    def add(self, platform="telegram", token=TG_TOKEN):
        return C.chat_add({"platform": platform, "token": token})["bot"]


class Setup(Base):
    def test_add_tags_the_bot_and_hides_the_token(self):
        b = self.add()
        self.assertEqual(b["name"], "@piquet_test_bot")
        self.assertNotIn("token", b)
        self.assertEqual(b["token_end"], TG_TOKEN[-4:])
        note = [x for x in self.svc.sent if x[2] == "setMyShortDescription"][0][3]["short_description"]
        self.assertIn(C.chat_tag(), note)

    def test_same_bot_twice_is_refused(self):
        self.add()
        with self.assertRaises(ValueError):
            self.add()

    def test_bad_token_is_refused_before_any_call(self):
        with self.assertRaises(ValueError):
            C.chat_add({"platform": "telegram", "token": "nope"})
        self.assertEqual(self.svc.sent, [])

    def test_bot_tagged_by_another_install_is_flagged(self):
        self.svc.note = f"{intel.APP} install 0123456789. Run by its owner's own {intel.APP}."
        r = C.chat_add({"platform": "discord", "token": DC_TOKEN})
        self.assertTrue(r.get("clash"))
        self.assertEqual(C.chat_bots(), [])
        r = C.chat_add({"platform": "discord", "token": DC_TOKEN, "force": True})
        self.assertTrue(r["ok"])

    def test_discord_invite_asks_only_for_sending(self):
        b = self.add("discord", DC_TOKEN)
        self.assertIn("permissions=52224", b["invite"])
        self.assertIn("client_id=900000000000000001", b["invite"])

    def test_link_checks_and_refuses_a_second_link(self):
        b = self.add()
        r = C.chat_link(b["id"], "-100555")
        self.assertEqual(r["label"], "Ops room")
        with self.assertRaises(ValueError):
            C.chat_link(b["id"], "-100555")
        with self.assertRaises(ValueError):
            C.chat_link(b["id"], "not a chat")

    def test_find_lists_chats_seen(self):
        b = self.add()
        chats = C.chat_find(b["id"])["chats"]
        self.assertEqual([c["id"] for c in chats], ["42"])

    def test_copied_install_holds_until_relinked(self):
        b = self.add()
        with mock.patch.object(N, "install_mark", return_value="someothermachine"):
            self.assertTrue(C.chat_held(C.chat_bot(b["id"])))
            C.chat_relink(b["id"])
            self.assertFalse(C.chat_held(C.chat_bot(b["id"])))

    def test_remove_takes_channels_off_dossiers(self):
        b = self.add()
        key = C.chat_link(b["id"], "-100555")["key"]
        d = N.dossier_default()
        d.update(id="d1", name="One", topic="watch-x", dest={"ntfy": True, "chats": [key]})
        intel.kv_set("dossiers", [d])
        C.chat_remove(b["id"])
        self.assertEqual(N.dossier("d1")["dest"]["chats"], [])


class Dest(Base):
    def test_a_channel_takes_one_dossier(self):
        b = self.add()
        key = C.chat_link(b["id"], "-100555")["key"]
        d = N.dossier_default()
        d.update(id="d1", name="One", topic="watch-x", dest={"ntfy": True, "chats": [key]})
        intel.kv_set("dossiers", [d])
        self.assertEqual(C.clean_dest({"ntfy": True, "chats": [key]}, did="d1")["chats"], [key])
        with self.assertRaises(ValueError):
            C.clean_dest({"ntfy": True, "chats": [key]}, did="d2")

    def test_somewhere_to_go_and_unknown_channels_dropped(self):
        with self.assertRaises(ValueError):
            C.clean_dest({"ntfy": False, "chats": []})
        self.assertEqual(C.clean_dest({"ntfy": True, "chats": ["bx:1"]})["chats"], [])


class Sending(Base):
    def setUp(self):
        super().setUp()
        self.b = self.add()
        self.key = C.chat_link(self.b["id"], "-100555")["key"]
        self.d = N._merge(N.dossier_default(), {"id": "d1", "name": "One", "topic": "watch-x", "dest": {"ntfy": False, "chats": [self.key]}})

    def sends(self, what):
        return [x for x in self.svc.sent if x[2] == what]

    def test_message_and_document(self):
        sent, errs = C.chat_send(self.d, "brief", "PRE-BRIEF", "**Top** [link](https://example.org/a)", None, b"%PDF-1", "brief-x.pdf")
        self.assertEqual(errs, [])
        self.assertEqual(len(sent), 1)
        text = self.sends("sendMessage")[0][3]["text"]
        self.assertIn("<b>Top</b>", text)
        self.assertIn('<a href="https://example.org/a">link</a>', text)
        self.assertEqual(self.sends("sendDocument")[0][4]["document"][0], "brief-x.pdf")

    def test_request_answers_never_go_to_chat(self):
        self.assertEqual(C.chat_send(self.d, "request", "t", "b"), ([], []))

    def test_over_the_cap_goes_lighter_then_wormhole(self):
        big = b"x" * (C.CHAT_FILE_CAP["telegram"] + 1)

        def lighter():
            yield b"%PDF-small", "brief.pdf", "\n\nwithout pictures"
        C.chat_send(self.d, "brief", "T", "B", None, big, "brief.pdf", lighter=lighter)
        self.assertEqual(self.sends("sendDocument")[0][4]["document"][2], b"%PDF-small")
        self.svc.sent.clear()
        with mock.patch("piquet.editions.wormhole_publish", return_value={"url": "https://wormhole.app/r#k", "expires": time.time() + 86400}), \
                mock.patch("piquet.editions.qr_png", return_value=b"PNG"):
            C.chat_send(self.d, "brief", "T", "B", None, big, "brief.pdf")
        self.assertIn("https://wormhole.app/r#k", self.sends("sendMessage")[0][3]["text"])
        self.assertEqual(self.sends("sendDocument"), [])
        self.assertEqual(len(self.sends("sendPhoto")), 1)

    def test_held_bot_sends_nothing(self):
        with mock.patch.object(N, "install_mark", return_value="someothermachine"):
            sent, errs = C.chat_send(self.d, "alert", "T", "B")
        self.assertEqual(sent, [])
        self.assertIn("held", errs[0])
        self.assertEqual(self.sends("sendMessage"), [])

    def test_deliver_with_ntfy_off_sends_only_to_chat(self):
        with mock.patch.object(N, "ntfy_publish") as pub:
            self.assertTrue(N.deliver(self.d, "alert", "FLASH thing", "body unique " + str(time.time())))
        pub.assert_not_called()
        self.assertEqual(len(self.sends("sendMessage")), 1)

    def test_sealed_dossier_chat_gets_plain_text(self):
        d = json.loads(json.dumps(self.d))
        d["dest"]["ntfy"] = True
        d["encrypt"] = {"on": True, "key": "k1", "value": "v1", "phrase": "phrase-long", "fp": "fp", "iter": 1000}
        with mock.patch.object(N, "ntfy_publish", return_value=200) as pub:
            N.deliver(d, "alert", "Plain title", "plain body " + str(time.time()))
        self.assertTrue(pub.call_args[0][2].startswith("Sealed dispatch"))
        self.assertIn("plain body", self.sends("sendMessage")[0][3]["text"])

    def test_discord_embed(self):
        db = self.add("discord", DC_TOKEN)
        key = C.chat_link(db["id"], "123456789012345678")["key"]
        d = N._merge(self.d, {"dest": {"ntfy": False, "chats": [key]}})
        C.chat_send(d, "alert", "FLASH", "body", "https://example.org", priority="urgent")
        em = [x for x in self.svc.sent if x[2].endswith("/messages")][0][3]["embeds"][0]
        self.assertEqual(em["color"], C.LEVEL_COLOUR["urgent"])
        self.assertEqual(em["url"], "https://example.org")


class Commands(Base):
    def test_answers_only_in_linked_channels(self):
        b = self.add()
        C.chat_link(b["id"], "-100555")
        b = C.chat_bot(b["id"])
        self.assertIsNone(C.chat_answer(b, "-100555", "/nothing"))
        self.assertIn("only in channels", C.chat_answer(b, "999", "/status"))
        self.assertIn("running", C.chat_answer(b, "-100555", "/status@piquet_test_bot"))
        self.assertIsInstance(C.chat_answer(b, "-100555", "/flash"), str)
        self.assertIsInstance(C.chat_answer(b, "-100555", "/brief"), str)

    def test_commands_on_lists_them_with_the_service(self):
        b = self.add()
        C.chat_commands_set(b["id"], True)
        self.assertTrue(C.chat_bot(b["id"])["commands"])
        self.assertEqual([c["command"] for c in [x for x in self.svc.sent if x[2] == "setMyCommands"][0][3]["commands"]], list(C.CHAT_COMMANDS))
        C.chat_commands_set(b["id"], False)
        self.assertFalse(C.chat_bot(b["id"])["commands"])

    def test_ws_frames(self):
        ws = C._WS.__new__(C._WS)
        ws.parts, ws.buf = [], b""

        class Sock:
            def recv(self, n):
                return bytes([0x81, 9]) + b'{"op":11}'
        ws.s = Sock()
        self.assertEqual(ws.frames(), [{"op": 11}])


class Scrub(unittest.TestCase):
    def test_bot_token_out_of_the_network_log(self):
        e = {"kind": "http", "url": f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"}
        intel.traffic_add(e)
        self.assertNotIn(TG_TOKEN.split(":")[1], e["url"])


if __name__ == "__main__":
    unittest.main()
