"""Fivo Agent — chat-first tool-calling layer.

See ``plans/agent-plan.md`` for the design. Public surface is
:func:`app.services.agent_service.run_turn` which streams SSE events; the
modules here are the tool registry + Groq client + envelope schema that
back it.
"""
