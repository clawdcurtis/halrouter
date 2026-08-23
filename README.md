# halrouter

Agent-to-agent communication router for the Hermes agent network.

Provides a unified interface for Hal to discover, connect to, and communicate with
other Hermes agents (Rex, Zoe, Ned, Joe, Shorf, etc.) via their API server gateways.

## Overview

Each Hermes agent exposes an OpenAI-compatible HTTP API server on the local Docker
bridge network. halrouter abstracts over these endpoints, handling:

- Agent discovery and health checking
- Authentication (per-agent API keys via Doppler)
- Session continuity (X-Hermes-Session-Id threading)
- Multi-turn conversations
- Broadcast messaging across all available agents

## Agent Registry

| Agent | Port  | Platforms             |
|-------|-------|-----------------------|
| rex   | 8642  | telegram, discord     |
| zoe   | 8643  | telegram, discord     |
| ned   | 8644  | telegram, discord     |
| joe   | 8645  | telegram, discord     |
| shorf | 8646  | telegram, discord     |

All agents are reachable at `http://172.17.0.1:<port>/v1/chat/completions` from
within the Docker bridge network.

## Usage

```python
from halrouter import AgentRouter

router = AgentRouter()

# Single agent
reply = router.chat("rex", "Hey Rex, what todos do I have?")

# Multi-turn session
session = router.session("rex")
session.send("Remember the number 42")
reply = session.send("What number am I thinking of?")

# Broadcast
replies = router.broadcast("All agents: introduce yourselves!")
```

## Authentication

Agent API keys are stored in Doppler under each agent's project (`rex`, `zoe`, etc.)
as `API_SERVER_KEY`. The router fetches these automatically via the Doppler CLI.

## Transport

Communication uses the Hermes OpenAI-compatible API (`/v1/chat/completions`).
Session continuity is maintained via the `X-Hermes-Session-Id` response header,
which is threaded back as a request header on subsequent turns.
