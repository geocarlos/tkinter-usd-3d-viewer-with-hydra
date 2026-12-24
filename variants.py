"""Variant sets of the open stage's main prim, and switching between them.

Selections go on the session layer, so the file itself is never modified."""

from pxr import Usd


def _main_prim(stage):
    prim = stage.GetDefaultPrim()
    if not prim:
        prim = next(iter(stage.GetPseudoRoot().GetChildren()), None)
    return prim


def list_choices(stage):
    """[(set name, options, current selection or "")] for each variant set
    that offers a choice."""
    prim = _main_prim(stage)
    if not prim:
        return []
    sets = prim.GetVariantSets()
    choices = []
    for name in sets.GetNames():
        variant_set = sets.GetVariantSet(name)
        options = variant_set.GetVariantNames()
        selection = variant_set.GetVariantSelection()
        if len(options) > 1 or (options and not selection):
            choices.append((name, options, selection))
    return choices


def select(stage, set_name, option):
    """Switch one set and keep the other selections. The session layer's
    other contents (tessellated meshes, default light, binding fixes) were
    derived from the previous variant, so they are dropped here: the caller
    must reload the stage into the viewport, which authors them again."""
    path = _main_prim(stage).GetPath()
    session = stage.GetSessionLayer()
    spec = session.GetPrimAtPath(path)
    selections = dict(spec.variantSelections) if spec else {}
    selections[set_name] = option

    session.Clear()
    with Usd.EditContext(stage, session):
        sets = stage.GetPrimAtPath(path).GetVariantSets()
        for name, value in selections.items():
            sets.SetSelection(name, value)
