import numpy as np
import matplotlib.pyplot as plt
from matplotlib.widgets import Slider


def calculate_al_extinction(radius_nm, wavelengths_nm):
    """Calculate C_ext / V for one Aluminum nanoparticle radius."""
    # --- 1. Define Constants ---
    c = 3e8                        # Speed of light (m/s)
    eps_m = 1.006                  # Relative permittivity of surrounding medium (air)
    N = np.sqrt(eps_m)             # Refractive index of surrounding medium (N^2 = eps_m)
    f_p = 3.6e15                   # Free electron plasma frequency (Hz)
    gamma_bulk_hz = 1.94e13        # Damping frequency (Hz)
    v_F = 2e6                      # Fermi velocity (m/s)

    # Convert linear frequencies to angular frequencies (omega = 2 * pi * f)
    w_p = 2 * np.pi * f_p
    gamma_bulk = 2 * np.pi * gamma_bulk_hz

    wavelengths_m = wavelengths_nm * 1e-9
    r_p = radius_nm * 1e-9         # Particle radius in meters

    # Convert wavelength to angular frequency for the Drude model
    omega = (2 * np.pi * c) / wavelengths_m

    # Calculate size-dependent damping for the Drude model
    gamma_eff = gamma_bulk + (v_F / r_p)

    # Calculate complex permittivity using the Drude model
    # eps = eps' + i*eps''
    eps_complex = 1 - (w_p**2 / (omega**2 + 1j * gamma_eff * omega))

    eps_prime = np.real(eps_complex)              # Real part (epsilon')
    eps_double_prime = np.imag(eps_complex)       # Imaginary part (epsilon'')

    # Calculate size parameter 'x' from Equation 8.9
    x = (2 * np.pi * N * r_p) / wavelengths_m

    # Calculate volume-normalized extinction cross-section
    term1 = (18 * np.pi * (eps_m ** 1.5)) / wavelengths_m
    correction_factor = 2 + (12.0 / 5.0) * (x**2)

    denominator = (eps_prime + correction_factor * eps_m)**2 + eps_double_prime**2
    term2 = eps_double_prime / denominator

    return term1 * term2


def plot_al_extinction(radii_nm, wvl_min, wvl_max, num_points=500):
    """
    Plots the volume-normalized extinction cross-section for Aluminum nanoparticles.

    Parameters:
    radii_nm (list): List of particle radii in nanometers to simulate.
    wvl_min (float): Minimum wavelength for the plot in nanometers.
    wvl_max (float): Maximum wavelength for the plot in nanometers.
    num_points (int): Number of points to calculate along the wavelength range.
    """
    wavelengths_nm = np.linspace(wvl_min, wvl_max, num_points)

    plt.figure(figsize=(8, 6))

    for R_nm in radii_nm:
        C_ext_over_V = calculate_al_extinction(R_nm, wavelengths_nm)
        plt.plot(wavelengths_nm, C_ext_over_V, label=f'{R_nm} nm')

    plt.title('Effect of Particle Size on Extinction Coefficient of Aluminum Particles')
    plt.xlabel('Wavelength (nm)')
    plt.ylabel(r'$C_{ext} / V_{particle} \ (m^{-1})$') # Using raw string for LaTeX formatting
    plt.xlim(wvl_min, wvl_max)
    plt.grid(True, linestyle='--', alpha=0.6)
    plt.legend(title="Particle Radius ($r_p$)")
    plt.tight_layout()

    # Show the plot
    plt.show()


def plot_al_extinction_with_slider(
    initial_radius_nm=20,
    min_radius_nm=1,
    max_radius_nm=200,
    wvl_min=100,
    wvl_max=1000,
    num_points=500,
):
    """Show an interactive plot where the particle radius updates live."""
    wavelengths_nm = np.linspace(wvl_min, wvl_max, num_points)
    initial_extinction = calculate_al_extinction(initial_radius_nm, wavelengths_nm)

    fig, ax = plt.subplots(figsize=(8, 6))
    plt.subplots_adjust(bottom=0.22)

    (line,) = ax.plot(
        wavelengths_nm,
        initial_extinction,
        linewidth=2,
        label=f'{initial_radius_nm:.1f} nm',
    )

    ax.set_title('Effect of Particle Size on Extinction Coefficient of Aluminum Particles')
    ax.set_xlabel('Wavelength (nm)')
    ax.set_ylabel(r'$C_{ext} / V_{particle} \ (m^{-1})$')
    ax.set_xlim(wvl_min, wvl_max)
    ax.grid(True, linestyle='--', alpha=0.6)
    legend = ax.legend(title="Particle Radius ($r_p$)")

    slider_ax = fig.add_axes([0.18, 0.08, 0.68, 0.04])
    radius_slider = Slider(
        ax=slider_ax,
        label='Radius (nm)',
        valmin=min_radius_nm,
        valmax=max_radius_nm,
        valinit=initial_radius_nm,
        valstep=1,
    )

    def update(radius_nm):
        y_values = calculate_al_extinction(radius_nm, wavelengths_nm)
        line.set_ydata(y_values)
        line.set_label(f'{radius_nm:.1f} nm')
        ax.relim()
        ax.autoscale_view(scalex=False, scaley=True)
        legend.get_texts()[0].set_text(f'{radius_nm:.1f} nm')
        fig.canvas.draw_idle()

    radius_slider.on_changed(update)
    plt.show()


# ==========================================
# Run the function with your desired inputs
# ==========================================

# Interactive plot with a live particle-size slider:
plot_al_extinction_with_slider(
    initial_radius_nm=20,
    min_radius_nm=1,
    max_radius_nm=200,
    wvl_min=100,
    wvl_max=1000,
)
