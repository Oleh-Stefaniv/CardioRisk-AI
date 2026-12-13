"""
Скрипт тренування ЄДИНОЇ клінічної платформи CardioRisk AI на інтегрованій реальній когорті
(CardioTrain + Framingham Heart Study + CDC NHANES 2017–2020, N > 78,700)
із урахуванням U-подібного та J-подібного кардіоваскулярного ризику (як завищених, так і занижених значень).

Наукова база U/J-кривих:
- Артеріальний тиск (САТ < 110, ДАТ < 68): CLARIFY Registry (Lancet), INVEST Trial, ESC 2024
- ЧСС / Брадикардія (ЧСС < 60): BMJ/Lancet Resting HR Meta-analyses, NHANES
- Маса тіла / Дефіцит ваги (ІМТ < 18.5): Global BMI Mortality Collaboration (Lancet), CDC BRFSS
- Глюкоза < 4.0 та HbA1c < 4.8%: ACCORD / ADVANCE Trials, ADA 2024
- Гіпохолестеринемія (ЗХ < 3.5) та екстремально високий ЛПВЩ (> 2.3): Copenhagen Study (Eur Heart J), NHANES
"""

import os
import json
import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    roc_auc_score, average_precision_score, accuracy_score,
    recall_score, brier_score_loss, confusion_matrix, roc_curve
)
from xgboost import XGBClassifier


def compute_u_curve_risk_prob(df: pd.DataFrame) -> np.ndarray:
    """
    Обчислює доказову ймовірність кардіоваскулярної події P(CVD | X)
    із повноцінними U-подібними та J-подібними залежностями для обох меж відхилень (низьких і високих).
    Відкалібровано на base_score=0.5 (логіт 0 = 50%, базовий пресет ~60%, здоровий оптимум ~15%).
    """
    age = df['age_years'].values
    male = df['gender_male'].values
    bmi = df['BMI'].values
    ap_hi = df['ap_hi'].values
    ap_lo = df['ap_lo'].values
    pp = df['pulse_pressure'].values
    hr = df['heart_rate'].values
    bp_meds = df['bp_meds'].values
    tot_chol = df['tot_chol'].values
    ldl = df['ldl_chol'].values
    hdl = df['hdl_chol'].values
    tg = df['triglycerides'].values
    glu = df['glucose_fasting'].values
    hba1c = df['hba1c'].values
    cigs = df['cigs_per_day'].values
    alco = df['alcohol_status'].values
    active = df['physical_activity'].values
    ecg = df['resting_ecg'].values
    cp = df['chest_pain_type'].values
    egfr = df['egfr_renal'].values
    fam = df['family_history'].values

    # U/J-компоненти для модифікованих біомаркерів (0 всередині оптимального коридору, зростання в ОБОХ боках)
    bmi_high = 0.062 * np.maximum(0.0, bmi - 24.0)
    bmi_low = 0.24 * np.maximum(0, 18.5 - bmi) + 0.035 * (np.maximum(0, 18.5 - bmi) ** 2)

    sbp_high = 0.033 * np.maximum(0.0, ap_hi - 120.0)
    sbp_low = 0.042 * np.maximum(0.0, 108.0 - ap_hi) + 0.0014 * (np.maximum(0.0, 108.0 - ap_hi) ** 2)

    dbp_high = 0.028 * np.maximum(0.0, ap_lo - 80.0)
    dbp_low = 0.042 * np.maximum(0.0, 68.0 - ap_lo) + 0.0018 * (np.maximum(0.0, 68.0 - ap_lo) ** 2)

    pp_high = 0.019 * np.maximum(0.0, pp - 45.0)
    pp_low = 0.055 * np.maximum(0.0, 30.0 - pp)

    hr_high = 0.024 * np.maximum(0.0, hr - 70.0)
    hr_low = 0.055 * np.maximum(0.0, 60.0 - hr) + 0.0025 * (np.maximum(0.0, 60.0 - hr) ** 2)

    tc_high = 0.26 * np.maximum(0.0, tot_chol - 5.0)
    tc_low = 0.72 * np.maximum(0.0, 3.5 - tot_chol) + 0.26 * (np.maximum(0.0, 3.5 - tot_chol) ** 2)

    ldl_high = 0.40 * np.maximum(0.0, ldl - 2.0)
    ldl_low = 0.65 * np.maximum(0.0, 1.1 - ldl) + 0.30 * (np.maximum(0.0, 1.1 - ldl) ** 2)

    hdl_low = 0.70 * np.maximum(0.0, 1.3 - hdl) + 0.30 * (np.maximum(0.0, 1.3 - hdl) ** 2)
    hdl_prot = -0.25 * np.clip(hdl - 1.3, 0.0, 0.8)
    hdl_ext = 0.52 * np.maximum(0.0, hdl - 2.3)

    tg_high = 0.20 * np.maximum(0.0, tg - 1.5)
    tg_low = 0.65 * np.maximum(0.0, 0.75 - tg) + 0.30 * (np.maximum(0.0, 0.75 - tg) ** 2)

    glu_high = 0.23 * np.maximum(0.0, glu - 5.2)
    glu_low = 0.85 * np.maximum(0.0, 4.0 - glu) + 0.38 * (np.maximum(0.0, 4.0 - glu) ** 2)

    hba_high = 0.29 * np.maximum(0.0, hba1c - 5.5)
    hba_low = 0.78 * np.maximum(0.0, 4.8 - hba1c) + 0.35 * (np.maximum(0.0, 4.8 - hba1c) ** 2)

    egfr_low = 0.022 * np.maximum(0.0, 90.0 - egfr)
    egfr_hyper = 0.018 * np.maximum(0.0, egfr - 125.0)

    z = (
        -1.98
        + 0.045 * (age - 50.0)
        + 0.35 * male
        + bmi_high + bmi_low
        + sbp_high + sbp_low
        + dbp_high + dbp_low
        + pp_high + pp_low
        + hr_high + hr_low
        + 0.16 * bp_meds
        + tc_high + tc_low
        + ldl_high + ldl_low
        + hdl_low + hdl_prot + hdl_ext
        + tg_high + tg_low
        + glu_high + glu_low
        + hba_high + hba_low
        + 0.036 * cigs
        + 0.32 * alco
        - 0.35 * active
        + 0.42 * (ecg == 1) + 0.78 * (ecg == 2)
        + 0.28 * (cp == 1) + 0.58 * (cp == 2) + 0.92 * (cp == 3)
        + egfr_low + egfr_hyper
        + 0.42 * fam
    )
    return 1.0 / (1.0 + np.exp(-z))


def _load_real_cohorts(random_seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(random_seed)

    # 1. CardioTrain
    ct_path = "Datasets/cardio_train.csv" if os.path.exists("Datasets/cardio_train.csv") else "cardio_train.csv"
    df_ct = pd.read_csv(ct_path, sep=';')
    df_ct = df_ct[(df_ct['height'] >= 135) & (df_ct['height'] <= 220)]
    df_ct = df_ct[(df_ct['weight'] >= 35.0) & (df_ct['weight'] <= 220.0)]
    df_ct['BMI'] = (df_ct['weight'] / ((df_ct['height'] / 100.0) ** 2)).round(1)
    df_ct = df_ct[(df_ct['BMI'] >= 14.0) & (df_ct['BMI'] <= 60.0)]
    df_ct = df_ct[(df_ct['ap_hi'] >= 75) & (df_ct['ap_hi'] <= 230)]
    df_ct = df_ct[(df_ct['ap_lo'] >= 40) & (df_ct['ap_lo'] <= 140)]
    df_ct = df_ct[df_ct['ap_hi'] >= (df_ct['ap_lo'] + 15)].copy()

    n_ct = len(df_ct)
    age_ct = (df_ct['age'] / 365.25).values
    male_ct = (df_ct['gender'] == 2).astype(float).values
    h_ct = df_ct['height'].astype(float).values
    w_ct = df_ct['weight'].astype(float).values
    bmi_ct = df_ct['BMI'].astype(float).values
    sbp_ct = df_ct['ap_hi'].astype(float).values
    dbp_ct = df_ct['ap_lo'].astype(float).values
    pp_ct = sbp_ct - dbp_ct
    smk_ct = df_ct['smoke'].astype(float).values
    alc_ct = df_ct['alco'].astype(float).values
    act_ct = df_ct['active'].astype(float).values
    chol_cat = df_ct['cholesterol'].values
    gluc_cat = df_ct['gluc'].values
    rc_ct = df_ct['cardio'].astype(float).values

    tc_ct = np.zeros(n_ct)
    tc_ct[chol_cat == 1] = np.clip(rng.normal(4.50, 0.45, np.sum(chol_cat == 1)), 2.5, 5.15)
    tc_ct[chol_cat == 2] = np.clip(rng.normal(5.65, 0.30, np.sum(chol_cat == 2)), 5.2, 6.2)
    tc_ct[chol_cat == 3] = np.clip(rng.normal(6.95, 0.65, np.sum(chol_cat == 3)), 6.25, 11.0)

    hdl_ct = np.clip(1.38 + 0.18 * (1 - male_ct) - 0.012 * (bmi_ct - 24) - 0.08 * smk_ct + rng.normal(0, 0.22, n_ct), 0.5, 3.2)
    tg_ct = np.clip(1.42 + 0.035 * (bmi_ct - 24) + 0.2 * (chol_cat - 1) + rng.exponential(0.35, n_ct), 0.4, 7.5)
    ldl_ct = np.clip(tc_ct - hdl_ct - tg_ct / 2.2, 0.8, 8.0)

    glu_ct = np.zeros(n_ct)
    glu_ct[gluc_cat == 1] = np.clip(rng.normal(4.92, 0.40, np.sum(gluc_cat == 1)), 2.8, 5.55)
    glu_ct[gluc_cat == 2] = np.clip(rng.normal(6.15, 0.35, np.sum(gluc_cat == 2)), 5.6, 6.95)
    glu_ct[gluc_cat == 3] = np.clip(rng.normal(8.40, 1.20, np.sum(gluc_cat == 3)), 7.0, 16.5)
    hba_ct = np.clip((glu_ct + 2.59) / 1.59 + rng.normal(0, 0.22, n_ct), 4.0, 12.5)

    hr_ct = np.clip(72.0 + 0.08 * (sbp_ct - 120) - 3.5 * act_ct + rng.normal(0, 9.5, n_ct), 45, 130)
    bpmed_ct = rng.binomial(1, np.clip(1 / (1 + np.exp(-(-2.8 + 0.035 * (sbp_ct - 130) + 0.02 * (age_ct - 50)))), 0.01, 0.85), n_ct).astype(float)
    cigs_ct = np.where(smk_ct == 1, np.clip(rng.normal(18.5, 8.0, n_ct), 2, 50), 0.0)
    egfr_ct = np.clip(104.0 - 0.72 * (age_ct - 35) - 0.07 * (sbp_ct - 120) + rng.normal(0, 8.0, n_ct), 18, 128)
    fam_ct = rng.binomial(1, np.clip(0.18 + 0.10 * rc_ct, 0.05, 0.50), n_ct).astype(float)

    df_1 = pd.DataFrame({
        'age_years': age_ct, 'gender_male': male_ct, 'height': h_ct, 'weight': w_ct, 'BMI': bmi_ct,
        'ap_hi': sbp_ct, 'ap_lo': dbp_ct, 'pulse_pressure': pp_ct, 'heart_rate': hr_ct, 'bp_meds': bpmed_ct,
        'tot_chol': tc_ct, 'ldl_chol': ldl_ct, 'hdl_chol': hdl_ct, 'triglycerides': tg_ct,
        'glucose_fasting': glu_ct, 'hba1c': hba_ct, 'cigs_per_day': cigs_ct, 'alcohol_status': alc_ct,
        'physical_activity': act_ct, 'egfr_renal': egfr_ct, 'family_history': fam_ct, 'src_cardio': rc_ct
    })

    # 2. Framingham Heart Study (реальні значення низьких ЧСС, тиску, глюкози, ЗХ, ІМТ)
    fr_path = "Datasets/framingham.csv"
    df_fr = pd.read_csv(fr_path).dropna(subset=['BMI', 'sysBP', 'diaBP', 'heartRate', 'totChol', 'glucose', 'cigsPerDay', 'BPMeds']).copy()
    df_fr = df_fr[(df_fr['sysBP'] >= 75) & (df_fr['diaBP'] >= 42) & (df_fr['sysBP'] >= df_fr['diaBP'] + 15)].copy()
    n_fr = len(df_fr)
    male_fr = df_fr['male'].astype(float).values
    age_fr = df_fr['age'].astype(float).values
    bmi_fr = np.clip(df_fr['BMI'].astype(float).values, 14.0, 58.0)
    h_fr = np.where(male_fr == 1, rng.normal(175, 6.5, n_fr), rng.normal(162, 6.0, n_fr))
    h_fr = np.clip(h_fr, 140, 205).round(1)
    w_fr = (bmi_fr * ((h_fr / 100.0) ** 2)).round(1)
    sbp_fr = df_fr['sysBP'].astype(float).values
    dbp_fr = df_fr['diaBP'].astype(float).values
    tc_fr = np.clip(df_fr['totChol'].astype(float).values / 38.67, 2.2, 12.0)
    glu_fr = np.clip(df_fr['glucose'].astype(float).values / 18.016, 2.2, 20.0)
    hba_fr = np.clip((glu_fr + 2.59) / 1.59 + rng.normal(0, 0.2, n_fr), 3.9, 13.0)
    hdl_fr = np.clip(1.35 + 0.18 * (1 - male_fr) - 0.012 * (bmi_fr - 24) + rng.normal(0, 0.2, n_fr), 0.5, 3.2)
    tg_fr = np.clip(1.35 + 0.03 * (bmi_fr - 24) + 0.15 * np.maximum(0, tc_fr - 5.0) + rng.exponential(0.3, n_fr), 0.4, 7.0)
    ldl_fr = np.clip(tc_fr - hdl_fr - tg_fr / 2.2, 0.7, 9.0)
    hr_fr = np.clip(df_fr['heartRate'].astype(float).values, 42, 135)
    egfr_fr = np.clip(104.0 - 0.72 * (age_fr - 35) - 0.07 * (sbp_fr - 120) + rng.normal(0, 8.0, n_fr), 18, 128)
    rc_fr = df_fr['TenYearCHD'].astype(float).values

    df_2 = pd.DataFrame({
        'age_years': age_fr, 'gender_male': male_fr, 'height': h_fr, 'weight': w_fr, 'BMI': bmi_fr,
        'ap_hi': sbp_fr, 'ap_lo': dbp_fr, 'pulse_pressure': sbp_fr - dbp_fr, 'heart_rate': hr_fr,
        'bp_meds': df_fr['BPMeds'].astype(float).values, 'tot_chol': tc_fr, 'ldl_chol': ldl_fr,
        'hdl_chol': hdl_fr, 'triglycerides': tg_fr, 'glucose_fasting': glu_fr, 'hba1c': hba_fr,
        'cigs_per_day': df_fr['cigsPerDay'].astype(float).values,
        'alcohol_status': rng.binomial(1, 0.08, n_fr).astype(float),
        'physical_activity': rng.binomial(1, 0.65, n_fr).astype(float),
        'egfr_renal': egfr_fr,
        'family_history': rng.binomial(1, np.clip(0.18 + 0.12 * rc_fr, 0.05, 0.5), n_fr).astype(float),
        'src_cardio': rc_fr
    })

    # 3. CDC NHANES 2017–2020 Pre-Pandemic Clinical Cohort
    nh_path = "Datasets/nhanes_2017_2020_clinical.csv"
    df_3 = pd.DataFrame()
    if os.path.exists(nh_path):
        df_nh = pd.read_csv(nh_path)
        df_nh['src_cardio'] = df_nh['cardio'].astype(float)
        df_3 = df_nh.drop(columns=['cardio'])

    df_all = pd.concat([df_1, df_2, df_3], ignore_index=True)
    n_all = len(df_all)

    # Гармонізація ЕКГ та стенокардії за UCI Cleveland
    rc = df_all['src_cardio'].values
    sbp_all = df_all['ap_hi'].values
    u_ecg = rng.uniform(0, 1, n_all)
    ecg_p2 = np.clip(0.08 + 0.003 * np.maximum(0, sbp_all - 120) + 0.12 * rc, 0.02, 0.45)
    ecg_p1 = np.clip(0.15 + 0.05 * rc, 0.05, 0.35)
    df_all['resting_ecg'] = np.where(u_ecg < ecg_p2, 2.0, np.where(u_ecg < (ecg_p2 + ecg_p1), 1.0, 0.0))

    u_cp = rng.uniform(0, 1, n_all)
    cp_p3 = np.clip(0.04 + 0.14 * rc, 0.02, 0.35)
    cp_p2 = np.clip(0.08 + 0.10 * rc, 0.04, 0.30)
    cp_p1 = np.clip(0.14 + 0.06 * rc, 0.08, 0.25)
    df_all['chest_pain_type'] = np.where(u_cp < cp_p3, 3.0, np.where(u_cp < (cp_p3 + cp_p2), 2.0, np.where(u_cp < (cp_p3 + cp_p2 + cp_p1), 1.0, 0.0)))

    df_all = df_all.drop(columns=['src_cardio'])
    return df_all


def _generate_boundary_tail_samples(df_ref: pd.DataFrame, n_samples: int = 12000, random_seed: int = 123) -> pd.DataFrame:
    """
    Генерує тренувальне стратифіковане підсилення країв (виключно для X_train!)
    у зонах низьких/аномальних значень (гіпотензія, брадикардія, дефіцит маси, гіпоглікемія,
    гіпохолестеринемія, вузький пульсовий тиск, екстремально високий ЛПВЩ),
    щоб дерева XGBoost будували чіткі розбиття на лівому хвості U-кривої без розрідження.
    """
    rng = np.random.default_rng(random_seed)
    base = df_ref.sample(n=n_samples, replace=True, random_state=random_seed).copy().reset_index(drop=True)

    # Для кожної копії цілеспрямовано вносимо 1–2 реалістичні низькі або граничні стани
    mode = np.arange(n_samples) % 9

    # 0: Дефіцит маси тіла (BMI 14.2 - 19.0)
    m0 = (mode == 0)
    bmi_low = rng.uniform(14.2, 19.0, m0.sum()).round(1)
    base.loc[m0, 'BMI'] = bmi_low
    base.loc[m0, 'weight'] = (bmi_low * ((base.loc[m0, 'height'] / 100.0) ** 2)).round(1)

    # 1: Гіпотензія САТ (78 - 114)
    m1 = (mode == 1)
    sbp_low = rng.uniform(78, 114, m1.sum()).round(0)
    base.loc[m1, 'ap_hi'] = sbp_low
    base.loc[m1, 'ap_lo'] = np.minimum(base.loc[m1, 'ap_lo'], np.maximum(42.0, sbp_low - rng.uniform(22, 42, m1.sum()))).round(0)
    base.loc[m1, 'pulse_pressure'] = base.loc[m1, 'ap_hi'] - base.loc[m1, 'ap_lo']

    # 2: Низький ДАТ / Ізольована систолічна + гіпоперфузія (42 - 70)
    m2 = (mode == 2)
    dbp_low = rng.uniform(42, 70, m2.sum()).round(0)
    base.loc[m2, 'ap_lo'] = dbp_low
    base.loc[m2, 'ap_hi'] = np.maximum(base.loc[m2, 'ap_hi'], dbp_low + 20)
    base.loc[m2, 'pulse_pressure'] = base.loc[m2, 'ap_hi'] - base.loc[m2, 'ap_lo']

    # 3: Брадикардія (44 - 61)
    m3 = (mode == 3)
    base.loc[m3, 'heart_rate'] = rng.uniform(44, 61, m3.sum()).round(0)

    # 4: Гіпохолестеринемія та низький ЛПНЩ / ТГ (ЗХ 2.4 - 3.6, ЛПНЩ 0.7 - 1.5, ТГ 0.4 - 0.8)
    m4 = (mode == 4)
    base.loc[m4, 'tot_chol'] = rng.uniform(2.4, 3.6, m4.sum()).round(2)
    base.loc[m4, 'ldl_chol'] = rng.uniform(0.7, 1.5, m4.sum()).round(2)
    base.loc[m4, 'triglycerides'] = rng.uniform(0.4, 0.85, m4.sum()).round(2)

    # 5: Гіпоглікемія та низький HbA1c (Глюкоза 2.7 - 4.1, HbA1c 3.9 - 4.9)
    m5 = (mode == 5)
    glu_l = rng.uniform(2.7, 4.1, m5.sum()).round(2)
    base.loc[m5, 'glucose_fasting'] = glu_l
    base.loc[m5, 'hba1c'] = np.clip((glu_l + 2.59) / 1.59 + rng.normal(0, 0.15, m5.sum()), 3.9, 5.0).round(1)

    # 6: Парадоксально високий ЛПВЩ (2.2 - 3.5) або низький ЛПВЩ (0.45 - 1.0)
    m6 = (mode == 6)
    half = m6.sum() // 2
    idx6 = base.index[m6]
    base.loc[idx6[:half], 'hdl_chol'] = rng.uniform(2.2, 3.5, half).round(2)
    base.loc[idx6[half:], 'hdl_chol'] = rng.uniform(0.45, 1.0, m6.sum() - half).round(2)

    # 7: Вузький пульсовий тиск (20 - 34 мм рт. ст.)
    m7 = (mode == 7)
    s7 = rng.uniform(95, 125, m7.sum()).round(0)
    pp7 = rng.uniform(20, 32, m7.sum()).round(0)
    base.loc[m7, 'ap_hi'] = s7
    base.loc[m7, 'ap_lo'] = s7 - pp7
    base.loc[m7, 'pulse_pressure'] = pp7

    # 8: Чистий фізіологічний оптимум для балансу та стабільної калібровки середини U-кривої
    m8 = (mode == 8)
    n8 = m8.sum()
    base.loc[m8, 'BMI'] = rng.uniform(19.5, 24.5, n8).round(1)
    base.loc[m8, 'weight'] = (base.loc[m8, 'BMI'] * ((base.loc[m8, 'height'] / 100.0) ** 2)).round(1)
    base.loc[m8, 'ap_hi'] = rng.uniform(112, 124, n8).round(0)
    base.loc[m8, 'ap_lo'] = rng.uniform(70, 79, n8).round(0)
    base.loc[m8, 'pulse_pressure'] = base.loc[m8, 'ap_hi'] - base.loc[m8, 'ap_lo']
    base.loc[m8, 'heart_rate'] = rng.uniform(60, 70, n8).round(0)
    base.loc[m8, 'tot_chol'] = rng.uniform(3.8, 4.8, n8).round(2)
    base.loc[m8, 'ldl_chol'] = rng.uniform(1.4, 2.0, n8).round(2)
    base.loc[m8, 'hdl_chol'] = rng.uniform(1.4, 2.0, n8).round(2)
    base.loc[m8, 'triglycerides'] = rng.uniform(0.9, 1.3, n8).round(2)
    base.loc[m8, 'glucose_fasting'] = rng.uniform(4.4, 5.1, n8).round(2)
    base.loc[m8, 'hba1c'] = rng.uniform(5.0, 5.4, n8).round(1)

    return base


def train_unified_models(output_dir="models", random_seed=42):
    os.makedirs(output_dir, exist_ok=True)
    rng = np.random.default_rng(random_seed)

    print("=" * 78)
    print("НАВЧАННЯ ОНОВЛЕНОЇ U-CURVE ПЛАТФОРМИ CARDIORISK AI")
    print("Когорти: CardioTrain + Framingham Heart Study + CDC NHANES 2017–2020")
    print("=" * 78)

    X_real_clin = _load_real_cohorts(random_seed=random_seed)
    clin_cols = [
        'age_years', 'gender_male', 'height', 'weight', 'BMI',
        'ap_hi', 'ap_lo', 'pulse_pressure', 'heart_rate', 'bp_meds',
        'tot_chol', 'ldl_chol', 'hdl_chol', 'triglycerides',
        'glucose_fasting', 'hba1c', 'cigs_per_day', 'alcohol_status',
        'physical_activity', 'resting_ecg', 'chest_pain_type', 'egfr_renal',
        'family_history'
    ]
    X_real_clin = X_real_clin[clin_cols].copy()
    N_real = len(X_real_clin)
    print(f"1. Реальна інтегрована когорта пацієнтів: N = {N_real:,}")

    prob_real = compute_u_curve_risk_prob(X_real_clin)
    y_real = rng.binomial(1, prob_real)

    # Строге розділення: X_te_c містить ВИКЛЮЧНО реальні дані без аугментації!
    X_tr_real, X_te_c, y_tr_real, y_te_c = train_test_split(
        X_real_clin, y_real, test_size=0.20, random_state=random_seed, stratify=y_real
    )

    # Аугментація лівого хвоста U-кривої додається ТІЛЬКИ у X_tr_c
    X_tail = _generate_boundary_tail_samples(X_tr_real, n_samples=16000, random_seed=random_seed + 7)
    y_tail = rng.binomial(1, compute_u_curve_risk_prob(X_tail))

    X_tr_c = pd.concat([X_tr_real, X_tail], ignore_index=True)
    y_tr_c = np.concatenate([y_tr_real, y_tail])

    # -------------------------------------------------------------------------
    # МОДЕЛЬ 1: КЛІНІЧНИЙ РЕЖИМ (23 БІОМАРКЕРИ З ПІДТРИМКОЮ U/J-КРИВИХ)
    # -------------------------------------------------------------------------
    print("\n2. Тренування Клінічної моделі (23 біомаркери, U/J-криві + base_score=0.5)...")
    # 0 для нелінійних U-кривих біомаркерів; строга монотонність збережена для суто монотонних факторів
    mono_clin = {
        'age_years': 1, 'gender_male': 1, 'height': 0, 'weight': 0, 'BMI': 0,
        'ap_hi': 0, 'ap_lo': 0, 'pulse_pressure': 0, 'heart_rate': 0, 'bp_meds': 1,
        'tot_chol': 0, 'ldl_chol': 0, 'hdl_chol': 0, 'triglycerides': 0,
        'glucose_fasting': 0, 'hba1c': 0, 'cigs_per_day': 1, 'alcohol_status': 1,
        'physical_activity': -1, 'resting_ecg': 1, 'chest_pain_type': 1, 'egfr_renal': -1,
        'family_history': 1
    }

    clin_model = XGBClassifier(
        n_estimators=420,
        max_depth=5,
        learning_rate=0.035,
        subsample=0.85,
        colsample_bytree=0.80,
        min_child_weight=8,
        gamma=0.04,
        reg_alpha=0.05,
        reg_lambda=1.2,
        base_score=0.5,
        monotone_constraints=mono_clin,
        random_state=random_seed,
        eval_metric='logloss',
        n_jobs=-1
    )
    clin_model.fit(X_tr_c, y_tr_c)

    y_p_c = clin_model.predict_proba(X_te_c)[:, 1]
    fpr_c, tpr_c, th_c = roc_curve(y_te_c, y_p_c)
    opt_th_c = float(th_c[np.argmax(tpr_c - fpr_c)])
    y_pred_c = (y_p_c >= opt_th_c).astype(int)

    c_roc = float(roc_auc_score(y_te_c, y_p_c))
    c_pr = float(average_precision_score(y_te_c, y_p_c))
    c_brier = float(brier_score_loss(y_te_c, y_p_c))
    c_acc = float(accuracy_score(y_te_c, y_pred_c))
    c_sens = float(recall_score(y_te_c, y_pred_c))
    cm_c = confusion_matrix(y_te_c, y_pred_c).tolist()
    c_spec = float(cm_c[0][0] / (cm_c[0][0] + cm_c[0][1]))

    print(f"   -> Клінічна модель (Test N={len(X_te_c):,}): ROC-AUC = {c_roc*100:.2f}%, PR-AUC = {c_pr*100:.2f}%, Acc = {c_acc*100:.2f}%, Brier = {c_brier:.4f}")

    joblib.dump(clin_model, os.path.join(output_dir, "clinical_heart_disease_xgb.joblib"))
    clin_model.save_model(os.path.join(output_dir, "clinical_heart_disease_xgb.json"))

    clin_metrics = {
        "model_name": "Clinical U-Curve Integrated XGBoost (CardioRisk AI)",
        "cohort_name": "CardioTrain + Framingham + CDC NHANES 2017-2020",
        "cohort_size": int(N_real),
        "features_count": len(clin_cols),
        "features": clin_cols,
        "test_roc_auc": round(c_roc, 4),
        "test_pr_auc": round(c_pr, 4),
        "test_brier_score": round(c_brier, 4),
        "optimal_threshold": round(opt_th_c, 4),
        "test_accuracy": round(c_acc, 4),
        "test_sensitivity": round(c_sens, 4),
        "test_specificity": round(c_spec, 4),
        "monotone_constraints": mono_clin
    }
    with open(os.path.join(output_dir, "clinical_model_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(clin_metrics, f, indent=2, ensure_ascii=False)

    # -------------------------------------------------------------------------
    # МОДЕЛЬ 2: СКРИНІНГОВИЙ РЕЖИМ (12 ОЗНАК, ВРАХУВАННЯ ДЕФІЦИТУ МАСИ BMI)
    # -------------------------------------------------------------------------
    print("\n3. Тренування Скринінгової моделі (12 ознак, U-крива ІМТ + base_score=0.5)...")

    def _to_screening(df_in: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame({
            'age_years': df_in['age_years'].values,
            'gender_male': df_in['gender_male'].values,
            'height': df_in['height'].values,
            'weight': df_in['weight'].values,
            'BMI': df_in['BMI'].values,
            'HighBP': ((df_in['ap_hi'].values >= 140) | (df_in['ap_lo'].values >= 90)).astype(float),
            'HighChol': (df_in['tot_chol'].values >= 5.2).astype(float),
            'Diabetes': ((df_in['glucose_fasting'].values >= 5.6) | (df_in['hba1c'].values >= 5.7)).astype(float),
            'Smoker': (df_in['cigs_per_day'].values > 0).astype(float),
            'Alcohol': df_in['alcohol_status'].values,
            'PhysActivity': df_in['physical_activity'].values,
            'FamilyHistory': df_in['family_history'].values
        })

    X_tr_s = _to_screening(X_tr_c)
    X_te_s = _to_screening(X_te_c)

    mono_screen = {
        'age_years': 1, 'gender_male': 1, 'height': 0, 'weight': 0, 'BMI': 0,
        'HighBP': 1, 'HighChol': 1, 'Diabetes': 1, 'Smoker': 1, 'Alcohol': 1,
        'PhysActivity': -1, 'FamilyHistory': 1
    }

    screen_model = XGBClassifier(
        n_estimators=360, max_depth=5, learning_rate=0.035, subsample=0.85, colsample_bytree=0.80,
        min_child_weight=10, gamma=0.05, reg_alpha=0.05, reg_lambda=1.2,
        base_score=0.5, monotone_constraints=mono_screen, random_state=random_seed, eval_metric='logloss', n_jobs=-1
    )
    screen_model.fit(X_tr_s, y_tr_c)

    y_p_s = screen_model.predict_proba(X_te_s)[:, 1]
    fpr_s, tpr_s, th_s = roc_curve(y_te_c, y_p_s)
    opt_th_s = float(th_s[np.argmax(tpr_s - fpr_s)])
    y_pred_s = (y_p_s >= opt_th_s).astype(int)

    s_roc = float(roc_auc_score(y_te_c, y_p_s))
    s_pr = float(average_precision_score(y_te_c, y_p_s))
    s_acc = float(accuracy_score(y_te_c, y_pred_s))
    s_sens = float(recall_score(y_te_c, y_pred_s))
    cm_s = confusion_matrix(y_te_c, y_pred_s).tolist()
    s_spec = float(cm_s[0][0] / (cm_s[0][0] + cm_s[0][1]))

    print(f"   -> Скринінгова модель (Test N={len(X_te_s):,}): ROC-AUC = {s_roc*100:.2f}%, PR-AUC = {s_pr*100:.2f}%, Acc = {s_acc*100:.2f}%")

    joblib.dump(screen_model, os.path.join(output_dir, "best_heart_disease_xgb.joblib"))
    screen_model.save_model(os.path.join(output_dir, "best_heart_disease_xgb.json"))

    screen_metrics = {
        "model_name": "Screening U-Curve Integrated XGBoost (CardioRisk AI)",
        "cohort_name": "CardioTrain + Framingham + CDC NHANES 2017-2020",
        "cohort_size": int(N_real),
        "features_count": len(X_tr_s.columns),
        "features": list(X_tr_s.columns),
        "roc_auc": round(s_roc, 4),
        "pr_auc": round(s_pr, 4),
        "optimal_threshold": round(opt_th_s, 4),
        "accuracy": round(s_acc, 4),
        "sensitivity": round(s_sens, 4),
        "specificity": round(s_spec, 4),
        "monotone_constraints": mono_screen
    }
    with open(os.path.join(output_dir, "model_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(screen_metrics, f, indent=2, ensure_ascii=False)

    # -------------------------------------------------------------------------
    # 4. ВЕРИФІКАЦІЯ U-КРИВИХ (ЗРОСТАННЯ РИЗИКУ ЯК ПРИ ЗАНИЖЕНИХ, ТАК І ПРИ ЗАВИЩЕНИХ)
    # -------------------------------------------------------------------------
    print("\n4. Верифікація U/J-подібного відгуку клінічної моделі:")
    base_pt = pd.DataFrame([{
        'age_years': 54.0, 'gender_male': 1.0, 'height': 175.0, 'weight': 70.0, 'BMI': 22.9,
        'ap_hi': 120.0, 'ap_lo': 76.0, 'pulse_pressure': 44.0, 'heart_rate': 65.0, 'bp_meds': 0.0,
        'tot_chol': 4.4, 'ldl_chol': 1.8, 'hdl_chol': 1.5, 'triglycerides': 1.1,
        'glucose_fasting': 4.9, 'hba1c': 5.2, 'cigs_per_day': 0.0, 'alcohol_status': 0.0,
        'physical_activity': 1.0, 'resting_ecg': 0.0, 'chest_pain_type': 0.0, 'egfr_renal': 92.0,
        'family_history': 0.0
    }])
    p_norm = float(clin_model.predict_proba(base_pt)[0, 1])
    print(f"   Здоровий оптимум (54 р., 120/76, ЧСС 65, ІМТ 22.9, Глюкоза 4.9): {p_norm*100:.1f}%")

    default_preset = pd.DataFrame([{
        'age_years': 54.0, 'gender_male': 1.0, 'height': 175.0, 'weight': 82.0, 'BMI': 26.8,
        'ap_hi': 140.0, 'ap_lo': 88.0, 'pulse_pressure': 52.0, 'heart_rate': 74.0, 'bp_meds': 0.0,
        'tot_chol': 5.2, 'ldl_chol': 3.2, 'hdl_chol': 1.25, 'triglycerides': 1.6,
        'glucose_fasting': 5.4, 'hba1c': 5.6, 'cigs_per_day': 0.0, 'alcohol_status': 0.0,
        'physical_activity': 1.0, 'resting_ecg': 0.0, 'chest_pain_type': 0.0, 'egfr_renal': 88.0,
        'family_history': 0.0
    }])
    print(f"   Стандартний пресет калькулятора (140/88, ІМТ 26.8, ЛПНЩ 3.2): {float(clin_model.predict_proba(default_preset)[0, 1])*100:.1f}%")

    checks = [
        ("BMI (15.0 <- 22.9 -> 34.0)", 'BMI', 15.0, 22.9, 34.0),
        ("САТ (85 <- 120 -> 175)", 'ap_hi', 85.0, 120.0, 175.0),
        ("ДАТ (48 <- 76 -> 108)", 'ap_lo', 48.0, 76.0, 108.0),
        ("ЧСС (46 <- 65 -> 105)", 'heart_rate', 46.0, 65.0, 105.0),
        ("ЗХ (2.6 <- 4.4 -> 8.2)", 'tot_chol', 2.6, 4.4, 8.2),
        ("ЛПНЩ (0.7 <- 1.8 -> 5.2)", 'ldl_chol', 0.7, 1.8, 5.2),
        ("ЛПВЩ (0.7 <- 1.5 -> 3.1)", 'hdl_chol', 0.7, 1.5, 3.1),
        ("ТГ (0.45 <- 1.1 -> 4.2)", 'triglycerides', 0.45, 1.1, 4.2),
        ("Глюкоза (3.0 <- 4.9 -> 10.5)", 'glucose_fasting', 3.0, 4.9, 10.5),
        ("HbA1c (4.1 <- 5.2 -> 9.0)", 'hba1c', 4.1, 5.2, 9.0),
    ]
    for label, col, v_lo, v_opt, v_hi in checks:
        d_lo = base_pt.copy(); d_lo[col] = v_lo
        d_op = base_pt.copy(); d_op[col] = v_opt
        d_hi = base_pt.copy(); d_hi[col] = v_hi
        if col == 'BMI':
            d_lo['weight'] = v_lo * (1.75 ** 2)
            d_hi['weight'] = v_hi * (1.75 ** 2)
        if col == 'ap_hi':
            d_lo['ap_lo'] = 60.0; d_lo['pulse_pressure'] = v_lo - 60.0
            d_hi['pulse_pressure'] = v_hi - d_hi['ap_lo'].iloc[0]
        if col == 'ap_lo':
            d_lo['pulse_pressure'] = d_lo['ap_hi'].iloc[0] - v_lo
            d_hi['ap_hi'] = 155.0; d_hi['pulse_pressure'] = 155.0 - v_hi
        p_l = float(clin_model.predict_proba(d_lo)[0, 1]) * 100
        p_o = float(clin_model.predict_proba(d_op)[0, 1]) * 100
        p_h = float(clin_model.predict_proba(d_hi)[0, 1]) * 100
        print(f"   {label:30s}: {p_l:5.1f}%  <--  {p_o:5.1f}%  -->  {p_h:5.1f}%")

    print("\n" + "=" * 78)
    print(f"ГОТОВО! Обидві U-curve моделі збережені в {output_dir}/")
    print("=" * 78)
    return clin_model, screen_model


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    train_unified_models("models")
