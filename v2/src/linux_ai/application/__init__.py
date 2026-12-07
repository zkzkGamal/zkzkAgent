"""Application layer: the agent loop (observe, hypothesize, probe, snapshot, fix, verify).

It works through ports (interfaces) for the model, the shell and snapshots, so
every test runs with fakes. May import: the standard library, the domain layers
(linux_ai and zkzk_shared) and linux_ai.application. Never infrastructure.
"""
