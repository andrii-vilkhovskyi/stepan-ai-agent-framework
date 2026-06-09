"""Agent Autopilot — optional unattended driver for the framework.

This package is intentionally separate from ``orchestrator`` so the thin
core stays thin. It is the first part of the framework that runs Claude
headlessly and unsupervised, so every LLM call goes through
:class:`autopilot.runner.AgentRunner`, which is built to fail safe.
"""

from __future__ import annotations


__version__ = "0.1.0"
