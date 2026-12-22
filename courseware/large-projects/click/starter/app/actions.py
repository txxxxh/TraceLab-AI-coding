import json
from string import Template


def render(action, inputs, variables):
    """Perform a deterministic action using input bytes, returning output bytes."""
    if action == "copy":
        return inputs[0]
    # TODO: concat, json_merge and strict template expansion.
    raise NotImplementedError(action)
