#!/usr/bin/env python3
"""footprint-ai's window: the repositories tracked on this machine, each one's
numbers, and the total. Needs GTK 4 and libadwaita 1.5 (PyGObject); the
counting is footprint_repos.py's, the same as on the command line.

    python3 footprint_window.py

Copyright (C) 2026 The footprint-ai contributors. GNU GPL, version 3 or later.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, GLib, Gtk
except (ImportError, ValueError) as e:
    sys.exit(f"The window needs GTK 4, libadwaita and PyGObject ({e}).\n"
             "On Ubuntu or Debian: sudo apt install python3-gi gir1.2-adw-1\n"
             "Without a window: footprint-ai --overview, footprint-ai --update-all")

import footprint_ai as core
import footprint_repos as repos
import footprint_updates as updates

APP_ID = "io.github.gluontools.FootprintAI"
# One colour per kind of number, everywhere: (background, text on light, text on dark)
COLOURS = {"tokens": ("#9141ac", "#813d9c", "#d3a0e3"), "kg_co2": ("#865e3c", "#6f4a2c", "#d6b698"),
           "kwh": ("#f5a511", "#9c5700", "#f8c64f"), "water_l": ("#3584e4", "#1a5fb4", "#8fc0f7")}
CSS = """
.stat-value { font-size: 1.9em; font-weight: 800; font-feature-settings: "tnum"; }
.stat, .tile { border-radius: 14px; }
.stat { padding: 14px 16px; }
.stat-icon { font-size: 1.5em; }
.tile { padding: 12px 8px; }
.tile-icon { font-size: 2.5em; }
.tile-value { font-size: 1.45em; font-weight: 800; font-feature-settings: "tnum"; }
.number { font-feature-settings: "tnum"; }
.chip { border-radius: 999px; padding: 1px 9px; font-size: 0.85em; font-weight: bold; }
.chip-new { background-color: alpha(@accent_bg_color, 0.18); color: @accent_color; }
.chip-warn { background-color: alpha(@warning_bg_color, 0.22); color: @warning_color; }
""" + "".join(f"""
.tint-{k} {{ background-color: alpha({back}, 0.15); }}
.ink-{k} {{ color: {light}; }}
window.dark .tint-{k} {{ background-color: alpha({back}, 0.24); }}
window.dark .ink-{k} {{ color: {dark}; }}
""" for k, (back, light, dark) in COLOURS.items())
STATS = (("kg_co2", "CO₂e", "kg", "☁️"), ("kwh", "Energy", "kWh", "⚡"), ("water_l", "Water", "L", "💧"))
KINDS = (("input", "Fresh input"), ("cache_write", "Cache writes"), ("cache_read", "Cache reads"), ("output", "Output"))


def home_path(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def flow() -> Gtk.FlowBox:
    return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=2,
                       max_children_per_line=4, column_spacing=8, row_spacing=8)


def stat_cards(res: dict) -> Gtk.Widget:
    """Tokens, CO2e, energy and water: the central estimate, with its range under it."""
    box = flow()

    def card(kind: str, icon: str, title: str, value: str, under: str) -> None:
        c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["stat", f"tint-{kind}"])
        top = Gtk.Box(spacing=8)
        top.append(Gtk.Label(label=icon, css_classes=["stat-icon"]))
        top.append(Gtk.Label(label=title, css_classes=["heading", f"ink-{kind}"]))
        c.append(top)
        c.append(Gtk.Label(label=value, xalign=0, css_classes=["stat-value", f"ink-{kind}"]))
        c.append(Gtk.Label(label=under, xalign=0, css_classes=["caption", "dim-label"]))
        box.append(Gtk.FlowBoxChild(child=c, focusable=False))

    card("tokens", "💬", "Tokens", core.short(res["tokens_total"]), "counted exactly")
    for key, title, unit, icon in STATS:
        card(key, icon, title, f"{core.short(res['central'][key])} {unit}",
             f"{core.short(res['low'][key])} to {core.short(res['high'][key])} {unit}")
    return box


def at_a_glance(x: float) -> str:
    """How many, to be read at once: 69, 1.4, and below two thirds a fraction (1/4)."""
    return f"1/{round(1 / x):,}" if 0 < x < 0.67 else core.fmt_n(x)


def comparisons(res: dict) -> Gtk.Widget | None:
    """A tile per everyday thing, in the colour of what it is compared with; the whole sentence and source on hover."""
    eq = core.load_equivalents()
    if not eq or not res["tokens_total"]:
        return None
    box = flow()
    for e in eq:
        n = res["central"][e["of"]] / e["per"]
        c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["tile", f"tint-{e['of']}"],
                    tooltip_text=f"{core.how_many(n)} {e['label']}\n{e.get('source', '')}".strip())
        c.append(Gtk.Label(label=str(e.get("icon") or "≈"), css_classes=["tile-icon"]))
        c.append(Gtk.Label(label=at_a_glance(n), css_classes=["tile-value", f"ink-{e['of']}"]))
        c.append(Gtk.Label(label=str(e.get("short") or e["label"]), wrap=True, justify=Gtk.Justification.CENTER, css_classes=["caption"]))
        box.append(Gtk.FlowBoxChild(child=c, focusable=False))
    group = Adw.PreferencesGroup(title="That is about as much as…")
    group.add(box)
    return group


def text_row(title: str, value: str = "", subtitle: str = "") -> Adw.ActionRow:
    row = Adw.ActionRow(use_markup=False)  # before the texts: a folder's name may have & or <
    row.set_title(title)
    row.set_subtitle(subtitle)
    if value:
        row.add_suffix(Gtk.Label(label=value, css_classes=["number", "dim-label"], selectable=True))
    return row


def chip(text: str, kind: str) -> Gtk.Label:
    return Gtk.Label(label=text, valign=Gtk.Align.CENTER, css_classes=["chip", f"chip-{kind}"])


def numbers(res: dict) -> Gtk.Widget:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
    box.append(Gtk.Label(label=f"{core.short(res['tokens_total'])} tokens", xalign=1, css_classes=["number", "ink-tokens"]))
    box.append(Gtk.Label(label=f"{core.short(res['central']['kg_co2'])} kg CO₂e", xalign=1,
                         css_classes=["number", "caption", "ink-kg_co2"]))
    return box


def page(content: Gtk.Widget) -> Gtk.Widget:
    clamp = Adw.Clamp(maximum_size=860, child=content, margin_top=18, margin_bottom=24, margin_start=14, margin_end=14)
    return Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=clamp)


class Window(Adw.ApplicationWindow):
    def __init__(self, method=repos.Method, **kwargs):
        super().__init__(title="footprint-ai", default_width=880, default_height=780, width_request=360, **kwargs)
        self.method = method  # makes the Method, in the working thread
        self.data: dict | None = None
        self.busy = False
        self.shown: str | None = None  # the repository whose page is open
        style = Adw.StyleManager.get_default()
        style.connect("notify::dark", self.on_dark)
        self.on_dark(style)
        self.toasts = Adw.ToastOverlay()
        self.nav = Adw.NavigationView()
        self.nav.connect("popped", self.on_popped)
        self.toasts.set_child(self.nav)
        self.set_content(self.toasts)

        for name, call in (("add", self.on_add), ("look-in", self.on_look_in), ("refresh", lambda *_: self.refresh()),
                           ("update", lambda *_: self.update())):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", call)
            self.add_action(action)
        self.on_open = Gio.SimpleAction.new_stateful("update-on-open", None, GLib.Variant.new_boolean(True))
        self.on_open.connect("change-state", self.on_update_on_open)
        self.add_action(self.on_open)

        self.allow_check = Gio.SimpleAction.new_stateful("check-updates", None, GLib.Variant.new_boolean(updates.load()["allowed"]))
        self.allow_check.connect("change-state", self.on_allow_check)
        self.add_action(self.allow_check)

        header = Adw.HeaderBar()
        self.update_btn = Gtk.Button(label="Update all", action_name="win.update", css_classes=["suggested-action"],
                                     tooltip_text="Write the ledger, badge and summary of each tracked repository (nothing is committed)")
        header.pack_start(self.update_btn)
        menu = Gio.Menu()
        first, second = Gio.Menu(), Gio.Menu()
        first.append("Track a Repository…", "win.add")
        first.append("Look for Repositories in a Folder…", "win.look-in")
        second.append("Update When Opened", "win.update-on-open")
        second.append("Refresh", "win.refresh")
        second.append("Check for New Versions", "win.check-updates")
        second.append("About footprint-ai", "app.about")
        menu.append_section(None, first)
        menu.append_section(None, second)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Menu", primary=True))
        self.spinner = Gtk.Spinner()
        header.pack_end(self.spinner)
        self.banner = Adw.Banner(use_markup=False)
        self.body = Adw.Bin(vexpand=True)
        view = Adw.ToolbarView(content=self.body)
        view.add_top_bar(header)
        view.add_top_bar(self.banner)
        view.add_top_bar(self.build_version_bar())
        self.nav.add(Adw.NavigationPage(title="AI footprint", tag="home", child=view))

    def on_dark(self, style, *_) -> None:
        (self.add_css_class if style.get_dark() else self.remove_css_class)("dark")

    # ---------- newer versions ----------

    def build_version_bar(self) -> Gtk.Widget:
        self.version_bar = Gtk.Box(spacing=12, visible=False, margin_start=14, margin_end=8, margin_top=6, margin_bottom=6)
        self.version_label = Gtk.Label(xalign=0, hexpand=True, wrap=True, css_classes=["heading"])
        see = Gtk.Button(label="See and Download", valign=Gtk.Align.CENTER, tooltip_text=updates.DOWNLOAD_PAGE)
        see.connect("clicked", lambda *_: Gtk.UriLauncher(uri=updates.DOWNLOAD_PAGE).launch(self, None, None))
        close = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                           tooltip_text="Not this version")
        close.connect("clicked", lambda *_: self.show_version(updates.change(dismissed=updates.load()["latest"])))
        for part in (self.version_label, see, close):
            self.version_bar.append(part)
        self.show_version(updates.load())
        return self.version_bar

    def show_version(self, data: dict) -> None:
        found = updates.newer(data)
        self.version_label.set_text(f"footprint-ai {found} is available (you have {core.__version__})" if found else "")
        self.version_bar.set_visible(bool(found))

    def check_version(self) -> bool:
        """Asks for the latest version, at most once a day, whatever else the window is doing."""
        if updates.is_due(updates.load(), time.time()):
            def run():
                try:
                    data = updates.check()
                except Exception:  # offline, usually: asked again later
                    return
                GLib.idle_add(lambda: self.show_version(data) and False)
            threading.Thread(target=run, daemon=True).start()
        return True  # again in an hour, for a window that stays open for days

    def on_allow_check(self, action, value) -> None:
        try:
            data = updates.change(allowed=value.get_boolean())
        except OSError as e:
            self.say(str(e))
            return
        action.set_state(value)
        self.show_version(data)
        self.check_version()

    # ---------- work, off the window's thread ----------

    def work(self, job, done) -> None:
        """job() in a thread, then done(its result) here. One at a time."""
        if self.busy:
            return
        self.set_busy(True)

        def run():
            try:
                result, error = job(), None
            except (SystemExit, Exception) as e:  # the core says what went wrong by exiting with a message
                result, error = None, str(e) or type(e).__name__
            GLib.idle_add(finish, result, error)

        def finish(result, error):
            self.set_busy(False)
            self.warn(error or "")
            if error is None:
                done(result)
            elif self.data is not None:
                self.show(self.data)  # a switch goes back to what is true
            else:
                self.body.set_child(Adw.StatusPage(icon_name="dialog-warning-symbolic", title="Nothing Could Be Counted"))
            return False

        threading.Thread(target=run, daemon=True).start()

    def warn(self, text: str) -> None:
        self.banner.set_title(text)
        self.banner.set_revealed(bool(text))
        if text and self.shown:  # the banner is on the first page
            self.say(text)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.spinner.set_spinning(busy)
        for name in ("add", "look-in", "refresh", "update"):
            self.lookup_action(name).set_enabled(not busy)

    def open_list(self) -> None:
        """The first count, updating the tracked repositories if the menu says so."""
        def job():
            conf = repos.load_list()
            m = self.method()
            results = repos.update_all(m) if conf["update_on_open"] else []
            return conf["update_on_open"], results, repos.overview(m)

        def done(result):
            on, results, data = result
            self.on_open.set_state(GLib.Variant.new_boolean(on))
            self.show(data)
            self.tell(results, quiet=True)
        self.work(job, done)

    def refresh(self) -> None:
        self.work(lambda: repos.overview(self.method()), self.show)

    def update(self, path: str | None = None) -> None:
        def job():
            m = self.method()
            results = [repos.update_repo(Path(path), m)] if path else repos.update_all(m)
            return results, repos.overview(m)

        def done(result):
            self.show(result[1])
            self.tell(result[0])
        self.work(job, done)

    def change(self, job) -> None:
        """A change to the list, then a new count."""
        def both():
            said = job()
            return said, repos.overview(self.method())

        def done(result):
            self.show(result[1])
            if isinstance(result[0], str):
                self.say(result[0])
        self.work(both, done)

    def say(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=text, use_markup=False, timeout=5))

    def tell(self, results: list[dict], quiet: bool = False) -> None:
        updated = [r for r in results if r["state"] == "updated"]
        failed = [r for r in results if r["state"] == "failed"]
        if updated:
            self.say(f"Updated {plural(len(updated), 'repository', 'repositories')}: commit their .footprint-ai when you like")
        elif not failed and not quiet:
            self.say("Everything is up to date" if any(r["state"] == "current" for r in results) else "No usage found yet")
        if failed:
            self.warn("Not updated: " + "; ".join(f"{Path(r['path']).name} ({r['message']})" for r in failed))

    # ---------- the list ----------

    def show(self, data: dict) -> None:
        old = self.body.get_child()
        at = old.get_vadjustment().get_value() if isinstance(old, Gtk.ScrolledWindow) else 0
        self.data = data
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        top.append(stat_cards(data["total"]))
        top.append(Gtk.Label(label="Tokens are counted; the energy behind each one is an assumption, so read the range rather than the "
                             "central figure.", wrap=True, xalign=0, css_classes=["caption", "dim-label"]))
        box.append(top)
        same = comparisons(data["total"])
        if same:
            box.append(same)

        tracked = Adw.PreferencesGroup(title="Tracked repositories", description=self.sum_text(
            data["tracked_total"], "Kept up to date by this app; your next commit includes the changes."))
        for r in data["tracked"]:
            tracked.add(self.tracked_row(r))
        if not data["tracked"]:
            tracked.add(text_row("No repositories yet", subtitle="Switch one on below, or use the menu to choose one"))
        box.append(tracked)

        if data["other"]:
            text = self.sum_text(data["other_total"], "Only shown: nothing is written there until you switch it on.")
            if data["overlap"]:
                text += (f"\nThe tracked repositories have {plural(data['overlap'], 'entry', 'entries')} added by hand. "
                         "If they describe sessions listed here, those count twice in the total.")
            other = Adw.PreferencesGroup(title="Other sessions on this machine", description=text)
            for r in data["other"]:
                other.add(self.other_row(r))
            box.append(other)

        if data["unused"]:
            group = Adw.PreferencesGroup()
            more = Adw.ExpanderRow(title="Repositories without sessions here", subtitle=f"{len(data['unused']):,} found in the folders you chose")
            for r in data["unused"]:
                more.add_row(self.other_row(r))
            group.add(more)
            box.append(group)

        scroller = page(box)
        self.body.set_child(scroller)
        if at:
            GLib.idle_add(lambda: scroller.get_vadjustment().set_value(at) and False)
        if self.shown:
            r = next((r for r in data["tracked"] if r["path"] == self.shown), None)
            if r:
                self.details.set_child(self.details_content(r))
            else:
                self.nav.pop_to_tag("home")

    @staticmethod
    def sum_text(res: dict, text: str) -> str:
        c = res["central"]
        return (f"{core.short(res['tokens_total'])} tokens, {core.short(c['kg_co2'])} kg CO₂e, {core.short(c['kwh'])} kWh, "
                f"{core.short(c['water_l'])} L. {text}")

    def tracked_row(self, r: dict) -> Gtk.Widget:
        row = text_row(r["name"], subtitle=r["error"] or home_path(r["path"]))
        if r["error"]:
            row.add_suffix(chip("Problem", "warn"))
        else:
            if r["hook_state"]:
                text, meaning = repos.HOOK_SAYS[r["hook_state"]]
                c = chip(f"⚠ {text}", "warn")
                c.set_tooltip_text(f"{meaning}:\n{home_path(r['hook_copy'])}\nOpen the repository to change it")
                row.add_suffix(c)
            if r["check_state"]:
                text, meaning = repos.CHECK_SAYS[r["check_state"]]
                c = chip(f"⚠ {text}", "warn")
                c.set_tooltip_text(f"{meaning}: {r['check']}\nOpen the repository to change it")
                row.add_suffix(c)
            if r["pending"]:
                row.add_suffix(chip(f"{r['pending']:,} new", "new"))
            if r["uncommitted"]:
                row.add_suffix(chip("Not committed", "warn"))
            row.add_suffix(numbers(r["res"]))
        row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        row.set_activatable(True)
        row.connect("activated", lambda *_: self.open_details(r))
        return row

    def other_row(self, r: dict) -> Gtk.Widget:
        where = home_path(r["path"]) if r["path"] else "Folder unknown"
        if not r["repository"]:
            where += " · not a git repository" if r.get("there") else " · no longer there"
        elif r["ledger_tokens"]:
            where += f" · its ledger says {core.short(r['ledger_tokens'])} tokens"
        row = text_row(r["name"], subtitle=where)
        if "res" in r:
            row.add_suffix(numbers(r["res"]))
        if r["repository"]:
            on = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text="Track this repository")
            on.connect("notify::active", lambda sw, _: self.on_track(sw, r["path"]))
            row.add_suffix(on)
        return row

    # ---------- one repository ----------

    def open_details(self, r: dict) -> None:
        self.shown = r["path"]
        self.details = Adw.Bin(vexpand=True, child=self.details_content(r))
        view = Adw.ToolbarView(content=self.details)
        view.add_top_bar(Adw.HeaderBar())
        self.nav.push(Adw.NavigationPage(title=r["name"], child=view))

    def on_popped(self, *_):
        self.shown = None

    def details_content(self, r: dict) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        path, res = r["path"], r["res"]
        if not r["error"]:
            box.append(stat_cards(res))
            same = comparisons(res)
            if same:
                box.append(same)

        state = Adw.PreferencesGroup(title="Status")
        state.add(text_row("Folder", subtitle=home_path(path)))
        if r["error"]:
            state.add(text_row("Problem", subtitle=r["error"]))
        else:
            state.add(text_row("Last written", r["counted"] or "never"))
            state.add(text_row("Replies to add", f"{r['pending']:,}", "Included in the numbers above, not yet in the repository"))
            state.add(text_row("Changes to commit", "yes" if r["uncommitted"] else "no", "In the .footprint-ai folder"))
            hook = text_row("Commit hook", "installed" if r["hook"] else "", "Also updates the footprint at each commit")
            if not r["hook"]:
                b = Gtk.Button(label="Install", valign=Gtk.Align.CENTER)
                b.connect("clicked", lambda *_: self.change(lambda: self.install_hook(path)))
                hook.add_suffix(b)
            here = str(Path(core.__file__).resolve())
            if r["hook_state"]:
                text, meaning = repos.HOOK_SAYS[r["hook_state"]]
                hook.set_subtitle(f"{meaning}: {home_path(r['hook_copy'])}")
                hook.add_suffix(chip(f"⚠ {text}", "warn"))
                both = " and check" if r["check_state"] else ""
                b = Gtk.Button(label=f"Update hook{both}", valign=Gtk.Align.CENTER,
                               tooltip_text=f"Make it run this copy: {home_path(here)}" + (
                                   "\nand pin the GitHub check to the same version" if both else ""))
                b.connect("clicked", lambda *_: self.change(lambda: repos.point_here(Path(path))))
                hook.add_suffix(b)
            state.add(hook)
            if r["check"]:
                check = text_row("GitHub check", r["check"], "The version of footprint-ai its workflow runs")
                if r["check_state"]:
                    text, meaning = repos.CHECK_SAYS[r["check_state"]]
                    check.set_subtitle(meaning)
                    check.add_suffix(chip(f"⚠ {text}", "warn"))
                    if not r["hook_state"]:  # else the hook's button does both
                        b = Gtk.Button(label="Update check", valign=Gtk.Align.CENTER,
                                       tooltip_text="Pin its workflow to this copy's commit (you commit the change)")
                        b.connect("clicked", lambda *_: self.change(lambda: repos.point_here(Path(path))))
                        check.add_suffix(b)
                state.add(check)
            counted = plural(r["machines"], "machine", "machines") if r["machines"] else "sessions"
            if r["manual"]:
                counted += f", {plural(r['manual'], 'entry', 'entries')} by hand"
            state.add(text_row("Counted from", counted))
            state.add(text_row("Grid", f"{r['grid']['g_per_kwh']:.0f} g CO₂/kWh",
                               r["grid"]["where"] + (f", {r['grid']['year']}" if r["grid"].get("year") else "")))
        box.append(state)

        if res["tokens_total"]:
            kinds = Adw.PreferencesGroup(title="Tokens by kind")
            for key, name in KINDS:
                kinds.add(text_row(name, f"{res['tokens'][key]:,}"))
            box.append(kinds)
            models = Adw.PreferencesGroup(title="Tokens by model")
            for name, n in r["models"].items():
                models.add(text_row(name, f"{n:,}"))
            box.append(models)

        buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        for label, classes, call in (
                ("Update now", ["pill", "suggested-action"], lambda *_: self.update(path)),
                ("Open folder", ["pill"], lambda *_: Gtk.FileLauncher(file=Gio.File.new_for_path(path)).launch(self, None, None)),
                ("Stop tracking", ["pill"], lambda *_: self.stop_tracking(path))):
            b = Gtk.Button(label=label, css_classes=classes, sensitive=not r["error"] or label == "Stop tracking")
            b.connect("clicked", call)
            buttons.append(b)
        box.append(buttons)
        return page(box)

    @staticmethod
    def install_hook(path: str) -> str:
        opts = core.repo_options(Path(path))
        extra = [x for p in opts.get("also", []) for x in ("--also", p)]
        extra += [x for k in ("detail", "machine") if opts.get(k) for x in (f"--{k}", opts[k])]
        core.install_hook(Path(path), extra)
        return "Hook installed: commit .gitattributes too"

    # ---------- changing the list ----------

    def on_track(self, switch: Gtk.Switch, path: str) -> None:
        if not switch.get_active():
            return
        if self.busy:
            switch.set_active(False)
            return
        self.change(lambda: f"{repos.track(path).name} is tracked: Update all writes its badge and summary")

    def stop_tracking(self, path: str) -> None:
        self.change(lambda: repos.untrack(path) or f"{Path(path).name} is no longer tracked; its files stay")

    def on_update_on_open(self, action, value) -> None:
        def job():
            conf = repos.load_list()
            conf["update_on_open"] = value.get_boolean()
            repos.save_list(conf)
        try:
            job()
            action.set_state(value)
        except (SystemExit, OSError) as e:
            self.say(str(e))

    def choose(self, title: str, then) -> None:
        def chosen(dialog, result):
            try:
                folder = dialog.select_folder_finish(result)
            except GLib.Error:
                return  # cancelled
            if folder and folder.get_path():
                then(folder.get_path())
        Gtk.FileDialog(title=title).select_folder(self, None, chosen)

    def on_add(self, *_):
        self.choose("Track a Repository", lambda p: self.change(lambda: f"{repos.track(p).name} is tracked"))

    def on_look_in(self, *_):
        self.choose("Look for Repositories in a Folder", lambda p: self.change(lambda: repos.look_in(p) and None))


class App(Adw.Application):
    def __init__(self, method=repos.Method, **kwargs):
        super().__init__(application_id=APP_ID, **kwargs)
        self.method = method
        self.window: Window | None = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_data(CSS, -1)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        about = Gio.SimpleAction.new("about", None)
        about.connect("activate", self.on_about)
        self.add_action(about)
        quit_ = Gio.SimpleAction.new("quit", None)
        quit_.connect("activate", lambda *_: self.quit())
        self.add_action(quit_)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("win.refresh", ["<Control>r", "F5"])
        self.set_accels_for_action("win.add", ["<Control>o"])

    def do_activate(self):
        if self.window is None:
            self.window = Window(self.method, application=self)
            self.window.open_list()
            self.window.check_version()
            GLib.timeout_add_seconds(3600, self.window.check_version)
        self.window.present()

    def on_about(self, *_):
        Adw.AboutDialog(application_name="footprint-ai", application_icon=APP_ID, version=core.__version__, developer_name="The footprint-ai contributors",
                        license_type=Gtk.License.GPL_3_0, website=core.REPO_URL,
                        comments="Tokens an AI coding assistant used on your repositories, and an estimate of the energy, "
                                 "CO₂ and water behind them.").present(self.window)


def main() -> int:
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
