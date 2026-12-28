# SYNTHETIC fixture: deterministic scientific-style plot with known export hazards.
import numpy as np
import matplotlib.pyplot as plt

plt.rcParams.update({"savefig.bbox": "tight", "figure.dpi": 77, "savefig.dpi": 77,
                     "pdf.fonttype": 3, "ps.fonttype": 3})

def make_figure():
    rng = np.random.default_rng(7)
    fig, axes = plt.subplots(1, 2, figsize=(6.4, 4.2))
    x = np.arange(1, 101)
    ax = axes[0]
    ax.plot(x, 2.0 + np.sin(x / 9), color="tab:blue", lw=1.2, label="Control")
    ax.fill_between(x, 1.7 + np.sin(x / 9), 2.3 + np.sin(x / 9), color="tab:blue", alpha=.22, lw=0)
    ax.errorbar(x[::20], 2 + np.sin(x[::20] / 9), yerr=.15, fmt="o", color="tab:red", lw=.25, label="Treated")
    ax.grid(True, lw=.2, ls="--", color="0.65")
    ax.set_xlabel("Cycle number")
    ax.set_ylabel(r"Capacity (mAh g$^{-1}$)")
    ax.set_title("Synthetic capacity")
    ax.legend(fontsize=8)
    ax2 = axes[1]
    z = np.sin(np.linspace(0, 3, 12))[:, None] + np.cos(np.linspace(0, 4, 16))[None, :]
    im = ax2.imshow(z, origin="lower", cmap="viridis", interpolation="bilinear", alpha=.9)
    ax2.contour(z, levels=[-.5, 0, .5], colors="white", linewidths=.15)
    ax2.set_xlabel("Channel")
    ax2.set_ylabel("Position")
    ax2.set_title(r"Signal $\mu$")
    fig.colorbar(im, ax=ax2, label="a.u.")
    fig.tight_layout()
    return fig
