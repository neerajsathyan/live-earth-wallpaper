"""Menu bar app with settings window and built-in periodic wallpaper updates."""

from __future__ import annotations

import atexit
import datetime
import logging
import os
import signal
import threading
from pathlib import Path

from AppKit import (
    NSApp,
    NSApplication,
    NSBackingStoreBuffered,
    NSBezelStyleRounded,
    NSButton,
    NSClosableWindowMask,
    NSColor,
    NSFont,
    NSImage,
    NSMenu,
    NSMenuItem,
    NSMiniaturizableWindowMask,
    NSObject,
    NSOffState,
    NSOnState,
    NSPopUpButton,
    NSRect,
    NSStatusBar,
    NSSwitchButton,
    NSTextField,
    NSTitledWindowMask,
    NSVariableStatusItemLength,
    NSWindow,
)
from Foundation import NSBundle, NSRunLoop, NSTimer

from .config import (
    AppConfig,
    DisplayConfig,
    GeneralConfig,
    ImageryConfig,
    LocationConfig,
    TerminatorConfig,
    latest_output_path,
    load_config,
    save_config,
)

logger = logging.getLogger(__name__)


class _MainThreadBlock(NSObject):
    """Helper for dispatching callables to the main thread."""
    _fn = None

    def run_(self, _sender):
        if self._fn is not None:
            self._fn()
            self._fn = None


def _on_main_thread(fn):
    """Dispatch a no-arg callable to the main thread (blocks until done)."""
    obj = _MainThreadBlock.alloc().init()
    obj._fn = fn
    obj.performSelectorOnMainThread_withObject_waitUntilDone_("run:", None, True)

SOURCE_LABELS = {
    "satellite": "Live satellite (NASA VIIRS)",
    "blue_marble": "Blue Marble (cloud-free)",
}
_SOURCE_BY_LABEL = {v: k for k, v in SOURCE_LABELS.items()}

WINDOW_WIDTH = 500
WINDOW_HEIGHT = 850
LEFT_MARGIN = 20
LABEL_WIDTH = 180
CONTROL_X = 210
CONTROL_WIDTH = 260


# =============================================================================
# Helper factories for Cocoa controls
# =============================================================================

def _make_label(text: str, x: float, y: float, width: float = LABEL_WIDTH) -> NSTextField:
    label = NSTextField.alloc().initWithFrame_(NSRect((x, y), (width, 20)))
    label.setStringValue_(text)
    label.setBezeled_(False)
    label.setDrawsBackground_(False)
    label.setEditable_(False)
    label.setSelectable_(False)
    label.setFont_(NSFont.systemFontOfSize_(13))
    return label


def _make_section_label(text: str, x: float, y: float) -> NSTextField:
    label = NSTextField.alloc().initWithFrame_(NSRect((x, y), (WINDOW_WIDTH - 40, 22)))
    label.setStringValue_(text)
    label.setBezeled_(False)
    label.setDrawsBackground_(False)
    label.setEditable_(False)
    label.setSelectable_(False)
    label.setFont_(NSFont.boldSystemFontOfSize_(14))
    return label


def _make_text_field(value: str, x: float, y: float, width: float = CONTROL_WIDTH) -> NSTextField:
    field = NSTextField.alloc().initWithFrame_(NSRect((x, y), (width, 22)))
    field.setStringValue_(str(value))
    field.setFont_(NSFont.systemFontOfSize_(13))
    return field


def _make_popup(items: list[str], selected: str, x: float, y: float, width: float = CONTROL_WIDTH) -> NSPopUpButton:
    popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(NSRect((x, y), (width, 26)), False)
    for item in items:
        popup.addItemWithTitle_(item)
    if selected in items:
        popup.selectItemWithTitle_(selected)
    return popup


def _make_checkbox(checked: bool, x: float, y: float) -> NSButton:
    btn = NSButton.alloc().initWithFrame_(NSRect((x, y), (22, 22)))
    btn.setButtonType_(NSSwitchButton)
    btn.setTitle_("")
    btn.setState_(NSOnState if checked else NSOffState)
    return btn


def _make_button(title: str, x: float, y: float, width: float = 120, height: float = 32) -> NSButton:
    btn = NSButton.alloc().initWithFrame_(NSRect((x, y), (width, height)))
    btn.setTitle_(title)
    btn.setBezelStyle_(NSBezelStyleRounded)
    return btn


def _get_last_render_time() -> str:
    """Check when the wallpaper was last rendered."""
    path = latest_output_path()
    if path is None:
        return "Not rendered yet"
    dt = datetime.datetime.fromtimestamp(path.stat().st_mtime)
    return dt.strftime("%Y-%m-%d %H:%M")


# =============================================================================
# Launch at Login (SMAppService, macOS 13+)
# =============================================================================

def _sm_app_service():
    """Return SMAppService.mainAppService(), or None if unavailable.

    Only works when running from a signed .app bundle on macOS 13 or later;
    login items registered this way appear under System Settings > General >
    Login Items with the app's name and icon.
    """
    from .config import _is_bundled

    # Only from our own .app — a dev run inside Homebrew's Python.app must not
    # register Python itself as a login item.
    if not _is_bundled():
        return None
    try:
        import objc
        sm = NSBundle.bundleWithPath_("/System/Library/Frameworks/ServiceManagement.framework")
        if sm is None or not sm.load():
            return None
        return objc.lookUpClass("SMAppService").mainAppService()
    except Exception as e:  # noqa: BLE001 — older macOS
        logger.debug("SMAppService unavailable: %s", e)
        return None


def _login_item_enabled() -> bool:
    service = _sm_app_service()
    return service is not None and service.status() == 1  # SMAppServiceStatusEnabled


def _set_login_item(enabled: bool) -> bool:
    service = _sm_app_service()
    if service is None:
        return False
    if enabled:
        ok, err = service.registerAndReturnError_(None)
    else:
        ok, err = service.unregisterAndReturnError_(None)
    if not ok:
        logger.error("Could not %s login item: %s", "enable" if enabled else "disable", err)
    return bool(ok)


# =============================================================================
# Settings window (opened from menu bar)
# =============================================================================

class SettingsWindowDelegate(NSObject):
    """Hides the window on close instead of terminating the app."""

    def windowShouldClose_(self, window):
        window.orderOut_(None)
        return False


class SettingsWindowController:
    """Settings window with all config options."""

    def __init__(self, config: AppConfig, app_controller: "MenuBarApp"):
        self.config = config
        self.app_controller = app_controller
        self.controls: dict = {}
        self._build_window()
        self._populate(config)

    def _build_window(self):
        style = NSTitledWindowMask | NSClosableWindowMask | NSMiniaturizableWindowMask
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSRect((200, 100), (WINDOW_WIDTH, WINDOW_HEIGHT)),
            style,
            NSBackingStoreBuffered,
            False,
        )
        self.window.setTitle_("Live Earth Wallpaper — Settings")
        self.window.center()

        delegate = SettingsWindowDelegate.alloc().init()
        self.window.setDelegate_(delegate)
        self._delegate = delegate

        content = self.window.contentView()
        y = WINDOW_HEIGHT - 50

        # Title
        title_label = NSTextField.alloc().initWithFrame_(NSRect((LEFT_MARGIN, y), (WINDOW_WIDTH - 40, 28)))
        title_label.setStringValue_("Live Earth Wallpaper")
        title_label.setBezeled_(False)
        title_label.setDrawsBackground_(False)
        title_label.setEditable_(False)
        title_label.setSelectable_(False)
        title_label.setFont_(NSFont.boldSystemFontOfSize_(20))
        content.addSubview_(title_label)
        y -= 28

        # Status line
        self.controls["status_label"] = _make_label(
            f"Last updated: {_get_last_render_time()}", LEFT_MARGIN, y, WINDOW_WIDTH - 40
        )
        self.controls["status_label"].setTextColor_(NSColor.secondaryLabelColor())
        content.addSubview_(self.controls["status_label"])
        y -= 36

        # Update Now button
        update_btn = _make_button("Update Now", LEFT_MARGIN, y, 130)
        update_btn.setTarget_(self)
        update_btn.setAction_("updateNowClicked:")
        content.addSubview_(update_btn)
        y -= 20

        # Separator
        sep = NSTextField.alloc().initWithFrame_(NSRect((LEFT_MARGIN, y), (WINDOW_WIDTH - 40, 1)))
        sep.setBezeled_(False)
        sep.setDrawsBackground_(True)
        sep.setBackgroundColor_(NSColor.separatorColor())
        sep.setEditable_(False)
        content.addSubview_(sep)
        y -= 16

        # --- General ---
        content.addSubview_(_make_section_label("General", LEFT_MARGIN, y))
        y -= 30

        content.addSubview_(_make_label("View Mode:", LEFT_MARGIN, y))
        self.controls["view_mode"] = _make_popup(["globe", "flat"], "", CONTROL_X, y)
        content.addSubview_(self.controls["view_mode"])
        y -= 32

        content.addSubview_(_make_label("Update Interval (min):", LEFT_MARGIN, y))
        self.controls["update_interval_minutes"] = _make_text_field("", CONTROL_X, y, 80)
        content.addSubview_(self.controls["update_interval_minutes"])
        y -= 32

        content.addSubview_(_make_label("Set Lock Screen:", LEFT_MARGIN, y))
        self.controls["set_lockscreen"] = _make_checkbox(True, CONTROL_X, y)
        content.addSubview_(self.controls["set_lockscreen"])
        y -= 36

        # --- Location ---
        content.addSubview_(_make_section_label("Location", LEFT_MARGIN, y))
        y -= 30

        content.addSubview_(_make_label("Mode:", LEFT_MARGIN, y))
        self.controls["location_mode"] = _make_popup(["auto", "manual"], "", CONTROL_X, y)
        content.addSubview_(self.controls["location_mode"])
        y -= 32

        content.addSubview_(_make_label("Latitude:", LEFT_MARGIN, y))
        self.controls["latitude"] = _make_text_field("", CONTROL_X, y, 100)
        content.addSubview_(self.controls["latitude"])
        y -= 32

        content.addSubview_(_make_label("Longitude:", LEFT_MARGIN, y))
        self.controls["longitude"] = _make_text_field("", CONTROL_X, y, 100)
        content.addSubview_(self.controls["longitude"])
        y -= 36

        # --- Display ---
        content.addSubview_(_make_section_label("Display", LEFT_MARGIN, y))
        y -= 30

        content.addSubview_(_make_label("Resolution:", LEFT_MARGIN, y))
        self.controls["resolution"] = _make_text_field("", CONTROL_X, y, 140)
        content.addSubview_(self.controls["resolution"])
        y -= 32

        content.addSubview_(_make_label("Background Color:", LEFT_MARGIN, y))
        self.controls["background_color"] = _make_text_field("", CONTROL_X, y, 100)
        content.addSubview_(self.controls["background_color"])
        y -= 36

        # --- Imagery ---
        content.addSubview_(_make_section_label("Imagery", LEFT_MARGIN, y))
        y -= 30

        content.addSubview_(_make_label("Earth Imagery:", LEFT_MARGIN, y))
        self.controls["source"] = _make_popup(list(SOURCE_LABELS.values()), "", CONTROL_X, y)
        content.addSubview_(self.controls["source"])
        y -= 32

        content.addSubview_(_make_label("Satellite Update (hours):", LEFT_MARGIN, y))
        self.controls["satellite_update_interval_hours"] = _make_text_field("", CONTROL_X, y, 80)
        content.addSubview_(self.controls["satellite_update_interval_hours"])
        y -= 32

        content.addSubview_(_make_label("Cloud Overlay:", LEFT_MARGIN, y))
        self.controls["cloud_overlay"] = _make_checkbox(True, CONTROL_X, y)
        content.addSubview_(self.controls["cloud_overlay"])
        y -= 32

        content.addSubview_(_make_label("Cloud Update (hours):", LEFT_MARGIN, y))
        self.controls["cloud_update_interval_hours"] = _make_text_field("", CONTROL_X, y, 80)
        content.addSubview_(self.controls["cloud_update_interval_hours"])
        y -= 32

        content.addSubview_(_make_label("Texture Resolution:", LEFT_MARGIN, y))
        self.controls["texture_resolution"] = _make_popup(["low", "medium", "high"], "", CONTROL_X, y)
        content.addSubview_(self.controls["texture_resolution"])
        y -= 36

        # --- Terminator ---
        content.addSubview_(_make_section_label("Terminator", LEFT_MARGIN, y))
        y -= 30

        content.addSubview_(_make_label("Twilight Degrees:", LEFT_MARGIN, y))
        self.controls["twilight_degrees"] = _make_text_field("", CONTROL_X, y, 80)
        content.addSubview_(self.controls["twilight_degrees"])
        y -= 40

        # Bottom buttons
        save_apply_btn = _make_button("Save & Apply", WINDOW_WIDTH - 140, y, 120)
        save_apply_btn.setTarget_(self)
        save_apply_btn.setAction_("saveApplyClicked:")
        content.addSubview_(save_apply_btn)

        save_btn = _make_button("Save", WINDOW_WIDTH - 260, y, 100)
        save_btn.setTarget_(self)
        save_btn.setAction_("saveClicked:")
        content.addSubview_(save_btn)

    def _populate(self, config: AppConfig):
        """Load config values into controls."""
        self.controls["view_mode"].selectItemWithTitle_(config.general.view_mode)
        self.controls["update_interval_minutes"].setStringValue_(str(config.general.update_interval_minutes))
        self.controls["set_lockscreen"].setState_(NSOnState if config.general.set_lockscreen else NSOffState)

        self.controls["location_mode"].selectItemWithTitle_(config.location.mode)
        self.controls["latitude"].setStringValue_(str(config.location.latitude))
        self.controls["longitude"].setStringValue_(str(config.location.longitude))

        self.controls["resolution"].setStringValue_(config.display.resolution)
        self.controls["background_color"].setStringValue_(config.display.background_color)

        self.controls["source"].selectItemWithTitle_(
            SOURCE_LABELS.get(config.imagery.source, SOURCE_LABELS["satellite"])
        )
        self.controls["satellite_update_interval_hours"].setStringValue_(
            str(config.imagery.satellite_update_interval_hours)
        )
        self.controls["cloud_overlay"].setState_(NSOnState if config.imagery.cloud_overlay else NSOffState)
        self.controls["cloud_update_interval_hours"].setStringValue_(str(config.imagery.cloud_update_interval_hours))
        self.controls["texture_resolution"].selectItemWithTitle_(config.imagery.texture_resolution)

        self.controls["twilight_degrees"].setStringValue_(str(config.terminator.twilight_degrees))

    def _read_config(self) -> AppConfig:
        """Read current values from controls into an AppConfig."""
        return AppConfig(
            general=GeneralConfig(
                view_mode=str(self.controls["view_mode"].titleOfSelectedItem()),
                update_interval_minutes=int(self.controls["update_interval_minutes"].stringValue()),
                set_lockscreen=self.controls["set_lockscreen"].state() == NSOnState,
            ),
            location=LocationConfig(
                mode=str(self.controls["location_mode"].titleOfSelectedItem()),
                latitude=float(self.controls["latitude"].stringValue()),
                longitude=float(self.controls["longitude"].stringValue()),
            ),
            display=DisplayConfig(
                resolution=str(self.controls["resolution"].stringValue()),
                background_color=str(self.controls["background_color"].stringValue()),
            ),
            imagery=ImageryConfig(
                source=_SOURCE_BY_LABEL[str(self.controls["source"].titleOfSelectedItem())],
                satellite_update_interval_hours=max(
                    1, int(self.controls["satellite_update_interval_hours"].stringValue())
                ),
                cloud_overlay=self.controls["cloud_overlay"].state() == NSOnState,
                cloud_update_interval_hours=int(self.controls["cloud_update_interval_hours"].stringValue()),
                texture_resolution=str(self.controls["texture_resolution"].titleOfSelectedItem()),
            ),
            terminator=TerminatorConfig(
                twilight_degrees=float(self.controls["twilight_degrees"].stringValue()),
            ),
        )

    def _set_status(self, text: str):
        """Update the status label in the settings window."""
        self.controls["status_label"].setStringValue_(text)

    def updateNowClicked_(self, sender):
        config = self._save_config()
        if config:
            self.app_controller.update_config(config)
        self.app_controller.render_now()

    def saveApplyClicked_(self, sender):
        config = self._save_config()
        if config:
            self._set_status("Saved. Rendering...")
            self.app_controller.update_config(config)
            self.app_controller.render_now()

    def saveClicked_(self, sender):
        config = self._save_config()
        if config:
            self._set_status("Settings saved")
            self.app_controller.update_config(config)

    def _save_config(self) -> AppConfig | None:
        """Save current settings. Returns config on success, None on error."""
        try:
            config = self._read_config()
            path = save_config(config)
            logger.info("Configuration saved to %s", path)
            self.config = config
            return config
        except (ValueError, TypeError) as e:
            logger.error("Invalid configuration value: %s", e)
            self._set_status(f"Error: invalid value \u2014 {e}")
            return None

    def refresh_status(self):
        """Refresh the status label with the latest render time."""
        self._set_status(f"Last updated: {_get_last_render_time()}")

    def show(self):
        self.window.makeKeyAndOrderFront_(None)
        NSApp().activateIgnoringOtherApps_(True)


# =============================================================================
# Menu bar app controller
# =============================================================================

class MenuBarApp:
    """Manages the menu bar icon, dropdown menu, and periodic update timer."""

    def __init__(self, config: AppConfig):
        self.config = config
        self._timer = None
        self._rendering = False
        self._render_thread = None
        self._settings_controller = None
        self._cleaned_up = False

        self._setup_status_item()
        self._start_timer()

        # Initial render on launch
        self.render_now()

    def _setup_status_item(self):
        """Create the menu bar icon and dropdown menu."""
        self._status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength
        )
        icon = None
        if hasattr(NSImage, "imageWithSystemSymbolName_accessibilityDescription_"):
            icon = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
                "globe.europe.africa.fill", "Live Earth Wallpaper"
            )
        if icon is not None:
            icon.setTemplate_(True)  # adapts to light/dark menu bar
            self._status_item.button().setImage_(icon)
        else:
            self._status_item.setTitle_("\U0001F30D")  # Globe emoji (macOS < 11)

        menu = NSMenu.alloc().init()

        # Status info item (disabled, just for display)
        self._status_menu_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            f"Last updated: {_get_last_render_time()}", None, ""
        )
        self._status_menu_item.setEnabled_(False)
        menu.addItem_(self._status_menu_item)

        menu.addItem_(NSMenuItem.separatorItem())

        # Update Now
        update_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Update Now", "menuUpdateNow:", ""
        )
        update_item.setTarget_(self)
        menu.addItem_(update_item)

        # Preferences
        prefs_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Preferences\u2026", "menuOpenPreferences:", ","
        )
        prefs_item.setTarget_(self)
        menu.addItem_(prefs_item)

        if _sm_app_service() is not None:
            self._login_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                "Launch at Login", "menuToggleLoginItem:", ""
            )
            self._login_item.setTarget_(self)
            self._login_item.setState_(NSOnState if _login_item_enabled() else NSOffState)
            menu.addItem_(self._login_item)

        menu.addItem_(NSMenuItem.separatorItem())

        # Quit
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Quit", "menuQuit:", "q"
        )
        quit_item.setTarget_(self)
        menu.addItem_(quit_item)

        self._status_item.setMenu_(menu)

    def _start_timer(self):
        """Start (or restart) the periodic update timer."""
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None

        interval_seconds = self.config.general.update_interval_minutes * 60
        self._timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            interval_seconds, self, "timerFired:", None, True
        )
        # Ensure the timer fires even when menus are open
        NSRunLoop.currentRunLoop().addTimer_forMode_(self._timer, "NSModalPanelRunLoopMode")
        logger.info("Timer started: updating every %d minutes", self.config.general.update_interval_minutes)

    def update_config(self, config: AppConfig):
        """Update the config and restart the timer if interval changed."""
        old_interval = self.config.general.update_interval_minutes
        self.config = config
        if config.general.update_interval_minutes != old_interval:
            self._start_timer()
            logger.info("Timer restarted with new interval: %d minutes", config.general.update_interval_minutes)

    def render_now(self):
        """Trigger a render + wallpaper set in a background thread."""
        if self._rendering:
            logger.info("Render already in progress, skipping")
            return

        self._rendering = True
        self._status_menu_item.setTitle_("Updating...")
        if self._settings_controller:
            self._settings_controller._set_status("Rendering...")

        def _work():
            try:
                from .__main__ import render, _set_wallpapers, _auto_setup
                _auto_setup(self.config)
                output_path = render(self.config)
                _set_wallpapers(self.config, output_path)

                timestamp = _get_last_render_time()
                status_text = f"Last updated: {timestamp}"
                logger.info("Wallpaper updated successfully")
            except Exception as e:
                logger.exception("Render failed")
                status_text = f"Error: {e}"
            finally:
                self._rendering = False

            # All UI updates must happen on the main thread
            def _update_ui():
                self._status_menu_item.setTitle_(status_text)
                if self._settings_controller:
                    self._settings_controller._set_status(status_text)

            _on_main_thread(_update_ui)

        self._render_thread = threading.Thread(target=_work, daemon=True)
        self._render_thread.start()

    def timerFired_(self, timer):
        """Called by NSTimer at the configured interval."""
        logger.info("Timer fired — updating wallpaper")
        self.render_now()

    def menuUpdateNow_(self, sender):
        self.render_now()

    def menuToggleLoginItem_(self, sender):
        _set_login_item(not _login_item_enabled())
        sender.setState_(NSOnState if _login_item_enabled() else NSOffState)

    def menuOpenPreferences_(self, sender):
        if self._settings_controller is None:
            self._settings_controller = SettingsWindowController(self.config, self)
        else:
            self._settings_controller._populate(self.config)
            self._settings_controller.refresh_status()
        self._settings_controller.show()

    def cleanup(self):
        """Gracefully release all resources."""
        if self._cleaned_up:
            return
        self._cleaned_up = True
        logger.info("Shutting down...")

        # Stop the periodic update timer
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
            logger.info("Timer stopped")

        # Wait for any in-progress render to finish
        if self._render_thread is not None and self._render_thread.is_alive():
            logger.info("Waiting for render to finish...")
            self._render_thread.join(timeout=30)
            if self._render_thread.is_alive():
                logger.warning("Render thread did not finish in time")

        # Close the settings window
        if self._settings_controller is not None:
            self._settings_controller.window.close()
            self._settings_controller = None

        # Remove the status item from the menu bar
        if self._status_item is not None:
            NSStatusBar.systemStatusBar().removeStatusItem_(self._status_item)
            self._status_item = None
            logger.info("Menu bar icon removed")

        # Release the PID lock
        _release_single_instance_lock()
        logger.info("Shutdown complete")

    def menuQuit_(self, sender):
        self.cleanup()
        NSApp().terminate_(None)


# =============================================================================
# Public entry point
# =============================================================================

def _set_app_icon(app):
    """Set the Dock icon from the bundled or repo icon file."""
    icon_paths = []

    bundle = NSBundle.mainBundle()
    if bundle:
        bundle_icon = bundle.pathForResource_ofType_("AppIcon", "icns")
        if bundle_icon:
            icon_paths.append(bundle_icon)

    repo_icon = Path(__file__).resolve().parent.parent.parent / "assets" / "AppIcon.icns"
    icon_paths.append(str(repo_icon))

    for icon_path in icon_paths:
        img = NSImage.alloc().initWithContentsOfFile_(str(icon_path))
        if img:
            app.setApplicationIconImage_(img)
            return


_active_controller = None


class _AppDelegate(NSObject):
    """NSApplication delegate to handle app lifecycle events."""

    def applicationWillTerminate_(self, notification):
        """Called when the app is about to terminate (Cmd+Q, kill, etc.)."""
        global _active_controller
        if _active_controller is not None:
            _active_controller.cleanup()
            _active_controller = None


def _acquire_single_instance_lock() -> bool:
    """Ensure only one instance is running. Returns True if lock acquired."""
    from .config import CACHE_DIR

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    lock_file = CACHE_DIR / "app.pid"

    # Check if another instance is already running
    if lock_file.exists():
        try:
            old_pid = int(lock_file.read_text().strip())
            # Check if process is still alive
            os.kill(old_pid, 0)
            # Process exists — another instance is running
            logger.warning("Another instance is already running (PID %d)", old_pid)
            return False
        except (ValueError, ProcessLookupError, PermissionError):
            # PID file is stale or invalid — safe to proceed
            pass

    # Write our PID
    lock_file.write_text(str(os.getpid()))
    return True


def _release_single_instance_lock():
    """Remove the PID lock file."""
    from .config import CACHE_DIR

    lock_file = CACHE_DIR / "app.pid"
    lock_file.unlink(missing_ok=True)


def open_app():
    """Start the menu bar app with periodic wallpaper updates."""
    global _active_controller

    if not _acquire_single_instance_lock():
        print("Live Earth Wallpaper is already running.")
        return

    # Ensure PID lock is released even on unexpected exit (e.g. crash)
    atexit.register(_release_single_instance_lock)

    def _signal_handler(signum, _frame):
        logger.info("Received signal %d, shutting down...", signum)
        if _active_controller is not None:
            _active_controller.cleanup()
        NSApp().terminate_(None)

    signal.signal(signal.SIGTERM, _signal_handler)
    signal.signal(signal.SIGINT, _signal_handler)

    app = NSApplication.sharedApplication()
    # Accessory = no Dock icon, just menu bar
    app.setActivationPolicy_(1)  # NSApplicationActivationPolicyAccessory

    delegate = _AppDelegate.alloc().init()
    app.setDelegate_(delegate)

    _set_app_icon(app)

    config = load_config()
    _active_controller = MenuBarApp(config)

    app.run()


# Keep backward compatibility
open_preferences = open_app
