import numpy as np
import matplotlib.pyplot as plt
# -----------------------------
# Manual input
# -----------------------------
phi = 0.75               # nonlinear phase shift
z0_mm = 6.0              # Rayleigh length in mm
center_position = 95.0   # value to subtract from position

# Raw position data
raw_positions = np.array([78, 80, 82, 84, 86, 88, 90, 92, 94, 96, 98, 100, 102, 104, 106, 108, 110], dtype=float)

# Experimental transmitted power data
transmitted_power = np.array([1.15, 1.13, 1.12, 1.10, 1.08, 1.06, 1.04, 1.04, 1.07, 1.13, 1.22, 1.29, 1.29, 1.24, 1.13, 1.12, 1.15], dtype=float)

# Normalize experimental data?
normalize_exp = True

# -----------------------------
# Position conversion
# -----------------------------
z_shifted_mm = raw_positions - center_position   # shifted position in mm
z_m = z_shifted_mm * 1e-3                        # convert mm to m
z0_m = z0_mm * 1e-3                              # convert mm to m

# -----------------------------
# Experimental data
# -----------------------------
if normalize_exp:
    exp_power = transmitted_power / transmitted_power[0]
else:
    exp_power = transmitted_power.copy()

# -----------------------------
# Theoretical transmittance
# -----------------------------
x = z_m / z0_m
Fhi = phi / (1 + x**2)
J = (4 * Fhi * x) / ((x**2 + 1) * (x**2 + 9))
T = 1 - J
plt.figure(figsize=(9, 5))

# Theoretical curve
plt.plot(z_shifted_mm, T, 'b*-', label='Theoretical Transmittance')

# Experimental curve
plt.plot(z_shifted_mm, exp_power, 'ro-', label='Experimental Transmitted Power')

plt.xlabel("Position (mm)")
plt.ylabel("Transmitted Power / Transmittance")
plt.title("Transmitted Power vs Position")
plt.grid(True)
plt.legend()
plt.show()

print("Shifted Position (mm):")
print(z_shifted_mm)

print("\nExperimental Power Used:")
print(exp_power)

print("\nTheoretical Transmittance:")
print(T)

