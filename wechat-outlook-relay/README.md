# WeChat Outlook Relay

Forward explicitly marked text from your own WeChat ClawBot chat to a configured email address via classic Outlook for Windows. No OpenClaw runtime, hosted relay, or ChatGPT account is needed.

This is useful for dropping mobile notes, reference links, or tasks into an Outlook-based inbox. It does not remove the need to select the text. It cannot read Official Account subscriptions, forward article cards or media, sync other chats, or receive replies from email. Independent project, not affiliated with Tencent or Microsoft.

## Quick start / 快速开始

1. On Windows, install Python 3.13 and sign into **classic Outlook** with the sending account. New Outlook is not supported. Start Outlook.
2. Copy `settings.example.json` to `settings.json`. Set `sender` to an account already signed into classic Outlook. Set `recipient` to your own inbox for initial testing.
3. Double-click `start.cmd`. On first use it installs pinned dependencies into the checkout's local virtual environment using PyPI. The setup does not require administrator privileges.
4. Scan the locally generated QR code with WeChat and confirm on your phone. Send `RELAY-TEST` as text to ClawBot. The relay only opens a draft: check the sender and recipient, then send manually.
5. For normal use, run one of these commands from this directory:

   | Command | What it does |
   | --- | --- |
   | `.\start.cmd draft` | Opens a draft for each qualifying message; never sends automatically. |
   | `.\start.cmd send` | Sends to the fixed recipient after you type `YES` at startup. |
   
   Send a new plain-text message like `mail: Review the design notes` to ClawBot. Stop with Ctrl+C or close the terminal. Do not start multiple copies. Outlook policy or user prompts can prevent automatic sending; do not lower security settings.

中文版：在 Windows 上打开已登录的经典 Outlook，复制示例配置并填写自己的发件和收件邮箱。双击 `start.cmd`，微信扫码后发 `RELAY-TEST`，在 Outlook 检查并手动发送测试草稿。测试通过后再选草稿或自动发送模式；只处理本人主动发送的 `mail:` 开头纯文字。

## Privacy & limitations

- The relay checks the QR-confirmed owner's identifier and ignores groups, media, old messages and messages without the configured marker. The sender and recipient come from local settings, not the chat text.
- The client fetches the bot's inbound messages from WeChat to apply those filters locally. It does not persist chat bodies to its own files. Any forwarded text appears in Outlook and the recipient's mail service subject to their own retention policies.
- The browser displays the QR from a local file; do not share the QR, verification digits, local settings, or state directory. Pairing data and cursor are encrypted with Windows DPAPI for the current Windows user in `%LOCALAPPDATA%/WeChatOutlookRelay`. Closing the terminal stops polling. To disconnect, also unlink the bot in WeChat, then delete the local state directory.
- Supported proof so far: the Windows prototype delivered a real text message through Outlook to an email inbox. This generalized edition has offline tests; it has not been run against a live account. Tencent's protocol and Outlook policies may change.
- No changes are made to employer / marketing systems, and there is no batch-send interface. Use only with a WeChat account and recipient you are authorized to use.

## Development

Run `python -m unittest discover -s tests -v`. The tests use fixtures and mocked Outlook; they make no network calls. See [Tencent's published iLink protocol description](https://github.com/Tencent/openclaw-weixin/blob/main/docs/protocol.md).

## License

[MIT](LICENSE).
