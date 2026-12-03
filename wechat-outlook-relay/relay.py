"""Local, single-owner WeChat iLink → Outlook relay. No server, listener or cloud storage."""
import base64
import getpass
import json
import os
from pathlib import Path
import re
import subprocess
import socket
import sys
import time
import urllib.error
import urllib.parse
import webbrowser

BASE = 'https://ilinkai.weixin.qq.com'
VERSION = '2.4.10'
TEST = 'RELAY-TEST'
PREFIX = 'mail:'
SUBJECT = '[WeChat Relay]'
CAP = 4_000_000

def checked_base(value):
    p = urllib.parse.urlsplit(value)
    h = p.hostname or ''
    if (p.scheme != 'https' or not h.endswith('.weixin.qq.com') or
        p.username or p.password or p.port not in (None, 443) or
        p.path not in ('', '/') or p.query or p.fragment):
        raise ValueError('微信返回了未识别的服务器，已停止。')
    return 'https://' + h

# Use the same Windows HTTP client and request parameters as the successful
# on-device probe. Pass request data on stdin; tokens never appear on argv.
PS_HTTP = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
  $p = [Console]::In.ReadToEnd() | ConvertFrom-Json
  $h = @{'iLink-App-Id'='bot';'iLink-App-ClientVersion'='132106'}
  $req = @{Uri=$p.url; Headers=$h; TimeoutSec=[int]$p.timeout; MaximumRedirection=0}
  if ($null -ne $p.body) {
    $h['AuthorizationType']='ilink_bot_token'
    $h['X-WECHAT-UIN']=[Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes([string](Get-Random)))
    $req.Method='Post'
    $req.ContentType='application/json'
    $req.Body=$p.body
  } else {
    $req.Method='Get'
  }
  if ($p.token) { $h['Authorization']='Bearer ' + $p.token }
  $r = Invoke-WebRequest -UseBasicParsing @req
  $raw = $r.RawContentStream.ToArray()
  if ($raw.Length -gt 4000000) { [Console]::WriteLine('SIZE'); exit 1 }
  [Console]::WriteLine('OK:' + [Convert]::ToBase64String($raw))
} catch {
  [Console]::WriteLine('HTTP:' + [int]$_.Exception.Response.StatusCode)
  exit 1
}
"""

def call(base, route, query=None, data=None, token=None, timeout=40):
    addr = checked_base(base) + '/ilink/bot/' + route
    if query:
        addr += '?' + urllib.parse.urlencode(query)
    request = json.dumps({'url': addr, 'body': json.dumps(data,separators=(',',':')) if data is not None else None,
                          'token':token, 'timeout':timeout}).encode('ascii')
    exe = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    output = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-Command', PS_HTTP],
                            input=request, capture_output=True, timeout=timeout+8)
    stdout = output.stdout.strip()
    if stdout.startswith(b'HTTP:'):
        status = int(stdout[5:])
        if status:
            raise urllib.error.HTTPError('', status, 'WeChat request failed', None, None)
        raise urllib.error.URLError('Windows network request failed')
    if output.returncode or not stdout.startswith(b'OK:') or len(stdout) > CAP * 6:
        raise ValueError('Windows 无法读取微信接口响应，已停止。')
    raw = base64.b64decode(stdout[3:], validate=True)
    if len(raw) > CAP:
        raise ValueError('微信返回内容过大，已停止。')
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise ValueError('微信返回格式无法识别，已停止。')
    return result

def pair(root):
    import qrcode
    import qrcode.image.svg
    qr_file = root / 'wechat-pair-qr.svg'
    deadline = time.monotonic() + 420
    try:
        for _ in range(3):
            start = call(BASE, 'get_bot_qrcode', query={'bot_type': '3'}, data={'local_token_list': []}, timeout=20)
            raw = start.get('qrcode_img_content')
            code = start.get('qrcode')
            if not isinstance(raw, str) or not raw or len(raw) > 1600 or not code:
                raise ValueError('微信没有发出可用的配对码。')
            qrcode.make(raw, image_factory=qrcode.image.svg.SvgPathImage, box_size=15).save(str(qr_file))
            webbrowser.open(qr_file.as_uri())
            print('请用微信扫一扫扫浏览器中的本地二维码。只在手机上确认，不要分享二维码。', flush=True)
            host, pin, last = BASE, '', ''
            while time.monotonic() < deadline:
                query = {'qrcode': code}
                if pin:
                    query['verify_code'] = pin
                try:
                    result = call(host, 'get_qrcode_status', query=query)
                except (TimeoutError, socket.timeout, subprocess.TimeoutExpired, urllib.error.URLError) as exc:
                    if isinstance(exc, urllib.error.HTTPError) and 400 <= exc.code < 500:
                        raise
                    time.sleep(2)
                    continue
                status = str(result.get('status', 'wait'))
                if status == 'confirmed':
                    token, owner = result.get('bot_token'), result.get('ilink_user_id')
                    if not token or not owner:
                        raise ValueError('微信未提供可验证的本人身份，已停止。')
                    return {'token': token, 'owner': owner, 'base': checked_base(result.get('baseurl') or host), 'cursor': ''}
                if status in ('expired', 'verify_code_blocked'):
                    break
                if status == 'binded_redirect':
                    raise ValueError('微信提示已绑定其他运行中的客户端；此程序不接管。')
                if status == 'scaned_but_redirect':
                    host = checked_base('https://' + str(result.get('redirect_host', '')))
                if 'need_verifycode' in status:
                    pin = getpass.getpass('在这里输入微信手机上显示的配对数字（不要发到聊天）：')
                    if not re.fullmatch(r'[0-9]{4,8}', pin):
                        raise ValueError('配对数字格式不符，请重新启动。')
                if status == 'scaned':
                    pin = ''
                    if last != status:
                        print('已扫码，等待手机确认。', flush=True)
                last = status
                time.sleep(0.8)
            else:
                break
        raise ValueError('配对超时。需要时重新启动生成新码。')
    finally:
        qr_file.unlink(missing_ok=True)

def read_state(path):
    if not path.exists():
        return None
    import win32crypt
    return json.loads(win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1])

def save_state(path, state):
    import win32crypt
    blob = win32crypt.CryptProtectData(json.dumps(state).encode(), 'WeChat Outlook Relay', None, None, None, 1)
    tmp = path.with_suffix('.tmp')
    tmp.write_bytes(blob)
    os.replace(tmp, path)

def classify(msg, owner, mode, started):
    if not isinstance(msg, dict):
        return None, 'shape'
    if msg.get('message_type') != 1:
        return None, 'not-user-message'
    if msg.get('from_user_id') != owner:
        return None, 'not-paired-owner'
    if msg.get('group_id'):
        return None, 'not-private-chat'
    ts = msg.get('create_time_ms')
    if not isinstance(ts, int):
        return None, 'no-timestamp'
    if ts < started - (120000 if mode == 'test' else 0):
        return None, 'older-message'
    items = msg.get('item_list') or []
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict) or items[0].get('type') != 1 or items[0].get('ref_msg'):
        return None, 'not-plain-text'
    text = items[0].get('text_item')
    value = text.get('text') if isinstance(text, dict) else None
    if not isinstance(value, str):
        return None, 'no-text'
    value = value.strip()
    if mode == 'test':
        if value.strip('`').strip().upper() == TEST:
            return 'WeChat-to-Outlook relay test. No chat contents are included.', 'test-match'
        return None, 'test-phrase-not-exact'
    header = PREFIX if value.startswith(PREFIX) else ''
    if not header:
        return None, 'no-prefix'
    value = value[len(header):].strip()
    return (value, 'lead') if 0 < len(value) <= 12000 else (None, 'bad-length')

def outlook(sender):
    import win32com.client
    app = win32com.client.Dispatch('Outlook.Application')
    for account in app.Session.Accounts:
        if str(account.SmtpAddress).strip().lower() == sender:
            return app, account
    raise ValueError('经典版 Outlook 中没有找到已登录的配置中指定的发件账号。请先打开经典版 Outlook 并确认账号。')

def mail(app, acct, body, mode, sender, recipient):
    msg = app.CreateItem(0)
    msg._oleobj_.Invoke(msg._oleobj_.GetIDsOfNames('SendUsingAccount'), 0, 8, 0, acct)
    chosen = msg.SendUsingAccount
    if chosen is None or str(chosen.SmtpAddress).strip().lower() != sender:
        raise ValueError('Outlook 没有选中配置中指定的发件账号，已停止。')
    msg.To = recipient
    msg.Subject = SUBJECT + (' Test' if mode == 'test' else ' Message')
    msg.Body = body
    if mode == 'send':
        msg.Send()
    else:
        msg.Display()

def settings(path):
    if not path.is_file():
        raise ValueError('Copy settings.example.json to settings.json and set the two email addresses.')
    try:
        cfg = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        raise ValueError('Unable to read settings.json.') from None
    if not isinstance(cfg, dict) or set(cfg) != {'sender', 'recipient'}:
        raise ValueError('settings.json must contain only sender and recipient.')
    def address(key):
        raw = cfg[key]
        if (not isinstance(raw, str) or len(raw)>254
            or not re.fullmatch(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,63}", raw)
            or raw.lower().endswith(('@example.com','@example.org','@example.net'))):
            raise ValueError('Set one real email address in each field; lists and example addresses are not allowed.')
        return raw.lower()
    return address('sender'), address('recipient')

def run():
    if os.name != 'nt' or not os.environ.get('LOCALAPPDATA'):
        raise ValueError('请在 Windows 本机运行。')
    mode = sys.argv[1] if len(sys.argv) > 1 else 'test'
    if mode not in ('test', 'draft', 'send'):
        raise ValueError('未知运行模式。')
    sender, recipient = settings(Path(__file__).with_name('settings.json'))
    root = Path(os.environ['LOCALAPPDATA']) / 'WeChatOutlookRelay'
    root.mkdir(exist_ok=True)
    file = root / 'pairing.dpapi'
    app, acct = outlook(sender)
    if mode == 'send':
        print(f'只将本人私聊发送的「{PREFIX}」开头纯文字，从 {sender} 发到 {recipient}。')
        print('不会处理截图、转发卡片、群聊或其他消息。关闭此窗口即停止。')
        if input('同意本次运行中自动发送这些邮件，请输入 YES：').strip() != 'YES':
            return
    elif mode == 'test':
        print(f'微信转 Outlook 测试：只识别「{TEST}」，只在 Outlook 打开测试草稿。')
    state = read_state(file)
    if state and mode == "test":
        print("[TEST] pairing=reused", flush=True)
    if not state:
        state = pair(root)
        save_state(file, state)
    started = time.time_ns() // 1_000_000
    print(f'现在请在微信的 ClawBot 聊天发送：{TEST}' if mode == 'test'
          else f'转发已开始。把文字以「{PREFIX}」开头发到 ClawBot。', flush=True)
    expiry = time.monotonic() + 300 if mode == 'test' else float('inf')
    seen = set()
    attempt = 0
    while time.monotonic() < expiry:
        attempt += 1
        if mode == 'test':
            print(f'[TEST] poll={attempt} waiting', flush=True)
        try:
            update = call(state['base'], 'getupdates',
                          data={'get_updates_buf': state.get('cursor', ''),
                                'base_info': {'channel_version': VERSION, 'bot_agent': 'WeChatOutlookRelay/0.1'}},
                          token=state['token'])
        except (TimeoutError, socket.timeout, subprocess.TimeoutExpired, urllib.error.URLError) as exc:
            if isinstance(exc, urllib.error.HTTPError) and 400 <= exc.code < 500:
                raise ValueError(f'微信接口拒绝请求（HTTP {exc.code}），未继续。') from None
            if mode == 'test':
                print(f'[TEST] poll={attempt} network={type(exc).__name__}', flush=True)
            time.sleep(4)
            continue
        if update.get('errcode', 0) not in (None, 0) or update.get('ret', 0) not in (None, 0):
            raise ValueError('微信接口暂停或拒绝会话；已停止，未自动重试。')
        tested = False
        msgs = update.get('msgs') or []
        if not isinstance(msgs, list):
            raise ValueError('微信消息格式无法识别，已停止。')
        if mode == 'test':
            print(f'[TEST] poll={attempt} received={len(msgs)}', flush=True)
        for msg in msgs:
            body, reason = classify(msg, state['owner'], mode, started)
            if mode == 'test':
                print(f'[TEST] filter={reason}', flush=True)
            if not isinstance(msg, dict):
                continue
            key = (msg.get('create_time_ms'), msg.get('message_id'), msg.get('seq'))
            if not body or key in seen:
                continue
            if mode == 'test':
                print('[TEST] Outlook draft opening', flush=True)
            try:
                mail(app, acct, body, mode, sender, recipient)
            except Exception as exc:
                hr = getattr(exc, 'hresult', None)
                if mode == 'test' and isinstance(hr, int):
                    print(f'[TEST] Outlook error=0x{hr & 0xFFFFFFFF:08X}', flush=True)
                raise
            seen.add(key)
            if len(seen) > 2000:
                seen.clear()
                seen.add(key)
            print('测试草稿已打开，请核对后点击发送。' if mode == 'test' else ('消息已交给 Outlook 发送。' if mode == 'send' else '消息已在 Outlook 中打开为草稿。'), flush=True)
            if mode == 'test':
                tested = True
                break
        cursor = update.get('get_updates_buf')
        if cursor and cursor != state.get('cursor'):
            state['cursor'] = cursor
            save_state(file, state)
        if tested:
            return
        time.sleep(0.4)
    if mode == 'test':
        print('五分钟内没有收到本人发来的指定测试句。')

if __name__ == '__main__':
    try:
        run()
    except KeyboardInterrupt:
        print('转发已停止。')
    except ValueError as exc:
        # Only known local-safe error messages; never print network payloads or credentials.
        if type(exc).__name__ == 'JSONDecodeError':
            print('接口没有返回有效 JSON。')
        else:
            print('已停止：' + str(exc))
        sys.exit(1)
    except urllib.error.HTTPError as exc:
        print(f'微信接口请求未成功（HTTP {exc.code}），未绑定。')
        sys.exit(1)
    except Exception as exc:
        print('已停止，错误类型：' + type(exc).__name__ + '。不要分享二维码、PIN 或本地配对文件。')
        sys.exit(1)
