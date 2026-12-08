import functools
import inspect
import sys
import threading
import types
from typing import Any, Callable, TypeVar, cast

import ipywidgets as widgets

try:
    from typing_extensions import ParamSpec
    P = ParamSpec("P")
except ImportError:
    P = ...

T = TypeVar("T")

_MISSING = object()
_PRIMITIVES = (str, int, float, bool, bytes)
_Element: Any = None
_same_component: Any = None


def without_default(func: Callable, kwargs):
    sig = inspect.signature(func)
    {name: param.default for name, param in sig.parameters.items()}
    non_default_kwargs = {name: kwargs[name] for name, param in sig.parameters.items() if kwargs[name] is not param.default}
    return non_default_kwargs


def implements(f: Callable[P, T]) -> Callable[[Callable], Callable[P, T]]:
    def caster(fimpl: Callable) -> Callable[P, T]:
        # wraps gives us the right signature at runtime (such as Jupyter)
        return cast(Callable[P, T], functools.wraps(f)(fimpl))

    return caster


def wrap(mod, globals):
    from .core import component

    for cls_name in dir(mod):
        cls = getattr(mod, cls_name)
        if inspect.isclass(cls) and issubclass(cls, widgets.Widget):
            globals[cls_name] = component(cls)


def equals(a, b):
    global _Element, _same_component

    if a is b:
        return True
    ta = type(a)
    if ta is not type(b):
        return False
    if ta in _PRIMITIVES:
        return bool(a == b)
    if ta is list or ta is tuple:
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            if x is y:
                continue
            tx = type(x)
            if tx is type(y) and tx in _PRIMITIVES:
                if x != y:
                    return False
            elif not equals(x, y):
                return False
        return True
    if ta is dict:
        if len(a) != len(b):
            return False
        for key, va in a.items():
            vb = b.get(key, _MISSING)
            if vb is _MISSING:
                return False
            if va is vb:
                continue
            tv = type(va)
            if tv is type(vb) and tv in _PRIMITIVES:
                if va != vb:
                    return False
            elif not equals(va, vb):
                return False
        return True
    if _Element is None:
        from reacton.core import Element as _El, same_component as _sc

        _same_component = _sc
        _Element = _El
    if isinstance(a, _Element):
        return _same_component(a.component, b.component) and equals(a.args, b.args) and equals(a.kwargs, b.kwargs)
    elif isinstance(a, types.FunctionType) and isinstance(b, types.FunctionType):
        if a.__code__ != b.__code__:
            return False
        if not equals(a.__defaults__, b.__defaults__):
            return False
        if not equals(a.__kwdefaults__, b.__kwdefaults__):
            return False
        # comparing the closure is tricky, because the cells are not comparable
        if a.__closure__ is None and b.__closure__ is None:
            # easy case, both have no closure
            return True
        elif a.__closure__ is None or b.__closure__ is None:
            # one has a closure, the other not
            return False
        else:
            # both have a closure
            for cell_a, cell_b in zip(a.__closure__, b.__closure__):
                if not (equals(cell_a, cell_b) or equals(cell_a.cell_contents, cell_b.cell_contents)):
                    return False
        return True
    elif isinstance(a, dict) and isinstance(b, dict):
        if len(a) != len(b):
            return False
        for key in a:
            if key not in b:
                return False
            if not equals(a[key], b[key]):
                return False
        return True
    elif isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return False
        for i in range(len(a)):
            if not equals(a[i], b[i]):
                return False
        return True
    try:
        return bool(a == b)
    except Exception:
        pass
    return False


def import_item(name: str):
    """Import an object by name like pandas.DataFrame if the module is imported, else return None"""
    parts = name.rsplit(".", 1)
    if len(parts) == 1:
        return sys.modules.get(name)
    else:
        module = sys.modules.get(parts[0])
        if module is None:
            return None
        return getattr(module, parts[-1])


def isinstance_lazy(value, types):
    if not isinstance(types, (list, tuple)):
        types = [types]
    types = [import_item(t) if isinstance(t, str) else t for t in types]
    for type in types:
        if type is not None and isinstance(value, type):
            return True
    return False


def dataframe_fingerprint(df):
    return {"index": id(df.index), **{column: id(df[column]) for column in df.columns}}


def not_equals(a, b):
    return a != b
    if a is None and b is not None:
        return True
    if a is not None and b is None:
        return True
    if a is b:
        return False

    def numpyish(obj):
        import sys

        if "pandas" in sys.modules:
            import pandas as pd

            if isinstance(obj, pd.Series):
                return True
        if "numpy" in sys.modules:
            import numpy as np

            if isinstance(obj, np.ndarray):
                return True
        return False

    if numpyish(a) or numpyish(b):
        return (a != b).any()
    else:
        return a != b


def environment() -> str:
    try:
        module = get_ipython().__module__  # type: ignore
        shell = get_ipython().__class__.__name__  # type: ignore
    except NameError:
        return "python"  # Probably standard Python interpreter
    else:
        if module == "google.colab._shell":
            return "colab"
        elif shell == "ZMQInteractiveShell":
            return "jupyter"  # Jupyter notebook, lab or qtconsole
        elif shell == "TerminalInteractiveShell":
            return "ipython"  # Terminal running IPython
        else:
            return "unknown"  # Other type


class ThreadSafeCounter:
    def __init__(self):
        self._value = 0
        self._lock = threading.Lock()

    def current(self):
        return self._value

    def increment(self):
        with self._lock:
            self._value += 1
            return self._value

    def decrement(self):
        with self._lock:
            self._value -= 1
            return self._value
