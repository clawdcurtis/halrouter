#!/usr/bin/env python3
"""
halrouter/chat.py -- multi-turn conversation client for Hermes agent API servers.

Usage:
    python chat.py <port>
    python chat.py 8642          # talk to rex
    python chat.py 8646          # talk to shorf

The agent's API key is fetched from Doppler using the port-to-profile mapping.
Session continuity is maintained via X-Hermes-Session-Id across turns.
"""

import json
import os
import subprocess
import sys
import tempfile

BASE_HOST = "http://172.17.0.1"

PORT_TO_PROFILE = {
    8642: "rex",
    8643: "zoe",
    8644: "ned",
    8645: "joe",
    8646: "shorf",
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
        print(f"Usage: {sys.argv[0]} <port>")
        print(f"Known ports: {', '.join(str(p) for p in PORT_TO_PROFILE)}")
        sys.exit(1)

    try:
        port = int(sys.argv[1])
    except ValueError:
        print(f"Error: port must be an integer, got '{sys.argv[1]}'")
        sys.exit(1)

    profile = PORT_TO_PROFILE.get(port)
    if not profile:
        print(f"Warning: port {port} not in known profile map, using generic key lookup")
        profile = str(port)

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
