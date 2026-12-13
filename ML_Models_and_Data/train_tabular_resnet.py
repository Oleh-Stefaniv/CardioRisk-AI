"""
Навчання та бенчмаркінг глибокої табличної залишкової нейронної мережі PyTorch Tabular ResNet
у порівнянні з Logistic Regression, Random Forest, MLP (128-64) та основною моделлю XGBoost (CardioRisk AI).

Запуск із будь-якої папки:
    python ML_Models_and_Data/train_tabular_resnet.py

Результати автоматично зберігаються у:
    - ML_Models_and_Data/models/tabular_resnet.pt
    - ML_Models_and_Data/models/tabular_resnet_scaler.joblib
    - ML_Models_and_Data/models/nn_benchmark_results.json
    - ML_Models_and_Data/reports/model_roc_pr_5arch.png
    - ML_Models_and_Data/reports/model_comparison_cost_5arch.png
"""

import json
import os
os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(os.cpu_count() or 8))
import sys
import time
import warnings

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
import torch
import torch.nn as nn
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    precision_recall_curve,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from torch.utils.data import DataLoader, TensorDataset
from xgboost import XGBClassifier

warnings.filterwarnings("ignore")

# ==============================================================================
# 1. ШЛЯХИ ТА ГІПЕРПАРАМЕТРИ (МОЖНА ЗМІНЮВАТИ ДЛЯ ЕКСПЕРИМЕНТІВ)
# ==============================================================================
ML_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(ML_DIR, "models")
REPORTS_DIR = os.path.join(ML_DIR, "reports")
if ML_DIR not in sys.path:
    sys.path.insert(0, ML_DIR)
os.chdir(ML_DIR)

from train_unified_platform import (
    _generate_boundary_tail_samples,
    _load_real_cohorts,
    compute_u_curve_risk_prob,
)

RESNET_CONFIG = {
    "random_seed": 42,
    "stem_dim": 256,
    "mid_dim": 128,
    "head_dim": 64,
    "dropout_res1": 0.15,
    "dropout_res2": 0.12,
    "dropout_head": 0.10,
    "batch_size": 512,
    "epochs": 28,
    "lr": 1.5e-3,
    "weight_decay": 1e-4,
    "patience": 6,
    # Офіційний тариф AWS EC2 c6i.xlarge (eu-central-1 Франкфурт, 4 vCPU, 8 GiB, Linux On-Demand)
    # Курс НБУ (bank.gov.ua, 11–12.12.2026): 45.2543 грн/USD -> 8.7793 (~8.78) грн/год
    "cloud_instance": "AWS EC2 c6i.xlarge (eu-central-1 Frankfurt, 4 vCPU)",
    "cloud_usd_per_hr": 0.194,
    "uah_per_usd": 45.2543,
    "gpu_reference_usd_per_hr": 0.658,  # AWS EC2 g4dn.xlarge (1x NVIDIA T4) eu-central-1
}

CLIN_COLS = [
    "age_years", "gender_male", "height", "weight", "BMI",
    "ap_hi", "ap_lo", "pulse_pressure", "heart_rate", "bp_meds",
    "tot_chol", "ldl_chol", "hdl_chol", "triglycerides",
    "glucose_fasting", "hba1c", "cigs_per_day", "alcohol_status",
    "physical_activity", "resting_ecg", "chest_pain_type", "egfr_renal",
    "family_history",
]


# ==============================================================================
# 2. АРХІТЕКТУРА PYTORCH TABULAR RESNET
# ==============================================================================
class ResBlock(nn.Module):
    """Залишковий блок для табличних даних: BatchNorm -> SiLU -> Dropout -> Linear (x2) + skip-з'єднання."""

    def __init__(self, dim: int, dropout: float = 0.15):
        super().__init__()
        self.block = nn.Sequential(
            nn.BatchNorm1d(dim),
            nn.SiLU(),
            nn.Dropout(dropout),
            nn.Linear(dim, dim),
            nn.BatchNorm1d(dim),
            nn.SiLU(),
            nn.Dropout(dropout),
            nn.Linear(dim, dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.block(x)


class TabularResNet(nn.Module):
    """Глибока таблична залишкова мережа (256 -> Res256 -> 128 -> Res128 -> 64 -> 1)."""

    def __init__(
        self,
        in_features: int = 23,
        stem_dim: int = 256,
        mid_dim: int = 128,
        head_dim: int = 64,
        d1: float = 0.15,
        d2: float = 0.12,
        dh: float = 0.10,
    ):
        super().__init__()
        self.stem = nn.Sequential(
            nn.Linear(in_features, stem_dim),
            nn.BatchNorm1d(stem_dim),
            nn.SiLU(),
        )
        self.res1 = ResBlock(stem_dim, dropout=d1)
        self.proj = nn.Sequential(
            nn.Linear(stem_dim, mid_dim),
            nn.BatchNorm1d(mid_dim),
            nn.SiLU(),
        )
        self.res2 = ResBlock(mid_dim, dropout=d2)
        self.head = nn.Sequential(
            nn.Linear(mid_dim, head_dim),
            nn.BatchNorm1d(head_dim),
            nn.SiLU(),
            nn.Dropout(dh),
            nn.Linear(head_dim, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.stem(x)
        h = self.res1(h)
        h = self.proj(h)
        h = self.res2(h)
        return self.head(h).squeeze(-1)


def evaluate_predictions(name: str, y_true: np.ndarray, y_prob: np.ndarray) -> dict:
    """Обчислення метрик класифікації та калібрування на чистому тесті."""
    fpr, tpr, th = roc_curve(y_true, y_prob)
    opt_idx = int(np.argmax(tpr - fpr))
    opt_th = float(th[opt_idx])
    y_pred = (y_prob >= opt_th).astype(int)
    cm = confusion_matrix(y_true, y_pred)
    spec = float(cm[0, 0] / (cm[0, 0] + cm[0, 1]))
    return {
        "name": name,
        "roc_auc": float(roc_auc_score(y_true, y_prob)),
        "pr_auc": float(average_precision_score(y_true, y_prob)),
        "brier": float(brier_score_loss(y_true, y_prob)),
        "recall": float(recall_score(y_true, y_pred)),
        "specificity": spec,
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "youden_th": opt_th,
        "fpr": fpr[::max(1, len(fpr) // 200)].tolist(),
        "tpr": tpr[::max(1, len(tpr) // 200)].tolist(),
        "y_prob": y_prob,
    }


def save_plots(y_test: np.ndarray, results: list, probs_map: dict):
    """Збереження діаграм порівняння 5 моделей у ML_Models_and_Data/reports/."""
    os.makedirs(REPORTS_DIR, exist_ok=True)
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Segoe UI", "Arial"]
    plt.rcParams["axes.edgecolor"] = "#CBD5E1"

    # 1. ROC + PR криві 5 архітектур
    specs = [
        ("XGBoost (CardioRisk AI)", "#059669", "-", 2.5, 5),
        ("Tabular ResNet (PyTorch 4-blk)", "#7C3AED", "--", 2.0, 4),
        ("Neural Network (MLP 128-64)", "#D97706", "-.", 1.6, 3),
        ("Random Forest (120 дерев)", "#2563EB", ":", 1.6, 2),
        ("Logistic Regression (Linear)", "#64748B", ":", 1.4, 1),
    ]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.1), dpi=220)
    fig.patch.set_facecolor("white")
    for name, col, ls, lw, zo in specs:
        yp = probs_map[name]
        fpr, tpr, _ = roc_curve(y_test, yp)
        prec, rec, _ = precision_recall_curve(y_test, yp)
        ax1.plot(fpr, tpr, label=f"{name} ({roc_auc_score(y_test, yp):.4f})", color=col, ls=ls, lw=lw, zorder=zo)
        ax2.plot(rec, prec, label=f"{name} ({average_precision_score(y_test, yp):.4f})", color=col, ls=ls, lw=lw, zorder=zo)

    ax1.plot([0, 1], [0, 1], color="#CBD5E1", ls="--", lw=1.0)
    ax1.set_title("ROC-криві порівняння 5 архітектур (тест N = 15 780)", fontsize=12, fontweight="bold")
    ax1.set_xlabel("False Positive Rate")
    ax1.set_ylabel("True Positive Rate (Recall)")
    ax1.grid(True, ls="--", alpha=0.35)
    ax1.legend(loc="lower right", fontsize=8.5)

    ax2.axhline(float(y_test.mean()), color="#94A3B8", ls="--", lw=1.0)
    ax2.set_title("Precision-Recall криві (5 архітектур)", fontsize=12, fontweight="bold")
    ax2.set_xlabel("Повнота (Recall)")
    ax2.set_ylabel("Точність (Precision)")
    ax2.grid(True, ls="--", alpha=0.35)
    ax2.legend(loc="lower left", fontsize=8.5)
    plt.tight_layout(pad=1.3)
    plt.savefig(os.path.join(REPORTS_DIR, "model_roc_pr_5arch.png"), dpi=220)
    plt.close(fig)

    # 2. Латентність XAI та обчислювальна вартість 1 млн запитів
    by_name = {r["name"]: r for r in results}
    fig2, (bx1, bx2) = plt.subplots(1, 2, figsize=(11.5, 4.3), dpi=220)
    fig2.patch.set_facecolor("white")
    bar_items = [
        ("XGBoost\n(TreeSHAP)", by_name["XGBoost (CardioRisk AI)"], "#059669"),
        ("Tabular ResNet\n(KernelSHAP)", by_name["Tabular ResNet (PyTorch 4-blk)"], "#7C3AED"),
        ("MLP 128-64\n(KernelSHAP)", by_name["Neural Network (MLP 128-64)"], "#D97706"),
        ("Random Forest\n(TreeSHAP)", by_name["Random Forest (120 дерев)"], "#2563EB"),
    ]
    y_pos = np.arange(len(bar_items))
    bx1.barh(y_pos, [x[1]["xai_ms"] for x in bar_items], color=[x[2] for x in bar_items], height=0.55)
    bx1.set_xscale("log")
    bx1.set_xlim(0.1, 450)
    bx1.set_yticks(y_pos)
    bx1.set_yticklabels([x[0] for x in bar_items], fontsize=9.5, fontweight="bold")
    bx1.invert_yaxis()
    bx1.set_title("Час XAI на 1 пацієнта (мс, лог)", fontsize=11.5, fontweight="bold")
    bx1.grid(True, axis="x", ls="--", alpha=0.35)
    for i, (_, item, _) in enumerate(bar_items):
        v = item["xai_ms"]
        bx1.text(v * 1.12, i, f" {v:.2f} мс" if v < 10 else f" {v:.1f} мс", va="center", fontsize=9, fontweight="bold")

    bx2.barh(y_pos, [x[1]["op_cost_1m_uah"] for x in bar_items], color=[x[2] for x in bar_items], height=0.55)
    bx2.set_xscale("log")
    bx2.set_xlim(0.25, 1100)
    bx2.set_yticks(y_pos)
    bx2.set_yticklabels(["", "", "", ""])
    bx2.invert_yaxis()
    ax3 = bx2
    ax3.set_title("Вартість 1 млн XAI-запитів (грн, лог)", fontsize=11.5, fontweight="bold")
    ax3.set_xlabel("AWS EC2 c6i.xlarge Frankfurt (8,78 грн/год ≈ $0,194/год)", fontsize=9.5)
    bx2.grid(True, axis="x", ls="--", alpha=0.35)
    for i, (_, item, _) in enumerate(bar_items):
        v, usd = item["op_cost_1m_uah"], item["op_cost_1m_usd"]
        bx2.text(v * 1.12, i, f" {v:.2f} грн (${usd:.2f})" if v < 10 else f" {v:.1f} грн (${usd:.2f})", va="center", fontsize=9, fontweight="bold")

    plt.tight_layout(pad=1.2)
    plt.savefig(os.path.join(REPORTS_DIR, "model_comparison_cost_5arch.png"), dpi=220)
    plt.close(fig2)


def main():
    seed = RESNET_CONFIG["random_seed"]
    np.random.seed(seed)
    torch.manual_seed(seed)

    print("=" * 76)
    print("НАВЧАННЯ PYTORCH TABULAR RESNET ТА ПОРІВНЯННЯ 5 АРХІТЕКТУР")
    print("=" * 76)

    rng = np.random.default_rng(seed)
    X_real = _load_real_cohorts(random_seed=seed)[CLIN_COLS].copy()
    y_real = rng.binomial(1, compute_u_curve_risk_prob(X_real))

    X_tr_real, X_test, y_tr_real, y_test = train_test_split(
        X_real, y_real, test_size=0.20, random_state=seed, stratify=y_real
    )
    X_tail = _generate_boundary_tail_samples(X_tr_real, n_samples=16000, random_seed=seed + 7)
    y_tail = rng.binomial(1, compute_u_curve_risk_prob(X_tail))

    X_train = pd.concat([X_tr_real, X_tail], ignore_index=True)
    y_train = np.concatenate([y_tr_real, y_tail])
    print(f"Вибірка: Train = {len(X_train):,} (63 119 реал. + 16 000 край.) | Test = {len(X_test):,} (чистий)")

    bg_summary = shap.kmeans(X_train.iloc[:300], 10)
    X_test_xai = X_test.iloc[:10]
    results = []
    probs_map = {}

    # 1. Logistic Regression
    t0 = time.perf_counter()
    lr_pipe = Pipeline([("scaler", StandardScaler()), ("lr", LogisticRegression(max_iter=1000, random_state=seed))])
    lr_pipe.fit(X_train, y_train)
    t_lr = time.perf_counter() - t0
    p_lr = lr_pipe.predict_proba(X_test)[:, 1]
    lin_exp = shap.LinearExplainer(lr_pipe.named_steps["lr"], lr_pipe.named_steps["scaler"].transform(X_train.iloc[:300]))
    _ = lin_exp.shap_values(lr_pipe.named_steps["scaler"].transform(X_test.iloc[:20]))
    tx = time.perf_counter()
    _ = lin_exp.shap_values(lr_pipe.named_steps["scaler"].transform(X_test.iloc[:100]))
    xai_lr_ms = (time.perf_counter() - tx) / 100.0 * 1000.0
    m_lr = evaluate_predictions("Logistic Regression (Linear)", y_test, p_lr)
    probs_map[m_lr["name"]] = m_lr.pop("y_prob")
    m_lr.update({"train_s": t_lr, "xai_ms": xai_lr_ms, "xai_method": "LinearSHAP"})
    results.append(m_lr)

    # 2. Random Forest (120)
    t0 = time.perf_counter()
    rf_mod = RandomForestClassifier(n_estimators=120, max_depth=12, min_samples_leaf=8, random_state=seed, n_jobs=-1)
    rf_mod.fit(X_train, y_train)
    t_rf = time.perf_counter() - t0
    p_rf = rf_mod.predict_proba(X_test)[:, 1]
    rf_tree_exp = shap.TreeExplainer(rf_mod)
    _ = rf_tree_exp.shap_values(X_test.iloc[:5])
    tx = time.perf_counter()
    _ = rf_tree_exp.shap_values(X_test.iloc[:50])
    xai_rf_ms = (time.perf_counter() - tx) / 50.0 * 1000.0
    m_rf = evaluate_predictions("Random Forest (120 дерев)", y_test, p_rf)
    probs_map[m_rf["name"]] = m_rf.pop("y_prob")
    m_rf.update({"train_s": t_rf, "xai_ms": xai_rf_ms, "xai_method": "TreeSHAP (точн.)"})
    results.append(m_rf)

    # 3. Baseline MLP (128-64)
    t0 = time.perf_counter()
    mlp_pipe = Pipeline([("scaler", StandardScaler()), ("mlp", MLPClassifier(hidden_layer_sizes=(128, 64), activation="relu", max_iter=35, batch_size=512, early_stopping=True, random_state=seed))])
    mlp_pipe.fit(X_train, y_train)
    t_mlp = time.perf_counter() - t0
    p_mlp = mlp_pipe.predict_proba(X_test)[:, 1]
    mlp_kexp = shap.KernelExplainer(lambda d: mlp_pipe.predict_proba(pd.DataFrame(d, columns=CLIN_COLS))[:, 1], bg_summary)
    _ = mlp_kexp.shap_values(X_test.iloc[:1], nsamples=100, silent=True)
    tx = time.perf_counter()
    _ = mlp_kexp.shap_values(X_test_xai, nsamples=100, silent=True)
    xai_mlp_ms = (time.perf_counter() - tx) / len(X_test_xai) * 1000.0
    m_mlp = evaluate_predictions("Neural Network (MLP 128-64)", y_test, p_mlp)
    probs_map[m_mlp["name"]] = m_mlp.pop("y_prob")
    m_mlp.update({"train_s": t_mlp, "xai_ms": xai_mlp_ms, "xai_method": "KernelSHAP (100)"})
    results.append(m_mlp)

    # 4. PyTorch Tabular ResNet (214 401 параметр)
    t0 = time.perf_counter()
    scaler_res = StandardScaler()
    X_tr_scaled = scaler_res.fit_transform(X_train.values).astype(np.float32)
    X_te_scaled = scaler_res.transform(X_test.values).astype(np.float32)

    X_sub_tr, X_sub_val, y_sub_tr, y_sub_val = train_test_split(
        X_tr_scaled, y_train.astype(np.float32), test_size=0.10, random_state=seed, stratify=y_train
    )
    train_loader = DataLoader(
        TensorDataset(torch.from_numpy(X_sub_tr), torch.from_numpy(y_sub_tr)),
        batch_size=RESNET_CONFIG["batch_size"],
        shuffle=True,
    )

    resnet = TabularResNet(
        in_features=len(CLIN_COLS),
        stem_dim=RESNET_CONFIG["stem_dim"],
        mid_dim=RESNET_CONFIG["mid_dim"],
        head_dim=RESNET_CONFIG["head_dim"],
        d1=RESNET_CONFIG["dropout_res1"],
        d2=RESNET_CONFIG["dropout_res2"],
        dh=RESNET_CONFIG["dropout_head"],
    )
    n_params = sum(p.numel() for p in resnet.parameters() if p.requires_grad)
    optimizer = torch.optim.AdamW(resnet.parameters(), lr=RESNET_CONFIG["lr"], weight_decay=RESNET_CONFIG["weight_decay"])
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=RESNET_CONFIG["epochs"])
    criterion = nn.BCEWithLogitsLoss()

    best_val_loss, best_state, no_imp, epochs_run = float("inf"), None, 0, 0
    X_val_t, y_val_t = torch.from_numpy(X_sub_val), torch.from_numpy(y_sub_val)

    for epoch in range(RESNET_CONFIG["epochs"]):
        resnet.train()
        for xb, yb in train_loader:
            optimizer.zero_grad()
            loss = criterion(resnet(xb), yb)
            loss.backward()
            optimizer.step()
        scheduler.step()
        resnet.eval()
        with torch.no_grad():
            val_loss = float(criterion(resnet(X_val_t), y_val_t).item())
        epochs_run = epoch + 1
        if val_loss < best_val_loss - 1e-4:
            best_val_loss = val_loss
            best_state = {k: v.clone() for k, v in resnet.state_dict().items()}
            no_imp = 0
        else:
            no_imp += 1
            if no_imp >= RESNET_CONFIG["patience"]:
                print(f"[TabularResNet] Рання зупинка на епосі {epochs_run} (best_val_loss = {best_val_loss:.4f})")
                break

    if best_state is not None:
        resnet.load_state_dict(best_state)
    resnet.eval()
    t_res = time.perf_counter() - t0

    with torch.no_grad():
        p_res = torch.sigmoid(resnet(torch.from_numpy(X_te_scaled))).numpy()

    def resnet_predict_proba(arr: np.ndarray) -> np.ndarray:
        sc = scaler_res.transform(np.asarray(arr, dtype=np.float32)).astype(np.float32)
        with torch.no_grad():
            return torch.sigmoid(resnet(torch.from_numpy(sc))).numpy()

    res_kexp = shap.KernelExplainer(resnet_predict_proba, bg_summary)
    _ = res_kexp.shap_values(X_test.iloc[:1], nsamples=100, silent=True)
    tx = time.perf_counter()
    _ = res_kexp.shap_values(X_test_xai, nsamples=100, silent=True)
    xai_res_ms = (time.perf_counter() - tx) / len(X_test_xai) * 1000.0

    m_res = evaluate_predictions("Tabular ResNet (PyTorch 4-blk)", y_test, p_res)
    probs_map[m_res["name"]] = m_res.pop("y_prob")
    m_res.update({"train_s": t_res, "xai_ms": xai_res_ms, "xai_method": "KernelSHAP (100)", "params": int(n_params), "epochs_run": epochs_run})
    results.append(m_res)

    # 5. Основна модель XGBoost (CardioRisk AI)
    mono_clin = {
        "age_years": 1, "gender_male": 1, "height": 0, "weight": 0, "BMI": 0,
        "ap_hi": 0, "ap_lo": 0, "pulse_pressure": 0, "heart_rate": 0, "bp_meds": 1,
        "tot_chol": 0, "ldl_chol": 0, "hdl_chol": 0, "triglycerides": 0,
        "glucose_fasting": 0, "hba1c": 0, "cigs_per_day": 1, "alcohol_status": 1,
        "physical_activity": -1, "resting_ecg": 1, "chest_pain_type": 1, "egfr_renal": -1,
        "family_history": 1,
    }
    t0 = time.perf_counter()
    xgb_mod = XGBClassifier(
        n_estimators=420, max_depth=5, learning_rate=0.035, subsample=0.85,
        colsample_bytree=0.80, min_child_weight=8, gamma=0.04, reg_alpha=0.05,
        reg_lambda=1.2, base_score=0.5, monotone_constraints=mono_clin,
        random_state=seed, eval_metric="logloss", n_jobs=-1,
    )
    xgb_mod.fit(X_train, y_train)
    t_xgb = time.perf_counter() - t0
    p_xgb = xgb_mod.predict_proba(X_test)[:, 1]
    tree_exp = shap.TreeExplainer(xgb_mod)
    _ = tree_exp.shap_values(X_test.iloc[:50])
    tx = time.perf_counter()
    _ = tree_exp.shap_values(X_test.iloc[:1000])
    xai_xgb_ms = (time.perf_counter() - tx) / 1000.0 * 1000.0
    m_xgb = evaluate_predictions("XGBoost (CardioRisk AI)", y_test, p_xgb)
    probs_map[m_xgb["name"]] = m_xgb.pop("y_prob")
    m_xgb.update({"train_s": t_xgb, "xai_ms": xai_xgb_ms, "xai_method": "TreeSHAP (точн.)"})
    results.append(m_xgb)

    # Розрахунок хмарної вартості (AWS EC2 c6i.xlarge eu-central-1 @ $0.194/год, НБУ 45.2543 = 8.78 грн/год)
    usd_hr = RESNET_CONFIG["cloud_usd_per_hr"]
    uah_hr = usd_hr * RESNET_CONFIG["uah_per_usd"]
    for r in results:
        r["train_cost_uah"] = (r["train_s"] / 3600.0) * uah_hr
        r["op_hours_1m"] = (1_000_000 * (r["xai_ms"] / 1000.0)) / 3600.0
        r["op_cost_1m_uah"] = r["op_hours_1m"] * uah_hr
        r["op_cost_1m_usd"] = r["op_hours_1m"] * usd_hr

    # Збереження артефактів нейромережі та бенчмарку у models/
    os.makedirs(MODELS_DIR, exist_ok=True)
    pt_path = os.path.join(MODELS_DIR, "tabular_resnet.pt")
    torch.save({
        "model_state_dict": resnet.state_dict(),
        "config": RESNET_CONFIG,
        "clin_cols": CLIN_COLS,
        "n_params": int(n_params),
        "metrics": m_res,
    }, pt_path)

    scaler_path = os.path.join(MODELS_DIR, "tabular_resnet_scaler.joblib")
    joblib.dump(scaler_res, scaler_path)

    json_path = os.path.join(MODELS_DIR, "nn_benchmark_results.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({
            "cloud_instance": RESNET_CONFIG["cloud_instance"],
            "tariff_usd_hr": usd_hr,
            "uah_per_usd": RESNET_CONFIG["uah_per_usd"],
            "tariff_uah_hr": round(uah_hr, 4),
            "gpu_reference_usd_hr": RESNET_CONFIG["gpu_reference_usd_per_hr"],
            "gpu_reference_uah_hr": round(RESNET_CONFIG["gpu_reference_usd_per_hr"] * RESNET_CONFIG["uah_per_usd"], 4),
            "results": results,
        }, f, ensure_ascii=False, indent=2)

    save_plots(y_test, results, probs_map)

    print("\n" + "-" * 76)
    print(f"{'Модель':<32} | {'ROC-AUC':>7} | {'PR-AUC':>6} | {'Recall':>6} | {'XAI (мс)':>9} | {'1M XAI (грн)':>12}")
    print("-" * 76)
    for r in results:
        print(f"{r['name']:<32} | {r['roc_auc']:7.4f} | {r['pr_auc']:6.4f} | {r['recall']*100:5.2f}% | {r['xai_ms']:9.2f} | {r['op_cost_1m_uah']:11.2f}")
    print("-" * 76)
    print(f"Збережено PyTorch модель -> {pt_path}")
    print(f"Збережено Scaler         -> {scaler_path}")
    print(f"Збережено Метрики        -> {json_path}")


if __name__ == "__main__":
    main()
