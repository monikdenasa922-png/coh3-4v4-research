# -*- coding: utf-8 -*-
"""Reference implementation of the 4v4 matchmaking rules (not a production system).

params   all parameters and the two presets (default, strict)
core     scoring, lane split, relaxation, party and protection rules (pure functions)
queue    queue and match search
rating   rating
penalty  leaving and AFK penalties
"""
from .params import Params, DEFAULT, STRICT, PRESETS, with_changes  # noqa: F401
