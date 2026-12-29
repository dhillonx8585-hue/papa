import os
import json
import time
import threading
import hmac
import re
import html
from urllib.parse import parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from instagrapi import Client

status = "Ready - start login manually"
verify_key = os.getenv("IG_VERIFY_KEY", "")
guard = threading.Condition()
started = False
pending = False
used_challenge = False
deadline = 0.0
submitted = None

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PAPAPLAYER verification</title>
<style>body{font:16px system-ui;background:#101827;color:#fff;margin:0;padding:24px}
main{max-width:440px;margin:30px auto;background:#1b263b;padding:24px;border-radius:12px}
input,button{box-sizing:border-box;width:100%;padding:12px;margin:6px 0 16px;border-radius:7px;border:1px solid #64748b;font:inherit}
button{background:#b8f1c5;color:#13311c;font-weight:700;cursor:pointer}
small{color:#b9c6d6}h1{font-size:24px}</style>
<main><h1>PAPAPLAYER — Verify</h1><p>MESSAGE</p>
<form method="post" action="/verify" autocomplete="off">
<label>Private access key (IG_VERIFY_KEY)</label>
<input name="key" type="password" required maxlength="64" autocomplete="off">
<button name="action" value="start">Start Instagram login</button>
<label>6-digit Instagram email code</label>
<input name="code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code">
<button name="action" value="verify">Submit code</button>
</form><small>Start once, then check the email and submit the latest code. Never share the key or code. This page does not save codes.</small></main></html>"""

def key_configured():
    return bool(re.fullmatch(r"[0-9a-f]{64}", verify_key))

def request_code(username, choice):
    global pending, used_challenge, deadline, submitted, status
    with guard:
        if used_challenge:
            raise RuntimeError("Additional verification required")
        used_challenge = True
        pending = True
        deadline = time.monotonic() + 300
        status = "Waiting for verification code"
        print("Instagram verification requested; waiting for owner", flush=True)
        try:
            while submitted is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Verification expired")
                guard.wait(remaining)
            code = submitted
            submitted = None
            status = "Verifying"
            return code
        finally:
            pending = False

class Server(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Keep credentials and verification request details out of HTTP logs.
        return

    def respond(self, code, content, content_type):
        body = content.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def page(self, message, code=200):
        self.respond(code, PAGE.replace("MESSAGE", html.escape(message)), "text/html; charset=utf-8")

    def do_GET(self):
        if self.path == "/verify":
            self.page("Use your private access key to begin.")
        elif self.path == "/":
            self.respond(200, json.dumps({"bot": "PAPAPLAYER", "status": status}), "application/json")
        else:
            self.respond(404, "Not found.", "text/plain")

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        global started, submitted, status
        if self.path != "/verify":
            self.respond(404, "Not found.", "text/plain")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 512 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise ValueError()
            data = parse_qs(self.rfile.read(length).decode("utf-8"), max_num_fields=4)
            key = data.get("key", [""])[0]
        except (ValueError, UnicodeError):
            self.page("Invalid request.", 400)
            return
        if not key_configured() or not hmac.compare_digest(key.encode("utf-8"), verify_key.encode("utf-8")):
            self.page("Access denied.", 403)
            return
        action = data.get("action", [""])[0]
        if action == "start":
            with guard:
                if started:
                    self.page("Login already started. Current status: " + status, 409)
                    return
                started = True
                status = "Connecting"
                threading.Thread(target=start_bot, daemon=True).start()
            self.page("Login requested. Check your Instagram email. If a code arrives, enter the access key and code here.")
        elif action == "verify":
            code = data.get("code", [""])[0]
            with guard:
                if not pending or time.monotonic() >= deadline or submitted is not None:
                    self.page("There is no active verification request.", 409)
                    return
                if not re.fullmatch(r"[0-9]{6}", code):
                    self.page("Enter six digits.", 400)
                    return
                submitted = code
                guard.notify_all()
            self.page("Code submitted for verification. Check the bot status.")
        else:
            self.page("Invalid action.", 400)

def start_bot():
    global status
    username = os.getenv("IG_USERNAME")
    password = os.getenv("IG_PASSWORD")
    group_name = os.getenv("IG_GROUP_NAME")
    if not all([username, password, group_name]):
        status = "Missing Instagram configuration"
        print(status, flush=True)
        return
    try:
        cl = Client()
        cl.challenge_code_handler = request_code
        if not cl.login(username, password):
            raise RuntimeError("Login failed")
        print("Instagram login successful", flush=True)
        groups = [
            t for t in cl.direct_threads(amount=20)
            if t.thread_title == group_name.strip() and len(t.users) > 1
        ]
        if len(groups) != 1:
            status = "Group not found or ambiguous"
            print(status, flush=True)
            return
        thread_id = int(groups[0].id)
        last_timestamp = time.time()
        status = "Connected"
        print("Instagram group connected", flush=True)
        while True:
            messages = cl.direct_messages(thread_id, amount=20)
            for message in sorted(messages, key=lambda m: m.timestamp):
                timestamp = message.timestamp.timestamp()
                if timestamp <= last_timestamp:
                    continue
                last_timestamp = timestamp
                if str(message.user_id) == str(cl.user_id):
                    continue
                command = (message.text or "").strip().lower()
                if command == "!ping":
                    cl.direct_send("Pong! PAPAPLAYER is online.", thread_ids=[thread_id])
                elif command == "!help":
                    cl.direct_send("PAPAPLAYER Commands: !ping, !help", thread_ids=[thread_id])
            time.sleep(60)
    except Exception as error:
        status = "Connection failed"
        print("Instagram error:", type(error).__name__, flush=True)

if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))
    print(f"PAPAPLAYER running on port {port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Server).serve_forever()
