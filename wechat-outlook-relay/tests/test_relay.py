import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import relay

def message(text, **changes):
    obj = {"message_type":1,"from_user_id":"paired-user","create_time_ms":1000,
           "item_list":[{"type":1,"text_item":{"text":text}}]}
    obj.update(changes)
    return obj

class RelayTests(unittest.TestCase):
    def test_flagged_owner_only(self):
        for text, extra, reason in [
            ("mail: note", {}, "lead"),
            ("hello", {}, "no-prefix"),
            ("mail: note", {"from_user_id":"other"}, "not-paired-owner"),
            ("mail: note", {"group_id":"group"}, "not-private-chat"),
            ("mail: note", {"create_time_ms":99}, "older-message"),
            ("mail: note", {"item_list":[{"type":2}]}, "not-plain-text"),
        ]:
            with self.subTest(reason=reason):
                self.assertEqual(relay.classify(message(text, **extra),"paired-user","draft",100)[1], reason)

    def test_plain_test_never_copies_chat_text(self):
        body, reason = relay.classify(message("RELAY-TEST"),"paired-user","test",100)
        self.assertEqual(reason,"test-match")
        self.assertNotIn("RELAY-TEST",body)

    def test_draft_does_not_send_and_recipient_is_fixed(self):
        app = Mock()
        item = app.CreateItem.return_value
        item.SendUsingAccount.SmtpAddress = "s@example.test"
        relay.mail(app, Mock(), "opaque message: cc someone", "draft", "s@example.test", "r@example.test")
        self.assertEqual(item.To,"r@example.test")
        item.Display.assert_called_once()
        item.Send.assert_not_called()
        item.SendUsingAccount.SmtpAddress = "wrong@example.test"
        with self.assertRaises(ValueError):
            relay.mail(app, Mock(), "note", "send", "s@example.test", "r@example.test")
        item.Send.assert_not_called()

    def test_settings_disallow_recipient_lists_and_examples(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"settings.json"
            for recipient in ("r@example.com", "r@example.test; second@example.test"):
                p.write_text(json.dumps({"sender":"s@example.test","recipient":recipient}))
                with self.assertRaises(ValueError):
                    relay.settings(p)
            p.write_text(json.dumps({"sender":"s@example.test","recipient":"r@example.test"}))
            self.assertEqual(relay.settings(p),("s@example.test","r@example.test"))

    def test_rejects_cross_origin(self):
        for host in ("https://weixin.qq.com.invalid", "http://ilinkai.weixin.qq.com",
                     "https://ilinkai.weixin.qq.com@bad.invalid", "https://ilinkai.weixin.qq.com/x"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                relay.checked_base(host)

    def test_raw_utf8_and_exact_qr_url(self):
        expected = {"ret":0,"qrcode_img_content":"示例"}
        raw = json.dumps(expected,ensure_ascii=False).encode("utf-8")
        with patch.object(relay.subprocess,"run",return_value=Mock(returncode=0,stdout=b"OK:"+base64.b64encode(raw))) as run:
            self.assertEqual(relay.call(relay.BASE,"get_bot_qrcode",query={"bot_type":"3"},data={"local_token_list":[]}), expected)
            payload = json.loads(run.call_args.kwargs["input"])
            self.assertEqual(payload["url"],"https://ilinkai.weixin.qq.com/ilink/bot/get_bot_qrcode?bot_type=3")
            self.assertIsNone(payload["token"])
