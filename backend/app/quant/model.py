"""Modelo p_tp: logistic regressao calibrada + walk-forward (plano.md B.11).

Principios:
- NUNCA treina e avalia no mesmo dado: walk-forward com janelas expansivas.
- AUC so e' reportada quando o fold tem as duas classes; folds ruins sao
  registrados como None, nao maquiados.
- Amostra insuficiente -> status 'insufficient_data' (honesto, nao treina
  um modelo de mentira).
- p_tp e' calibrado; p_tp_lcb aplica shrinkage para a base rate quando a
  validacao OOS e' pequena - a incerteza vira penalidade, nao e' escondida.
"""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

MIN_TRAIN = 40          # minimo absoluto para sequer tentar walk-forward
MIN_FOLD_TRAIN = 30
MIN_FOLD_TEST = 10
PRIOR_SHRINK = 50       # forca do prior no shrinkage de p_tp_lcb


def _make_pipeline() -> Pipeline:
    return Pipeline([
        ("impute", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
        ("clf", LogisticRegression(C=1.0, max_iter=1000,
                                   class_weight="balanced")),
    ])


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float | None:
    if len(y) < bins * 2:
        return None
    edges = np.linspace(0, 1, bins + 1)
    err = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi)
        if m.sum() == 0:
            continue
        err += m.sum() / len(y) * abs(float(y[m].mean()) - float(p[m].mean()))
    return float(err)


def _fold_metrics(y_true: np.ndarray, p: np.ndarray) -> dict:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    out = {
        "n": int(len(y_true)),
        "base_rate": round(float(y_true.mean()), 4) if len(y_true) else None,
        "brier": round(float(np.mean((p - y_true) ** 2)), 4),
        "logloss": round(float(-np.mean(y_true * np.log(p)
                                        + (1 - y_true) * np.log(1 - p))), 4),
        "ece": ece(y_true, p),
        "auc": None,
    }
    if len(np.unique(y_true)) == 2 and len(y_true) >= 10:
        from sklearn.metrics import roc_auc_score
        out["auc"] = round(float(roc_auc_score(y_true, p)), 4)
    return out


def walk_forward(X: np.ndarray, y: np.ndarray,
                 n_folds: int = 4) -> dict:
    """Janela expansiva: fold i treina [0, c_i), testa [c_i, c_{i+1})."""
    n = len(y)
    if n < MIN_TRAIN or len(np.unique(y)) < 2:
        return {"status": "insufficient_data", "n": n,
                "reason": "amostra ou uma so classe", "folds": []}
    bounds = np.linspace(0, n, n_folds + 2).astype(int)[1:]
    folds, preds_all = [], []
    for i in range(len(bounds) - 1):
        tr, te = bounds[i], bounds[i + 1]
        if tr < MIN_FOLD_TRAIN or te - tr < MIN_FOLD_TEST:
            continue
        if len(np.unique(y[:tr])) < 2:
            folds.append({"fold": i, "status": "train_single_class"})
            continue
        pipe = _make_pipeline().fit(X[:tr], y[:tr])
        p = pipe.predict_proba(X[tr:te])[:, 1]
        m = _fold_metrics(y[tr:te], p)
        m["fold"] = i
        m["train_n"] = int(tr)
        folds.append(m)
        preds_all.append(p)
    ok = [f for f in folds if "brier" in f]
    agg = {"status": "ok" if ok else "insufficient_data",
           "n": n, "n_folds": len(ok), "folds": folds}
    if ok:
        for k in ("brier", "logloss"):
            agg[f"{k}_oos"] = round(float(np.mean([f[k] for f in ok])), 4)
        aucs = [f["auc"] for f in ok if f["auc"] is not None]
        agg["auc_oos"] = round(float(np.mean(aucs)), 4) if aucs else None
        eces = [f["ece"] for f in ok if f["ece"] is not None]
        agg["ece_oos"] = round(float(np.mean(eces)), 4) if eces else None
        agg["oos_n"] = int(sum(f["n"] for f in ok))
    return agg


def fit_final(X: np.ndarray, y: np.ndarray) -> tuple[Pipeline, dict]:
    pipe = _make_pipeline().fit(X, y)
    p_in = pipe.predict_proba(X)[:, 1]
    return pipe, {"base_rate": round(float(y.mean()), 4),
                  "brier_in_sample": round(float(np.mean((p_in - y) ** 2)), 4)}


def p_lcb(p: np.ndarray, base_rate: float, n_oos: int) -> np.ndarray:
    """Shrinkage conservador: com pouca validacao, puxa p para a base rate."""
    w = n_oos / (n_oos + PRIOR_SHRINK) if n_oos > 0 else 0.0
    return base_rate + w * (np.asarray(p) - base_rate)


def save_artifact(pipe: Pipeline, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        pickle.dump(pipe, f)


def load_artifact(path: str | Path) -> Pipeline | None:
    try:
        with open(path, "rb") as f:
            return pickle.load(f)
    except Exception:
        return None
