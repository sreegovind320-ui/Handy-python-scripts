import tkinter as tk
from tkinter import ttk, messagebox
import serial
import struct
import time

class StageControllerGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Holmarc 2-Axis Stage Controller")
        self.root.geometry("450x400")
        self.root.resizable(False, False)
        
        self.ser = None
        
        # ----------------------------------------------------
        # UI STYLING & VARIABLES
        # ----------------------------------------------------
        self.port_var = tk.StringVar(value="COM3")
        self.baud_var = tk.StringVar(value="19200")
        self.mode_var = tk.StringVar(value="Manual")
        self.status_var = tk.StringVar(value="Status: Disconnected")
        
        self.create_widgets()
        
    def create_widgets(self):
        # 1. CONNECTION FRAME
        conn_frame = ttk.LabelFrame(self.root, text=" Connection Settings ", padding=10)
        conn_frame.pack(fill="x", padx=15, pady=10)
        
        ttk.Label(conn_frame, text="Port:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        ttk.Entry(conn_frame, textvariable=self.port_var, width=10).grid(row=0, column=1, padx=5, pady=5)
        
        ttk.Label(conn_frame, text="Baud:").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        ttk.Entry(conn_frame, textvariable=self.baud_var, width=10).grid(row=0, column=3, padx=5, pady=5)
        
        self.btn_connect = ttk.Button(conn_frame, text="Connect", command=self.connect_hardware)
        self.btn_connect.grid(row=0, column=4, padx=10, pady=5)
        
        # 2. MODE SELECTION FRAME
        mode_frame = ttk.LabelFrame(self.root, text=" Operation Mode ", padding=10)
        mode_frame.pack(fill="x", padx=15, pady=5)
        
        ttk.Label(mode_frame, text="Select Mode:").pack(side="left", padx=5)
        self.mode_dropdown = ttk.Combobox(mode_frame, textvariable=self.mode_var, values=["Manual", "Programmable"], state="readonly", width=15)
        self.mode_dropdown.pack(side="left", padx=5)
        self.mode_dropdown.bind("<<ComboboxSelected>>", self.handle_mode_change)
        
        # 3. CONTROL PANEL FRAME (MANUAL)
        self.control_frame = ttk.LabelFrame(self.root, text=" Manual Control Panel (15cm Stage) ", padding=15)
        self.control_frame.pack(fill="both", expand=True, padx=15, pady=10)
        
        # X Axis Row Controls (Left uses -81, Right uses -131)
        ttk.Label(self.control_frame, text="X-Axis:", font=('Helvetica', 10, 'bold')).grid(row=0, column=0, padx=5, pady=10, sticky="w")
        self.btn_x_left = ttk.Button(self.control_frame, text="◀ Left (Home)", command=lambda: self.send_motion(-81, 125))
        self.btn_x_left.grid(row=0, column=1, padx=5, pady=10)
        
        self.btn_x_stop = ttk.Button(self.control_frame, text="🛑 STOP X", command=self.send_stop)
        self.btn_x_stop.grid(row=0, column=2, padx=5, pady=10)
        
        self.btn_x_right = ttk.Button(self.control_frame, text="Right (Away) ▶", command=lambda: self.send_motion(-131, 125))
        self.btn_x_right.grid(row=0, column=3, padx=5, pady=10)
        
        # Y Axis Row Controls (Down uses -81, Up uses -131)
        ttk.Label(self.control_frame, text="Y-Axis:", font=('Helvetica', 10, 'bold')).grid(row=1, column=0, padx=5, pady=10, sticky="w")
        self.btn_y_down = ttk.Button(self.control_frame, text="▼ Down (Home)", command=lambda: self.send_motion(125, -81))
        self.btn_y_down.grid(row=1, column=1, padx=10, pady=10)
        
        self.btn_y_stop = ttk.Button(self.control_frame, text="🛑 STOP Y", command=self.send_stop)
        self.btn_y_stop.grid(row=1, column=2, padx=5, pady=10)
        
        self.btn_y_up = ttk.Button(self.control_frame, text="Up (Away) ▲", command=lambda: self.send_motion(125, -131))
        self.btn_y_up.grid(row=1, column=3, padx=5, pady=10)
        
        # Programmable Placeholder Layout
        self.prog_label = ttk.Label(self.control_frame, text="[Programmable Mode Workspace - Left Empty]", font=('Helvetica', 10, 'italic'), foreground="gray")
        
        # 4. STATUS BAR
        self.status_label = ttk.Label(self.root, textvariable=self.status_var, relief="sunken", anchor="w", padding=5)
        self.status_label.pack(fill="x", side="bottom")
        
        self.toggle_controls(state="disabled")

    def toggle_controls(self, state):
        self.btn_x_left.config(state=state)
        self.btn_x_stop.config(state=state)
        self.btn_x_right.config(state=state)
        self.btn_y_down.config(state=state)
        self.btn_y_stop.config(state=state)
        self.btn_y_up.config(state=state)

    def handle_mode_change(self, event=None):
        if self.mode_var.get() == "Programmable":
            self.btn_x_left.grid_remove()
            self.btn_x_stop.grid_remove()
            self.btn_x_right.grid_remove()
            self.btn_y_down.grid_remove()
            self.btn_y_stop.grid_remove()
            self.btn_y_up.grid_remove()
            self.prog_label.grid(row=0, column=0, columnspan=4, padx=20, pady=40)
        else:
            self.prog_label.grid_remove()
            self.btn_x_left.grid()
            self.btn_x_stop.grid()
            self.btn_x_right.grid()
            self.btn_y_down.grid()
            self.btn_y_stop.grid()
            self.btn_y_up.grid()

    def connect_hardware(self):
        try:
            self.status_var.set("Connecting...")
            self.root.update_idletasks()
            
            self.ser = serial.Serial(
                port=self.port_var.get(),
                baudrate=int(self.baud_var.get()),
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=2.0
            )
            
            self.ser.dtr = True
            self.ser.rts = True
            time.sleep(2.0)
            self.ser.reset_input_buffer()
            self.ser.reset_output_buffer()
            
            self.ser.write(b'\x64')
            self.ser.flush()
            response = self.ser.read(1)
            
            if response == b'\xc8':
                self.status_var.set("Status: Connected Successfully (0xC8)")
                self.toggle_controls(state="normal")
                self.btn_connect.config(state="disabled")
            else:
                self.status_var.set("Status: Handshake failed!")
                messagebox.showerror("Handshake Error", f"Unexpected verification byte: {response.hex().upper()}")
                self.ser.close()
                
        except Exception as e:
            self.status_var.set("Status: Connection Error")
            messagebox.showerror("Serial Connection Error", str(e))

    def send_motion(self, x_val, y_val):
        if not self.ser or not self.ser.is_open:
            return
            
        packet = struct.pack('>BiiH', 0x13, x_val, y_val, 0x0000)
        print(f"Streaming Command Matrix: {packet.hex(' ').upper()}")
        
        for b in packet:
            self.ser.write(bytes([b]))
            self.ser.flush()
            ack = self.ser.read(1)
            if ack != b'\x0a':
                print(f"Ack status warning on byte {hex(b)}: expected 0x0A, got {ack.hex().upper()}")

    def send_stop(self):
        if not self.ser or not self.ser.is_open:
            return
            
        print("Sending Controlled Interrupt sequence...")
        self.ser.write(b'\x68')
        self.ser.flush()
        ack1 = self.ser.read(1)
        
        self.ser.write(b'\xa3')
        self.ser.flush()
        ack2 = self.ser.read(1)
        
        for _ in range(6):
            self.ser.write(b'\x0a')
            self.ser.flush()
            self.ser.read(1)
            
        print(f"Motion Intercept Completed Safely: {ack1.hex().upper()} -> {ack2.hex().upper()}")

    def __del__(self):
        if self.ser and self.ser.is_open:
            self.ser.close()

if __name__ == "__main__":
    root = tk.Tk()
    app = StageControllerGUI(root)
    root.mainloop()