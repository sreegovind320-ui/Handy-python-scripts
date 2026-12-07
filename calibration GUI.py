import os
import cv2
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

class MicroscopeCalibrationApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Microscopy Scale Bar Calibrator v1.0")
        self.root.geometry("460x220")
        self.root.configure(bg="#f0f2f5")
        self.root.resizable(False, False)
        
        # --- Internal Calibration Database ---
        # Modify these values based on your exact slide calibration measurements
        self.pixels_per_um = {
            "20x": 2.508494625,   
            "45x": 5.2871335,   
            "100x": 11.74918556   
        }
        
        self.loaded_image_path = None
        self.create_widgets()

    def create_widgets(self):
        # Configure global ttk style parameters
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TLabelframe", background="#f0f2f5", borderwidth=1)
        style.configure("TLabelframe.Label", font=("Helvetica", 10, "bold"), background="#f0f2f5", foreground="#1a202c")
        
        # Calibration Main Panel
        calib_frame = ttk.LabelFrame(self.root, text="Image Calibration & Scale Bar Settings")
        calib_frame.pack(fill="both", expand=True, padx=15, pady=15)
        
        # Objective lens selection dropdown
        tk.Label(calib_frame, text="Objective Lens:", bg="#f0f2f5", font=("Helvetica", 10)).grid(row=0, column=0, padx=10, pady=12, sticky="w")
        self.obj_dropdown = ttk.Combobox(calib_frame, values=["20x", "45x", "100x"], width=10, state="readonly")
        self.obj_dropdown.set("45x")
        self.obj_dropdown.grid(row=0, column=1, padx=10, pady=12, sticky="w")
        
        # Scale bar target dimension input box
        tk.Label(calib_frame, text="Scale Bar Size (µm):", bg="#f0f2f5", font=("Helvetica", 10)).grid(row=0, column=2, padx=10, pady=12, sticky="w")
        self.scale_size_entry = tk.Entry(calib_frame, width=10, font=("Helvetica", 10))
        self.scale_size_entry.insert(0, "50")
        self.scale_size_entry.grid(row=0, column=3, padx=10, pady=12, sticky="w")
        
        # Operation execution buttons (FIXED: changed fill="x" to sticky="ew")
        self.import_btn = tk.Button(calib_frame, text="1. Load Micrograph Image", bg="#edf2f7", font=("Helvetica", 9, "bold"), command=self.select_image)
        self.import_btn.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=10)
        
        self.export_btn = tk.Button(calib_frame, text="2. Export Calibrated Image", bg="#48bb78", fg="white", font=("Helvetica", 9, "bold"), command=self.export_calibrated_frame)
        self.export_btn.grid(row=1, column=2, columnspan=2, sticky="ew", padx=10, pady=10)
        
        # Live status updates
        self.img_status_label = tk.Label(calib_frame, text="Status: No image file selected.", bg="#f0f2f5", fg="#718096", font=("Helvetica", 8, "italic"))
        self.img_status_label.grid(row=2, column=0, columnspan=4, pady=5, sticky="w", padx=10)

    def select_image(self):
        """Opens a file dialog to import the raw microscope snapshot."""
        file_path = filedialog.askopenfilename(
            filetypes=[("Image Files", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff"), ("All Files", "*.*")]
        )
        if file_path:
            self.loaded_image_path = file_path
            filename = os.path.basename(file_path)
            self.img_status_label.config(text=f"Status: Loaded '{filename}' successfully.", fg="#2f855a")

    def export_calibrated_frame(self):
        """Calculates pixel-to-micrometer ratios and burns a white scale bar onto the image matrix."""
        if not self.loaded_image_path:
            messagebox.showwarning("File Missing", "Please load a source micrograph image first.")
            return
            
        try:
            # Extract inputs from GUI panel fields
            objective = self.obj_dropdown.get()
            scale_um = float(self.scale_size_entry.get())
            px_per_um = self.pixels_per_um[objective]
            
            # Compute total required line footprint thickness in pixels
            scale_bar_width_pixels = int(scale_um * px_per_um)
            
            # Read target file into matrix
            img = cv2.imread(self.loaded_image_path)
            if img is None:
                raise Exception("Unable to process the image array format.")
                
            height, width, _ = img.shape
            
            # Protect against drawing a line wider than the picture itself
            if scale_bar_width_pixels > width:
                raise ValueError("The requested scale bar is too wide for this image file resolution.")
            
            # Position alignment parameters (Bottom-Right corner with a 5% border margin)
            margin_x = int(width * 0.05)
            margin_y = int(height * 0.05)
            
            pt2_x = width - margin_x
            pt1_x = pt2_x - scale_bar_width_pixels
            line_y = height - margin_y
            
            # Draw scale bar line element (White profile, thickness = 6 pixels)
            cv2.line(img, (pt1_x, line_y), (pt2_x, line_y), (255, 255, 255), 6, cv2.LINE_AA)
            
            # Set up measurement label text metrics
            text_string = f"{int(scale_um)} um"
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 0.7
            text_thickness = 2
            
            # Center text string perfectly centered directly above the line boundary
            text_size = cv2.getTextSize(text_string, font, font_scale, text_thickness)[0]
            text_x = pt1_x + (scale_bar_width_pixels - text_size[0]) // 2
            text_y = line_y - 10  # 10-pixel spacing shift above scale bar
            
            cv2.putText(img, text_string, (text_x, text_y), font, font_scale, (255, 255, 255), text_thickness, cv2.LINE_AA)
            
            # Open save prompt location window
            save_path = filedialog.asksaveasfilename(
                defaultextension=".png",
                filetypes=[("PNG Image", "*.png"), ("JPEG Image", "*.jpg"), ("All Files", "*.*")]
            )
            
            if save_path:
                cv2.imwrite(save_path, img)
                messagebox.showinfo("Success", f"Calibrated image saved to disk location:\n{os.path.basename(save_path)}")
                
        except ValueError as val_err:
            messagebox.showerror("Input Error", f"Invalid numeric constraints:\n{str(val_err)}")
        except Exception as err:
            messagebox.showerror("System Error", f"Failed to finalize image rendering array:\n{str(err)}")

if __name__ == "__main__":
    root = tk.Tk()
    app = MicroscopeCalibrationApp(root)
    root.mainloop()