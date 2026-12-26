"""Construct the public transition atlas and resolve policy paths."""

from itertools import product

from model import (
    TOKENS,
    descriptor,
    family_bit,
    next_stage,
    phase_key,
    plain,
    state,
    state_id,
)


def build(a, banks):
    entry = descriptor([-6658, 6657], [0, 3328])
    z = state(0, "ENTRY", entry.OutputDomain, 0)
    initial = state_id(z)
    states = {initial: z}
    layers = [[initial]]
    transitions = []
    lookup = {}
    entry_key = phase_key(0, entry, a)
    components = {entry_key: (0, entry)}
    for h in range(1, 8):
        next_layer = set()
        for state_id_key in layers[-1]:
            z = states[state_id_key]
            for token in TOKENS:
                stage = next_stage(h, token, z[1], z[2:4], banks)
                next_state = state(h, token, stage.StoredDomain, z[4] | family_bit(token))
                target_id = state_id(next_state)
                key = phase_key(h, stage, a)
                components[key] = (h, stage)
                row = dict(From=state_id_key, To=target_id, Token=token, PhaseKey=key, Phase=h)
                transitions.append(row)
                lookup[state_id_key, token] = row
                states[target_id] = next_state
                next_layer.add(target_id)
        layers.append(sorted(next_layer))
    terminals = {}
    for state_id_key in layers[-1]:
        end = descriptor(states[state_id_key][2:4], [0, 3328])
        key = phase_key(8, end, a)
        components[key] = (8, end)
        terminals[state_id_key] = key
    return dict(
        Initial=initial,
        EntryKey=entry_key,
        States=states,
        Layers=layers,
        Transitions=transitions,
        Lookup=lookup,
        Terminals=terminals,
        Components=components,
    )


def public(atlas):
    return plain({k: v for k, v in atlas.items() if k not in ("Lookup", "Components")})


def policies():
    for i, t in enumerate(product(TOKENS, repeat=7), 1):
        yield "FS%05d" % i, t


def path(atlas, t):
    state_id_key = atlas["Initial"]
    keys = [atlas["EntryKey"]]
    for x in t:
        r = atlas["Lookup"][state_id_key, x]
        state_id_key = r["To"]
        keys.append(r["PhaseKey"])
    return keys + [atlas["Terminals"][state_id_key]], state_id_key
