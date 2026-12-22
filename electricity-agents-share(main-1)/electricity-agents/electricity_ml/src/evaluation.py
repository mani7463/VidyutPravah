"""Model evaluation metrics, baseline comparisons, and diagnostic plotting.

Purpose:
    Provides standardized regression metrics (MAE, RMSE, R2), optional
    classification metrics (only invoked when valid labelled data exists),
    anomaly summary statistics, and matplotlib/seaborn-compatible charts.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)

from .data_preprocessing import to_json_safe

# Graceful seaborn styling if installed; clean matplotlib fallback otherwise
try:
    import seaborn as sns  # type: ignore
    sns.set_theme(style="whitegrid", context="notebook")
except ImportError:
    plt.style.use("ggplot")


def compute_regression_metrics(
    y_true: np.ndarray | pd.Series,
    y_pred: np.ndarray | pd.Series,
) -> dict[str, float]:
    """Compute MAE, RMSE, and R2 for a regression model or baseline."""
    y_t = np.asarray(y_true, dtype=float)
    y_p = np.asarray(y_pred, dtype=float)
    mask = ~(np.isnan(y_t) | np.isnan(y_p))
    y_t, y_p = y_t[mask], y_p[mask]
    if len(y_t) == 0:
        raise ValueError("Cannot compute regression metrics on empty/all-NaN arrays.")
    mae = mean_absolute_error(y_t, y_p)
    rmse = float(np.sqrt(mean_squared_error(y_t, y_p)))
    r2 = r2_score(y_t, y_p) if len(y_t) > 1 else float("nan")
    return {
        "n_samples": int(len(y_t)),
        "mae": round(float(mae), 4),
        "rmse": round(float(rmse), 4),
        "r2": round(float(r2), 4),
    }


def compare_with_baseline(
    model_metrics: dict[str, float],
    baseline_metrics: dict[str, float],
) -> dict[str, Any]:
    """Quantify absolute and percentage improvement over a baseline."""
    def _pct_improvement(base_val: float, mod_val: float) -> Optional[float]:
        if base_val == 0 or np.isnan(base_val):
            return None
        return round(float((base_val - mod_val) / base_val * 100.0), 2)

    return to_json_safe(
        {
            "mae_improvement_abs": round(baseline_metrics["mae"] - model_metrics["mae"], 4),
            "mae_improvement_pct": _pct_improvement(baseline_metrics["mae"], model_metrics["mae"]),
            "rmse_improvement_abs": round(baseline_metrics["rmse"] - model_metrics["rmse"], 4),
            "rmse_improvement_pct": _pct_improvement(baseline_metrics["rmse"], model_metrics["rmse"]),
            "r2_delta": round(model_metrics["r2"] - baseline_metrics["r2"], 4),
            "beats_baseline_on_rmse": bool(model_metrics["rmse"] < baseline_metrics["rmse"]),
        }
    )


def compute_classification_metrics(
    y_true: np.ndarray | pd.Series,
    y_pred: np.ndarray | pd.Series,
    y_prob: Optional[np.ndarray | pd.Series] = None,
) -> dict[str, Any]:
    """Compute classification metrics including class imbalance and confusion matrix."""
    y_t = np.asarray(y_true, dtype=int)
    y_p = np.asarray(y_pred, dtype=int)
    cm = confusion_matrix(y_t, y_p, labels=[0, 1])
    pos_count = int((y_t == 1).sum())
    neg_count = int((y_t == 0).sum())
    metrics: dict[str, Any] = {
        "n_samples": int(len(y_t)),
        "positive_count": pos_count,
        "negative_count": neg_count,
        "positive_rate_pct": round(pos_count / len(y_t) * 100.0, 2) if len(y_t) else 0.0,
        "accuracy": round(float(accuracy_score(y_t, y_p)), 4),
        "precision": round(float(precision_score(y_t, y_p, zero_division=0)), 4),
        "recall": round(float(recall_score(y_t, y_p, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_t, y_p, zero_division=0)), 4),
        "confusion_matrix": {
            "labels": ["0 (no event)", "1 (event)"],
            "matrix": cm.tolist(),
        },
        "roc_auc": None,
    }
    if y_prob is not None and len(np.unique(y_t)) == 2:
        metrics["roc_auc"] = round(float(roc_auc_score(y_t, np.asarray(y_prob, dtype=float))), 4)
    return to_json_safe(metrics)


def plot_actual_vs_predicted(
    dates: pd.Series,
    y_true: np.ndarray | pd.Series,
    y_pred: np.ndarray | pd.Series,
    *,
    y_baseline: Optional[np.ndarray | pd.Series] = None,
    title: str,
    ylabel: str,
    output_path: Path | str,
    subtitle: str = "SIMULATED PROTOTYPE DATA — Chronological Holdout Test Set",
    max_points: int = 400,
) -> Path:
    """Save a two-panel Actual vs Predicted chart (time series + scatter parity)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2), gridspec_kw={"width_ratios": [1.8, 1.0]})

    # Panel 1: Time-series comparison
    ax1 = axes[0]
    y_t = np.asarray(y_true, dtype=float)
    y_p = np.asarray(y_pred, dtype=float)
    d = pd.to_datetime(dates).to_numpy()
    if len(d) > max_points:
        sl = slice(-max_points, None)
        d_plot, yt_plot, yp_plot = d[sl], y_t[sl], y_p[sl]
        yb_plot = np.asarray(y_baseline, dtype=float)[sl] if y_baseline is not None else None
    else:
        d_plot, yt_plot, yp_plot = d, y_t, y_p
        yb_plot = np.asarray(y_baseline, dtype=float) if y_baseline is not None else None

    ax1.plot(d_plot, yt_plot, label="Actual", linewidth=1.6, color="#1f77b4", alpha=0.9)
    ax1.plot(d_plot, yp_plot, label="Random Forest Predicted", linewidth=1.4, color="#d62728", linestyle="--")
    if yb_plot is not None:
        ax1.plot(d_plot, yb_plot, label="Historical Baseline", linewidth=1.0, color="#7f7f7f", alpha=0.7)
    ax1.set_title("Time-Series Comparison (Recent Test Window)")
    ax1.set_xlabel("Date / Timestamp")
    ax1.set_ylabel(ylabel)
    ax1.legend(loc="best", fontsize=8)
    ax1.tick_params(axis="x", rotation=25)

    # Panel 2: Scatter parity plot
    ax2 = axes[1]
    ax2.scatter(y_t, y_p, alpha=0.35, s=16, color="#1f77b4", edgecolors="none")
    lo = float(min(np.nanmin(y_t), np.nanmin(y_p)))
    hi = float(max(np.nanmax(y_t), np.nanmax(y_p)))
    ax2.plot([lo, hi], [lo, hi], "k--", linewidth=1.2, label="Ideal (y = x)")
    ax2.set_title("Actual vs Predicted Parity")
    ax2.set_xlabel(f"Actual {ylabel}")
    ax2.set_ylabel(f"Predicted {ylabel}")
    ax2.legend(loc="best", fontsize=8)

    fig.suptitle(f"{title}\n{subtitle}", fontsize=11, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def plot_feature_importance(
    feature_names: list[str],
    importances: np.ndarray,
    *,
    title: str,
    output_path: Path | str,
    top_n: int = 12,
) -> Path:
    """Save a horizontal bar chart of model feature importances."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    order = np.argsort(importances)[::-1][:top_n]
    names = [feature_names[i] for i in order][::-1]
    vals = [float(importances[i]) for i in order][::-1]

    fig, ax = plt.subplots(figsize=(8.5, max(4.0, 0.35 * len(names) + 1.2)))
    ax.barh(names, vals, color="#2b6cb0")
    ax.set_xlabel("Relative Feature Importance")
    ax.set_title(f"{title}\nSIMULATED PROTOTYPE DATA", fontsize=11, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out
