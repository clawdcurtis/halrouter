#!/usr/bin/env python3
"""
halrouter/chat.py -- conversation client for Hermes agent API servers.

Interactive mode (multi-turn REPL):
    python chat.py <agent>
    python chat.py rex

One-shot mode (single message, streamed output):
    python chat.py <agent> "your message here"
    python chat.py rex "what todos do I have?"
    echo "what todos do I have?" | python chat.py rex

Session continuity is maintained via X-Hermes-Session-Id across turns.
API keys are fetched from Doppler using the agent's profile name.
"""

import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import urllib.error

BASE_HOST = "http://172.17.0.1"

PROFILE_TO_PORT = {
    "rex":   8642,
    "zoe":   8643,
    "ned":   8644,
    "joe":   8645,
    "shorf": 8646,
}


def get_api_key(profile: str) -> str:
    result = subprocess.run(
        ["doppler", "secrets", "get", "API_SERVER_KEY",
         "--project", profile, "--config", "dev", "--plain"],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        print(f"Error fetching API key for profile '{profile}': {result.stderr.strip()}", file=sys.stderr)
        sys.exit(1)
    return result.stdout.strip()


def check_health(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"{BASE_HOST}:{port}/health", timeout=3) as r:
            h = json.loads(r.read())
            print(f"[{h.get('status', '?')} | v{h.get('version', '?')}]", file=sys.stderr)
            return True
    except Exception:
        return False


def stream(message: str, port: int, api_key: str, session_id: str = None):
    """Send message and stream response chunks to stdout. Returns final session_id."""
    url = f"{BASE_HOST}:{port}/v1/chat/completions"
    body = json.dumps({
        "model": "hermes-agent",
        "stream": True,
        "messages": [{"role": "user", "content": message}]
    }).encode()

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    if session_id:
        headers["X-Hermes-Session-Id"] = session_id

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")

    new_session_id = session_id
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            # Grab session ID from response headers
            new_session_id = resp.headers.get("X-Hermes-Session-Id", session_id)

            # Stream SSE chunks
            for raw_line in resp:
                line = raw_line.decode("utf-8").rstrip("\n\r")
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    delta = chunk["choices"][0]["delta"].get("content", "")
                    if delta:
                        sys.stdout.write(delta)
                        sys.stdout.flush()
                except (json.JSONDecodeError, KeyError, IndexError):
                    continue

    except urllib.error.HTTPError as e:
        body = e.read().decode()
        print(f"\n[HTTP {e.code}]: {body}", file=sys.stderr)
        sys.exit(1)

    sys.stdout.write("\n")
    sys.stdout.flush()
    return new_session_id


def chat(message: str, port: int, api_key: str, session_id: str = None):
    """Send message, return (reply_text, new_session_id). Non-streaming."""
    hdr_file = tempfile.mktemp()
    args = [
        "curl", "-s",
        "-H", f"Authorization: Bearer {api_key}",
        "-H", "Content-Type: application/json",
        "-D", hdr_file,
    ]
    if session_id:
        args += ["-H", f"X-Hermes-Session-Id: {session_id}"]

    body = json.dumps({
        "model": "hermes-agent",
        "messages": [{"role": "user", "content": message}]
    })

    result = subprocess.run(
        args + ["-d", body, f"{BASE_HOST}:{port}/v1/chat/completions"],
        capture_output=True, text=True
    )

    new_session_id = session_id
    try:
        with open(hdr_file) as f:
            for line in f:
                if line.lower().startswith("x-hermes-session-id:"):
                    new_session_id = line.split(":", 1)[1].strip()
        os.unlink(hdr_file)
    except Exception:
        pass

    try:
        data = json.loads(result.stdout)
        reply = data["choices"][0]["message"]["content"]
    except Exception as e:
        reply = f"[parse error: {e}]\nraw: {result.stdout[:500]}"

    return reply, new_session_id


def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <agent> [message]")
        print(f"Known agents: {', '.join(PROFILE_TO_PORT)}")
        sys.exit(1)

    profile = sys.argv[1].lower()
    if profile not in PROFILE_TO_PORT:
        print(f"Error: unknown agent '{profile}'. Known agents: {', '.join(PROFILE_TO_PORT)}")
        sys.exit(1)

    port = PROFILE_TO_PORT[profile]
    api_key = get_api_key(profile)

    if not check_health(port):
        print(f"Error: agent '{profile}' is not reachable at {BASE_HOST}:{port}", file=sys.stderr)
        sys.exit(1)

    # One-shot mode: message passed as argument or piped via stdin
    if len(sys.argv) >= 3:
        message = " ".join(sys.argv[2:])
        stream(message, port, api_key)
        return

    if not sys.stdin.isatty():
        message = sys.stdin.read().strip()
        if message:
            stream(message, port, api_key)
        return

    # Interactive REPL mode
    print(f"Multi-turn chat with {profile} (port {port}). Type 'quit' to exit.\n", file=sys.stderr)
    session_id = None
    while True:
        try:
            user_input = input("YOU: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.", file=sys.stderr)
            break

        if user_input.lower() in ("quit", "exit", "q"):
            break
        if not user_input:
            continue

        reply, session_id = chat(user_input, port, api_key, session_id)
        print(f"AGENT: {reply}")
        print(f"       [session: {session_id}]\n", file=sys.stderr)


if __name__ == "__main__":
    main()
