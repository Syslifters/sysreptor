import itertools
from collections.abc import Iterable

from django.core.cache import caches


def cache(key, cache_name='default', **cache_kwargs):
    def inner(func):
        def wrapped(*args, **kwargs):
            c = caches[cache_name]
            val = c.get(key)
            if val is not None:
                return val
            val = func(*args, **kwargs)
            c.set(key=key, value=val, **cache_kwargs)
            return val
        return wrapped
    return inner


def acache(key, cache_name='default', **cache_kwargs):
    def inner(func):
        async def wrapped(*args, **kwargs):
            c = caches[cache_name]
            val = await c.aget(key)
            if val is not None:
                return val
            val = await func(*args, **kwargs)
            await c.aset(key=key, value=val, **cache_kwargs)
            return val
        return wrapped
    return inner


def receiver_multiple(signals, senders, **kwargs):
    """
    Connect the decorated function to the given signal for multiple senders.
    """
    if not isinstance(signals, Iterable):
        signals = [signals]
    if not isinstance(senders, Iterable):
        senders = [senders]

    def _decorator(func):
        for signal, sender in itertools.product(signals, senders):
            signal.connect(func, sender=sender, **kwargs)
        return func

    return _decorator
