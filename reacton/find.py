import collections.abc
import time
from typing import Any, Callable, Generic, Iterable, List, Optional, Set, Tuple, Type, TypeVar, Union, cast

from ipywidgets import Widget

from .core import Element, WidgetAdapter, _RenderContext, get_widget_adapter

W = TypeVar("W")  # used for widgets
X = TypeVar("X")  # used for widgets


def _is_widget(value: Any, adapter: Optional[WidgetAdapter]) -> bool:
    return isinstance(value, Widget) or (adapter is not None and adapter.owns_widget(value))


def _widget_class(widget: Any, adapter: Optional[WidgetAdapter]) -> type:
    if adapter is not None and adapter.owns_widget(widget):
        get_cls = getattr(adapter, "widget_class", None)
        if get_cls is not None:
            cls = get_cls(widget)
            if isinstance(cls, type):
                return cls
    if isinstance(widget, Widget):
        return type(widget)
    schema = getattr(widget, "_schema", None)
    state = getattr(widget, "_state", None)
    if schema is not None and isinstance(state, dict):
        cls = getattr(schema, "cls", None)
        if isinstance(cls, type):
            return cls
    return type(widget)


def _matches_widget_class(widget: Any, widget_class: Union[Type[Any], Tuple[Type[Any], ...]], adapter: Optional[WidgetAdapter]) -> bool:
    if isinstance(widget, widget_class):
        return True
    if adapter is not None and adapter.owns_widget(widget):
        return issubclass(_widget_class(widget, adapter), widget_class)
    return False


def _widget_keys(widget: Any, adapter: Optional[WidgetAdapter]) -> Iterable[str]:
    if adapter is not None and adapter.owns_widget(widget):
        get_keys = getattr(adapter, "widget_keys", None)
        if get_keys is not None:
            return get_keys(widget)
    if isinstance(widget, Widget):
        return widget.keys
    keys = getattr(widget, "keys", None)
    if keys and isinstance(keys, collections.abc.Iterable) and not isinstance(keys, (str, bytes)):
        return keys
    schema = getattr(widget, "_schema", None)
    state = getattr(widget, "_state", None)
    if schema is not None and isinstance(state, dict):
        return tuple(state.keys())
    if hasattr(widget, "children"):
        return ("children",)
    return ()


def _widget_repr_keys(widget: Any, adapter: Optional[WidgetAdapter]) -> List[str]:
    if adapter is not None and adapter.owns_widget(widget):
        get_repr_keys = getattr(adapter, "widget_repr_keys", None)
        if get_repr_keys is not None:
            return list(get_repr_keys(widget))
    if isinstance(widget, Widget):
        return list(widget._repr_keys())
    repr_keys = getattr(widget, "_repr_keys", None)
    if callable(repr_keys):
        return list(repr_keys())
    return list(_widget_keys(widget, adapter))


def pretty_print(widget: Widget, indent=0, indent_size=2, _seen: Optional[Set[int]] = None):
    adapter = get_widget_adapter()
    seen = _seen if _seen is not None else set()
    name = _widget_class(widget, adapter).__name__
    widget_id = id(widget)
    if widget_id in seen:
        return f"{name}(...)"
    seen.add(widget_id)

    def format_arg(value):
        if _is_widget(value, adapter):
            return pretty_print(value, indent + 1, indent_size, _seen=seen)
        if isinstance(value, list):
            val_id = id(value)
            if val_id in seen:
                return "[...]"
            seen.add(val_id)
            try:
                return "[" + ", ".join(format_arg(v) for v in value) + "]"
            finally:
                seen.discard(val_id)
        if isinstance(value, tuple):
            val_id = id(value)
            if val_id in seen:
                return "(...)"
            seen.add(val_id)
            try:
                items = ", ".join(format_arg(v) for v in value)
                suffix = "," if len(value) == 1 else ""
                return f"({items}{suffix})"
            finally:
                seen.discard(val_id)
        value_repr = repr(value)
        if len(value_repr) > 300:
            value_repr = value_repr[:50] + "..." + value_repr[-50:]
        return value_repr

    def format_kwarg(key, value):
        return f"{' ' * ((indent+1) * indent_size)}{key} = {format_arg(value)}"

    try:
        keys = _widget_repr_keys(widget, adapter)
        if getattr(widget, "_react_meta", None) is not None and "_react_meta" not in keys:
            keys += ["_react_meta"]
        if "children" in keys:
            keys.remove("children")
            keys = keys + ["children"]
        kwargs = [format_kwarg(key, getattr(widget, key, None)) for key in keys]
        args_formatted = "".join([f"\n{arg}," for arg in kwargs])
        return f"{name}({args_formatted}\n{' ' * (indent * indent_size)})"
    finally:
        seen.discard(widget_id)


class Finder(collections.abc.Sequence, Generic[W]):
    def __init__(self, widgets: List[W] = [], queries=[], parent=None) -> None:
        # for performance reason, we eagerly evaluate the queries and store the widgets in self.widgets
        # but if we want to wait for a widget to appear, we need to re-evaluate the queries every time
        self.widgets = widgets.copy()
        self.queries = queries.copy()
        self.parent = parent

    def _root(self):
        parent = self
        while parent.parent is not None:
            parent = parent.parent
        return parent

    def __repr__(self):
        return "Finder structure:\n%s" % self._current_structure()

    def _reexecute_find(self):
        finder = self._root()
        for query in self.queries:
            type = query["type"]
            if type == "find":
                cls = query["cls"]
                matches = query["matches"]
                finder = finder.find(cls, **matches)
            elif type == "single":
                finder = finder.single
            elif type == "getitem":
                finder = finder[query["item"]]
            else:
                raise ValueError(f"Unknown query type {type}")

        return finder

    @property
    def widget(self):
        return self.single.widgets[0]

    def assert_empty(self):
        assert len(self.widgets) == 0, f"Expected no widgets, but got: {self.widgets}, current structure:\n{self._current_structure()}"

    def assert_not_empty(self):
        assert len(self.widgets) != 0, f"Expected widgets, but none found, current structure:\n{self._current_structure()}"

    def assert_single(self):
        assert len(self.widgets) == 1, f"Expected a single widget, but got: {self.widgets}"

    def assert_single_wait(self):
        assert len(self.widgets) == 1, f"Expected a single widget, but got: {self.widgets}"

    def matches(self, **matches):
        self.assert_matches(**matches)

    def wait_for(self, state="attached", timeout=1, iteration_delay=0.01):
        start = time.time()
        finder = self
        while time.time() - start < timeout:
            if state == "attached":
                if len(finder) > 0:
                    return finder
            elif state == "detached":
                if len(finder) == 0:
                    return finder
            else:
                raise ValueError(f"Unknown state {state}, expected 'attached' or 'detached'")
            time.sleep(iteration_delay)
            finder = self._reexecute_find()
        raise TimeoutError(f"Timeout waiting for {self}, current structure:\n{self._current_structure()}")

    def _current_structure(self):
        non_empty = self
        while len(non_empty) == 0:
            non_empty = non_empty.parent
        pp_rendered = "\n".join(pretty_print(widget) for widget in non_empty.widgets)
        return pp_rendered

    def assert_matches(self, **matches):
        widget = self.single.widget
        for name, expected in matches.items():
            if not hasattr(widget, name):
                raise AttributeError(f"Widget {widget} has no attribute {name}")
            value = getattr(widget, name)
            assert value == expected, f"Expected {widget}.{name} == {expected}, got {value}"

    def assert_matches_wait(self, timeout=1, iteration_delay=0.001, **matches):
        start = time.time()
        last_e = None
        while time.time() - start < timeout:
            try:
                self.assert_matches(**matches)
                return
            except AssertionError as e:
                last_e = e
            time.sleep(iteration_delay)

        assert last_e is not None
        raise TimeoutError(f"Timeout, waiting for {matches}, current structure:\n{self._current_structure()}") from last_e

    def assert_wait(self, f: Callable[[W], bool], timeout=1, iteration_delay=0.001):
        start = time.time()
        while time.time() - start < timeout:
            result = f(self.widget)
            if result:
                return
            time.sleep(iteration_delay)
        raise TimeoutError(f"Timeout, waiting for condition on widget, current structure:\n{self.parent._current_structure()}")

    @property
    def single(self) -> "Finder[W]":
        if len(self.widgets) != 1:
            raise ValueError(f"Expected 1 match, got {self.widgets}, current structure:\n{self._current_structure()}")
        queries = self.queries + [{"type": "single"}]
        return Finder([self.widgets[0]], queries, parent=self)

    def __len__(self):
        return len(self.widgets)

    def __getitem__(self, item):
        queries = self.queries + [{"type": "getitem", "item": item}]
        return Finder([self.widgets[item]], queries, parent=self)

    def find(self, widget_class: Type[X] = Widget, **matches):
        adapter = get_widget_adapter()

        def test(widget: Widget):
            if _matches_widget_class(widget, widget_class, adapter):
                for name, expected in matches.items():
                    if not hasattr(widget, name) and name.startswith("meta_"):
                        meta_attr_name = name[5:]
                        meta = getattr(widget, "_react_meta", None)
                        if isinstance(meta, dict) and meta_attr_name in meta:
                            value = meta[meta_attr_name]
                        else:
                            return False
                    elif hasattr(widget, name):
                        value = getattr(widget, name)
                    else:
                        return False
                    if value != expected:
                        return False
                return True
            else:
                return False

        queries = self.queries + [{"type": "find", "cls": widget_class, "matches": matches}]
        return Finder[X](cast(List[X], self._walk(test)), queries, parent=self)

    def _walk(self, f: Callable[[Element], bool]):
        adapter = get_widget_adapter()
        visited: Set[int] = set([id(k) for k in self.widgets])
        queue: List[Any] = list(self.widgets)

        found: List[Element] = []

        def enqueue(el: Any) -> None:
            if _is_widget(el, adapter) or isinstance(el, (list, tuple, dict)):
                el_id = id(el)
                if el_id not in visited:
                    visited.add(el_id)
                    queue.append(el)

        while queue:
            value = queue.pop(0)
            if _is_widget(value, adapter):
                if f(value):
                    found.append(value)
                else:
                    for name in _widget_keys(value, adapter):
                        child = getattr(value, name, None)
                        if _is_widget(child, adapter):
                            enqueue(child)
                        elif isinstance(child, (list, tuple)):
                            for el in child:
                                enqueue(el)
                        elif isinstance(child, dict):
                            for el in child.values():
                                enqueue(el)
            elif isinstance(value, (list, tuple)):
                for el in value:
                    enqueue(el)
            elif isinstance(value, dict):
                for el in value.values():
                    enqueue(el)

        return found


def finder(rc: _RenderContext):
    if rc.container is None:
        return Finder[Widget]([rc.last_root_widget])
    else:
        return Finder[Widget](list(rc.container.children))
