#!/usr/bin/env python3
"""
halrouter/chat.py -- multi-turn conversation client for Hermes agent API servers.

Usage:
    python chat.py <agent>
    python chat.py rex
    python chat.py shorf

The agent's API key is fetched from Doppler using the agent's profile name.
Session continuity is maintained via X-Hermes-Session-Id across turns.
"""

import json
import os
import subprocess
import sys
import tempfile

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
        print(f"Error fetching API key for profile '{profile}': {result.stderr.strip()}")
        sys.exit(1)
    return result.stdout.strip()


def chat(message: str, port: int, api_key: str, session_id: str = None):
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
        print(f"Usage: {sys.argv[0]} <agent>")
        print(f"Known agents: {', '.join(PROFILE_TO_PORT)}")
        sys.exit(1)

    profile = sys.argv[1].lower()
    if profile not in PROFILE_TO_PORT:
        print(f"Error: unknown agent '{profile}'. Known agents: {', '.join(PROFILE_TO_PORT)}")
        sys.exit(1)

    port = PROFILE_TO_PORT[profile]

    print(f"Connecting to agent '{profile}' at {BASE_HOST}:{port}")
    api_key = get_api_key(profile)

    # Check health
    health = subprocess.run(
        ["curl", "-s", "--max-time", "3", f"{BASE_HOST}:{port}/health"],
        capture_output=True, text=True
    )
    try:
        h = json.loads(health.stdout)
        print(f"Status: {h.get('status')} | version: {h.get('version')}")
    except Exception:
        print(f"Warning: could not reach agent at port {port}")
        sys.exit(1)

    print(f"\nMulti-turn chat session with {profile} (port {port}). Type 'quit' to exit.\n")

    session_id = None
    while True:
        try:
            user_input = input("YOU: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        if user_input.lower() in ("quit", "exit", "q"):
            break
        if not user_input:
            continue

        reply, session_id = chat(user_input, port, api_key, session_id)
        print(f"AGENT: {reply}")
        print(f"       [session: {session_id}]\n")


if __name__ == "__main__":
    main()
