"""Bind the qualified signed store to the original finite-state atlas."""

from copy import copy

from model import phase_key
from search import build
from store_baselines import store_descriptor


def signed_atlas(architecture, banks):
    atlas = build(architecture, banks)
    original = atlas["Components"]
    components, aliases = {}, {}
    for previous, (phase, component) in original.items():
        if 1 <= phase <= 7 and component.Policy == "L":
            component = copy(component)
            component.StoreA = store_descriptor(component.StoreA, "A", "SIGN_SHIFT")
            component.StoreB = store_descriptor(component.StoreB, "B", "SIGN_SHIFT")
        key = phase_key(phase, component, architecture)
        assert key not in components
        components[key] = (phase, component)
        aliases[key] = previous
    keys = {previous: key for key, previous in aliases.items()}
    for edge in atlas["Transitions"]:
        edge["PhaseKey"] = keys[edge["PhaseKey"]]
    atlas["Components"] = components
    return atlas, original, aliases
