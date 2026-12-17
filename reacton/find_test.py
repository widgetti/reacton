import contextlib
import threading
import time
from typing import Any, Dict, List

import ipywidgets as widgets
import pytest

import reacton as react
import reacton.core as core
import reacton.find as find_mod
import reacton.ipywidgets as w


def test_find_by_class():
    @react.component
    def Test():
        with w.VBox() as main:
            with w.HBox():
                w.Button(description="test")
        return main

    box, rc = react.render(Test())
    assert rc.find(widgets.Button).single.widget.description == "test"


def test_find_non_existing_attr():
    el = w.Button(description="test")
    box, rc = react.render(el, handle_error=False)
    rc.find(widgets.Button, doesnotexist="test").assert_empty()


def test_find_by_class_and_attr():
    @react.component
    def Test():
        with w.VBox() as main:
            with w.HBox():
                w.Button(description="1")
                with w.VBox():
                    w.Button(description="2")
        return main

    box, rc = react.render(Test())
    assert rc.find(widgets.Button, description="1").single.widget.description == "1"
    assert rc.find(widgets.Button, description="2").single.widget.description == "2"


def test_find_nested():
    @react.component
    def Test():
        with w.VBox() as main:
            with w.VBox():
                w.Button(description="1")
            with w.HBox():
                w.Button(description="2")
        return main

    box, rc = react.render(Test())
    assert rc.find(widgets.HBox).single.find(widgets.Button).single.widget.description == "2"


def test_assert_matches_wait():
    @react.component
    def Test():
        with w.VBox() as main:
            with w.VBox():
                w.Button(description="1")
        return main

    box, rc = react.render(Test())
    rc.find(widgets.Button).assert_matches_wait(description="1")
    with pytest.raises(TimeoutError):
        rc.find(widgets.Button).assert_matches_wait(description="3", timeout=0.1)


def test_assert_wait():
    @react.component
    def Test():
        with w.VBox() as main:
            with w.VBox():
                w.Button(description="1")
        return main

    box, rc = react.render(Test())
    rc.find(widgets.Button).assert_wait(lambda x: x.description == "1")
    with pytest.raises(TimeoutError):
        rc.find(widgets.Button).assert_wait(lambda x: x.description == "xx", timeout=0.1)


def test_find_by_class_and_attr_nested():
    @react.component
    def Test():
        with w.VBox() as main:
            with w.HBox(box_style="SUCCESS"):
                w.Button(description="1", disabled=True)
                with w.VBox():
                    w.Button(description="2", disabled=False)
            with w.HBox(box_style="info"):
                w.Button(description="1", disabled=True)
                with w.VBox():
                    w.Button(description="2", disabled=False)
        return main

    box, rc = react.render(Test())
    rc.find(widgets.HBox, box_style="success").find(widgets.Button, description="1").matches(description="1", disabled=True)
    rc.find(widgets.HBox, box_style="info").find(widgets.Button, description="2").matches(description="2", disabled=False)


def test_find_by_meta_widget():
    @react.component
    def Test():
        with w.VBox() as main:
            with w.HBox().meta(name="a"):
                w.Button(description="testb").meta(name="b")
                w.Button(description="testc").meta(name="c")
                w.Button(description="testd")
        return main

    box, rc = react.render(Test())
    rc.find(widgets.Widget, meta_name="a").single
    assert rc.find(widgets.Button, meta_name="b").widget.description == "testb"
    assert rc.find(widgets.Button, meta_not_exist="b").widgets == []


@react.component
def ButtonLevel2(**kwargs):
    return w.Button(**kwargs).meta(level2="2")


@react.component
def ButtonLevel1(**kwargs):
    return ButtonLevel2(**kwargs).meta(level1="1")


def test_find_by_meta_component():
    @react.component
    def Test():
        with w.VBox() as main:
            with w.HBox():
                ButtonLevel1(description="testa").meta(name="a")
                ButtonLevel1(description="testb").meta(name="b")
        return main

    box, rc = react.render(Test())
    assert rc.find(widgets.Button, meta_name="b").widget.description == "testb"
    # make sure the meta dicts get merged
    assert len(rc.find(widgets.Button, meta_level1="1").widgets) == 2
    assert len(rc.find(widgets.Button, meta_level2="2").widgets) == 2


def test_find_count():
    @react.component
    def Test():
        with w.VBox() as main:
            w.Button(description="1")
            w.Button(description="2")
        return main

    box, rc = react.render(Test())
    assert len(rc.find(widgets.Button, description="should-not-be-found")) == 0
    assert len(rc.find(widgets.Button, description="1")) == 1
    assert len(rc.find(widgets.Button)) == 2


def test_wait_for():
    set_state = None

    @react.component
    def Test():
        nonlocal set_state
        state, set_state = react.use_state(0)
        with w.VBox() as main:
            w.Button(description="1")
            w.Button(description="2")
            if state == 1:
                w.Button(description="3")
        return main

    box, rc = react.render(Test(), handle_error=False)
    assert set_state is not None

    def run():
        assert set_state is not None
        time.sleep(0.3)
        set_state(1)

    threading.Thread(target=run).start()
    assert len(rc.find(widgets.Button, description="should-not-be-found")) == 0
    assert len(rc.find(widgets.Button, description="1")) == 1
    assert len(rc.find(widgets.Button)) == 2
    finder = rc.find(widgets.Button, description="3")
    assert len(finder) == 0
    finder = finder.wait_for()
    assert finder.widget.description == "3"


def test_find_and_pretty_print_with_widget_adapter_hooks():
    class ProxyWidget:
        def __init__(self, cls: type, props: Dict[str, Any]):
            self._cls = cls
            self._props = dict(props)
            self._react_meta = None

        def __getattr__(self, name: str) -> Any:
            if name in self._props:
                return self._props[name]
            raise AttributeError(name)

    class HookAdapter:
        def create_widget(self, el, kwargs):
            if el.component.widget in (widgets.VBox, widgets.HBox, widgets.Button):
                props = dict(kwargs)
                if "children" in props:
                    props["children"] = tuple(props["children"])
                return ProxyWidget(el.component.widget, props), set()
            return None

        def owns_widget(self, widget):
            return isinstance(widget, ProxyWidget)

        def update_widget(self, el, widget, el_prev, kwargs):
            widget._props.update(kwargs)

        def cleanup_callbacks(self, el, widget):
            pass

        def close_widget(self, el, widget):
            pass

        @contextlib.contextmanager
        def render_scope(self, rc):
            yield

        def widget_class(self, widget):
            return widget._cls

        def widget_keys(self, widget):
            return tuple(widget._props.keys())

        def widget_repr_keys(self, widget):
            return tuple(widget._props.keys())

    prev = core.set_widget_adapter(HookAdapter())
    try:

        @react.component
        def WrappedButton(description: str):
            return w.Button(description=description).meta(inner="yes")

        @react.component
        def Test():
            with w.VBox() as main:
                with w.HBox().meta(name="row"):
                    w.Button(description="1").meta(name="first")
                    WrappedButton(description="2").meta(name="second")
            return main

        root, rc = react.render_fixed(Test(), handle_error=False)
        try:
            assert isinstance(root, ProxyWidget)
            assert len(rc.find(widgets.Button)) == 2
            assert rc.find(widgets.Button, description="2").single.widget.description == "2"
            assert rc.find(widgets.Button, meta_name="first").single.widget.description == "1"
            assert rc.find(widgets.Button, meta_name="second", meta_inner="yes").single.widget.description == "2"
            assert rc.find(widgets.HBox, meta_name="row").single.find(widgets.Button, description="2").single.widget.description == "2"
            assert len(rc.find((widgets.HBox, widgets.Button))) == 1  # type: ignore[arg-type]
            assert len(rc.find(widgets.Widget)) == 1  # stops at top-most matching root VBox

            pp = find_mod.pretty_print(root)
            assert "VBox(" in pp
            assert "HBox(" in pp
            assert "Button(" in pp
            assert "description = '2'" in pp
            assert "_react_meta = {'name': 'first'}" in pp
        finally:
            rc.close()
    finally:
        core.set_widget_adapter(prev)


def test_find_with_schema_state_proxy_fallback():
    """Adapters without optional inspection hooks still work for schema-backed state proxies."""

    class FakeSchema:
        def __init__(self, cls: type):
            self.cls = cls
            self.sync_names = ("children", "description", "unset_default")

    class DictLikeProxy:
        keys: List[str] = []  # mimics Widget.keys default on proxy without populated keys

        def __init__(self, cls: type, state: Dict[str, Any]):
            self._schema = FakeSchema(cls)
            self._state = dict(state)
            self._react_meta = None
            self.unset_default_reads = 0

        def __getattr__(self, name: str) -> Any:
            if name in self._state:
                return self._state[name]
            if name == "unset_default":
                self.unset_default_reads += 1
                self._state[name] = []
                return self._state[name]
            raise AttributeError(name)

    class FallbackAdapter:
        def create_widget(self, el, kwargs):
            if el.component.widget in (widgets.VBox, widgets.Button):
                return DictLikeProxy(el.component.widget, kwargs), set()
            return None

        def owns_widget(self, widget):
            return isinstance(widget, DictLikeProxy)

        def update_widget(self, el, widget, el_prev, kwargs):
            widget._state.update(kwargs)

        def cleanup_callbacks(self, el, widget):
            pass

        def close_widget(self, el, widget):
            pass

        @contextlib.contextmanager
        def render_scope(self, rc):
            yield

    prev = core.set_widget_adapter(FallbackAdapter())
    try:

        @react.component
        def PlainButton(description: str):
            return w.Button(description=description)

        @react.component
        def Test():
            with w.VBox() as main:
                w.Button(description="alpha")
                PlainButton(description="beta").meta(tag="outer")
            return main

        root, rc = react.render_fixed(Test(), handle_error=False)
        try:
            assert isinstance(root, DictLikeProxy)
            assert rc.find(widgets.Button, description="beta").single.widget.description == "beta"
            assert rc.find(widgets.Button, meta_tag="outer").single.widget.description == "beta"
            # Walking _state avoids touching unset_default (which would mutate _state on DictWidget)
            assert root.unset_default_reads == 0
            assert "unset_default" not in root._state
            pp = find_mod.pretty_print(root)
            assert "VBox(" in pp and "Button(" in pp and "description = 'alpha'" in pp

            # Without a dict _state, _schema.cls is ignored so traversal still reaches real children.
            class SchemaOnlyContainer:
                def __init__(self, child: Any):
                    self._schema = FakeSchema(widgets.Button)
                    self.children = [child]

            # Public keys take precedence over _state in both traversal and pretty_print.
            class ExplicitKeysProxy:
                keys = ("children",)

                def __init__(self, child: Any):
                    self._schema = FakeSchema(widgets.VBox)
                    self._state = {"internal_only": 123}
                    self.children = [child]

            class ExtraAdapter(FallbackAdapter):
                def owns_widget(self, widget):
                    return super().owns_widget(widget) or isinstance(widget, (SchemaOnlyContainer, ExplicitKeysProxy))

            core.set_widget_adapter(ExtraAdapter())
            real_btn = widgets.Button(description="real")
            assert find_mod.Finder([SchemaOnlyContainer(real_btn)]).find(widgets.Button).single.widget is real_btn
            explicit = ExplicitKeysProxy(real_btn)
            explicit_pp = find_mod.pretty_print(explicit)
            assert "children = [Button(" in explicit_pp
            assert "internal_only" not in explicit_pp
        finally:
            rc.close()
    finally:
        core.set_widget_adapter(prev)


def test_find_traverses_minimal_proxy_container():
    """A minimal slot-only proxy container without _react_meta still renders with .meta() and traverses children."""

    class MinimalBox:
        __slots__ = ("children",)

        def __init__(self, children: Any = ()):
            self.children = list(children)

    class MinimalAdapter:
        def create_widget(self, el, kwargs):
            if el.component.widget is widgets.VBox:
                return MinimalBox(kwargs.get("children", ())), set()
            return None

        def owns_widget(self, widget):
            return isinstance(widget, MinimalBox)

        def update_widget(self, el, widget, el_prev, kwargs):
            widget.children = list(kwargs.get("children", ()))

        def cleanup_callbacks(self, el, widget):
            pass

        def close_widget(self, el, widget):
            pass

        @contextlib.contextmanager
        def render_scope(self, rc):
            yield

    prev = core.set_widget_adapter(MinimalAdapter())
    try:

        @react.component
        def WrappedBox():
            with w.VBox().meta(direct="yes") as main:
                w.Button(description="inside")
            return main

        @react.component
        def Test():
            return WrappedBox().meta(component="yes")

        root, rc = react.render_fixed(Test(), handle_error=False)
        try:
            assert isinstance(root, MinimalBox)
            assert rc.find(widgets.Button, description="inside").single.widget.description == "inside"
        finally:
            rc.close()
    finally:
        core.set_widget_adapter(prev)


def test_find_honors_adapter_hooks_for_owned_widget_subclass_and_missing_keys():
    class OwnedWidgetProxy(widgets.Widget):
        def __init__(self, cls: type, props: Dict[str, Any]):
            self._cls = cls
            self._props = dict(props)
            super().__init__()

        def __getattr__(self, name: str) -> Any:
            if name in self._props:
                return self._props[name]
            raise AttributeError(name)

    class OwnedWidgetAdapter:
        def create_widget(self, el, kwargs):
            return None

        def owns_widget(self, widget):
            return isinstance(widget, OwnedWidgetProxy)

        def update_widget(self, el, widget, el_prev, kwargs):
            pass

        def cleanup_callbacks(self, el, widget):
            pass

        def close_widget(self, el, widget):
            pass

        @contextlib.contextmanager
        def render_scope(self, rc):
            yield

        def widget_class(self, widget):
            return widget._cls

        def widget_keys(self, widget):
            return ("missing_key", *widget._props.keys())

        def widget_repr_keys(self, widget):
            return tuple(widget._props.keys())

    prev = core.set_widget_adapter(OwnedWidgetAdapter())
    try:
        btn = OwnedWidgetProxy(widgets.Button, {"description": "proxied"})
        box = OwnedWidgetProxy(widgets.VBox, {"children": (btn,)})
        finder = find_mod.Finder([box])
        assert finder.find(widgets.Button, description="proxied").single.widget is btn
        pp = find_mod.pretty_print(box)
        assert "VBox(" in pp and "Button(" in pp and "description = 'proxied'" in pp
        assert "(Button(" in pp
    finally:
        core.set_widget_adapter(prev)


def test_pretty_print_guards_cycles_and_preserves_tuples():
    box = widgets.VBox()
    box.children = (box,)
    pp = find_mod.pretty_print(box)
    assert "VBox(...)" in pp
    with pytest.raises(ValueError, match="Expected 1 match"):
        find_mod.Finder([box]).find(widgets.Button).single

    slider = widgets.FloatRangeSlider(value=(1.0, 2.0))
    assert "value = (1.0, 2.0)" in find_mod.pretty_print(slider)
