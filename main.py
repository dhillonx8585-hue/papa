
import os
import json
import time
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from instagrapi import Client

status = "Disconnected"

class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({
            "bot": "PAPAPLAYER",
            "status": status
        }).encode())

def start_bot():
    global status

    username = os.getenv("IG_USERNAME")
    password = os.getenv("IG_PASSWORD")
    group_name = os.getenv("IG_GROUP_NAME")

    if not all([username, password, group_name]):
        print("Missing Instagram configuration", flush=True)
        return

    try:
        status = "Connecting"
        cl = Client()

        if not cl.login(username, password):
            raise RuntimeError("Login failed")

        print("Instagram login successful", flush=True)

        groups = [
            t for t in cl.direct_threads(amount=20)
            if t.thread_title == group_name.strip()
            and len(t.users) > 1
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
            messages = cl.direct_messages(
                thread_id, amount=20
            )

            for message in sorted(
                messages, key=lambda m: m.timestamp
            ):
                timestamp = message.timestamp.timestamp()

                if timestamp <= last_timestamp:
                    continue

                last_timestamp = timestamp

                if str(message.user_id) == str(cl.user_id):
                    continue

                command = (message.text or "").strip().lower()

                if command == "!ping":
                    cl.direct_send(
                        "Pong! PAPAPLAYER is online.",
                        thread_ids=[thread_id]
                    )

                elif command == "!help":
                    cl.direct_send(
                        "PAPAPLAYER Commands: !ping, !help",
                        thread_ids=[thread_id]
                    )

            time.sleep(60)

    except Exception as error:
        status = "Connection failed"
        print("Instagram error:", type(error).__name__, flush=True)

threading.Thread(
    target=start_bot, daemon=True
).start()

port = int(os.getenv("PORT", "10000"))

print(f"PAPAPLAYER running on port {port}", flush=True)

HTTPServer(
    ("0.0.0.0", port), Server
).serve_forever()
