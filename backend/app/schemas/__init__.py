"""
VELTRIX P1.8 — Shared Contracts Module
Package initialization for schemas.
"""
try:
    from backend.app.schemas.p18_contracts import *
except ImportError:
    from app.schemas.p18_contracts import *
