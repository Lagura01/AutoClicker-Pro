import platform
import random
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

try:
    from pynput import keyboard, mouse
    from pynput.keyboard import Key, KeyCode
    from pynput.mouse import Button
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False
    keyboard = None
    mouse = None
    Key = None
    KeyCode = None
    Button = None

# ---------------------------------------------------------------------------
# Theme & Design Tokens (Monochrome Dark & White Shades)
# ---------------------------------------------------------------------------
THEME = {
    "bg": "#0A0A0A",            # Deep obsidian black background
    "card": "#141414",          # Elevated dark charcoal card surface
    "card_border": "#2A2A2A",   # Subtle neutral gray card border
    "input_bg": "#050505",      # Recessed pitch-black input background
    "text": "#FFFFFF",          # Pure crisp white primary text
    "text_muted": "#9E9E9E",    # Soft neutral gray secondary text
    "text_dark": "#0A0A0A",     # Deep black text for white/light buttons
    "surface_btn": "#242424",   # Neutral dark gray button surface
    "surface_hover": "#383838", # Lighter gray hover shade
    "accent": "#FFFFFF",        # Pure white primary accent
    "accent_hover": "#E0E0E0",  # Light gray hover shade
    "success": "#FFFFFF",       # Pure white start/active highlight
    "success_hover": "#E5E5E5", # Light gray hover for start button
    "danger": "#2B2B2B",        # Charcoal stop state (contrasts with white Start)
    "danger_hover": "#3D3D3D",  # Lighter charcoal hover for stop button
    "warning": "#D4D4D4",       # Silver-white recording state
    "overlay_bg": "#0A0A0A",    # Floating HUD deep black background
}


# ---------------------------------------------------------------------------
# Key Normalization Utility
# ---------------------------------------------------------------------------
def normalize_key(key) -> str:
    """
    Converts a pynput Key or KeyCode object into a consistent, human-readable
    uppercase string identifier (e.g., 'F6', 'G', 'SPACE', 'INSERT').
    """
    try:
        if isinstance(key, Key):
            name = key.name.upper()
            # Normalize left/right modifiers if captured
            return name
        if isinstance(key, KeyCode):
            if key.char is not None and key.char.isprintable():
                return key.char.upper()
            if key.vk is not None:
                # Handle standard alphanumeric virtual keys on Windows/Linux
                if 65 <= key.vk <= 90 or 48 <= key.vk <= 57:
                    return chr(key.vk)
                return f"VK_{key.vk}"
    except Exception:
        pass
    return str(key).replace("'", "").upper()


# ---------------------------------------------------------------------------
# Floating Always-On-Top Overlay Window
# ---------------------------------------------------------------------------
class FloatingOverlay:
    """
    A compact, borderless, translucent HUD window that stays pinned on top of
    other applications. Users can drag it anywhere on the screen, monitor live
    clicking status, and toggle clicking directly from the HUD.
    """

    def __init__(self, app: "AutoClickerApp"):
        self.app = app
        self.window: tk.Toplevel | None = None
        self._drag_x = 0
        self._drag_y = 0
        self._last_meta_text = ""

        # Widget references updated live by the main app
        self.dot_canvas: tk.Canvas | None = None
        self.dot_id: int | None = None
        self.status_label: tk.Label | None = None
        self.meta_label: tk.Label | None = None
        self.toggle_btn: tk.Button | None = None

    @property
    def is_visible(self) -> bool:
        return self.window is not None and self.window.winfo_exists()

    def show(self):
        """Creates and displays the floating overlay above other applications."""
        if self.is_visible:
            self._enforce_topmost()
            return

        win = tk.Toplevel(self.app.root)
        self.window = win
        win.title("AutoClicker Overlay")
        win.configure(bg=THEME["card_border"])
        win.overrideredirect(True)  # Borderless floating HUD

        # Apply always-on-top and translucency safely across operating systems
        try:
            win.attributes("-topmost", True)
            win.attributes("-alpha", 0.92)
        except tk.TclError:
            pass

        self._last_meta_text = ""

        # Inner container (creates a crisp 1px border effect)
        container = tk.Frame(win, bg=THEME["overlay_bg"], padx=14, pady=12)
        container.pack(fill="both", expand=True, padx=1, pady=1)

        # Top Row: Status Dot + Status Text + Quick Toggle + Close
        top_row = tk.Frame(container, bg=THEME["overlay_bg"])
        top_row.pack(fill="x")

        self.dot_canvas = tk.Canvas(
            top_row, width=12, height=12, bg=THEME["overlay_bg"],
            highlightthickness=0, bd=0
        )
        self.dot_canvas.pack(side="left", padx=(0, 8))
        self.dot_id = self.dot_canvas.create_oval(1, 1, 11, 11, fill=THEME["text_muted"], outline="")

        self.status_label = tk.Label(
            top_row,
            text="IDLE",
            font=("Segoe UI", 10, "bold"),
            fg=THEME["text"],
            bg=THEME["overlay_bg"],
        )
        self.status_label.pack(side="left")

        # Close overlay button
        close_btn = tk.Button(
            top_row,
            text="×",
            command=self.app.toggle_overlay,
            font=("Segoe UI", 11, "bold"),
            fg=THEME["text_muted"],
            bg=THEME["overlay_bg"],
            activeforeground=THEME["text"],
            activebackground=THEME["overlay_bg"],
            bd=0,
            relief="flat",
            cursor="hand2",
            padx=4,
        )
        close_btn.pack(side="right")

        # Mini Start/Stop button on the HUD
        self.toggle_btn = tk.Button(
            top_row,
            text="Start",
            command=lambda: self.app.toggle_clicking(from_ui=True),
            font=("Segoe UI", 8, "bold"),
            fg=THEME["text_dark"],
            bg=THEME["success"],
            activeforeground=THEME["text_dark"],
            activebackground=THEME["success_hover"],
            bd=0,
            relief="flat",
            cursor="hand2",
            padx=8,
            pady=1,
        )
        self.toggle_btn.pack(side="right", padx=(0, 6))

        # Bottom Row: Live CPS, Hotkey badge, Click count
        self.meta_label = tk.Label(
            container,
            text="10.0 CPS  •  Key: [F6]  •  0 clicks",
            font=("Segoe UI", 9),
            fg=THEME["text_muted"],
            bg=THEME["overlay_bg"],
            anchor="w",
        )
        self.meta_label.pack(fill="x", pady=(8, 0))

        # Bind mouse dragging to non-button regions so user can move the HUD freely
        for widget in (win, container, top_row, self.dot_canvas, self.status_label, self.meta_label):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)

        # Immediately synchronize overlay visuals and fit window size cleanly
        self.update_display(initial_fit=True)
        self._schedule_topmost_keepalive()

    def _fit_size(self, initial_position: bool = False):
        """Sizes the HUD cleanly so CPS, hotkey, and click count never get clipped."""
        if not self.is_visible or self.window is None:
            return
        self.window.update_idletasks()
        hud_w = max(340, self.window.winfo_reqwidth() + 14)
        hud_h = max(88, self.window.winfo_reqheight() + 4)

        if initial_position:
            screen_w = self.window.winfo_screenwidth()
            x_pos = max(20, screen_w - hud_w - 28)
            y_pos = 28
            self.window.geometry(f"{hud_w}x{hud_h}+{x_pos}+{y_pos}")
        else:
            cur_w = self.window.winfo_width()
            cur_h = self.window.winfo_height()
            if hud_w > cur_w or hud_h > cur_h:
                x_pos = self.window.winfo_x()
                y_pos = self.window.winfo_y()
                self.window.geometry(f"{max(cur_w, hud_w)}x{max(cur_h, hud_h)}+{x_pos}+{y_pos}")

    def hide(self):
        """Closes and destroys the floating overlay window."""
        if self.is_visible and self.window is not None:
            self.window.destroy()
        self.window = None

    def _start_drag(self, event):
        self._drag_x = event.x_root - self.window.winfo_x()
        self._drag_y = event.y_root - self.window.winfo_y()

    def _on_drag(self, event):
        if not self.is_visible:
            return
        new_x = event.x_root - self._drag_x
        new_y = event.y_root - self._drag_y
        self.window.geometry(f"+{new_x}+{new_y}")

    def _enforce_topmost(self):
        if self.is_visible and self.window is not None:
            try:
                self.window.attributes("-topmost", True)
                self.window.lift()
            except tk.TclError:
                pass

    def _schedule_topmost_keepalive(self):
        """Periodically keeps the HUD lifted above newly focused windows."""
        if self.is_visible and self.window is not None:
            self._enforce_topmost()
            self.window.after(1500, self._schedule_topmost_keepalive)

    def update_display(self, initial_fit: bool = False):
        """Refreshes status color, CPS, hotkey, and click counter on the HUD."""
        if not self.is_visible:
            return

        running = self.app.is_running
        cps = self.app.get_effective_cps()
        hotkey = self.app.hotkey_name
        clicks = self.app.click_count

        if running:
            dot_color = THEME["text"]
            status_text = "RUNNING"
            status_fg = THEME["text"]
            btn_text = "Stop"
            btn_bg = THEME["danger"]
            btn_fg = THEME["text"]
            btn_active = THEME["danger_hover"]
        elif self.app.is_recording_hotkey:
            dot_color = THEME["warning"]
            status_text = "PRESS KEY..."
            status_fg = THEME["warning"]
            btn_text = "Start"
            btn_bg = THEME["card_border"]
            btn_fg = THEME["text_muted"]
            btn_active = THEME["card_border"]
        else:
            dot_color = THEME["text_muted"]
            status_text = "STANDBY"
            status_fg = THEME["text_muted"]
            btn_text = "Start"
            btn_bg = THEME["success"]
            btn_fg = THEME["text_dark"]
            btn_active = THEME["success_hover"]

        if self.dot_canvas and self.dot_id is not None:
            self.dot_canvas.itemconfig(self.dot_id, fill=dot_color)
        if self.status_label:
            self.status_label.config(text=status_text, fg=status_fg)
        if self.toggle_btn:
            self.toggle_btn.config(
                text=btn_text,
                fg=btn_fg,
                activeforeground=btn_fg,
                bg=btn_bg,
                activebackground=btn_active,
            )
        if self.meta_label:
            meta_text = f"{cps:.1f} CPS  •  Key: [{hotkey}]  •  {clicks:,} clicks"
            if meta_text != self._last_meta_text or initial_fit:
                self._last_meta_text = meta_text
                self.meta_label.config(text=meta_text)
                self._fit_size(initial_position=initial_fit)
        elif initial_fit:
            self._fit_size(initial_position=True)


# ---------------------------------------------------------------------------
# Main AutoClicker Application
# ---------------------------------------------------------------------------
class AutoClickerApp:
    """
    Core controller and main Tkinter UI for AutoClicker Pro.
    Manages the global pynput keyboard listener, high-precision mouse clicking
    worker thread, speed configuration, hotkey binding, and overlay HUD.
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("AutoClicker Pro")
        self.root.configure(bg=THEME["bg"])
        self.root.resizable(True, True)

        # Core state
        self.is_running = False
        self.is_recording_hotkey = False
        self.hotkey_name = "F6"
        self.click_count = 0
        self._syncing_speed = False

        # Thread synchronization primitives
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._mouse_controller = mouse.Controller()
        self._kb_listener: keyboard.Listener | None = None

        # Tkinter reactive variables
        self.cps_var = tk.StringVar(value="10.0")
        self.interval_ms_var = tk.StringVar(value="100.0")
        self.jitter_ms_var = tk.StringVar(value="0")
        self.button_var = tk.StringVar(value="Left")
        self.click_type_var = tk.StringVar(value="Single")
        self.pin_main_var = tk.BooleanVar(value=False)

        # Floating overlay instance
        self.overlay = FloatingOverlay(self)

        # Build interface & start global listener
        self._configure_styles()
        self._build_ui()
        self._start_global_key_listener()

        # Graceful shutdown hook
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Size window cleanly to natural content dimensions, center on screen,
        # and allow free resizing down to a safe minimum size
        self.root.update_idletasks()
        w = max(440, self._main_frame.winfo_reqwidth())
        h = self._main_frame.winfo_reqheight()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.minsize(400, 320)
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        # Periodic UI refresh loop for live click counter
        self._ui_tick()

    # -----------------------------------------------------------------------
    # Styling & Layout Construction
    # -----------------------------------------------------------------------
    def _configure_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "Dark.Horizontal.TScale",
            background=THEME["card"],
            troughcolor=THEME["input_bg"],
            sliderlength=16,
            borderwidth=0,
        )
        style.configure(
            "Dark.TCombobox",
            fieldbackground=THEME["input_bg"],
            background=THEME["surface_btn"],
            foreground=THEME["text"],
            arrowcolor=THEME["text"],
            borderwidth=0,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", THEME["input_bg"])],
            foreground=[("readonly", THEME["text"])],
            selectbackground=[("readonly", THEME["surface_hover"])],
            selectforeground=[("readonly", THEME["text"])],
        )
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=THEME["surface_btn"],
            troughcolor=THEME["bg"],
            bordercolor=THEME["bg"],
            arrowcolor=THEME["text_muted"],
            relief="flat",
        )
        style.map(
            "Dark.Vertical.TScrollbar",
            background=[("active", THEME["surface_hover"])],
        )

        # Style dropdown popup list in matching monochrome shades
        self.root.option_add("*TCombobox*Listbox.background", THEME["card"])
        self.root.option_add("*TCombobox*Listbox.foreground", THEME["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", THEME["accent"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", THEME["text_dark"])

    def _create_card(self, parent, title: str) -> tk.Frame:
        """Creates a consistent styled section card with a header label."""
        outer = tk.Frame(parent, bg=THEME["card_border"], padx=1, pady=1)
        outer.pack(fill="x", pady=(0, 12))

        inner = tk.Frame(outer, bg=THEME["card"], padx=14, pady=12)
        inner.pack(fill="both", expand=True)

        tk.Label(
            inner,
            text=title.upper(),
            font=("Segoe UI", 8, "bold"),
            fg=THEME["text_muted"],
            bg=THEME["card"],
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        return inner

    def _build_ui(self):
        # Responsive scrollable container so resizing wider or smaller stays clean
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        self._canvas = tk.Canvas(
            self.root, bg=THEME["bg"], highlightthickness=0, bd=0
        )
        self._vscroll = ttk.Scrollbar(
            self.root,
            orient="vertical",
            command=self._canvas.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self._canvas.configure(yscrollcommand=self._vscroll.set)
        self._canvas.grid(row=0, column=0, sticky="nsew")

        main = tk.Frame(self._canvas, bg=THEME["bg"], padx=18, pady=16)
        self._main_frame = main
        self._canvas_window = self._canvas.create_window((0, 0), window=main, anchor="nw")

        self._canvas.bind("<Configure>", self._on_canvas_configure)
        main.bind("<Configure>", self._update_scroll_state)
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)

        # --- Header Banner ---
        header = tk.Frame(main, bg=THEME["bg"])
        header.pack(fill="x", pady=(0, 14))

        title_col = tk.Frame(header, bg=THEME["bg"])
        title_col.pack(side="left")

        tk.Label(
            title_col,
            text="AutoClicker Pro",
            font=("Segoe UI", 16, "bold"),
            fg=THEME["text"],
            bg=THEME["bg"],
        ).pack(anchor="w")

        tk.Label(
            title_col,
            text="Precision desktop click automation",
            font=("Segoe UI", 9),
            fg=THEME["text_muted"],
            bg=THEME["bg"],
        ).pack(anchor="w")

        # Live Status Pill
        self.status_badge = tk.Label(
            header,
            text="● STANDBY",
            font=("Segoe UI", 9, "bold"),
            fg=THEME["text_muted"],
            bg=THEME["card"],
            padx=12,
            pady=5,
        )
        self.status_badge.pack(side="right", anchor="center")

        # --- Card 1: Click Speed Configuration ---
        speed_card = self._create_card(main, "Click Speed")

        # CPS & Interval side-by-side numeric inputs
        inputs_row = tk.Frame(speed_card, bg=THEME["card"])
        inputs_row.pack(fill="x", pady=(0, 10))

        # Left column: CPS
        cps_col = tk.Frame(inputs_row, bg=THEME["card"])
        cps_col.pack(side="left", fill="x", expand=True, padx=(0, 8))

        tk.Label(
            cps_col,
            text="Clicks / Second (CPS)",
            font=("Segoe UI", 9),
            fg=THEME["text"],
            bg=THEME["card"],
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        self.cps_entry = tk.Entry(
            cps_col,
            textvariable=self.cps_var,
            font=("Segoe UI", 11, "bold"),
            fg=THEME["text"],
            bg=THEME["input_bg"],
            insertbackground=THEME["text"],
            relief="flat",
            bd=6,
        )
        self.cps_entry.pack(fill="x")
        self.cps_entry.bind("<KeyRelease>", self._on_cps_typed)

        # Right column: Interval (ms)
        ms_col = tk.Frame(inputs_row, bg=THEME["card"])
        ms_col.pack(side="left", fill="x", expand=True, padx=(8, 0))

        tk.Label(
            ms_col,
            text="Interval (milliseconds)",
            font=("Segoe UI", 9),
            fg=THEME["text"],
            bg=THEME["card"],
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        self.ms_entry = tk.Entry(
            ms_col,
            textvariable=self.interval_ms_var,
            font=("Segoe UI", 11, "bold"),
            fg=THEME["text"],
            bg=THEME["input_bg"],
            insertbackground=THEME["text"],
            relief="flat",
            bd=6,
        )
        self.ms_entry.pack(fill="x")
        self.ms_entry.bind("<KeyRelease>", self._on_ms_typed)

        # CPS Slider (1 to 100 CPS)
        self.cps_slider = ttk.Scale(
            speed_card,
            from_=1.0,
            to=100.0,
            orient="horizontal",
            style="Dark.Horizontal.TScale",
            command=self._on_slider_moved,
        )
        self.cps_slider.set(10.0)
        self.cps_slider.pack(fill="x", pady=(2, 10))

        # Quick Preset Pills + Random Jitter
        preset_row = tk.Frame(speed_card, bg=THEME["card"])
        preset_row.pack(fill="x")

        tk.Label(
            preset_row,
            text="Presets:",
            font=("Segoe UI", 8),
            fg=THEME["text_muted"],
            bg=THEME["card"],
        ).pack(side="left", padx=(0, 6))

        for preset_cps in (1, 5, 10, 25, 50, 100):
            btn = tk.Button(
                preset_row,
                text=f"{preset_cps}",
                command=lambda v=preset_cps: self._apply_cps(float(v)),
                font=("Segoe UI", 8, "bold"),
                fg=THEME["text"],
                bg=THEME["input_bg"],
                activeforeground=THEME["text_dark"],
                activebackground=THEME["accent"],
                relief="flat",
                bd=0,
                padx=8,
                pady=3,
                cursor="hand2",
            )
            btn.pack(side="left", padx=2)

        # Jitter input on right side of preset row
        tk.Label(
            preset_row,
            text="±ms:",
            font=("Segoe UI", 8),
            fg=THEME["text_muted"],
            bg=THEME["card"],
        ).pack(side="right", padx=(8, 4))

        self.jitter_entry = tk.Entry(
            preset_row,
            textvariable=self.jitter_ms_var,
            width=5,
            font=("Segoe UI", 9),
            fg=THEME["text"],
            bg=THEME["input_bg"],
            insertbackground=THEME["text"],
            relief="flat",
            bd=3,
            justify="center",
        )
        self.jitter_entry.pack(side="right")

        # --- Card 2: Click Options ---
        opts_card = self._create_card(main, "Click Options")
        opts_row = tk.Frame(opts_card, bg=THEME["card"])
        opts_row.pack(fill="x")

        # Mouse button dropdown
        btn_col = tk.Frame(opts_row, bg=THEME["card"])
        btn_col.pack(side="left", fill="x", expand=True, padx=(0, 8))
        tk.Label(
            btn_col, text="Mouse Button", font=("Segoe UI", 9),
            fg=THEME["text"], bg=THEME["card"], anchor="w"
        ).pack(fill="x", pady=(0, 4))

        ttk.Combobox(
            btn_col,
            textvariable=self.button_var,
            values=["Left", "Right", "Middle"],
            state="readonly",
            style="Dark.TCombobox",
            font=("Segoe UI", 9),
        ).pack(fill="x")

        # Click type dropdown
        type_col = tk.Frame(opts_row, bg=THEME["card"])
        type_col.pack(side="left", fill="x", expand=True, padx=(8, 0))
        tk.Label(
            type_col, text="Click Type", font=("Segoe UI", 9),
            fg=THEME["text"], bg=THEME["card"], anchor="w"
        ).pack(fill="x", pady=(0, 4))

        ttk.Combobox(
            type_col,
            textvariable=self.click_type_var,
            values=["Single", "Double"],
            state="readonly",
            style="Dark.TCombobox",
            font=("Segoe UI", 9),
        ).pack(fill="x")

        # --- Card 3: Global Hotkey & Overlay ---
        ctrl_card = self._create_card(main, "Hotkey & On-Top Overlay")

        # Hotkey row
        hk_row = tk.Frame(ctrl_card, bg=THEME["card"])
        hk_row.pack(fill="x", pady=(0, 10))

        tk.Label(
            hk_row,
            text="Start / Stop Hotkey:",
            font=("Segoe UI", 9),
            fg=THEME["text"],
            bg=THEME["card"],
        ).pack(side="left")

        self.hotkey_badge = tk.Label(
            hk_row,
            text=f"  {self.hotkey_name}  ",
            font=("Consolas", 10, "bold"),
            fg=THEME["text"],
            bg=THEME["input_bg"],
            padx=8,
            pady=4,
        )
        self.hotkey_badge.pack(side="left", padx=(10, 0))

        self.record_hk_btn = tk.Button(
            hk_row,
            text="Change Key",
            command=self.start_hotkey_recording,
            font=("Segoe UI", 9, "bold"),
            fg=THEME["text"],
            bg=THEME["surface_btn"],
            activeforeground=THEME["text"],
            activebackground=THEME["surface_hover"],
            relief="flat",
            bd=0,
            padx=12,
            pady=5,
            cursor="hand2",
        )
        self.record_hk_btn.pack(side="right")

        # Overlay toggle row
        ov_row = tk.Frame(ctrl_card, bg=THEME["card"])
        ov_row.pack(fill="x")

        self.overlay_btn = tk.Button(
            ov_row,
            text="Enable Floating Overlay (Always on Top)",
            command=self.toggle_overlay,
            font=("Segoe UI", 9, "bold"),
            fg=THEME["text"],
            bg=THEME["surface_btn"],
            activeforeground=THEME["text"],
            activebackground=THEME["surface_hover"],
            relief="flat",
            bd=0,
            padx=12,
            pady=7,
            cursor="hand2",
        )
        self.overlay_btn.pack(fill="x", pady=(0, 8))

        # Checkbox to also pin the full main window on top
        pin_check = tk.Checkbutton(
            ov_row,
            text="Also keep this main window pinned on top of other apps",
            variable=self.pin_main_var,
            command=self._toggle_pin_main_window,
            font=("Segoe UI", 8),
            fg=THEME["text_muted"],
            bg=THEME["card"],
            activeforeground=THEME["text"],
            activebackground=THEME["card"],
            selectcolor=THEME["input_bg"],
            cursor="hand2",
            anchor="w",
        )
        pin_check.pack(fill="x")

        # --- Action Footer: Primary Start/Stop Button + Counter ---
        footer = tk.Frame(main, bg=THEME["bg"])
        footer.pack(fill="x", pady=(4, 0))

        self.start_stop_btn = tk.Button(
            footer,
            text=f"START AUTOCLICKER  ({self.hotkey_name})",
            command=lambda: self.toggle_clicking(from_ui=True),
            font=("Segoe UI", 11, "bold"),
            fg=THEME["text_dark"],
            bg=THEME["success"],
            activeforeground=THEME["text_dark"],
            activebackground=THEME["success_hover"],
            relief="flat",
            bd=0,
            pady=11,
            cursor="hand2",
        )
        self.start_stop_btn.pack(fill="x")

        stats_row = tk.Frame(footer, bg=THEME["bg"])
        stats_row.pack(fill="x", pady=(8, 0))

        self.counter_label = tk.Label(
            stats_row,
            text="Total Clicks: 0",
            font=("Segoe UI", 9),
            fg=THEME["text_muted"],
            bg=THEME["bg"],
        )
        self.counter_label.pack(side="left")

        reset_btn = tk.Button(
            stats_row,
            text="Reset Counter",
            command=self._reset_counter,
            font=("Segoe UI", 8),
            fg=THEME["text_muted"],
            bg=THEME["bg"],
            activeforeground=THEME["text"],
            activebackground=THEME["bg"],
            relief="flat",
            bd=0,
            cursor="hand2",
        )
        reset_btn.pack(side="right")

    def _on_canvas_configure(self, event):
        """Stretches inner UI to match resized window width and updates scroll state."""
        self._canvas.itemconfig(self._canvas_window, width=event.width)
        self._update_scroll_state()

    def _update_scroll_state(self, _event=None):
        """Shows vertical scrollbar only when window height is smaller than content."""
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        canvas_h = self._canvas.winfo_height()
        content_h = self._main_frame.winfo_reqheight()
        if content_h > canvas_h and canvas_h > 1:
            if not self._vscroll.winfo_ismapped():
                self._vscroll.grid(row=0, column=1, sticky="ns")
        else:
            if self._vscroll.winfo_ismapped():
                self._vscroll.grid_remove()
            self._canvas.yview_moveto(0.0)

    def _on_mousewheel(self, event):
        """Allows mouse-wheel scrolling when the window is resized smaller vertically."""
        if self._vscroll.winfo_ismapped():
            if platform.system() == "Darwin":
                delta = -1 * int(event.delta)
            else:
                delta = -1 * int(event.delta / 120)
            self._canvas.yview_scroll(delta, "units")

    # -----------------------------------------------------------------------
    # Speed & Validation Synchronization
    # -----------------------------------------------------------------------
    def _apply_cps(self, cps: float):
        """Sets CPS cleanly and synchronizes the slider and millisecond interval."""
        cps = max(0.01, min(1000.0, cps))
        self._syncing_speed = True
        try:
            self.cps_var.set(f"{cps:.2f}".rstrip("0").rstrip("."))
            ms = 1000.0 / cps
            self.interval_ms_var.set(f"{ms:.2f}".rstrip("0").rstrip("."))
            self.cps_slider.set(min(100.0, max(1.0, cps)))
        finally:
            self._syncing_speed = False
        self.overlay.update_display()

    def _on_slider_moved(self, value_str: str):
        if self._syncing_speed:
            return
        try:
            cps = round(float(value_str), 1)
            self._apply_cps(cps)
        except ValueError:
            pass

    def _on_cps_typed(self, _event=None):
        if self._syncing_speed:
            return
        try:
            cps = float(self.cps_var.get())
            if cps > 0:
                self._syncing_speed = True
                ms = 1000.0 / cps
                self.interval_ms_var.set(f"{ms:.2f}".rstrip("0").rstrip("."))
                self.cps_slider.set(min(100.0, max(1.0, cps)))
                self._syncing_speed = False
                self.overlay.update_display()
        except ValueError:
            pass

    def _on_ms_typed(self, _event=None):
        if self._syncing_speed:
            return
        try:
            ms = float(self.interval_ms_var.get())
            if ms > 0:
                self._syncing_speed = True
                cps = 1000.0 / ms
                self.cps_var.set(f"{cps:.2f}".rstrip("0").rstrip("."))
                self.cps_slider.set(min(100.0, max(1.0, cps)))
                self._syncing_speed = False
                self.overlay.update_display()
        except ValueError:
            pass

    def get_effective_interval_sec(self) -> float:
        """Returns a safe positive click interval in seconds."""
        try:
            ms = float(self.interval_ms_var.get())
            if ms > 0:
                return max(0.001, ms / 1000.0)
        except ValueError:
            pass
        return 0.1  # Fallback: 10 CPS

    def get_effective_cps(self) -> float:
        return 1.0 / self.get_effective_interval_sec()

    def get_jitter_sec(self) -> float:
        """Returns optional random timing jitter in seconds."""
        try:
            j = abs(float(self.jitter_ms_var.get()))
            return j / 1000.0
        except ValueError:
            return 0.0

    # -----------------------------------------------------------------------
    # Global Hotkey Management (pynput)
    # -----------------------------------------------------------------------
    def _start_global_key_listener(self):
        """Starts the background global keyboard listener."""
        try:
            self._kb_listener = keyboard.Listener(on_press=self._on_global_key_press)
            self._kb_listener.daemon = True
            self._kb_listener.start()
        except Exception as exc:
            print(f"[AutoClicker] Could not start keyboard listener: {exc}", file=sys.stderr)

    def start_hotkey_recording(self):
        """Enters hotkey capture mode; the next pressed key becomes the new hotkey."""
        if self.is_running:
            self.stop_clicking()

        self.is_recording_hotkey = True
        self.record_hk_btn.config(
            text="Press any key...",
            bg=THEME["warning"],
            fg=THEME["text_dark"],
            activebackground=THEME["accent_hover"],
            activeforeground=THEME["text_dark"],
        )
        self.hotkey_badge.config(text="  [ ... ]  ", fg=THEME["warning"])
        self.overlay.update_display()

    def _finish_hotkey_recording(self, new_key_name: str | None):
        """Completes hotkey capture on the Tkinter main thread."""
        self.is_recording_hotkey = False
        if new_key_name:
            self.hotkey_name = new_key_name

        self.record_hk_btn.config(
            text="Change Key",
            bg=THEME["surface_btn"],
            fg=THEME["text"],
            activebackground=THEME["surface_hover"],
            activeforeground=THEME["text"],
        )
        self.hotkey_badge.config(text=f"  {self.hotkey_name}  ", fg=THEME["text"])
        self._refresh_status_widgets()
        self.overlay.update_display()

    def _on_global_key_press(self, key):
        """
        Callback executed in pynput's background thread whenever any key is
        pressed anywhere on the system.
        """
        key_name = normalize_key(key)

        # Case 1: Recording a new custom hotkey
        if self.is_recording_hotkey:
            if key_name == "ESC":
                # Pressing Escape cancels hotkey recording
                self.root.after(0, lambda: self._finish_hotkey_recording(None))
            else:
                self.root.after(0, lambda k=key_name: self._finish_hotkey_recording(k))
            return

        # Case 2: Toggle clicking when the configured hotkey is pressed
        if key_name == self.hotkey_name:
            self.root.after(0, lambda: self.toggle_clicking(from_ui=False))

    # -----------------------------------------------------------------------
    # Overlay & Window Pin Controls
    # -----------------------------------------------------------------------
    def toggle_overlay(self):
        """Shows or hides the always-on-top floating HUD overlay."""
        if self.overlay.is_visible:
            self.overlay.hide()
            self.overlay_btn.config(
                text="Enable Floating Overlay (Always on Top)",
                bg=THEME["surface_btn"],
                fg=THEME["text"],
                activebackground=THEME["surface_hover"],
                activeforeground=THEME["text"],
            )
        else:
            self.overlay.show()
            self.overlay_btn.config(
                text="Disable Floating Overlay (Active)",
                bg=THEME["accent"],
                fg=THEME["text_dark"],
                activebackground=THEME["accent_hover"],
                activeforeground=THEME["text_dark"],
            )

    def _toggle_pin_main_window(self):
        """Pins or unpins the main control window above other applications."""
        try:
            self.root.attributes("-topmost", bool(self.pin_main_var.get()))
        except tk.TclError:
            pass

    # -----------------------------------------------------------------------
    # High-Precision Auto-Clicking Engine
    # -----------------------------------------------------------------------
    def toggle_clicking(self, from_ui: bool = False):
        if self.is_recording_hotkey:
            return
        if self.is_running:
            self.stop_clicking()
        else:
            self.start_clicking(initial_delay=0.35 if from_ui else 0.0)

    def start_clicking(self, initial_delay: float = 0.0):
        """Starts the background clicking worker thread."""
        if self.is_running:
            return

        self.is_running = True
        self._stop_event.clear()
        self._refresh_status_widgets()
        self.overlay.update_display()

        self._worker_thread = threading.Thread(
            target=self._click_loop,
            args=(initial_delay,),
            daemon=True,
        )
        self._worker_thread.start()

    def stop_clicking(self):
        """Signals the background clicking thread to halt immediately."""
        if not self.is_running:
            return

        self.is_running = False
        self._stop_event.set()
        self._refresh_status_widgets()
        self.overlay.update_display()

    def _get_mouse_button(self) -> Button:
        mapping = {
            "Left": Button.left,
            "Right": Button.right,
            "Middle": Button.middle,
        }
        return mapping.get(self.button_var.get(), Button.left)

    def _click_loop(self, initial_delay: float):
        """
        Drift-compensated clicking loop running on a dedicated worker thread.
        Uses Event.wait() so stopping is instantaneous even at slow intervals.
        """
        # Brief grace delay when started from a UI button so the user doesn't
        # immediately click the Stop button under their cursor.
        if initial_delay > 0:
            if self._stop_event.wait(initial_delay):
                return

        next_tick = time.perf_counter()

        while not self._stop_event.is_set():
            try:
                btn = self._get_mouse_button()
                clicks_per_action = 2 if self.click_type_var.get() == "Double" else 1
                self._mouse_controller.click(btn, clicks_per_action)
                self.click_count += clicks_per_action
            except Exception as exc:
                print(f"[AutoClicker] Click error: {exc}", file=sys.stderr)

            interval = self.get_effective_interval_sec()
            jitter = self.get_jitter_sec()
            if jitter > 0:
                interval = max(0.001, interval + random.uniform(-jitter, jitter))

            next_tick += interval
            now = time.perf_counter()
            sleep_time = next_tick - now

            # Re-sync clock if the system lagged behind schedule
            if sleep_time < -interval:
                next_tick = now
                sleep_time = 0.0

            if sleep_time > 0:
                if self._stop_event.wait(sleep_time):
                    break

    # -----------------------------------------------------------------------
    # UI Synchronization & Cleanup
    # -----------------------------------------------------------------------
    def _refresh_status_widgets(self):
        if self.is_running:
            self.status_badge.config(
                text="● RUNNING",
                fg=THEME["text_dark"],
                bg=THEME["text"],
            )
            self.start_stop_btn.config(
                text=f"STOP AUTOCLICKER  ({self.hotkey_name})",
                fg=THEME["text"],
                activeforeground=THEME["text"],
                bg=THEME["danger"],
                activebackground=THEME["danger_hover"],
            )
        else:
            self.status_badge.config(
                text="● STANDBY",
                fg=THEME["text_muted"],
                bg=THEME["card"],
            )
            self.start_stop_btn.config(
                text=f"START AUTOCLICKER  ({self.hotkey_name})",
                fg=THEME["text_dark"],
                activeforeground=THEME["text_dark"],
                bg=THEME["success"],
                activebackground=THEME["success_hover"],
            )

    def _reset_counter(self):
        self.click_count = 0
        self.counter_label.config(text="Total Clicks: 0")
        self.overlay.update_display()

    def _ui_tick(self):
        """Lightweight 120ms UI heartbeat to refresh counters without thread races."""
        self.counter_label.config(text=f"Total Clicks: {self.click_count:,}")
        if self.overlay.is_visible:
            self.overlay.update_display()
        self.root.after(120, self._ui_tick)

    def _on_close(self):
        """Ensures worker threads, overlay, and global hooks shut down cleanly."""
        self.stop_clicking()
        if self.overlay.is_visible:
            self.overlay.hide()
        if self._kb_listener is not None:
            try:
                self._kb_listener.stop()
            except Exception:
                pass
        self.root.destroy()


# ---------------------------------------------------------------------------
# Fallback Error Window if pynput is Not Installed
# ---------------------------------------------------------------------------
def show_missing_dependency_window():
    """Displays a helpful GUI message if pynput is not installed yet."""
    root = tk.Tk()
    root.title("AutoClicker Pro — Setup Required")
    root.configure(bg=THEME["bg"])
    root.resizable(False, False)

    frame = tk.Frame(root, bg=THEME["bg"], padx=24, pady=20)
    frame.pack()

    tk.Label(
        frame,
        text="Missing Required Package: pynput",
        font=("Segoe UI", 13, "bold"),
        fg=THEME["text"],
        bg=THEME["bg"],
    ).pack(anchor="w", pady=(0, 8))

    tk.Label(
        frame,
        text=(
            "AutoClicker Pro uses 'pynput' to send system-wide mouse clicks\n"
            "and listen for your custom start/stop hotkey globally.\n\n"
            "Install it in your terminal with:"
        ),
        font=("Segoe UI", 10),
        fg=THEME["text_muted"],
        bg=THEME["bg"],
        justify="left",
    ).pack(anchor="w", pady=(0, 10))

    cmd_box = tk.Entry(
        frame,
        font=("Consolas", 11, "bold"),
        fg=THEME["text"],
        bg=THEME["input_bg"],
        relief="flat",
        bd=8,
        width=28,
        justify="center",
    )
    cmd_box.insert(0, "pip install pynput")
    cmd_box.config(state="readonly")
    cmd_box.pack(fill="x", pady=(0, 14))

    tk.Button(
        frame,
        text="Close",
        command=root.destroy,
        font=("Segoe UI", 10, "bold"),
        fg=THEME["text_dark"],
        bg=THEME["accent"],
        activeforeground=THEME["text_dark"],
        activebackground=THEME["accent_hover"],
        relief="flat",
        padx=18,
        pady=6,
        cursor="hand2",
    ).pack(anchor="e")

    root.mainloop()


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------
def main():
    if not PYNPUT_AVAILABLE:
        show_missing_dependency_window()
        sys.exit(1)

    # Enable crisp DPI scaling on Windows if available
    if platform.system() == "Windows":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    root = tk.Tk()
    AutoClickerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()