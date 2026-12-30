"""The skeletal animations of the open stage, and switching between them.

A stage offers its animations in one of two ways: an animation variant set on
its main prim (switched like any other variant set, see variants.py), or just
several SkelAnimation prims, of which `skel:animationSource` binds one. This
module handles the second, and the playback range of both. Rebinding goes on
the session layer, so the file itself is never modified."""

from pxr import Usd, UsdSkel

VARIANT_SET_NAMES = ("anim", "animation", "animations")


def _bound_source(prim):
    """The SkelAnimation prim that `prim` itself binds, or None."""
    rel = UsdSkel.BindingAPI(prim).GetAnimationSourceRel()
    targets = rel.GetForwardedTargets() if rel else []
    target = prim.GetStage().GetPrimAtPath(targets[0]) if targets else None
    return target if target and target.IsA(UsdSkel.Animation) else None


def _skel_root(prim):
    while prim and not prim.IsPseudoRoot():
        if prim.IsA(UsdSkel.Root):
            return prim.GetPath()
        prim = prim.GetParent()
    return None


def _binders(stage):
    """[(prim, bound animation or None)]: the prims that bind an animation,
    plus any skeleton that gets none, so that one can still be picked for it."""
    binders = []
    for prim in stage.Traverse():
        source = _bound_source(prim)
        if source:
            binders.append((prim, source))
        elif prim.IsA(UsdSkel.Skeleton):
            inherited = UsdSkel.BindingAPI(prim).GetInheritedAnimationSource()
            if not inherited:
                binders.append((prim, None))
    return binders


def list_choices(stage):
    """[(label, binder path, {name: animation path}, current name or "")] for
    each prim that has more than one animation to choose from: those under its
    SkelRoot, and those that belong to no SkelRoot."""
    animations = [(p, _skel_root(p)) for p in stage.Traverse() if p.IsA(UsdSkel.Animation)]
    choices = []
    for prim, source in _binders(stage):
        root = _skel_root(prim)
        paths = [a.GetPath() for a, owner in animations if owner is None or owner == root]
        if len(paths) < 2:
            continue
        names = [path.name for path in paths]
        if len(set(names)) < len(names):
            names = [str(path) for path in paths]
        options = dict(zip(names, paths))
        current = next((name for name, path in options.items()
                        if source and path == source.GetPath()), "")
        choices.append(((root or prim.GetPath()).name, prim.GetPath(), options, current))

    if len(choices) == 1:
        return [("Animation", *choices[0][1:])]
    return [(f"Animation ({owner})", *rest) for owner, *rest in choices]


def select(stage, binder_path, animation_path):
    """Bind `animation_path` to the prim at `binder_path`. Returns False if
    either is gone (e.g. after a hot reload or a variant switch)."""
    prim = stage.GetPrimAtPath(binder_path)
    if not prim or not stage.GetPrimAtPath(animation_path):
        return False
    with Usd.EditContext(stage, stage.GetSessionLayer()):
        binding = UsdSkel.BindingAPI.Apply(prim)
        binding.CreateAnimationSourceRel().SetTargets([animation_path])
    return True


def time_range(stage, has_variant_set=False):
    """(first, last) time code of the bound animations, or None to use the
    stage's own range: that one describes the default animation only, so it is
    replaced only when there is an animation to choose."""
    if not has_variant_set and not list_choices(stage):
        return None
    samples = [sample
               for _, source in _binders(stage) if source
               for attribute in source.GetAttributes()
               for sample in attribute.GetTimeSamples()]
    return (min(samples), max(samples)) if samples else None
