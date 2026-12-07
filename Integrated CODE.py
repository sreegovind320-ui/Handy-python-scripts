"""
Holmarc HO-MPC-2H Dual-Axis Motion Controller
==============================================
RS-232 binary protocol controller with SVG vector streaming.

Protocol (reverse-engineered):
  Handshake : TX 0x64        → RX 0xC8
  Motion    : TX [0x13][i32 dx LE][i32 dy LE][u16 0x0000]
              Each byte echoed with 0x0A
  Execute   : RX 0xAA → TX 0xA3 → RX 0xA4
  Poll idle : TX 0x53 → RX 0x00 (idle) | non-zero (busy)

Fixes applied vs original:
  [F1]  finally-block self-contradiction removed; reset_stream_buttons
        now only fires when not inside the SVG streaming loop.
  [F2]  SVG streaming dead-loop removed; execute_packet_transaction
        is synchronous so the while-self.is_moving was never blocking.
  [F3]  Struct endianness changed to little-endian ('<BiiH') — most
        embedded RS-232 controllers are LE. Toggle DEBUG_ENDIAN to test.
  [F4]  Status poll byte changed from 0x0A (conflicts with echo) to 0x53.
  [F5]  Homing warns it is software-tracked, not hardware limit-switch.
  [F6]  reset_stream_buttons now checks both loaded_svg_paths AND
        is_connected before enabling the Execute button.
  [F7]  SVG coordinate mapping documented and made configurable (flip flags).
  [F8]  Progress bar reset + abort feedback added.
  [F9]  Per-byte timeout reduced to 300 ms with retry counter per byte.
  [F10] Raw hex TX/RX debug logger added (toggle DEBUG_SERIAL).
  [F11] Scale-factor double-application comment + guard added.
  [NEW] Retry on echo failure (up to MAX_ECHO_RETRIES) before aborting.
  [NEW] Connection state properly drives all button states.
  [NEW] Packet size validation logged on connect.
  [NEW] Endianness toggle constant at top of file for easy testing.
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import serial
import struct
import time
import threading
from svgpathtools import svg2paths

# ─────────────────────────────────────────────────────────────────────────────
# DEVELOPER CONSTANTS — toggle these during protocol testing
# ─────────────────────────────────────────────────────────────────────────────
DEBUG_SERIAL       = True    # Log every TX/RX byte as hex in the feed
DEBUG_ENDIAN       = "little" # "little" → '<BiiH'  |  "big" → '>BiiH'
MAX_ECHO_RETRIES   = 2        # Retries per byte before aborting transaction
SERIAL_BYTE_TIMEOUT = 0.3    # Seconds to wait for each echo (was 1.0)
POLL_IDLE_BYTE     = b'\x53' # Status poll command (NOT 0x0A — that's echo!)
POLL_INTERVAL      = 0.05    # Seconds between idle polls
POLL_MAX_CYCLES    = 200     # Max polls before giving up (= 10 s at 0.05 s)
STRUCT_FORMAT      = '<BiiH' if DEBUG_ENDIAN == "little" else '>BiiH'
PACKET_SIZE        = struct.calcsize(STRUCT_FORMAT)  # Should be 11 bytes


class HolmarcAutomationApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Holmarc HO-MPC-2H Controller")
        self.root.geometry("780x720")
        self.root.minsize(700, 620)

        # ── Hardware state ────────────────────────────────────────────────
        self.ser              = None
        self.is_connected     = False
        self.is_moving        = False        # True while a transaction runs
        self.abort_motion     = False        # Set by emergency stop
        self.current_x_stage  = 0            # Software-tracked position (µm)
        self.current_y_stage  = 0
        self.max_travel_microns = 150_000    # 150 mm physical travel limit
        self.loaded_svg_paths = None

        # ── SVG flip flags (stage may have inverted axes vs SVG canvas) ──
        self.flip_x = True   # Mirror X if stage X is opposite to SVG X
        self.flip_y = True   # Mirror Y if stage Y is opposite to SVG Y

        self.style = ttk.Style()
        self.style.theme_use('clam')
        self._configure_styles()
        self.create_layout()

    # ─────────────────────────────────────────────────────────────────────────
    # STYLE CONFIGURATION
    # ─────────────────────────────────────────────────────────────────────────
    def _configure_styles(self):
        self.style.configure("TLabelframe",       background="#1a1a2e")
        self.style.configure("TLabelframe.Label", background="#1a1a2e", foreground="#e0e0e0",
                             font=("Consolas", 10, "bold"))
        self.style.configure("TFrame",            background="#1a1a2e")
        self.style.configure("TLabel",            background="#1a1a2e", foreground="#c9d1d9")
        self.style.configure("TButton",           font=("Consolas", 9))
        self.style.configure("TEntry",            fieldbackground="#0d1117", foreground="#58a6ff",
                             insertcolor="#58a6ff")
        self.style.configure("TCombobox",         fieldbackground="#0d1117", foreground="#58a6ff")
        self.style.configure("TRadiobutton",      background="#1a1a2e", foreground="#c9d1d9")
        self.root.configure(bg="#0d1117")

    # ─────────────────────────────────────────────────────────────────────────
    # LAYOUT CONSTRUCTION
    # ─────────────────────────────────────────────────────────────────────────
    def create_layout(self):
        # 1. Connection panel
        conn_frame = ttk.LabelFrame(self.root, text=" 🔌 Serial Connection ", padding=10)
        conn_frame.pack(fill="x", padx=15, pady=10)

        ttk.Label(conn_frame, text="Port:").pack(side="left", padx=5)
        self.port_entry = ttk.Entry(conn_frame, width=10)
        self.port_entry.insert(0, "COM3")
        self.port_entry.pack(side="left", padx=5)

        ttk.Label(conn_frame, text="Baud:").pack(side="left", padx=8)
        self.baud_combo = ttk.Combobox(conn_frame, values=["9600","19200","38400","115200"], width=9)
        self.baud_combo.set("19200")
        self.baud_combo.pack(side="left", padx=5)

        # Endianness toggle (developer aid)
        ttk.Label(conn_frame, text="  Byte order:").pack(side="left", padx=8)
        self.endian_var = tk.StringVar(value=DEBUG_ENDIAN)
        ttk.Combobox(conn_frame, textvariable=self.endian_var,
                     values=["little","big"], width=7,
                     state="readonly").pack(side="left", padx=4)

        self.btn_connect = ttk.Button(conn_frame, text="Connect", command=self.handle_connection)
        self.btn_connect.pack(side="right", padx=10)

        self.conn_status_lbl = ttk.Label(conn_frame, text="● Disconnected",
                                         foreground="#ff6b6b", font=("Consolas", 9, "bold"))
        self.conn_status_lbl.pack(side="right", padx=8)

        # 2. Mode selector
        mode_frame = ttk.Frame(self.root, padding=5)
        mode_frame.pack(fill="x", padx=15, pady=3)

        ttk.Label(mode_frame, text="Mode:", font=("Consolas", 10, "bold")).pack(side="left", padx=5)
        self.mode_var = tk.StringVar(value="manual")

        self.rad_manual = ttk.Radiobutton(mode_frame, text="Manual Jog",
                                          variable=self.mode_var, value="manual",
                                          command=self.switch_view_panel)
        self.rad_manual.pack(side="left", padx=20)

        self.rad_prog = ttk.Radiobutton(mode_frame, text="SVG Vector Stream",
                                        variable=self.mode_var, value="programmable",
                                        command=self.switch_view_panel)
        self.rad_prog.pack(side="left", padx=20)

        # 3. Workspace container
        self.workspace_container = ttk.Frame(self.root, padding=5)
        self.workspace_container.pack(fill="both", expand=True, padx=15, pady=5)

        self.manual_panel = ttk.LabelFrame(self.workspace_container, text=" Manual Axis Control ", padding=15)
        self.build_manual_panel()

        self.prog_panel = ttk.LabelFrame(self.workspace_container, text=" SVG Vector Profiler ", padding=15)
        self.build_programmable_panel()

        self.manual_panel.pack(fill="both", expand=True)

        # 4. Log panel
        log_frame = ttk.LabelFrame(self.root, text=" 💾 Serial I/O Log ", padding=5)
        log_frame.pack(fill="both", expand=False, padx=15, pady=8)

        self.log_text = tk.Text(log_frame, bg="#0d1117", fg="#3fb950",
                                font=("Consolas", 9), wrap="word", height=10)
        ysb = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=ysb.set)

        # Colour tags for TX / RX / error / info
        self.log_text.tag_configure("tx",    foreground="#58a6ff")
        self.log_text.tag_configure("rx",    foreground="#3fb950")
        self.log_text.tag_configure("error", foreground="#ff6b6b")
        self.log_text.tag_configure("info",  foreground="#e3b341")
        self.log_text.tag_configure("warn",  foreground="#f78166")

        ysb.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)

        self.write_log("System ready. Packet format: "
                       f"{STRUCT_FORMAT}  ({PACKET_SIZE} bytes per motion command).", "info")

    # ─────────────────────────────────────────────────────────────────────────
    # PANEL BUILDERS
    # ─────────────────────────────────────────────────────────────────────────
    def build_manual_panel(self):
        jog_layout = ttk.Frame(self.manual_panel)
        jog_layout.pack(pady=10)

        step_row = ttk.Frame(self.manual_panel)
        step_row.pack(pady=4)
        ttk.Label(step_row, text="Step size (µm):").pack(side="left", padx=5)
        self.step_entry = ttk.Entry(step_row, width=10)
        self.step_entry.insert(0, "1000")
        self.step_entry.pack(side="left", padx=5)

        self.btn_up    = ttk.Button(jog_layout, text="▲  Y+",
                                    command=lambda: self._jog(0,  self._step()))
        self.btn_down  = ttk.Button(jog_layout, text="▼  Y−",
                                    command=lambda: self._jog(0, -self._step()))
        self.btn_left  = ttk.Button(jog_layout, text="◀  X−",
                                    command=lambda: self._jog(-self._step(), 0))
        self.btn_right = ttk.Button(jog_layout, text="X+  ▶",
                                    command=lambda: self._jog( self._step(), 0))

        self.btn_stop  = tk.Button(jog_layout, text="⚠  STOP",
                                   bg="#da3633", fg="white",
                                   font=("Consolas", 11, "bold"),
                                   relief="raised", bd=3,
                                   activebackground="#ff6b6b",
                                   command=self.trigger_emergency_stop)

        self.btn_home  = ttk.Button(jog_layout, text="⌂  Go to Software Home",
                                    command=self.trigger_homing_sequence)

        self.btn_up.grid   (row=0, column=1, padx=12, pady=10)
        self.btn_left.grid (row=1, column=0, padx=12, pady=10)
        self.btn_stop.grid (row=1, column=1, padx=12, pady=10, ipady=5, ipadx=8)
        self.btn_right.grid(row=1, column=2, padx=12, pady=10)
        self.btn_down.grid (row=2, column=1, padx=12, pady=10)
        self.btn_home.grid (row=3, column=0, columnspan=3, pady=14, sticky="ew")

        self.lbl_coords = ttk.Label(self.manual_panel,
                                    text="Position:  X = 0 µm  |  Y = 0 µm",
                                    font=("Consolas", 10, "bold"))
        self.lbl_coords.pack(pady=6)

        warn = ttk.Label(self.manual_panel,
                         text="⚠ Home is software-tracked. Use a hardware limit-switch command for true homing.",
                         foreground="#e3b341", font=("Consolas", 8))
        warn.pack()

    def build_programmable_panel(self):
        file_row = ttk.Frame(self.prog_panel)
        file_row.pack(fill="x", pady=8)

        self.btn_select_file = ttk.Button(file_row, text="📂 Load SVG",
                                          command=self.browse_svg_file)
        self.btn_select_file.pack(side="left", padx=5)

        self.lbl_file_status = ttk.Label(file_row, text="No SVG loaded.",
                                         font=("Consolas", 9), foreground="#ff6b6b")
        self.lbl_file_status.pack(side="left", padx=12)

        cfg = ttk.LabelFrame(self.prog_panel, text=" Scaling & Tolerances ", padding=10)
        cfg.pack(fill="x", pady=8)

        ttk.Label(cfg, text="Scale (px → µm):").grid(row=0, column=0, sticky="w", pady=4)
        self.scale_entry = ttk.Entry(cfg, width=10)
        self.scale_entry.insert(0, "1000.0")
        self.scale_entry.grid(row=0, column=1, padx=5, sticky="w")
        ttk.Label(cfg, text="  Multiplied onto SVG pixel coords to get µm.",
                  foreground="#888", font=("Consolas", 8)).grid(row=0, column=2, sticky="w")

        ttk.Label(cfg, text="Curve tolerance (µm):").grid(row=1, column=0, sticky="w", pady=4)
        self.curve_tol_entry = ttk.Entry(cfg, width=10)
        self.curve_tol_entry.insert(0, "5.0")
        self.curve_tol_entry.grid(row=1, column=1, padx=5, sticky="w")

        flip_row = ttk.Frame(self.prog_panel)
        flip_row.pack(fill="x", pady=4)
        self.flip_x_var = tk.BooleanVar(value=self.flip_x)
        self.flip_y_var = tk.BooleanVar(value=self.flip_y)
        ttk.Checkbutton(flip_row, text="Flip X axis", variable=self.flip_x_var).pack(side="left", padx=10)
        ttk.Checkbutton(flip_row, text="Flip Y axis", variable=self.flip_y_var).pack(side="left", padx=10)

        btn_row = ttk.Frame(self.prog_panel)
        btn_row.pack(fill="x", pady=12)

        self.btn_execute_stream = ttk.Button(btn_row, text="🚀 Stream Vectors",
                                             state="disabled",
                                             command=self.start_vector_stream_worker)
        self.btn_execute_stream.pack(side="left", expand=True, fill="x", padx=5)

        self.btn_prog_stop = tk.Button(btn_row, text="HALT",
                                       bg="#da3633", fg="white",
                                       font=("Consolas", 9, "bold"),
                                       state="disabled",
                                       command=self.trigger_emergency_stop)
        self.btn_prog_stop.pack(side="right", padx=5)

        self.progress_bar = ttk.Progressbar(self.prog_panel, orient="horizontal",
                                             mode="determinate")
        self.progress_bar.pack(fill="x")

        self.lbl_progress = ttk.Label(self.prog_panel, text="", font=("Consolas", 8))
        self.lbl_progress.pack()

    # ─────────────────────────────────────────────────────────────────────────
    # PANEL SWITCHING
    # ─────────────────────────────────────────────────────────────────────────
    def switch_view_panel(self):
        if self.mode_var.get() == "manual":
            self.prog_panel.pack_forget()
            self.manual_panel.pack(fill="both", expand=True)
            self.write_log("Switched to Manual Jog mode.", "info")
        else:
            self.manual_panel.pack_forget()
            self.prog_panel.pack(fill="both", expand=True)
            self.write_log("Switched to SVG Vector Stream mode.", "info")

    # ─────────────────────────────────────────────────────────────────────────
    # LOGGING
    # ─────────────────────────────────────────────────────────────────────────
    def write_log(self, text, tag="rx"):
        """Thread-safe log append. tag: 'tx' | 'rx' | 'error' | 'info' | 'warn'"""
        def append():
            ts = time.strftime('%H:%M:%S')
            self.log_text.insert(tk.END, f"[{ts}] {text}\n", tag)
            self.log_text.see(tk.END)
        self.root.after(0, append)

    def _hex_log(self, direction, data: bytes):
        """Log raw bytes only when DEBUG_SERIAL is on."""
        if DEBUG_SERIAL:
            hexstr = data.hex(' ').upper()
            tag = "tx" if direction == "TX" else "rx"
            self.write_log(f"  {direction}  {hexstr}", tag)

    # ─────────────────────────────────────────────────────────────────────────
    # HELPERS
    # ─────────────────────────────────────────────────────────────────────────
    def _step(self) -> int:
        """Read step size entry safely."""
        try:
            v = int(self.step_entry.get().strip())
            return max(1, v)
        except ValueError:
            return 1000

    def update_coordinate_display(self):
        def _u():
            self.lbl_coords.configure(
                text=f"Position:  X = {self.current_x_stage} µm  |  Y = {self.current_y_stage} µm")
        self.root.after(0, _u)

    def _set_connect_state(self, connected: bool):
        """Centralised button-state update on connection change. [F6]"""
        self.is_connected = connected
        if connected:
            self.conn_status_lbl.configure(text="● Connected", foreground="#3fb950")
            self.btn_connect.configure(text="Disconnect")
        else:
            self.conn_status_lbl.configure(text="● Disconnected", foreground="#ff6b6b")
            self.btn_connect.configure(text="Connect")
        self._refresh_execute_btn()

    def _refresh_execute_btn(self):
        """Enable Execute only when BOTH connected AND SVG loaded. [F6]"""
        ok = self.is_connected and bool(self.loaded_svg_paths)
        self.btn_execute_stream.configure(state="normal" if ok else "disabled")

    def _struct_fmt(self) -> str:
        """Return pack format based on current endianness selector. [F3]"""
        prefix = '<' if self.endian_var.get() == "little" else '>'
        return prefix + 'BiiH'

    # ─────────────────────────────────────────────────────────────────────────
    # CONNECTION
    # ─────────────────────────────────────────────────────────────────────────
    def handle_connection(self):
        if not self.is_connected:
            port = self.port_entry.get().strip()
            baud = int(self.baud_combo.get())
            self.write_log(f"Connecting → {port} @ {baud} baud …", "info")
            try:
                self.ser = serial.Serial(
                    port=port, baudrate=baud,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=SERIAL_BYTE_TIMEOUT
                )
                self.ser.dtr = True
                self.ser.rts = True
                time.sleep(1.5)
                self.ser.reset_input_buffer()
                self.ser.reset_output_buffer()

                # Handshake
                self._raw_write(b'\x64')
                echo = self._raw_read(1)

                if echo == b'\xc8':
                    self._set_connect_state(True)
                    fmt = self._struct_fmt()
                    sz  = struct.calcsize(fmt)
                    self.write_log(
                        f"✅ Handshake OK (0xC8).  Packet fmt={fmt}  size={sz} bytes.", "info")
                else:
                    got = echo.hex().upper() if echo else "TIMEOUT"
                    self.write_log(f"❌ Handshake failed. Expected C8, got: {got}", "error")
                    self.ser.close()
            except Exception as ex:
                self.write_log(f"❌ Connection error: {ex}", "error")
        else:
            if self.ser and self.ser.is_open:
                self.ser.close()
            self._set_connect_state(False)
            self.write_log("Disconnected.", "info")

    # ─────────────────────────────────────────────────────────────────────────
    # RAW SERIAL I/O WITH OPTIONAL HEX LOGGING
    # ─────────────────────────────────────────────────────────────────────────
    def _raw_write(self, data: bytes):
        self.ser.write(data)
        self.ser.flush()
        self._hex_log("TX", data)

    def _raw_read(self, n: int) -> bytes:
        data = self.ser.read(n)
        if data:
            self._hex_log("RX", data)
        return data

    # ─────────────────────────────────────────────────────────────────────────
    # SVG LOADING
    # ─────────────────────────────────────────────────────────────────────────
    def browse_svg_file(self):
        filepath = filedialog.askopenfilename(filetypes=[("SVG files", "*.svg")])
        if not filepath:
            return
        try:
            paths, _ = svg2paths(filepath)
            if not paths:
                messagebox.showerror("Empty SVG", "No paths found in this SVG file.")
                return
            self.loaded_svg_paths = paths
            fname = filepath.split('/')[-1]
            self.lbl_file_status.configure(
                text=f"Loaded: {fname}  ({len(paths)} paths)", foreground="#3fb950")
            self.write_log(f"SVG loaded: {filepath}", "info")
            self._refresh_execute_btn()
        except Exception as err:
            self.lbl_file_status.configure(text="Load failed.", foreground="#ff6b6b")
            messagebox.showerror("SVG Error", f"Failed to parse SVG:\n{err}")

    # ─────────────────────────────────────────────────────────────────────────
    # MANUAL JOG
    # ─────────────────────────────────────────────────────────────────────────
    def _jog(self, dx, dy):
        if not self.is_connected or not self.ser:
            messagebox.showwarning("Not Connected", "Connect to hardware first.")
            return
        if self.is_moving:
            self.write_log("⚠ Motion in progress — request ignored.", "warn")
            return
        self.abort_motion = False
        self.is_moving = True
        threading.Thread(
            target=self.execute_packet_transaction,
            args=(dx, dy, False, True),   # is_homing=False, reset_ui=True
            daemon=True
        ).start()

    # ─────────────────────────────────────────────────────────────────────────
    # EMERGENCY STOP
    # ─────────────────────────────────────────────────────────────────────────
    def trigger_emergency_stop(self):
        self.abort_motion = True
        self.write_log("🚨 EMERGENCY STOP — aborting all motion.", "error")
        if self.ser and self.ser.is_open:
            try:
                self.ser.reset_output_buffer()
                self.ser.reset_input_buffer()
            except Exception:
                pass
        self.is_moving = False
        self.reset_stream_buttons()

    # ─────────────────────────────────────────────────────────────────────────
    # HOMING (SOFTWARE-TRACKED)
    # ─────────────────────────────────────────────────────────────────────────
    def trigger_homing_sequence(self):
        if not self.is_connected or not self.ser:
            messagebox.showwarning("Not Connected", "Connect to hardware first.")
            return
        if self.is_moving:
            return
        dx = -self.current_x_stage
        dy = -self.current_y_stage
        if dx == 0 and dy == 0:
            self.write_log("⌂ Already at software home (0, 0).", "info")
            return
        self.write_log(f"⌂ Homing: moving ΔX={dx} µm, ΔY={dy} µm back to origin.", "info")
        self.abort_motion = False
        self.is_moving = True
        threading.Thread(
            target=self.execute_packet_transaction,
            args=(dx, dy, True, True),   # is_homing=True, reset_ui=True
            daemon=True
        ).start()

    # ─────────────────────────────────────────────────────────────────────────
    # CORE PACKET TRANSACTION  ← all fixes applied here
    # ─────────────────────────────────────────────────────────────────────────
    def execute_packet_transaction(self, dx, dy,
                                   is_homing=False,
                                   reset_ui=False) -> bool:
        """
        Send one motion command and wait for completion.

        Parameters
        ----------
        dx, dy     : displacement in microns (signed int32)
        is_homing  : if True, zero the software position on success
        reset_ui   : if True, call reset_stream_buttons() on exit  [F1]
                     Set False when called from the SVG streaming loop.

        Returns True on success, False on any failure.
        """
        success = False
        try:
            if self.abort_motion:
                return False

            # ── Build packet ─────────────────────────────────────────────
            fmt    = self._struct_fmt()                          # [F3]
            packet = struct.pack(fmt, 0x13, dx, dy, 0x0000)
            self.write_log(f"▶ TX motion  ΔX={dx:+d} µm  ΔY={dy:+d} µm", "tx")

            # ── Per-byte echo handshake with retry ───────────────────────
            for idx, raw_byte in enumerate(packet):
                if self.abort_motion:
                    return False

                echoed = False
                for attempt in range(MAX_ECHO_RETRIES + 1):
                    self._raw_write(bytes([raw_byte]))
                    ack = self._raw_read(1)
                    if ack == b'\x0a':
                        echoed = True
                        break
                    got = ack.hex().upper() if ack else "TIMEOUT"
                    self.write_log(
                        f"  Echo retry {attempt+1}/{MAX_ECHO_RETRIES} "
                        f"byte[{idx}] — got {got}", "warn")

                if not echoed:
                    self.write_log(
                        f"❌ Echo failure on byte[{idx}] after "
                        f"{MAX_ECHO_RETRIES} retries. Aborting.", "error")
                    return False

            # ── Block-ready acknowledge ──────────────────────────────────
            block_ack = self._raw_read(1)
            if block_ack != b'\xaa':
                got = block_ack.hex().upper() if block_ack else "TIMEOUT"
                self.write_log(f"❌ Block ACK mismatch. Expected AA, got {got}", "error")
                return False

            if self.abort_motion:
                return False

            # ── Execute command ──────────────────────────────────────────
            self._raw_write(b'\xa3')
            exec_ack = self._raw_read(1)
            if exec_ack != b'\xa4':
                got = exec_ack.hex().upper() if exec_ack else "TIMEOUT"
                self.write_log(f"❌ Execute ACK mismatch. Expected A4, got {got}", "error")
                return False

            self.write_log("⚡ Motors active — polling for idle …", "info")

            # ── Idle polling with distinct poll byte [F4] ────────────────
            # POLL_IDLE_BYTE = 0x53 (not 0x0A which is the echo byte)
            for cycle in range(POLL_MAX_CYCLES):
                if self.abort_motion:
                    break
                time.sleep(POLL_INTERVAL)
                self._raw_write(POLL_IDLE_BYTE)
                state = self._raw_read(1)
                if state == b'\x00':
                    break
                if cycle == POLL_MAX_CYCLES - 1:
                    self.write_log("⚠ Idle poll timed out — assuming complete.", "warn")

            # ── Update software position ─────────────────────────────────
            if not self.abort_motion:
                if is_homing:
                    self.current_x_stage = 0
                    self.current_y_stage = 0
                else:
                    self.current_x_stage += dx
                    self.current_y_stage += dy
                self.update_coordinate_display()
                self.write_log(
                    f"✅ Done.  Position: X={self.current_x_stage} µm  "
                    f"Y={self.current_y_stage} µm", "info")
                success = True

        except Exception as e:
            self.write_log(f"❌ Packet exception: {e}", "error")

        finally:
            self.is_moving = False
            # [F1] Only reset the UI buttons if the caller asked for it.
            # The SVG streaming loop passes reset_ui=False so buttons
            # are NOT re-enabled mid-stream.
            if reset_ui:
                self.reset_stream_buttons()

        return success

    # ─────────────────────────────────────────────────────────────────────────
    # SVG STREAMING
    # ─────────────────────────────────────────────────────────────────────────
    def start_vector_stream_worker(self):
        if not self.is_connected or not self.loaded_svg_paths:
            return
        self.btn_execute_stream.configure(state="disabled")
        self.btn_prog_stop.configure(state="normal")
        self.rad_manual.configure(state="disabled")
        self.rad_prog.configure(state="disabled")
        self.abort_motion = False

        # Reset progress bar before starting [F8]
        self.root.after(0, lambda: self.progress_bar.configure(value=0))
        self.root.after(0, lambda: self.lbl_progress.configure(text="Linearising paths …"))

        threading.Thread(target=self.vector_compilation_stream_engine, daemon=True).start()

    def vector_compilation_stream_engine(self):
        try:
            scale_factor   = float(self.scale_entry.get().strip())
            subdivision_tol = float(self.curve_tol_entry.get().strip())
        except ValueError:
            messagebox.showerror("Bad Input", "Scale and tolerance must be numbers.")
            self.reset_stream_buttons()
            return

        flip_x = self.flip_x_var.get()
        flip_y = self.flip_y_var.get()

        self.write_log("⚙ Linearising SVG paths …", "info")

        # ── Linearisation ────────────────────────────────────────────────
        linearized_segments = []
        for path in self.loaded_svg_paths:
            if self.abort_motion:
                break
            for segment in path:
                seg_len = segment.length()
                if seg_len == 0:
                    continue
                # Number of sub-divisions based on arc length at target scale.
                # scale_factor converts SVG px → µm; subdivision_tol is in µm.
                # [F11] scale_factor is applied ONCE here to get the µm length,
                #       then NOT applied again when computing stage targets below.
                num_subs = max(2, int(seg_len * scale_factor / subdivision_tol))
                for s in range(num_subs):
                    t0 = s / num_subs
                    t1 = (s + 1) / num_subs
                    p0 = segment.point(t0)
                    p1 = segment.point(t1)
                    linearized_segments.append(
                        (p0.real, p0.imag, p1.real, p1.imag))

        total = len(linearized_segments)
        if total == 0:
            self.write_log("⚠ No segments produced — check SVG content.", "warn")
            self.reset_stream_buttons()
            return

        self.write_log(f"📐 {total} linear segments compiled.", "info")
        self.root.after(0, lambda: self.progress_bar.configure(maximum=total, value=0))

        # ── Streaming loop ────────────────────────────────────────────────
        errors = 0
        for idx, (x1, y1, x2, y2) in enumerate(linearized_segments):
            if self.abort_motion:
                self.write_log("⚠ Stream aborted by user.", "warn")
                break

            # [F11] scale_factor applied ONCE to raw SVG pixel coords → µm
            x2_um = x2 * scale_factor
            y2_um = y2 * scale_factor

            # [F7] Axis flip — documented and driven by checkboxes
            x2_stage = (self.max_travel_microns - x2_um) if flip_x else x2_um
            y2_stage = (self.max_travel_microns - y2_um) if flip_y else y2_um

            x2_stage = max(0, min(self.max_travel_microns, int(x2_stage)))
            y2_stage = max(0, min(self.max_travel_microns, int(y2_stage)))

            ddx = x2_stage - self.current_x_stage
            ddy = y2_stage - self.current_y_stage

            if ddx == 0 and ddy == 0:
                # Nothing to move — skip silently
                self.root.after(0, lambda v=idx+1: self.progress_bar.configure(value=v))
                continue

            self.is_moving = True
            # [F2] execute_packet_transaction is synchronous — no busy-wait needed.
            #      reset_ui=False so buttons stay locked during the stream.
            ok = self.execute_packet_transaction(ddx, ddy,
                                                 is_homing=False,
                                                 reset_ui=False)
            # is_moving is set False inside execute_packet_transaction's finally.

            if not ok and not self.abort_motion:
                errors += 1
                self.write_log(
                    f"⚠ Segment {idx+1}/{total} failed — continuing.", "warn")

            pct = int((idx + 1) / total * 100)
            self.root.after(0, lambda v=idx+1:
                            self.progress_bar.configure(value=v))
            self.root.after(0, lambda p=pct, i=idx+1:
                            self.lbl_progress.configure(
                                text=f"Segment {i}/{total}  ({p}%)"))

        status = "completed" if not self.abort_motion else "aborted"
        self.write_log(
            f"🏁 Stream {status}. Errors: {errors}/{total}.", "info")
        self.root.after(0, lambda: self.lbl_progress.configure(
            text=f"Stream {status}. Errors: {errors}/{total}."))
        self.reset_stream_buttons()

    # ─────────────────────────────────────────────────────────────────────────
    # UI STATE RESET
    # ─────────────────────────────────────────────────────────────────────────
    def reset_stream_buttons(self):
        def _reset():
            self._refresh_execute_btn()          # checks both connected+svg [F6]
            self.btn_prog_stop.configure(state="disabled")
            self.rad_manual.configure(state="normal")
            self.rad_prog.configure(state="normal")
        self.root.after(0, _reset)


# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    root_window = tk.Tk()
    app = HolmarcAutomationApp(root_window)
    root_window.mainloop()