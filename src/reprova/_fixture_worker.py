"""Resolve trusted planner instructions inside the isolated Python worker."""

from importlib import import_module
from pathlib import Path


def probe(module, path, owner, member, kind, constructor, arguments, steps, receiver):
    from rv_discovered import probe as ordinary
    from rv_discovered import sample

    objects = []

    def resolve(x):
        if type(x) is dict and "$object" in x:
            i = x["$object"]
            if type(i) is not int or not 0 <= i < len(objects):
                raise ValueError("Invalid fixture reference")
            return objects[i]
        return x

    def unpack(pair):
        return [resolve(x) for x in pair[0]], {k: resolve(v) for k, v in pair[1].items()}

    if len(steps) > 6:
        raise ValueError("Fixture budget exceeded")
    for mod, source, cls, params in steps:
        loaded = import_module(mod)
        if Path(loaded.__file__).resolve() != Path(source).resolve() or cls.startswith("_"):
            raise ImportError("Invalid fixture source")
        args, kwargs = unpack(params)
        objects.append(getattr(loaded, cls)(*args, **kwargs))
    args, kwargs = unpack(arguments)
    if receiver is None:
        return ordinary(module, path, owner, member, kind, constructor, [args, kwargs])
    if member.startswith("_") or steps[receiver][:3] != [module, path, owner]:
        raise ValueError("Invalid fixture method")
    return sample(getattr(objects[receiver], member)(*args, **kwargs))
