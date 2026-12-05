import copy
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import shap
import streamlit as st
import streamlit.components.v1 as components
import pdf_generator
from components.styles import render_html
from components.charts import (
    calculate_radar_scores,
    create_radar_chart,
    create_whatif_comparison_chart,
    create_shap_bar_chart,
    format_feature_label_with_value,
)
from components.risk_engine import (
    init_models,
    SCREENING_FEATURE_TRANSLATIONS,
    CLINICAL_FEATURE_TRANSLATIONS,
    get_insurance_profile,
    build_personalized_therapy_plan,
    calculate_subdisease_risks,
    calculate_time_horizon_projections,
    get_non_pharmacological_guidance,
    get_reimbursement_patient_guide,
    evaluate_patient_biomarkers,
)


def _format_delta_style(delta_pct: float):
    """Повертає (текст, колір, підпис) для дельти зміни ризику (позитивна = зниження, негативна = погіршення)."""
    if delta_pct > 0.05:
        return f"▼ -{delta_pct:.1f}%", "#059669", "Зниження ризику:"
    if delta_pct < -0.05:
        return f"▲ +{abs(delta_pct):.1f}%", "#DC2626", "Підвищення ризику:"
    return "0.0%", "#64748B", "Без змін (вихідний рівень):"


def _build_slider_delta_css(slider_specs):
    """Генерує CSS для триколірної смуги слайдерів: вихідне (синє) → підвищення (зелене) або зниження (червоне)."""
    rules = []
    for key, v_min, v_max, v_base, v_cur, is_disabled in slider_specs:
        span = float(v_max) - float(v_min)
        if span <= 0:
            continue
        base_pct = max(0.0, min(100.0, (float(v_base) - float(v_min)) / span * 100.0))
        cur_pct = max(0.0, min(100.0, (float(v_cur) - float(v_min)) / span * 100.0))
        diff = cur_pct - base_pct

        sel = f".st-key-{key}"
        wrap_sel = f"{sel} [data-testid='stSlider'] [role='group'] > div"
        track_sel = f"{wrap_sel} > div:first-child"
        thumb_sel = f"{wrap_sel} > div:nth-child(2)"
        val_sel = f"{sel} [data-testid='stSliderThumbValue']"

        if abs(diff) < 0.15:
            rules.append(f"{sel} {{ --whatif-base-pct: {base_pct:.4f}; --whatif-base-left: {base_pct:.4f}%; --whatif-tick-disp: none; }}")
            continue

        if is_disabled:
            blue = "#94A3B8"
            accent = "#22C55E" if diff > 0 else "#EF4444"
            thumb_bg = "#4ADE80" if diff > 0 else "#F87171"
            val_clr = "#15803D" if diff > 0 else "#DC2626"
            halo = "none"
        elif diff > 0:
            blue = "#2563EB"
            accent = "#16A34A"
            thumb_bg = "#16A34A"
            val_clr = "#15803D"
            halo = "0 0 0 3px rgba(22, 163, 74, 0.22)"
        else:
            blue = "#2563EB"
            accent = "#DC2626"
            thumb_bg = "#DC2626"
            val_clr = "#DC2626"
            halo = "0 0 0 3px rgba(220, 38, 38, 0.22)"

        neutral = "rgba(49, 51, 63, 0.16)"
        if diff > 0:
            grad = (
                f"linear-gradient(to right, "
                f"{blue} 0%, {blue} {base_pct:.4f}%, "
                f"{accent} {base_pct:.4f}%, {accent} {cur_pct:.4f}%, "
                f"{neutral} {cur_pct:.4f}%, {neutral} 100%)"
            )
        else:
            grad = (
                f"linear-gradient(to right, "
                f"{blue} 0%, {blue} {cur_pct:.4f}%, "
                f"{accent} {cur_pct:.4f}%, {accent} {base_pct:.4f}%, "
                f"{neutral} {base_pct:.4f}%, {neutral} 100%)"
            )

        rules.append(
            f"{sel} {{ --whatif-base-pct: {base_pct:.4f}; --whatif-base-left: {base_pct:.4f}%; --whatif-tick-disp: block; }}\n"
            f"{track_sel} {{ background: {grad} !important; height: 5px !important; border-radius: 999px !important; }}\n"
            f"{thumb_sel} {{ background-color: {thumb_bg} !important; width: 14px !important; height: 14px !important; "
            f"box-shadow: {halo} !important; z-index: 2 !important; }}\n"
            f"{val_sel} {{ color: {val_clr} !important; font-weight: 700 !important; }}"
        )
    return "\n".join(rules)


def _on_toggle_bp_opt():
    data = st.session_state.get('input_data')
    if data is None or len(data) == 0:
        return
    if st.session_state.get("res_sim_clin_bp", False):
        st.session_state["res_sim_target_sbp"] = 120
        st.session_state["res_sim_target_dbp"] = 76
    else:
        st.session_state["res_sim_target_sbp"] = int(round(float(data['ap_hi'].iloc[0])))
        st.session_state["res_sim_target_dbp"] = int(round(float(data['ap_lo'].iloc[0])))
    st.session_state["simulation_optimized_applied"] = False


def _on_toggle_hr_opt():
    data = st.session_state.get('input_data')
    if data is None or len(data) == 0:
        return
    if st.session_state.get("res_sim_clin_hr", False):
        st.session_state["res_sim_target_hr"] = 65
    else:
        st.session_state["res_sim_target_hr"] = int(round(float(data['heart_rate'].iloc[0])))
    st.session_state["simulation_optimized_applied"] = False


def _on_toggle_ldl_opt():
    data = st.session_state.get('input_data')
    if data is None or len(data) == 0:
        return
    if st.session_state.get("res_sim_clin_ldl", False):
        st.session_state["res_sim_target_ldl"] = 1.6
        st.session_state["res_sim_target_tot_chol"] = 4.2
        st.session_state["res_sim_target_hdl"] = float(round(max(1.5, float(data['hdl_chol'].iloc[0])), 2))
        st.session_state["res_sim_target_trig"] = 1.1
    else:
        st.session_state["res_sim_target_ldl"] = float(round(float(data['ldl_chol'].iloc[0]), 1))
        st.session_state["res_sim_target_tot_chol"] = float(round(float(data['tot_chol'].iloc[0]), 1))
        st.session_state["res_sim_target_hdl"] = float(round(float(data['hdl_chol'].iloc[0]), 2))
        st.session_state["res_sim_target_trig"] = float(round(float(data['triglycerides'].iloc[0]), 1))
    st.session_state["simulation_optimized_applied"] = False


def _on_toggle_gluc_opt():
    data = st.session_state.get('input_data')
    if data is None or len(data) == 0:
        return
    if st.session_state.get("res_sim_clin_gluc", False):
        st.session_state["res_sim_target_glu"] = 4.9
        st.session_state["res_sim_target_hba1c"] = 5.2
    else:
        st.session_state["res_sim_target_glu"] = float(round(float(data['glucose_fasting'].iloc[0]), 1))
        st.session_state["res_sim_target_hba1c"] = float(round(float(data['hba1c'].iloc[0]), 1))
    st.session_state["simulation_optimized_applied"] = False


def _on_toggle_smoke():
    data = st.session_state.get('input_data')
    cigs_base = int(round(float(data['cigs_per_day'].iloc[0]))) if (data is not None and 'cigs_per_day' in data.columns) else 0
    if st.session_state.get("res_sim_clin_smoke", False):
        st.session_state["res_sim_cigs_slider"] = 0
    else:
        st.session_state["res_sim_cigs_slider"] = cigs_base if cigs_base > 0 else 10
    st.session_state["simulation_optimized_applied"] = False


def _on_toggle_act():
    if st.session_state.get("res_sim_clin_act", False):
        if st.session_state.get("res_sim_act_mins", 0) < 150:
            st.session_state["res_sim_act_mins"] = 180
    else:
        st.session_state["res_sim_act_mins"] = 0
    st.session_state["simulation_optimized_applied"] = False


def apply_optimal_simulation():
    """Встановлює всі інтерактивні важелі симулятора на безпечний фізіологічний оптимум (ESC/AHA)."""
    data = st.session_state.get('input_data')
    if data is None or len(data) == 0:
        return
    is_clin = st.session_state.get('is_clinical_mode', False)

    if is_clin:
        clin_ap_hi = float(data['ap_hi'].iloc[0]) if 'ap_hi' in data.columns else 140.0
        clin_ap_lo = float(data['ap_lo'].iloc[0]) if 'ap_lo' in data.columns else 88.0
        clin_heart_rate = float(data['heart_rate'].iloc[0]) if 'heart_rate' in data.columns else 74.0
        ldl_chol = float(data['ldl_chol'].iloc[0]) if 'ldl_chol' in data.columns else 3.2
        tot_chol = float(data['tot_chol'].iloc[0]) if 'tot_chol' in data.columns else 5.2
        hdl_chol = float(data['hdl_chol'].iloc[0]) if 'hdl_chol' in data.columns else 1.25
        trig_val = float(data['triglycerides'].iloc[0]) if 'triglycerides' in data.columns else 1.6
        glucose_fasting = float(data['glucose_fasting'].iloc[0]) if 'glucose_fasting' in data.columns else 5.4
        hba1c = float(data['hba1c'].iloc[0]) if 'hba1c' in data.columns else 5.6
        clin_weight = float(data['weight'].iloc[0]) if 'weight' in data.columns else 82.0
        clin_height = float(data['height'].iloc[0]) if 'height' in data.columns else 175.0
        clin_bmi = clin_weight / ((clin_height / 100.0) ** 2)

        # Оптимальна маса тіла: для надмірної ваги -> до ІМТ 23.0, для дефіциту -> набір до ІМТ 21.5, в нормі -> збереження
        if clin_bmi > 24.5:
            opt_w = round((23.0 * ((clin_height / 100.0) ** 2)) * 2) / 2
        elif clin_bmi < 18.5:
            opt_w = round((21.5 * ((clin_height / 100.0) ** 2)) * 2) / 2
        else:
            opt_w = round(clin_weight * 2) / 2
        opt_w = float(min(max(35.0, opt_w), max(160.0, float(round(clin_weight + 15.0, 1)))))

        st.session_state["res_sim_clin_bp"] = True
        st.session_state["res_sim_target_sbp"] = int(min(max(80, 120), max(230, int(round(clin_ap_hi)))))
        st.session_state["res_sim_target_dbp"] = int(min(max(45, 76), max(140, int(round(clin_ap_lo)))))

        st.session_state["res_sim_clin_hr"] = True
        st.session_state["res_sim_target_hr"] = int(min(max(45, 65), max(135, int(round(clin_heart_rate)))))

        st.session_state["res_sim_clin_ldl"] = True
        st.session_state["res_sim_target_ldl"] = float(min(max(0.8, 1.6), max(9.0, float(round(ldl_chol, 1)))))
        st.session_state["res_sim_target_tot_chol"] = float(min(max(2.4, 4.2), max(12.0, float(round(tot_chol, 1)))))
        st.session_state["res_sim_target_hdl"] = float(min(max(0.4, 1.6 if hdl_chol < 1.6 or hdl_chol > 2.2 else round(hdl_chol, 2)), max(3.5, float(round(hdl_chol, 2)))))
        st.session_state["res_sim_target_trig"] = float(min(max(0.4, 1.1), max(8.0, float(round(trig_val, 1)))))

        st.session_state["res_sim_clin_gluc"] = True
        st.session_state["res_sim_target_glu"] = float(min(max(2.8, 4.9), max(18.0, float(round(glucose_fasting, 1)))))
        st.session_state["res_sim_target_hba1c"] = float(min(max(3.9, 5.2), max(13.0, float(round(hba1c, 1)))))

        st.session_state["res_sim_clin_smoke"] = True
        st.session_state["res_sim_cigs_slider"] = 0
        st.session_state["res_sim_clin_weight"] = float(opt_w)

        st.session_state["res_sim_clin_act"] = True
        st.session_state["res_sim_act_mins"] = 210
        st.session_state["res_sim_clin_dash"] = True
        st.session_state["res_sim_clin_alco_quit"] = True
    else:
        h_val = float(data['height'].iloc[0]) if 'height' in data.columns else 175.0
        w_val = float(data['weight'].iloc[0]) if 'weight' in data.columns else 82.0
        cur_bmi = w_val / ((h_val / 100.0) ** 2)
        if cur_bmi > 24.5:
            opt_w = round((23.0 * ((h_val / 100.0) ** 2)) * 2) / 2
        elif cur_bmi < 18.5:
            opt_w = round((21.5 * ((h_val / 100.0) ** 2)) * 2) / 2
        else:
            opt_w = round(w_val * 2) / 2

        st.session_state["res_sim_control_bp"] = True
        st.session_state["res_sim_control_chol"] = True
        st.session_state["res_sim_control_diab"] = True
        st.session_state["res_sim_quit_smoke"] = True
        st.session_state["res_sim_quit_alco"] = True
        st.session_state["res_sim_dash_screening"] = True
        st.session_state["res_sim_add_sport"] = True
        st.session_state["res_target_scr_weight"] = float(opt_w)

    st.session_state["simulation_optimized_applied"] = True


def reset_simulation_to_baseline():
    """Скидає всі симуляційні важелі та перемикачі строго до вихідних значень із калькулятора (Δ = 0.0%)."""
    data = st.session_state.get('input_data')
    if data is None or len(data) == 0:
        return
    is_clin = st.session_state.get('is_clinical_mode', False)

    if is_clin:
        clin_ap_hi = float(data['ap_hi'].iloc[0]) if 'ap_hi' in data.columns else 140.0
        clin_ap_lo = float(data['ap_lo'].iloc[0]) if 'ap_lo' in data.columns else 88.0
        clin_heart_rate = float(data['heart_rate'].iloc[0]) if 'heart_rate' in data.columns else 74.0
        ldl_chol = float(data['ldl_chol'].iloc[0]) if 'ldl_chol' in data.columns else 3.2
        tot_chol = float(data['tot_chol'].iloc[0]) if 'tot_chol' in data.columns else 5.2
        hdl_chol = float(data['hdl_chol'].iloc[0]) if 'hdl_chol' in data.columns else 1.25
        trig_val = float(data['triglycerides'].iloc[0]) if 'triglycerides' in data.columns else 1.6
        glucose_fasting = float(data['glucose_fasting'].iloc[0]) if 'glucose_fasting' in data.columns else 5.4
        hba1c = float(data['hba1c'].iloc[0]) if 'hba1c' in data.columns else 5.6
        cigs_per_day = float(data['cigs_per_day'].iloc[0]) if 'cigs_per_day' in data.columns else 0.0
        clin_active = int(data['physical_activity'].iloc[0]) if 'physical_activity' in data.columns else 1
        clin_weight = float(data['weight'].iloc[0]) if 'weight' in data.columns else 82.0
        alcohol_status = float(data['alcohol_status'].iloc[0]) if 'alcohol_status' in data.columns else 0.0

        st.session_state["res_sim_clin_bp"] = False
        st.session_state["res_sim_target_sbp"] = int(round(clin_ap_hi))
        st.session_state["res_sim_target_dbp"] = int(round(clin_ap_lo))
        st.session_state["res_sim_clin_hr"] = False
        st.session_state["res_sim_target_hr"] = int(round(clin_heart_rate))
        st.session_state["res_sim_clin_ldl"] = False
        st.session_state["res_sim_target_ldl"] = float(round(ldl_chol, 1))
        st.session_state["res_sim_target_tot_chol"] = float(round(tot_chol, 1))
        st.session_state["res_sim_target_hdl"] = float(round(hdl_chol, 2))
        st.session_state["res_sim_target_trig"] = float(round(trig_val, 1))
        st.session_state["res_sim_clin_gluc"] = False
        st.session_state["res_sim_target_glu"] = float(round(glucose_fasting, 1))
        st.session_state["res_sim_target_hba1c"] = float(round(hba1c, 1))
        st.session_state["res_sim_clin_smoke"] = True if cigs_per_day <= 0 else False
        st.session_state["res_sim_cigs_slider"] = int(round(cigs_per_day))
        st.session_state["res_sim_clin_weight"] = float(round(clin_weight * 2) / 2)
        st.session_state["res_sim_clin_act"] = bool(clin_active)
        st.session_state["res_sim_act_mins"] = 180 if clin_active else 0
        st.session_state["res_sim_clin_dash"] = False
        st.session_state["res_sim_clin_alco_quit"] = True if alcohol_status <= 0 else False
    else:
        high_bp = int(data['HighBP'].iloc[0]) if 'HighBP' in data.columns else 0
        high_chol = int(data['HighChol'].iloc[0]) if 'HighChol' in data.columns else 0
        diabetes = int(data['Diabetes'].iloc[0]) if 'Diabetes' in data.columns else 0
        smoker = int(data['Smoker'].iloc[0]) if 'Smoker' in data.columns else 0
        hvy_alcohol = int(data['Alcohol'].iloc[0]) if 'Alcohol' in data.columns else 0
        phys_activity = int(data['PhysActivity'].iloc[0]) if 'PhysActivity' in data.columns else 1
        w_val = float(data['weight'].iloc[0]) if 'weight' in data.columns else 82.0

        st.session_state["res_sim_control_bp"] = False if high_bp > 0 else True
        st.session_state["res_sim_control_chol"] = False if high_chol > 0 else True
        st.session_state["res_sim_control_diab"] = False if diabetes > 0 else True
        st.session_state["res_sim_quit_smoke"] = False if smoker > 0 else True
        st.session_state["res_sim_quit_alco"] = False if hvy_alcohol > 0 else True
        st.session_state["res_sim_dash_screening"] = False
        st.session_state["res_sim_add_sport"] = bool(phys_activity)
        st.session_state["res_target_scr_weight"] = float(round(w_val * 2) / 2)

    st.session_state["simulation_optimized_applied"] = False


def render_results_page():
    # Ensure models are loaded
    if not st.session_state.get('models_loaded', False):
        init_models()

    # Синхронізація з user_store
    user_store = st.session_state.get('user_store', {})
    if 'mode_selection' in user_store:
        st.session_state['is_clinical_mode'] = ("Клініка" in user_store['mode_selection'])
    if 'persp_selection' in user_store:
        st.session_state['is_doctor_view'] = ("Для лікаря" in user_store['persp_selection'])
    if 'use_nszu_program' in user_store and 'res_tab4_use_nszu' not in st.session_state:
        st.session_state['res_tab4_use_nszu'] = bool(user_store['use_nszu_program'])
    if 'use_dms_insurance' in user_store and 'res_tab4_use_dms' not in st.session_state:
        st.session_state['res_tab4_use_dms'] = bool(user_store['use_dms_insurance'])
    if 'dms_coverage_pct' in user_store and 'res_tab4_dms_pct' not in st.session_state:
        st.session_state['res_tab4_dms_pct'] = int(user_store['dms_coverage_pct'])

    # Fallback default data if visited directly without calculator
    if not st.session_state.get('calculation_done', False):
        if st.session_state.get('is_clinical_mode', True):
            st.session_state['is_clinical_mode'] = True
            st.session_state['input_data'] = pd.DataFrame([{
                'age_years': 54.0, 'gender_male': 1.0, 'height': 175.0, 'weight': 82.0,
                'BMI': 26.8, 'ap_hi': 140.0, 'ap_lo': 88.0, 'pulse_pressure': 52.0,
                'heart_rate': 74.0, 'bp_meds': 0.0, 'tot_chol': 5.2, 'ldl_chol': 3.2,
                'hdl_chol': 1.25, 'triglycerides': 1.6, 'glucose_fasting': 5.4, 'hba1c': 5.6,
                'cigs_per_day': 0.0, 'alcohol_status': 0.0, 'physical_activity': 1.0,
                'resting_ecg': 0.0, 'chest_pain_type': 0.0, 'egfr_renal': 88.0, 'family_history': 0.0
            }])
            st.session_state['patient_summary'] = {
                'is_clinical': True, 'sex_str': "Чоловік", 'age_str': "54 років",
                'height': 175, 'weight': 82.0, 'bmi': 26.8, 'bmi_status': "Надлишкова маса",
                'bp_str': "140/88 мм рт. ст.", 'HighBP': 1, 'HighChol': 1,
                'chol_str': "ЗХ 5.2 / ЛПНЩ 3.2 / ЛПВЩ 1.25 ммоль/л",
                'gluc_str': "Глюкоза 5.4 ммоль/л / HbA1c 5.6%",
                'Stroke': 0, 'Smoker': 0, 'cigs_per_day': 0, 'PhysActivity': 1,
                'Fruits': 1, 'Veggies': 1, 'HvyAlcoholConsump': 0,
                'GenHlth_str': "ШКФ: 88 мл/хв", 'MentHlth': 0, 'PhysHlth': 0, 'DiffWalk': 0
            }
        else:
            st.session_state['input_data'] = pd.DataFrame([{
                'age_years': 54.0, 'gender_male': 0.0, 'height': 175.0, 'weight': 82.0,
                'BMI': 26.8, 'HighBP': 0.0, 'HighChol': 0.0, 'Diabetes': 0.0,
                'Smoker': 0.0, 'Alcohol': 0.0, 'PhysActivity': 1.0, 'FamilyHistory': 0.0
            }])
            st.session_state['patient_summary'] = {
                'is_clinical': False, 'sex_str': "Жінка", 'age_str': "54 років",
                'height': 175, 'weight': 82.0, 'bmi': 26.8, 'bmi_status': "Надлишкова маса",
                'HighBP': 0, 'HighChol': 0, 'diabetes_str': "Норма", 'Stroke': 0,
                'Smoker': 0, 'PhysActivity': 1, 'Fruits': 1, 'Veggies': 1,
                'HvyAlcoholConsump': 0, 'GenHlth_str': 'Задовільне', 'FamilyHistory': 0
            }
        st.session_state['calculation_done'] = True

    input_data = st.session_state['input_data']
    is_clinical_mode = st.session_state.get('is_clinical_mode', True)
    is_doctor_view = st.session_state.get('is_doctor_view', False)
    patient_info = st.session_state.get('patient_summary', {})

    # Автоматична синхронізація симулятора при зміні вхідних даних на сторінці калькулятора
    _sig_items = tuple(sorted((k, round(float(v), 3)) for k, v in input_data.iloc[0].to_dict().items()))
    _cur_sig = f"{is_clinical_mode}_{_sig_items}"
    if st.session_state.get("_last_sim_input_sig") != _cur_sig:
        reset_simulation_to_baseline()
        st.session_state["_last_sim_input_sig"] = _cur_sig

    # Active model and explainer
    if is_clinical_mode:
        active_model = st.session_state['clinical_model']
        active_explainer = st.session_state['clinical_explainer']
        active_translations = CLINICAL_FEATURE_TRANSLATIONS
    else:
        active_model = st.session_state['screening_model']
        active_explainer = st.session_state['screening_explainer']
        active_translations = SCREENING_FEATURE_TRANSLATIONS

    # Top Action Bar
    t_c1, t_c2 = st.columns([1.2, 2.8])
    with t_c1:
        if st.button("← Змінити параметри", use_container_width=True):
            st.switch_page("pages/calculator.py")
    with t_c2:
        render_html(f"""
        <div style="display:flex; justify-content:flex-end; gap:0.5rem; align-items:center; padding-top:0.3rem;">
            <span style="font-size:0.75rem; font-weight:700; padding:0.25rem 0.65rem; border-radius:6px; background:#EFF6FF; color:#1D4ED8; border:1px solid #BFDBFE;">
                {'🩺 Клініка (23 маркери)' if is_clinical_mode else '🟢 Скринінг (12 ознак)'}
            </span>
            <span style="font-size:0.75rem; font-weight:700; padding:0.25rem 0.65rem; border-radius:6px; background:#F8FAFC; color:#475569; border:1px solid #CBD5E1;">
                {'🩺 Режим лікаря' if is_doctor_view else '👤 Режим пацієнта'}
            </span>
        </div>
        """)

    st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)

    # Risk Probability & TreeSHAP
    prob = float(active_model.predict_proba(input_data)[0, 1])
    shap_val = active_explainer(input_data)[0]

    shap_val_display = copy.deepcopy(shap_val)
    shap_val_display.feature_names = [active_translations.get(f, f) for f in shap_val.feature_names]

    s_vals = shap_val.values
    f_names = shap_val.feature_names
    factors = list(zip(f_names, s_vals, input_data.iloc[0]))
    top_risks = sorted([f for f in factors if f[1] > 0.015], key=lambda x: x[1], reverse=True)
    top_protect = sorted([f for f in factors if f[1] < -0.015], key=lambda x: x[1])

    # Counterfactual What-If calculation
    p_opt = input_data.copy()
    candidate_actions = []

    if not is_clinical_mode:
        cur_scr_bmi = float(input_data['BMI'].iloc[0])
        h_val = float(input_data['height'].iloc[0])
        w_val = float(input_data['weight'].iloc[0])
        p_opt['Smoker'] = 0.0
        p_opt['HighBP'] = 0.0
        p_opt['HighChol'] = 0.0
        opt_scr_bmi = float(np.clip(cur_scr_bmi, 20.5, 24.5))
        p_opt['BMI'] = opt_scr_bmi
        p_opt['weight'] = round(opt_scr_bmi * ((h_val / 100.0) ** 2), 1)
        p_opt['PhysActivity'] = 1.0
        p_opt['Alcohol'] = 0.0
        p_opt['Diabetes'] = 0.0
        opt_prob = float(active_model.predict_proba(p_opt)[0, 1])
        delta_total = prob - opt_prob

        smoker = int(input_data['Smoker'].iloc[0])
        high_bp = int(input_data['HighBP'].iloc[0])
        high_chol = int(input_data['HighChol'].iloc[0])
        bmi = cur_scr_bmi
        phys_activity = int(input_data['PhysActivity'].iloc[0])
        hvy_alcohol = int(input_data['Alcohol'].iloc[0])

        if smoker:
            p_m = input_data.copy(); p_m['Smoker'] = 0.0
            candidate_actions.append(("Повна відмова від тютюнопаління", prob - float(active_model.predict_proba(p_m)[0, 1]), "Усунення вазоспазму та відновлення ендотелію"))
        if high_bp:
            p_m = input_data.copy(); p_m['HighBP'] = 0.0
            candidate_actions.append(("Нормалізація артеріального тиску (<130/80)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Зниження гідравлічного стресу міокарда"))
        if high_chol:
            p_m = input_data.copy(); p_m['HighChol'] = 0.0
            candidate_actions.append(("Контроль ліпідного спектру (холестерин <5.2)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Гальмування росту атеросклеротичних бляшок"))
        if bmi > 25.0:
            p_m = input_data.copy(); p_m['BMI'] = 23.0; p_m['weight'] = round(23.0 * ((h_val / 100.0) ** 2), 1)
            candidate_actions.append((f"Зниження ваги до норми (ІМТ 23.0 з {bmi})", prob - float(active_model.predict_proba(p_m)[0, 1]), "Усунення вісцерального навантаження"))
        elif bmi < 18.5:
            p_m = input_data.copy(); p_m['BMI'] = 21.5; p_m['weight'] = round(21.5 * ((h_val / 100.0) ** 2), 1)
            candidate_actions.append((f"Корекція дефіциту ваги (ІМТ 21.5 з {bmi})", prob - float(active_model.predict_proba(p_m)[0, 1]), "Профілактика серцевої кахексії та саркопенії"))
        if not phys_activity:
            p_m = input_data.copy(); p_m['PhysActivity'] = 1.0
            candidate_actions.append(("Регулярна активність (≥150 хв/тиждень)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Поліпшення вінцевого кровообігу"))
        if hvy_alcohol:
            p_m = input_data.copy(); p_m['Alcohol'] = 0.0
            candidate_actions.append(("Відмова від надмірного алкоголю", prob - float(active_model.predict_proba(p_m)[0, 1]), "Профілактика токсичної аритмії"))

        # Simulator interactive toggles & parameters (по стандарту = точні значення з калькулятора)
        diabetes = int(input_data['Diabetes'].iloc[0])
        init_scr_w = float(round(w_val * 2) / 2)

        sim_patient = input_data.copy()
        sim_patient['Smoker'] = 0.0 if st.session_state.get("res_sim_quit_smoke", smoker == 0) else 1.0
        sim_patient['HighBP'] = 0.0 if st.session_state.get("res_sim_control_bp", high_bp == 0) else 1.0
        sim_patient['HighChol'] = 0.0 if st.session_state.get("res_sim_control_chol", high_chol == 0) else 1.0
        sim_patient['Diabetes'] = 0.0 if st.session_state.get("res_sim_control_diab", diabetes == 0) else 1.0
        sim_patient['PhysActivity'] = 1.0 if st.session_state.get("res_sim_add_sport", bool(phys_activity)) else 0.0
        sim_patient['Alcohol'] = 0.0 if st.session_state.get("res_sim_quit_alco", hvy_alcohol == 0) else 1.0

        sim_w = float(st.session_state.get("res_target_scr_weight", init_scr_w))
        sim_patient['weight'] = sim_w
        sim_patient['BMI'] = round(sim_w / ((h_val / 100.0) ** 2), 1)
        if st.session_state.get("res_sim_dash_screening", False) and sim_patient['HighBP'].iloc[0] == 1.0:
            sim_patient['HighBP'] = 0.0

    else:
        clin_ap_hi = float(input_data['ap_hi'].iloc[0])
        clin_ap_lo = float(input_data['ap_lo'].iloc[0])
        cigs_per_day = float(input_data['cigs_per_day'].iloc[0])
        ldl_chol = float(input_data['ldl_chol'].iloc[0])
        tot_chol = float(input_data['tot_chol'].iloc[0])
        hdl_chol = float(input_data['hdl_chol'].iloc[0])
        trig_val = float(input_data['triglycerides'].iloc[0])
        glucose_fasting = float(input_data['glucose_fasting'].iloc[0])
        hba1c = float(input_data['hba1c'].iloc[0])
        clin_heart_rate = float(input_data['heart_rate'].iloc[0])
        clin_active = int(input_data['physical_activity'].iloc[0])
        clin_bmi = float(input_data['BMI'].iloc[0])
        clin_weight = float(input_data['weight'].iloc[0])
        clin_height = float(input_data['height'].iloc[0])

        # Оптимальний симетричний цільовий вектор (виправляє як завищені, так і занижені показники)
        p_opt['cigs_per_day'] = 0.0
        p_opt['ap_hi'] = float(np.clip(clin_ap_hi, 115.0, 120.0))
        p_opt['ap_lo'] = float(np.clip(clin_ap_lo, 70.0, 76.0))
        p_opt['pulse_pressure'] = p_opt['ap_hi'] - p_opt['ap_lo']
        p_opt['heart_rate'] = float(np.clip(clin_heart_rate, 62.0, 68.0))
        p_opt['tot_chol'] = float(np.clip(tot_chol, 3.8, 4.4))
        p_opt['ldl_chol'] = float(np.clip(ldl_chol, 1.4, 1.9))
        p_opt['hdl_chol'] = float(np.clip(hdl_chol, 1.5, 2.0))
        p_opt['triglycerides'] = float(np.clip(trig_val, 0.9, 1.3))
        p_opt['glucose_fasting'] = float(np.clip(glucose_fasting, 4.5, 5.1))
        p_opt['hba1c'] = float(np.clip(hba1c, 5.0, 5.4))
        opt_clin_bmi = float(np.clip(clin_bmi, 21.0, 23.5))
        p_opt['BMI'] = opt_clin_bmi
        p_opt['weight'] = round(opt_clin_bmi * ((clin_height / 100.0) ** 2), 1)
        p_opt['physical_activity'] = 1.0
        p_opt['alcohol_status'] = 0.0

        opt_prob = float(active_model.predict_proba(p_opt)[0, 1])
        delta_total = prob - opt_prob

        if clin_ap_hi > 125 or clin_ap_lo > 82:
            p_m = input_data.copy()
            p_m['ap_hi'] = 120.0; p_m['ap_lo'] = min(float(p_m['ap_lo'].iloc[0]), 78.0)
            p_m['pulse_pressure'] = p_m['ap_hi'] - p_m['ap_lo']
            candidate_actions.append(("Контроль артеріального тиску (<120/80)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Усунення гідравлічного перевантаження судин"))
        elif clin_ap_hi < 105 or clin_ap_lo < 64:
            p_m = input_data.copy()
            p_m['ap_hi'] = max(clin_ap_hi, 115.0); p_m['ap_lo'] = max(clin_ap_lo, 72.0)
            p_m['pulse_pressure'] = p_m['ap_hi'] - p_m['ap_lo']
            candidate_actions.append(("Корекція гіпотензії (нормалізація АТ до 115/72)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Відновлення коронарної та мозкової перфузії (J-крива)"))
        if cigs_per_day > 0:
            p_m = input_data.copy(); p_m['cigs_per_day'] = 0.0
            candidate_actions.append(("Повна відмова від куріння", prob - float(active_model.predict_proba(p_m)[0, 1]), "Відновлення функції судинного ендотелію"))
        if ldl_chol > 2.6 or tot_chol > 5.0:
            p_m = input_data.copy(); p_m['ldl_chol'] = min(ldl_chol, 1.6); p_m['tot_chol'] = min(tot_chol, 4.2)
            candidate_actions.append(("Гіполіпідемічна терапія (ЛПНЩ <1.8 ммоль/л)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Стабілізація атеросклеротичних бляшок"))
        elif tot_chol < 3.4:
            p_m = input_data.copy(); p_m['tot_chol'] = 4.2; p_m['ldl_chol'] = max(ldl_chol, 1.6)
            candidate_actions.append(("Корекція гіпохолестеринемії (ЗХ -> 4.2 ммоль/л)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Усунення нутритивного дефіциту та зниження ризику геморагій"))
        if glucose_fasting > 5.6 or hba1c > 5.7:
            p_m = input_data.copy(); p_m['glucose_fasting'] = 4.9; p_m['hba1c'] = 5.2
            candidate_actions.append(("Глікемічний контроль (HbA1c <5.7%)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Профілактика діабетичної мікроангіопатії"))
        elif glucose_fasting < 3.9 or hba1c < 4.7:
            p_m = input_data.copy(); p_m['glucose_fasting'] = 4.9; p_m['hba1c'] = 5.2
            candidate_actions.append(("Профілактика гіпоглікемії (Глюкоза -> 4.9 ммоль/л)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Запобігання адреналовим аритмогенним кризам"))
        if clin_heart_rate > 75:
            p_m = input_data.copy(); p_m['heart_rate'] = 65.0
            candidate_actions.append(("Контроль пульсу (ЧСС спокою 60–70 уд/хв)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Зменшення потреби міокарда в кисні"))
        elif clin_heart_rate < 58:
            p_m = input_data.copy(); p_m['heart_rate'] = 65.0
            candidate_actions.append(("Корекція брадикардії (ЧСС -> 65 уд/хв)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Усунення хронотропної недостатності та гіпоперфузії"))
        if not clin_active:
            p_m = input_data.copy(); p_m['physical_activity'] = 1.0
            candidate_actions.append(("Аеробні тренування (≥150 хв/тиждень)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Підвищення антиатерогенного ЛПВЩ"))
        if clin_bmi > 25.0:
            p_m = input_data.copy(); p_m['BMI'] = 23.0; p_m['weight'] = round(23.0 * ((clin_height / 100.0) ** 2), 1)
            candidate_actions.append(("Нормалізація маси тіла (ІМТ 23.0)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Зниження навантаження на лівий шлуночок"))
        elif clin_bmi < 18.5:
            p_m = input_data.copy(); p_m['BMI'] = 21.5; p_m['weight'] = round(21.5 * ((clin_height / 100.0) ** 2), 1)
            candidate_actions.append(("Набір здорової маси тіла (ІМТ -> 21.5)", prob - float(active_model.predict_proba(p_m)[0, 1]), "Запобігання серцевій кахексії та саркопенії"))

        # Інтерактивні початкові значення (строго = вхідним показникам із калькулятора!)
        init_sim_clin_bp = False
        init_target_sbp = int(round(clin_ap_hi))
        init_target_dbp = int(round(clin_ap_lo))
        init_sim_clin_hr = False
        init_target_hr = int(round(clin_heart_rate))
        init_sim_clin_ldl = False
        init_target_ldl = float(round(ldl_chol, 1))
        init_target_tot_chol = float(round(tot_chol, 1))
        init_target_hdl = float(round(hdl_chol, 2))
        init_target_trig = float(round(trig_val, 1))
        init_sim_clin_gluc = False
        init_target_glu = float(round(glucose_fasting, 1))
        init_target_hba1c = float(round(hba1c, 1))
        init_sim_clin_smoke = True if cigs_per_day <= 0 else False
        init_cigs_val = int(round(cigs_per_day))
        init_clin_weight_val = float(round(clin_weight * 2) / 2)
        init_sim_clin_act = bool(clin_active)
        init_act_mins = 180 if clin_active else 0
        init_sim_clin_dash = False
        init_sim_clin_alco_quit = True if input_data['alcohol_status'].iloc[0] <= 0 else False

        sim_patient = input_data.copy()

        # Поточні значення зі слайдерів (вільно змінюються як вгору, так і вниз)
        target_sbp = float(st.session_state.get("res_sim_target_sbp", init_target_sbp))
        target_dbp = float(st.session_state.get("res_sim_target_dbp", init_target_dbp))
        sim_patient['ap_hi'] = target_sbp
        sim_patient['ap_lo'] = target_dbp

        # DASH дієта допомагає стабілізувати підвищений тиск, але не посилює гіпотензію
        dash_diet = st.session_state.get("res_sim_clin_dash", init_sim_clin_dash)
        if dash_diet and sim_patient['ap_hi'].iloc[0] > 118.0:
            sim_patient['ap_hi'] = max(115.0, float(sim_patient['ap_hi'].iloc[0]) - 3.0)
        sim_patient['pulse_pressure'] = max(10.0, float(sim_patient['ap_hi'].iloc[0]) - float(sim_patient['ap_lo'].iloc[0]))

        sim_patient['heart_rate'] = float(st.session_state.get("res_sim_target_hr", init_target_hr))
        sim_patient['ldl_chol'] = float(st.session_state.get("res_sim_target_ldl", init_target_ldl))
        sim_patient['tot_chol'] = float(st.session_state.get("res_sim_target_tot_chol", init_target_tot_chol))
        sim_patient['hdl_chol'] = float(st.session_state.get("res_sim_target_hdl", init_target_hdl))
        sim_patient['triglycerides'] = float(st.session_state.get("res_sim_target_trig", init_target_trig))
        sim_patient['glucose_fasting'] = float(st.session_state.get("res_sim_target_glu", init_target_glu))
        sim_patient['hba1c'] = float(st.session_state.get("res_sim_target_hba1c", init_target_hba1c))

        quit_smoke = st.session_state.get("res_sim_clin_smoke", init_sim_clin_smoke)
        cigs_val = st.session_state.get("res_sim_cigs_slider", init_cigs_val)
        sim_patient['cigs_per_day'] = 0.0 if quit_smoke else float(cigs_val)

        sim_w = float(st.session_state.get("res_sim_clin_weight", init_clin_weight_val))
        sim_patient['weight'] = sim_w
        sim_patient['BMI'] = round(sim_w / ((clin_height / 100.0) ** 2), 1)

        active_flag = st.session_state.get("res_sim_clin_act", init_sim_clin_act)
        act_mins = st.session_state.get("res_sim_act_mins", init_act_mins)
        sim_patient['physical_activity'] = 1.0 if (active_flag and act_mins >= 150) else 0.0

        quit_alco = st.session_state.get("res_sim_clin_alco_quit", init_sim_clin_alco_quit)
        sim_patient['alcohol_status'] = 0.0 if quit_alco else 1.0

    candidate_actions.sort(key=lambda x: x[1], reverse=True)
    sim_new_prob = float(active_model.predict_proba(sim_patient)[0, 1])

    # Risk Stratification according to ESC SCORE2
    if prob >= 0.35:
        risk_color = "#DC2626"
        risk_label = "Високий ризик (≥35%)"
        risk_desc = "Підвищена ймовірність виникнення гострих серцево-судинних подій (інфаркт, інсульт). Показано консультацію кардіолога, дообстеження та превентивну терапію."
        risk_badge_bg = "#FEF2F2"
    elif prob >= 0.18:
        risk_color = "#D97706"
        risk_label = "Помірний ризик (18–34%)"
        risk_desc = "Прикордонні значення ризику. Рекомендовано регулярний моніторинг артеріального тиску, здорове харчування (DASH), модифікацію способу життя та контроль ліпідів."
        risk_badge_bg = "#FFFBEB"
    else:
        risk_color = "#059669"
        risk_label = "Низький ризик (<18%)"
        risk_desc = "Ключові фактори ризику перебувають у межах фізіологічної норми. Рекомендовано підтримувати високий рівень щоденної рухової активності та здоровий раціон."
        risk_badge_bg = "#ECFDF5"

    # Biometric pills
    if not is_clinical_mode:
        chips_html = f'<span class="bio-pill">Стать: {patient_info.get("sex_str","?")}, {patient_info.get("age_str","?")}</span><span class="bio-pill">ІМТ: {patient_info.get("bmi","?")} кг/м²</span><span class="bio-pill">Тиск: {"Підвищений" if input_data["HighBP"].iloc[0] else "В нормі"}</span><span class="bio-pill">Холестерин: {"Підвищений" if input_data["HighChol"].iloc[0] else "В нормі"}</span><span class="bio-pill">Куріння: {"Так" if input_data["Smoker"].iloc[0] else "Ні"}</span>'
    else:
        chips_html = f'<span class="bio-pill">{patient_info.get("sex_str","?")}, {patient_info.get("age_str","?")}</span><span class="bio-pill">ІМТ: {patient_info.get("bmi","?")} кг/м²</span><span class="bio-pill">АТ: {input_data["ap_hi"].iloc[0]:.0f}/{input_data["ap_lo"].iloc[0]:.0f}</span><span class="bio-pill">ЛПНЩ: {input_data["ldl_chol"].iloc[0]} ммоль/л</span><span class="bio-pill">ШКФ: {input_data["egfr_renal"].iloc[0]} мл/хв</span>'

    # Ініціалізація фармакоекономічного профілю (оновлюється в Tab 4 перед генерацією PDF)
    whatif_cov_state = {
        'bp_toggle': bool(st.session_state.get("res_sim_clin_bp", False)),
        'hr_toggle': bool(st.session_state.get("res_sim_clin_hr", False)),
        'lipid_toggle': bool(st.session_state.get("res_sim_clin_ldl", False)),
        'gluc_toggle': bool(st.session_state.get("res_sim_clin_gluc", False)),
    }
    _pre_opt_ids = [
        k.replace("res_tab4_opt_", "")
        for k, v in st.session_state.items()
        if str(k).startswith("res_tab4_opt_") and bool(v)
    ]
    pre_therapy_plan = build_personalized_therapy_plan(
        input_data=input_data,
        sim_patient=sim_patient,
        prob=prob,
        is_clinical_mode=is_clinical_mode,
        whatif_state=whatif_cov_state,
        use_nszu=bool(st.session_state.get("res_tab4_use_nszu", True)),
        use_dms=bool(st.session_state.get("res_tab4_use_dms", False)),
        dms_pct=int(st.session_state.get("res_tab4_dms_pct", 80)),
        enabled_optional_ids=_pre_opt_ids,
    )
    patient_info['insurance_title'] = pre_therapy_plan['title']
    patient_info['insurance_cost'] = pre_therapy_plan['cost_patient']
    patient_info['insurance_covered_pct'] = pre_therapy_plan['covered_pct']
    patient_info['insurance_plan_desc'] = pre_therapy_plan['desc']
    patient_info['therapy_market_cost'] = f"{pre_therapy_plan['monthly_market_total']:,.0f} грн / міс".replace(",", " ")
    patient_info['therapy_comp_cost'] = f"-{pre_therapy_plan['monthly_comp_total']:,.0f} грн / міс".replace(",", " ")

    # ── РОЗРАХУНОК ДИФЕРЕНЦІАЦІЇ ТА ЧАСОВИХ ГОРИЗОНТІВ ──
    subdisease_risks = calculate_subdisease_risks(input_data, prob, is_clinical_mode)
    time_horizons = calculate_time_horizon_projections(prob, opt_prob)
    sim_time_horizons = calculate_time_horizon_projections(prob, sim_new_prob)
    sim_subdisease_risks = calculate_subdisease_risks(sim_patient, sim_new_prob, is_clinical_mode)
    non_pharm_guide = get_non_pharmacological_guidance(input_data, is_clinical_mode)
    reimburse_guide = get_reimbursement_patient_guide()

    # Часові горизонти для 3 підгруп ризику
    h1 = time_horizons['1_year']
    h5 = time_horizons['5_year']
    h10 = time_horizons['10_year']

    val_1, opt_1 = h1['current'], h1['optimized']
    delta_1 = (val_1 - opt_1) * 100
    if val_1 >= 0.05:
        color_1, badge_bg_1, label_1 = "#DC2626", "#FEF2F2", "Високий (≥5%)"
    elif val_1 >= 0.025:
        color_1, badge_bg_1, label_1 = "#D97706", "#FFFBEB", "Помірний (2.5–5%)"
    else:
        color_1, badge_bg_1, label_1 = "#059669", "#ECFDF5", "Низький (<2.5%)"

    val_5, opt_5 = h5['current'], h5['optimized']
    delta_5 = (val_5 - opt_5) * 100
    if val_5 >= 0.20:
        color_5, badge_bg_5, label_5 = "#DC2626", "#FEF2F2", "Високий (≥20%)"
    elif val_5 >= 0.10:
        color_5, badge_bg_5, label_5 = "#D97706", "#FFFBEB", "Помірний (10–20%)"
    else:
        color_5, badge_bg_5, label_5 = "#059669", "#ECFDF5", "Низький (<10%)"

    val_10, opt_10 = h10['current'], h10['optimized']
    delta_10 = (val_10 - opt_10) * 100
    if val_10 >= 0.35:
        color_10, badge_bg_10, label_10 = "#DC2626", "#FEF2F2", "Високий (≥35%)"
    elif val_10 >= 0.18:
        color_10, badge_bg_10, label_10 = "#D97706", "#FFFBEB", "Помірний (18–34%)"
    else:
        color_10, badge_bg_10, label_10 = "#059669", "#ECFDF5", "Низький (<18%)"

    # ==============================================================================
    # 3 ПІДГРУПИ ЗАГАЛЬНОГО РИЗИКУ (1 РІК, 5 РОКІВ, 10 РОКІВ)
    # ==============================================================================
    st.markdown("#### ⏱️ Стратифікація кардіоваскулярного ризику за часовими горизонтами:")
    st.caption("Декомпозиція загального кардіоваскулярного ризику на короткостроковий (1 рік), середньостроковий (5 років) та базовий довгостроковий (10 років за шкалою ESC SCORE2) періоди:")

    col_h1, col_h2, col_h3 = st.columns(3, gap="medium")

    with col_h1:
        render_html(f"""
        <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-left:6px solid {color_1}; border-radius:14px; padding:1.1rem; box-shadow:0 2px 8px rgba(0,0,0,0.03); height:100%; display:flex; flex-direction:column; justify-content:space-between;">
            <div>
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">
                    <span style="font-size:0.73rem; font-weight:800; color:{color_1}; background:{badge_bg_1}; border:1px solid {color_1}33; padding:0.2rem 0.55rem; border-radius:6px; text-transform:uppercase;">
                        ● {label_1}
                    </span>
                    <span style="font-size:0.8rem; font-weight:800; color:#1E293B;">⏱️ 1 рік</span>
                </div>
                <div style="font-size:2.35rem; font-weight:800; color:{color_1}; line-height:1.1; margin:0.35rem 0;">
                    {val_1:.1%}
                </div>
                <div style="font-size:0.75rem; color:#64748B; font-weight:700; text-transform:uppercase; letter-spacing:0.04em;">
                    Короткостроковий ризик
                </div>
                <div style="font-size:0.78rem; color:#475569; margin-top:0.45rem; line-height:1.45;">
                    {h1['desc']}
                </div>
            </div>
            <div style="margin-top:0.85rem; padding-top:0.65rem; border-top:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <div style="font-size:0.68rem; color:#94A3B8; font-weight:700; text-transform:uppercase;">Ціль при терапії</div>
                    <div style="font-size:1.1rem; font-weight:800; color:#059669;">{opt_1:.1%}</div>
                </div>
                <div style="text-align:right;">
                    <div style="font-size:0.68rem; color:#94A3B8; font-weight:700; text-transform:uppercase;">Потенціал</div>
                    <div style="font-size:1.1rem; font-weight:800; color:#059669;">-{delta_1:.1f}%</div>
                </div>
            </div>
        </div>
        """)

    with col_h2:
        render_html(f"""
        <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-left:6px solid {color_5}; border-radius:14px; padding:1.1rem; box-shadow:0 2px 8px rgba(0,0,0,0.03); height:100%; display:flex; flex-direction:column; justify-content:space-between;">
            <div>
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">
                    <span style="font-size:0.73rem; font-weight:800; color:{color_5}; background:{badge_bg_5}; border:1px solid {color_5}33; padding:0.2rem 0.55rem; border-radius:6px; text-transform:uppercase;">
                        ● {label_5}
                    </span>
                    <span style="font-size:0.8rem; font-weight:800; color:#1E293B;">📅 5 років</span>
                </div>
                <div style="font-size:2.35rem; font-weight:800; color:{color_5}; line-height:1.1; margin:0.35rem 0;">
                    {val_5:.1%}
                </div>
                <div style="font-size:0.75rem; color:#64748B; font-weight:700; text-transform:uppercase; letter-spacing:0.04em;">
                    Середньостроковий ризик
                </div>
                <div style="font-size:0.78rem; color:#475569; margin-top:0.45rem; line-height:1.45;">
                    {h5['desc']}
                </div>
            </div>
            <div style="margin-top:0.85rem; padding-top:0.65rem; border-top:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <div style="font-size:0.68rem; color:#94A3B8; font-weight:700; text-transform:uppercase;">Ціль при терапії</div>
                    <div style="font-size:1.1rem; font-weight:800; color:#059669;">{opt_5:.1%}</div>
                </div>
                <div style="text-align:right;">
                    <div style="font-size:0.68rem; color:#94A3B8; font-weight:700; text-transform:uppercase;">Потенціал</div>
                    <div style="font-size:1.1rem; font-weight:800; color:#059669;">-{delta_5:.1f}%</div>
                </div>
            </div>
        </div>
        """)

    with col_h3:
        render_html(f"""
        <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-left:6px solid {color_10}; border-radius:14px; padding:1.1rem; box-shadow:0 2px 8px rgba(0,0,0,0.03); height:100%; display:flex; flex-direction:column; justify-content:space-between;">
            <div>
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.4rem;">
                    <span style="font-size:0.73rem; font-weight:800; color:{color_10}; background:{badge_bg_10}; border:1px solid {color_10}33; padding:0.2rem 0.55rem; border-radius:6px; text-transform:uppercase;">
                        ● {label_10}
                    </span>
                    <span style="font-size:0.8rem; font-weight:800; color:#1E293B;">🎯 10 років (ESC)</span>
                </div>
                <div style="font-size:2.35rem; font-weight:800; color:{color_10}; line-height:1.1; margin:0.35rem 0;">
                    {val_10:.1%}
                </div>
                <div style="font-size:0.75rem; color:#64748B; font-weight:700; text-transform:uppercase; letter-spacing:0.04em;">
                    {'Ймовірність ССЗ (23 маркери)' if is_clinical_mode else 'Загальний 10-річний ризик'}
                </div>
                <div style="font-size:0.78rem; color:#475569; margin-top:0.45rem; line-height:1.45;">
                    {h10['desc']}
                </div>
            </div>
            <div style="margin-top:0.85rem; padding-top:0.65rem; border-top:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <div style="font-size:0.68rem; color:#94A3B8; font-weight:700; text-transform:uppercase;">Ціль при терапії</div>
                    <div style="font-size:1.1rem; font-weight:800; color:#059669;">{opt_10:.1%}</div>
                </div>
                <div style="text-align:right;">
                    <div style="font-size:0.68rem; color:#94A3B8; font-weight:700; text-transform:uppercase;">Потенціал</div>
                    <div style="font-size:1.1rem; font-weight:800; color:#059669;">-{delta_10:.1f}%</div>
                </div>
            </div>
        </div>
        """)

    # Блок клінічного опису та біометричних маркерів пацієнта
    render_html(f"""
    <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:12px; padding:0.9rem 1.15rem; margin-top:0.9rem; margin-bottom:1.3rem;">
        <div style="color:#334155; font-size:0.88rem; line-height:1.55; margin-bottom:0.6rem;">
            <b>Клінічна інтерпретація:</b> {risk_desc}
        </div>
        <div class="bio-pill-row">
            {chips_html}
        </div>
    </div>
    """)

    # Формування точного опису змін What-If для PDF-звіту (без нульових/порожніх полів)
    def _build_sim_pdf_data():
        if not is_clinical_mode:
            changed = abs(prob - sim_new_prob) >= 0.002 or abs(float(sim_patient['weight'].iloc[0]) - float(input_data['weight'].iloc[0])) >= 0.4
            steps_txt = "Модифікація факторів способу життя та ваги"
        else:
            b_r = input_data.iloc[0]
            s_r = sim_patient.iloc[0]
            checks = [
                ('ap_hi', 'САТ', 0, ' мм'),
                ('ap_lo', 'ДАТ', 0, ' мм'),
                ('heart_rate', 'ЧСС', 0, ' уд/хв'),
                ('ldl_chol', 'ЛПНЩ', 1, ' ммоль/л'),
                ('tot_chol', 'ЗХ', 1, ' ммоль/л'),
                ('hdl_chol', 'ЛПВЩ', 2, ' ммоль/л'),
                ('triglycerides', 'ТГ', 1, ' ммоль/л'),
                ('glucose_fasting', 'Глюкоза', 1, ' ммоль/л'),
                ('hba1c', 'HbA1c', 1, '%'),
                ('weight', 'Маса тіла', 1, ' кг'),
                ('cigs_per_day', 'Сигарети', 0, '/добу'),
            ]
            diffs = []
            for col, label, dec, unit in checks:
                bv = float(b_r.get(col, 0.0))
                sv = float(s_r.get(col, 0.0))
                if abs(bv - sv) >= (0.04 if dec >= 1 else 0.9):
                    fmt = f"{{:.{dec}f}}"
                    diffs.append(f"{label}: {fmt.format(bv)} → {fmt.format(sv)}{unit}")
            if int(round(float(b_r.get('physical_activity', 1)))) != int(round(float(s_r.get('physical_activity', 1)))):
                diffs.append("Активність: " + ("додано ≥150 хв/т" if float(s_r.get('physical_activity', 0)) >= 0.5 else "знижено"))
            if int(round(float(b_r.get('alcohol_status', 0)))) != int(round(float(s_r.get('alcohol_status', 0)))):
                diffs.append("Алкоголь: " + ("відмова" if float(s_r.get('alcohol_status', 0)) < 0.5 else "підвищено"))
            changed = len(diffs) > 0 or abs(prob - sim_new_prob) >= 0.002
            steps_txt = "; ".join(diffs) if diffs else "Модифікація клінічних параметрів у What-If"

        if not changed:
            return {'is_modified': False}
        s_clr = "#059669" if sim_new_prob < 0.18 else ("#D97706" if sim_new_prob < 0.35 else "#DC2626")
        s_cat = "Низький ризик (<18%)" if sim_new_prob < 0.18 else ("Помірний ризик (18–34%)" if sim_new_prob < 0.35 else "Високий ризик (≥35%)")
        return {
            'is_modified': True,
            'selected_steps': steps_txt,
            'new_prob': float(sim_new_prob),
            'diff': float(prob - sim_new_prob),
            'color': s_clr,
            'category': s_cat,
        }

    # PDF Report generator function
    def generate_pdf_report_bytes():
        live_plan = st.session_state.get('_latest_therapy_plan', pre_therapy_plan)
        buf = pdf_generator.build_clinical_report_pdf(
            patient_info=patient_info,
            prob=prob,
            risk_label=risk_label,
            risk_color_hex=risk_color,
            risk_desc=risk_desc,
            shap_val_display=shap_val_display,
            top_risks=top_risks,
            top_protect=top_protect,
            opt_prob=opt_prob,
            delta_total=delta_total,
            candidate_actions=candidate_actions,
            sim_patient_data=_build_sim_pdf_data(),
            subdisease_risks=subdisease_risks,
            time_horizons=time_horizons,
            input_row=input_data.iloc[0],
            is_clinical=is_clinical_mode,
            translations=active_translations,
            therapy_plan=live_plan,
        )
        return buf.getvalue()

    # 5 КЛІНІЧНО-АНАЛІТИЧНИХ ВКЛАДОК
    res_tab1, res_tab2, res_tab3, res_tab4, res_tab5 = st.tabs([
        "📋 Профіль пацієнта & Аналіз",
        "🫀 5 Нозологій & Горизонти",
        "⚡ Що-якщо? (What-If)",
        "💊 План терапії & Ліки",
        "📄 Висновок (PDF)"
    ])

    # ── TAB 1: КЛІНІЧНИЙ ПРОФІЛЬ ПАЦІЄНТА, ВІДХИЛЕННЯ ТА XAI-ФАКТОРИ ──
    with res_tab1:
        biomarker_groups = evaluate_patient_biomarkers(input_data.iloc[0], is_clinical_mode)
        radar_scores = calculate_radar_scores(input_data, is_clinical_mode)

        with st.container(border=True, key="tab1_profile_card"):
            render_html("""
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.4rem; margin-bottom:0.75rem; padding-bottom:0.55rem; border-bottom:1px solid #CBD5E1;">
                <div>
                    <div style="font-size:1.0rem; font-weight:800; color:#0F172A;">
                        🩺 Картка клінічного профілю та відхилення від норми
                    </div>
                    <div style="font-size:0.78rem; color:#475569; margin-top:0.12rem;">
                        Зіставлення всіх введених показників пацієнта з референсними нормами ESC / ВООЗ (зелений — норма, жовтий — прикордонно, червоний/синій — відхилення).
                    </div>
                </div>
                <span style="background:#FFFFFF; border:1px solid #BFDBFE; color:#1D4ED8; font-size:0.71rem; font-weight:800; padding:0.22rem 0.65rem; border-radius:999px; white-space:nowrap;">
                    ESC / ВООЗ • Контроль норми
                </span>
            </div>
            """)

            p_cols = st.columns(len(biomarker_groups), gap="small")
            for p_col, grp in zip(p_cols, biomarker_groups):
                with p_col:
                    rows_markup = []
                    for itm in grp['items']:
                        rows_markup.append(
                            f'<div style="padding:0.42rem 0; border-bottom:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:flex-start; gap:0.4rem;">'
                            f'<div style="min-width:0;">'
                            f'<div style="font-size:0.72rem; color:#64748B; font-weight:600;">{itm["label"]}</div>'
                            f'<div style="font-size:0.83rem; color:#0F172A; font-weight:800; line-height:1.25;">{itm["value"]}</div>'
                            f'<div style="font-size:0.68rem; color:#94A3B8;">Норма: {itm["norm"]}</div>'
                            f'</div>'
                            f'<span style="flex-shrink:0; font-size:0.67rem; font-weight:700; color:{itm["color"]}; background:{itm["bg"]}; border:1px solid {itm["color"]}44; padding:0.14rem 0.42rem; border-radius:999px; white-space:nowrap;">{itm["status"]}</span>'
                            f'</div>'
                        )
                    render_html(f"""
                    <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-top:3px solid {grp['accent']}; border-radius:11px; padding:0.65rem 0.75rem 0.45rem 0.75rem; height:100%;">
                        <div style="font-size:0.8rem; font-weight:800; color:#0F172A; margin-bottom:0.35rem;">
                            {grp['icon']} {grp['domain']}
                        </div>
                        {''.join(rows_markup)}
                    </div>
                    """)

        st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)

        c_prof_l, c_prof_r = st.columns([1.0, 1.15], gap="medium")
        with c_prof_l:
            with st.container(border=True, key="tab1_radar_card", height="stretch"):
                render_html("""
                <div class="whatif-domain-hdr" style="background:#ECFDF5; border-color:#A7F3D0;">
                    <span class="whatif-domain-title">🕸️ Шестикутник здоров’я (Відхилення від норми)</span>
                    <span class="whatif-domain-tag" style="background:#D1FAE5; color:#047857;">6 сфер ESC</span>
                </div>
                """)
                st.caption("Чим ближче контур пацієнта до зовнішньої зеленої межі (100%), тим краще стан системи; впадини показують зони відхилення.")
                st.plotly_chart(create_radar_chart(radar_scores), use_container_width=True, config={'displayModeBar': False})

                domain_names = ["Тиск (АТ)", "Ліпіди", "Глікемія", "Маса (ІМТ)", "Активність", "Звички"]
                pills_html = []
                for d_n, d_sc in zip(domain_names, radar_scores):
                    d_clr = "#059669" if d_sc >= 80 else ("#D97706" if d_sc >= 60 else "#DC2626")
                    d_bg = "#ECFDF5" if d_sc >= 80 else ("#FFFBEB" if d_sc >= 60 else "#FEF2F2")
                    pills_html.append(
                        f'<div style="background:{d_bg}; border:1px solid {d_clr}44; border-radius:8px; padding:0.35rem 0.55rem; display:flex; justify-content:space-between; align-items:center;">'
                        f'<span style="font-size:0.74rem; color:#334155; font-weight:700;">{d_n}</span>'
                        f'<span style="font-size:0.78rem; color:{d_clr}; font-weight:800;">{d_sc:.0f}%</span>'
                        f'</div>'
                    )
                render_html(f"""
                <div style="display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:0.4rem; margin-top:0.2rem;">
                    {''.join(pills_html)}
                </div>
                """)

        with c_prof_r:
            with st.container(border=True, key="tab1_drivers_card", height="stretch"):
                render_html("""
                <div class="whatif-domain-hdr" style="background:#EEF2FF; border-color:#C7D2FE;">
                    <span class="whatif-domain-title">📊 Чому модель оцінила такий ризик (Explainable AI)</span>
                    <span class="whatif-domain-tag" style="background:#E0E7FF; color:#4338CA;">TreeSHAP</span>
                </div>
                """)
                st.caption("Рейтинг реального впливу показників цього пацієнта: червоні смуги штовхають ризик угору, сині — працюють як захисний фактор.")
                st.plotly_chart(
                    create_shap_bar_chart(factors, active_translations),
                    use_container_width=True,
                    config={'displayModeBar': False}
                )

                c_f1, c_f2 = st.columns(2, gap="small")
                with c_f1:
                    st.markdown("<div style='font-size:0.72rem; font-weight:800; color:#DC2626; text-transform:uppercase; margin-bottom:0.3rem;'>▲ Підвищують ризик</div>", unsafe_allow_html=True)
                    if top_risks:
                        for f_key, s_v, f_val in top_risks[:3]:
                            lbl = format_feature_label_with_value(str(f_key), active_translations.get(f_key, f_key), float(f_val))
                            render_html(f"""
                            <div style="background:#FEF2F2; border:1px solid #FECACA; border-radius:8px; padding:0.38rem 0.6rem; margin-bottom:0.32rem; font-size:0.76rem; display:flex; justify-content:space-between; gap:0.3rem;">
                                <b style="color:#1E293B;">{lbl}</b>
                                <span style="color:#DC2626; font-weight:800; white-space:nowrap;">+{s_v:.2f}</span>
                            </div>
                            """)
                    else:
                        st.caption("Виражених факторів ризику не виявлено.")

                with c_f2:
                    st.markdown("<div style='font-size:0.72rem; font-weight:800; color:#2563EB; text-transform:uppercase; margin-bottom:0.3rem;'>▼ Захисні фактори</div>", unsafe_allow_html=True)
                    if top_protect:
                        for f_key, s_v, f_val in top_protect[:3]:
                            lbl = format_feature_label_with_value(str(f_key), active_translations.get(f_key, f_key), float(f_val))
                            render_html(f"""
                            <div style="background:#EFF6FF; border:1px solid #BFDBFE; border-radius:8px; padding:0.38rem 0.6rem; margin-bottom:0.32rem; font-size:0.76rem; display:flex; justify-content:space-between; gap:0.3rem;">
                                <b style="color:#1E293B;">{lbl}</b>
                                <span style="color:#2563EB; font-weight:800; white-space:nowrap;">{s_v:.2f}</span>
                            </div>
                            """)
                    else:
                        st.caption("Захисні фактори в межах базового рівня.")

        st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
        with st.expander("🔬 Детальна математична модель TreeSHAP (класичний waterfall-розклад логіту для наукового захисту)"):
            st.caption("Адитивний розклад Шеплі у просторі логарифму шансів моделі XGBoost від популяційного середнього E[f(X)] до індивідуального виходу f(x).")
            with pdf_generator.matplotlib_lock:
                plt.close('all')
                plt.rcParams['font.sans-serif'] = 'DejaVu Sans'
                plt.rcParams['font.family'] = 'sans-serif'
                plt.rcParams['text.usetex'] = False
                try:
                    plt.style.use('default')
                    fig = plt.figure(figsize=(8.2, 4.0), dpi=120)
                    shap.plots.waterfall(shap_val_display, max_display=9, show=False)
                    fig.patch.set_facecolor('#FFFFFF')
                    for ax in fig.axes:
                        ax.set_facecolor('#FFFFFF')
                    plt.tight_layout()
                    st.pyplot(fig)
                    plt.close('all')
                except Exception:
                    plt.close('all')
                    st.info("Не вдалося побудувати класичну водоспадну діаграму SHAP.")

    # ── TAB 2: 5 SUB-DISEASES & TIME HORIZONS ──
    with res_tab2:
        st.markdown("##### 🫀 Диференційована класифікація кардіоваскулярних патологій (МКХ-10):")
        st.caption("Декомпозиція загального кардіоваскулярного ризику за 5 окремими клінічними класами згідно з протоколами МОЗ України та ESC 2024:")

        for key, dis in subdisease_risks.items():
            d_p = dis['prob']
            d_clr = dis['color']
            d_badge_bg = "#FEF2F2" if d_p >= 0.35 else ("#FFFBEB" if d_p >= 0.18 else "#ECFDF5")
            d_cat = "Високий ризик" if d_p >= 0.35 else ("Помірний ризик" if d_p >= 0.18 else "Низький ризик")

            render_html(f"""
            <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-left:5px solid {d_clr}; border-radius:10px; padding:0.8rem 1rem; margin-bottom:0.6rem; box-shadow:0 1px 3px rgba(0,0,0,0.02);">
                <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:0.4rem;">
                    <div>
                        <span style="font-size:0.72rem; font-weight:800; color:#2563EB; background:#EFF6FF; border:1px solid #BFDBFE; padding:0.15rem 0.5rem; border-radius:4px;">
                            МКХ-10: {dis['code']}
                        </span>
                        <div style="font-size:0.95rem; font-weight:800; color:#1E293B; margin-top:0.25rem;">
                            {dis['name']}
                        </div>
                        <div style="font-size:0.8rem; color:#475569; margin-top:0.15rem; line-height:1.45;">
                            {dis['desc']}
                        </div>
                        <div style="font-size:0.75rem; color:#64748B; margin-top:0.35rem;">
                            <b>Ключові патогенетичні фактори:</b> {dis['drivers']}
                        </div>
                    </div>
                    <div style="text-align:right; min-width:115px;">
                        <span style="font-size:0.72rem; font-weight:700; color:{d_clr}; background:{d_badge_bg}; padding:0.2rem 0.6rem; border-radius:6px; border:1px solid {d_clr}33;">
                            ● {d_cat}
                        </span>
                        <div style="font-size:1.6rem; font-weight:800; color:{d_clr}; line-height:1.2; margin-top:0.2rem;">
                            {d_p:.1%}
                        </div>
                    </div>
                </div>
            </div>
            """)

        st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)
        st.markdown("##### ⏳ Прогнозний часовий горизонт розвитку ускладнень:")
        st.caption("Математичне моделювання динаміки захворювання за часовими інтервалами (поточна траєкторія vs активне терапевтичне втручання):")

        c_h1, c_h2, c_h3 = st.columns(3)
        h_cols = [c_h1, c_h2, c_h3]
        for col, (h_key, h_info) in zip(h_cols, time_horizons.items()):
            cur_v = h_info['current']
            opt_v = h_info['optimized']
            delta_h = cur_v - opt_v
            with col:
                render_html(f"""
                <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:12px; padding:0.9rem; text-align:center; height:100%;">
                    <div style="font-size:0.75rem; font-weight:700; color:#2563EB; text-transform:uppercase;">
                        {h_info['title']}
                    </div>
                    <div style="display:flex; justify-content:center; align-items:baseline; gap:0.5rem; margin-top:0.4rem;">
                        <div>
                            <div style="font-size:0.68rem; color:#64748B;">Поточний:</div>
                            <div style="font-size:1.35rem; font-weight:800; color:#DC2626;">{cur_v:.1%}</div>
                        </div>
                        <div style="font-size:1.1rem; color:#94A3B8;">➔</div>
                        <div>
                            <div style="font-size:0.68rem; color:#059669;">Оптимум:</div>
                            <div style="font-size:1.35rem; font-weight:800; color:#059669;">{opt_v:.1%}</div>
                        </div>
                    </div>
                    <div style="font-size:0.72rem; font-weight:700; color:#059669; margin-top:0.3rem;">
                        Потенціал зниження: -{delta_h*100:.1f}%
                    </div>
                    <div style="font-size:0.75rem; color:#475569; margin-top:0.45rem; line-height:1.4; text-align:left;">
                        {h_info['desc']}
                    </div>
                </div>
                """)

        st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)
        render_html("""
        <div style="background:#EFF6FF; border:1px solid #BFDBFE; border-radius:10px; padding:0.85rem 1rem; font-size:0.82rem; color:#1E3A8A; line-height:1.55;">
            <b>🔗 Взаємозв'язки та патофізіологічні ланцюги (Аналіз коморбідності):</b><br>
            • <b>Аритмії та Інсульт:</b> Фібриляція передсердь збільшує ризик кардіоемболічного інсульту у <b>5 разів</b> внаслідок стазу крові у вушку лівого передсердя.<br>
            • <b>Гіпертензія та ІХС:</b> САТ &gt;140 мм рт. ст. спричиняє гіпертрофію лівого шлуночка та ендотеліальну дисфункцію, прискорюючи ріст нестабільних коронарних бляшок.<br>
            • <b>Цукровий діабет та ХСН:</b> Поєднання діабетичної мікроангіопатії з гіпертензією підвищує ризик серцевої недостатності на <b>70%</b> (кардіоренальний синдром).
        </div>
        """)

    # ── TAB 3: WHAT-IF SIMULATOR ──
    with res_tab3:
        st.markdown("##### ⚡ Контрфактичне моделювання рішень (What-If Симулятор):")
        st.caption("Початково всі важелі стоять точно на ваших введених значеннях із калькулятора. Рухайте повзунки вгору або вниз, щоб оцінити вплив як підвищених, так і занижених значень:")

        # Розрахунок дельти ризику
        p_diff = (prob - sim_new_prob) * 100
        rel_diff = (p_diff / (prob * 100) * 100) if prob > 0 else 0
        sim_clr = "#059669" if sim_new_prob < 0.18 else ("#D97706" if sim_new_prob < 0.35 else "#DC2626")
        sim_cat = "Низький ризик" if sim_new_prob < 0.18 else ("Помірний ризик" if sim_new_prob < 0.35 else "Високий ризик")

        # 1. ТРИ ПІДГРУПИ НА 3 ЧАСОВІ ГОРИЗОНТИ (симуляція)
        st.markdown("###### ⏱️ Прогнозний вплив втручань на 3 часові горизонти:")

        wh1 = sim_time_horizons['1_year']
        w_cur_1, w_opt_1 = wh1['current'], wh1['optimized']
        w_delta_1 = (w_cur_1 - w_opt_1) * 100
        w_cclr_1 = "#DC2626" if w_cur_1 >= 0.05 else ("#D97706" if w_cur_1 >= 0.025 else "#059669")
        w_clr_1 = "#DC2626" if w_opt_1 >= 0.05 else ("#D97706" if w_opt_1 >= 0.025 else "#059669")
        w_bg_1 = "#FEF2F2" if w_opt_1 >= 0.05 else ("#FFFBEB" if w_opt_1 >= 0.025 else "#ECFDF5")
        w_lbl_1 = "Високий (≥5%)" if w_opt_1 >= 0.05 else ("Помірний (2.5–5%)" if w_opt_1 >= 0.025 else "Низький (<2.5%)")
        w_dtxt_1, w_dclr_1, w_dlbl_1 = _format_delta_style(w_delta_1)

        wh5 = sim_time_horizons['5_year']
        w_cur_5, w_opt_5 = wh5['current'], wh5['optimized']
        w_delta_5 = (w_cur_5 - w_opt_5) * 100
        w_cclr_5 = "#DC2626" if w_cur_5 >= 0.20 else ("#D97706" if w_cur_5 >= 0.10 else "#059669")
        w_clr_5 = "#DC2626" if w_opt_5 >= 0.20 else ("#D97706" if w_opt_5 >= 0.10 else "#059669")
        w_bg_5 = "#FEF2F2" if w_opt_5 >= 0.20 else ("#FFFBEB" if w_opt_5 >= 0.10 else "#ECFDF5")
        w_lbl_5 = "Високий (≥20%)" if w_opt_5 >= 0.20 else ("Помірний (10–20%)" if w_opt_5 >= 0.10 else "Низький (<10%)")
        w_dtxt_5, w_dclr_5, w_dlbl_5 = _format_delta_style(w_delta_5)

        wh10 = sim_time_horizons['10_year']
        w_cur_10, w_opt_10 = wh10['current'], wh10['optimized']
        w_delta_10 = (w_cur_10 - w_opt_10) * 100
        w_cclr_10 = "#DC2626" if w_cur_10 >= 0.35 else ("#D97706" if w_cur_10 >= 0.18 else "#059669")
        w_clr_10 = "#DC2626" if w_opt_10 >= 0.35 else ("#D97706" if w_opt_10 >= 0.18 else "#059669")
        w_bg_10 = "#FEF2F2" if w_opt_10 >= 0.35 else ("#FFFBEB" if w_opt_10 >= 0.18 else "#ECFDF5")
        w_lbl_10 = "Високий (≥35%)" if w_opt_10 >= 0.35 else ("Помірний (18–34%)" if w_opt_10 >= 0.18 else "Низький (<18%)")
        w_dtxt_10, w_dclr_10, w_dlbl_10 = _format_delta_style(w_delta_10)

        col_wh1, col_wh2, col_wh3 = st.columns(3, gap="medium")

        with col_wh1:
            render_html(f"""
            <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-left:5px solid {w_clr_1}; border-radius:12px; padding:0.95rem 1rem; box-shadow:0 1px 4px rgba(0,0,0,0.03); height:100%; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.35rem;">
                        <span style="font-size:0.72rem; font-weight:800; color:{w_clr_1}; background:{w_bg_1}; border:1px solid {w_clr_1}33; padding:0.15rem 0.5rem; border-radius:5px; text-transform:uppercase;">
                            ● {w_lbl_1}
                        </span>
                        <span style="font-size:0.78rem; font-weight:800; color:#1E293B;">⏱️ 1 рік</span>
                    </div>
                    <div style="display:flex; align-items:baseline; justify-content:space-between; margin-top:0.4rem; padding:0.4rem 0.6rem; background:#F8FAFC; border-radius:8px; border:1px solid #F1F5F9;">
                        <div>
                            <div style="font-size:0.68rem; color:#64748B; font-weight:700;">Поточний:</div>
                            <div style="font-size:1.25rem; font-weight:800; color:{w_cclr_1};">{w_cur_1:.1%}</div>
                        </div>
                        <div style="font-size:1.1rem; color:#94A3B8; font-weight:700;">➔</div>
                        <div style="text-align:right;">
                            <div style="font-size:0.68rem; color:#64748B; font-weight:700;">Змодельований:</div>
                            <div style="font-size:1.25rem; font-weight:800; color:{w_clr_1};">{w_opt_1:.1%}</div>
                        </div>
                    </div>
                    <div style="font-size:0.75rem; color:#475569; margin-top:0.45rem; line-height:1.4;">
                        {wh1['desc']}
                    </div>
                </div>
                <div style="margin-top:0.65rem; padding-top:0.5rem; border-top:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-size:0.72rem; color:#64748B; font-weight:600;">{w_dlbl_1}</span>
                    <span style="font-size:0.95rem; font-weight:800; color:{w_dclr_1};">{w_dtxt_1}</span>
                </div>
            </div>
            """)

        with col_wh2:
            render_html(f"""
            <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-left:5px solid {w_clr_5}; border-radius:12px; padding:0.95rem 1rem; box-shadow:0 1px 4px rgba(0,0,0,0.03); height:100%; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.35rem;">
                        <span style="font-size:0.72rem; font-weight:800; color:{w_clr_5}; background:{w_bg_5}; border:1px solid {w_clr_5}33; padding:0.15rem 0.5rem; border-radius:5px; text-transform:uppercase;">
                            ● {w_lbl_5}
                        </span>
                        <span style="font-size:0.78rem; font-weight:800; color:#1E293B;">📅 5 років</span>
                    </div>
                    <div style="display:flex; align-items:baseline; justify-content:space-between; margin-top:0.4rem; padding:0.4rem 0.6rem; background:#F8FAFC; border-radius:8px; border:1px solid #F1F5F9;">
                        <div>
                            <div style="font-size:0.68rem; color:#64748B; font-weight:700;">Поточний:</div>
                            <div style="font-size:1.25rem; font-weight:800; color:{w_cclr_5};">{w_cur_5:.1%}</div>
                        </div>
                        <div style="font-size:1.1rem; color:#94A3B8; font-weight:700;">➔</div>
                        <div style="text-align:right;">
                            <div style="font-size:0.68rem; color:#64748B; font-weight:700;">Змодельований:</div>
                            <div style="font-size:1.25rem; font-weight:800; color:{w_clr_5};">{w_opt_5:.1%}</div>
                        </div>
                    </div>
                    <div style="font-size:0.75rem; color:#475569; margin-top:0.45rem; line-height:1.4;">
                        {wh5['desc']}
                    </div>
                </div>
                <div style="margin-top:0.65rem; padding-top:0.5rem; border-top:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-size:0.72rem; color:#64748B; font-weight:600;">{w_dlbl_5}</span>
                    <span style="font-size:0.95rem; font-weight:800; color:{w_dclr_5};">{w_dtxt_5}</span>
                </div>
            </div>
            """)

        with col_wh3:
            render_html(f"""
            <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-left:5px solid {w_clr_10}; border-radius:12px; padding:0.95rem 1rem; box-shadow:0 1px 4px rgba(0,0,0,0.03); height:100%; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.35rem;">
                        <span style="font-size:0.72rem; font-weight:800; color:{w_clr_10}; background:{w_bg_10}; border:1px solid {w_clr_10}33; padding:0.15rem 0.5rem; border-radius:5px; text-transform:uppercase;">
                            ● {w_lbl_10}
                        </span>
                        <span style="font-size:0.78rem; font-weight:800; color:#1E293B;">🎯 10 років</span>
                    </div>
                    <div style="display:flex; align-items:baseline; justify-content:space-between; margin-top:0.4rem; padding:0.4rem 0.6rem; background:#F8FAFC; border-radius:8px; border:1px solid #F1F5F9;">
                        <div>
                            <div style="font-size:0.68rem; color:#64748B; font-weight:700;">Поточний:</div>
                            <div style="font-size:1.25rem; font-weight:800; color:{w_cclr_10};">{w_cur_10:.1%}</div>
                        </div>
                        <div style="font-size:1.1rem; color:#94A3B8; font-weight:700;">➔</div>
                        <div style="text-align:right;">
                            <div style="font-size:0.68rem; color:#64748B; font-weight:700;">Змодельований:</div>
                            <div style="font-size:1.25rem; font-weight:800; color:{w_clr_10};">{w_opt_10:.1%}</div>
                        </div>
                    </div>
                    <div style="font-size:0.75rem; color:#475569; margin-top:0.45rem; line-height:1.4;">
                        {wh10['desc']}
                    </div>
                </div>
                <div style="margin-top:0.65rem; padding-top:0.5rem; border-top:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-size:0.72rem; color:#64748B; font-weight:600;">{w_dlbl_10}</span>
                    <span style="font-size:0.95rem; font-weight:800; color:{w_dclr_10};">{w_dtxt_10}</span>
                </div>
            </div>
            """)

        # Підсумковий банер інтегрального ризику
        sum_dtxt, sum_dclr, sum_dlbl = _format_delta_style(p_diff)
        rel_str = f"(-{rel_diff:.1f}% відносно)" if p_diff > 0.05 else (f"(+{abs(rel_diff):.1f}% відносно)" if p_diff < -0.05 else "(рівень без змін)")
        render_html(f"""
        <div class="whatif-box" style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:12px; padding:0.9rem 1.2rem; margin:0.9rem 0 0.8rem 0;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
                <div>
                    <span style="font-size:0.75rem; font-weight:700; text-transform:uppercase; color:#64748B;">Результат змодельованих змін (10-річний прогноз):</span>
                    <div style="font-size:1.3rem; font-weight:800; color:{sim_clr}; margin-top:0.15rem;">
                        {prob:.1%} ➔ {sim_new_prob:.1%} <span style="font-size:0.85rem; color:#64748B; font-weight:600;">({sim_cat})</span>
                    </div>
                </div>
                <div style="text-align:right;">
                    <span style="font-size:0.75rem; font-weight:700; color:{sum_dclr}; text-transform:uppercase;">{sum_dlbl}</span>
                    <div style="font-size:1.4rem; font-weight:800; color:{sum_dclr};">
                        {sum_dtxt} <span style="font-size:0.85rem; color:{sum_dclr};">{rel_str}</span>
                    </div>
                </div>
            </div>
        </div>
        """)

        # Попередження про ризик критично занижених значень (J/U-крива)
        low_alerts = []
        s_bmi_chk = float(sim_patient['BMI'].iloc[0])
        if s_bmi_chk < 18.5:
            low_alerts.append(f"<b>Дефіцит маси тіла (ІМТ {s_bmi_chk} &lt; 18.5):</b> ризик саркопенії, дистрофії міокарда та аритмій (Global BMI Collaboration).")
        if is_clinical_mode:
            s_sbp_chk = float(sim_patient['ap_hi'].iloc[0])
            s_dbp_chk = float(sim_patient['ap_lo'].iloc[0])
            s_hr_chk = float(sim_patient['heart_rate'].iloc[0])
            s_tc_chk = float(sim_patient['tot_chol'].iloc[0])
            s_hdl_chk = float(sim_patient['hdl_chol'].iloc[0])
            s_tg_chk = float(sim_patient['triglycerides'].iloc[0])
            s_glu_chk = float(sim_patient['glucose_fasting'].iloc[0])
            s_hba_chk = float(sim_patient['hba1c'].iloc[0])
            if s_sbp_chk < 105:
                low_alerts.append(f"<b>Артеріальна гіпотензія (САТ {s_sbp_chk:.0f} &lt; 105):</b> ризик церебральної та коронарної гіпоперфузії (CLARIFY J-крива).")
            if s_dbp_chk < 65:
                low_alerts.append(f"<b>Занижений діастолічний тиск (ДАТ {s_dbp_chk:.0f} &lt; 65):</b> порушення діастолічного кровотоку коронарних артерій (INVEST / CLARIFY HR 1.4–2.0).")
            if s_hr_chk < 58:
                low_alerts.append(f"<b>Брадикардія (ЧСС {s_hr_chk:.0f} &lt; 58 уд/хв):</b> хронотропна недостатність, ризик AV-блокад та синкопе.")
            if s_glu_chk < 3.9:
                low_alerts.append(f"<b>Гіпоглікемія (Глюкоза {s_glu_chk:.1f} &lt; 3.9):</b> адреналова реакція, подовження QT та гострі аритмії (ACCORD / ADA).")
            if s_hba_chk < 4.7:
                low_alerts.append(f"<b>Занижений HbA1c ({s_hba_chk:.1f}% &lt; 4.7%):</b> ознака латентних гіпоглікемій або системного виснаження.")
            if s_tc_chk < 3.4:
                low_alerts.append(f"<b>Гіпохолестеринемія (ЗХ {s_tc_chk:.1f} &lt; 3.4):</b> асоціюється з нутритивною недостатністю та ризиком геморагічного інсульту (NHANES / Framingham).")
            if s_hdl_chk > 2.4:
                low_alerts.append(f"<b>Екстремально високий ЛПВЩ ({s_hdl_chk:.2f} &gt; 2.4):</b> парадоксальна U-крива смертності (Copenhagen General Population Study).")
            if s_tg_chk < 0.65:
                low_alerts.append(f"<b>Знижені тригліцериди ({s_tg_chk:.1f} &lt; 0.65):</b> можливий маркер гіпертиреозу або мальабсорбції.")

        if low_alerts:
            render_html(f"""
            <div style="background:#FEF2F2; border:1px solid #FECACA; border-left:5px solid #DC2626; border-radius:10px; padding:0.75rem 1rem; margin:0 0 1rem 0; font-size:0.8rem; color:#7F1D1D; line-height:1.5;">
                <b>⚠️ Клінічні застереження щодо занижених / аномальних значень (U/J-крива ризику):</b><br>
                {'<br>'.join([f'• {a}' for a in low_alerts])}
            </div>
            """)

        # 2. 5 НОЗОЛОГІЙ У 2 РЯДИ (РЯД 1: 3 БЛОКИ, РЯД 2: 2 БЛОКИ)
        st.markdown("###### 🫀 Динаміка 5 окремих кардіоваскулярних нозологій (МКХ-10):")
        st.caption("Оцінка зміни ймовірності кожної конкретної патології при модифікації обраних параметрів:")

        # Ряд 1: 3 блоки
        row1_keys = ['ihd', 'infarction', 'stroke']
        col_r1, col_r2, col_r3 = st.columns(3, gap="small")
        for c, k in zip([col_r1, col_r2, col_r3], row1_keys):
            base_dis = subdisease_risks[k]
            sim_dis = sim_subdisease_risks[k]
            b_p = base_dis['prob']
            s_p = sim_dis['prob']
            d_p = (b_p - s_p) * 100
            b_clr = "#DC2626" if b_p >= 0.35 else ("#D97706" if b_p >= 0.18 else "#059669")
            s_clr = "#DC2626" if s_p >= 0.35 else ("#D97706" if s_p >= 0.18 else "#059669")
            s_bg = "#FEF2F2" if s_p >= 0.35 else ("#FFFBEB" if s_p >= 0.18 else "#ECFDF5")
            s_cat = "Високий" if s_p >= 0.35 else ("Помірний" if s_p >= 0.18 else "Низький")
            d_txt, d_clr, d_lbl = _format_delta_style(d_p)
            with c:
                render_html(f"""
                <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-top:4px solid {s_clr}; border-radius:10px; padding:0.75rem 0.85rem; height:100%; box-shadow:0 1px 3px rgba(0,0,0,0.02); display:flex; flex-direction:column; justify-content:space-between;">
                    <div>
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <span style="font-size:0.68rem; font-weight:800; color:#2563EB; background:#EFF6FF; border:1px solid #BFDBFE; padding:0.1rem 0.4rem; border-radius:4px;">
                                МКХ-10: {base_dis['code']}
                            </span>
                            <span style="font-size:0.68rem; font-weight:700; color:{s_clr}; background:{s_bg}; padding:0.12rem 0.45rem; border-radius:4px; border:1px solid {s_clr}33;">
                                ● {s_cat}
                            </span>
                        </div>
                        <div style="font-size:0.86rem; font-weight:800; color:#1E293B; margin-top:0.35rem; line-height:1.25;">
                            {base_dis['short_name']}
                        </div>
                        <div style="display:flex; justify-content:space-between; align-items:baseline; margin-top:0.4rem; padding:0.3rem 0.5rem; background:#F8FAFC; border-radius:6px; border:1px solid #F1F5F9;">
                            <div>
                                <span style="font-size:0.66rem; color:#64748B;">Вихідний:</span>
                                <b style="font-size:0.92rem; color:{b_clr}; margin-left:0.2rem;">{b_p:.1%}</b>
                            </div>
                            <span style="font-size:0.8rem; color:#94A3B8;">➔</span>
                            <div>
                                <span style="font-size:0.66rem; color:#64748B;">Симуляція:</span>
                                <b style="font-size:0.92rem; color:{s_clr}; margin-left:0.2rem;">{s_p:.1%}</b>
                            </div>
                        </div>
                    </div>
                    <div style="margin-top:0.45rem; padding-top:0.35rem; border-top:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:center;">
                        <span style="font-size:0.68rem; color:#64748B;">{d_lbl}</span>
                        <b style="font-size:0.84rem; color:{d_clr};">{d_txt}</b>
                    </div>
                </div>
                """)

        st.markdown("<div style='height:0.25rem;'></div>", unsafe_allow_html=True)

        # Ряд 2: 2 блоки
        row2_keys = ['arrhythmia', 'hypertension_hf']
        col_r4, col_r5 = st.columns(2, gap="small")
        for c, k in zip([col_r4, col_r5], row2_keys):
            base_dis = subdisease_risks[k]
            sim_dis = sim_subdisease_risks[k]
            b_p = base_dis['prob']
            s_p = sim_dis['prob']
            d_p = (b_p - s_p) * 100
            b_clr = "#DC2626" if b_p >= 0.35 else ("#D97706" if b_p >= 0.18 else "#059669")
            s_clr = "#DC2626" if s_p >= 0.35 else ("#D97706" if s_p >= 0.18 else "#059669")
            s_bg = "#FEF2F2" if s_p >= 0.35 else ("#FFFBEB" if s_p >= 0.18 else "#ECFDF5")
            s_cat = "Високий" if s_p >= 0.35 else ("Помірний" if s_p >= 0.18 else "Низький")
            d_txt, d_clr, d_lbl = _format_delta_style(d_p)
            with c:
                render_html(f"""
                <div style="background:#FFFFFF; border:1px solid #E2E8F0; border-top:4px solid {s_clr}; border-radius:10px; padding:0.75rem 0.85rem; height:100%; box-shadow:0 1px 3px rgba(0,0,0,0.02); display:flex; flex-direction:column; justify-content:space-between;">
                    <div>
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <span style="font-size:0.68rem; font-weight:800; color:#2563EB; background:#EFF6FF; border:1px solid #BFDBFE; padding:0.1rem 0.4rem; border-radius:4px;">
                                МКХ-10: {base_dis['code']}
                            </span>
                            <span style="font-size:0.68rem; font-weight:700; color:{s_clr}; background:{s_bg}; padding:0.12rem 0.45rem; border-radius:4px; border:1px solid {s_clr}33;">
                                ● {s_cat}
                            </span>
                        </div>
                        <div style="font-size:0.86rem; font-weight:800; color:#1E293B; margin-top:0.35rem; line-height:1.25;">
                            {base_dis['short_name']}
                        </div>
                        <div style="display:flex; justify-content:space-between; align-items:baseline; margin-top:0.4rem; padding:0.3rem 0.5rem; background:#F8FAFC; border-radius:6px; border:1px solid #F1F5F9;">
                            <div>
                                <span style="font-size:0.66rem; color:#64748B;">Вихідний:</span>
                                <b style="font-size:0.92rem; color:{b_clr}; margin-left:0.2rem;">{b_p:.1%}</b>
                            </div>
                            <span style="font-size:0.8rem; color:#94A3B8;">➔</span>
                            <div>
                                <span style="font-size:0.66rem; color:#64748B;">Симуляція:</span>
                                <b style="font-size:0.92rem; color:{s_clr}; margin-left:0.2rem;">{s_p:.1%}</b>
                            </div>
                        </div>
                    </div>
                    <div style="margin-top:0.45rem; padding-top:0.35rem; border-top:1px dashed #E2E8F0; display:flex; justify-content:space-between; align-items:center;">
                        <span style="font-size:0.68rem; color:#64748B;">{d_lbl}</span>
                        <b style="font-size:0.84rem; color:{d_clr};">{d_txt}</b>
                    </div>
                </div>
                """)

        # 3. РОЗШИРЕНІ ІНТЕРАКТИВНІ ВАЖЕЛІ КЕРУВАННЯ (BENTO WORKSPACE)
        st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)
        with st.container(border=True, key="whatif_controls_shell"):
            mode_tag_txt = "Клініка • 23 маркери • U/J-модель" if is_clinical_mode else "Скринінг • 12 факторів"
            render_html(f"""
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem; margin-bottom:0.85rem; padding-bottom:0.65rem; border-bottom:1px solid #CBD5E1;">
                <div>
                    <div style="font-size:1rem; font-weight:800; color:#0F172A; display:flex; align-items:center; gap:0.45rem;">
                        <span>🎛️ Інтерактивні важелі керування симуляцією</span>
                    </div>
                    <div style="font-size:0.79rem; color:#475569; margin-top:0.15rem;">
                        Стартові положення відповідають вашим даним із калькулятора. Налаштуйте біомаркери або активуйте швидкі пресети втручань:
                    </div>
                    <div style="display:flex; flex-wrap:wrap; gap:0.7rem; margin-top:0.4rem; font-size:0.73rem; font-weight:700; color:#334155;">
                        <span style="display:inline-flex; align-items:center; gap:0.3rem;">
                            <span style="width:12px; height:4px; background:#2563EB; border-radius:2px; display:inline-block;"></span> Початкове значення (калькулятор)
                        </span>
                        <span style="display:inline-flex; align-items:center; gap:0.3rem; color:#15803D;">
                            <span style="width:12px; height:4px; background:#16A34A; border-radius:2px; display:inline-block;"></span> Підвищено вгору від початкового
                        </span>
                        <span style="display:inline-flex; align-items:center; gap:0.3rem; color:#DC2626;">
                            <span style="width:12px; height:4px; background:#DC2626; border-radius:2px; display:inline-block;"></span> Знижено вниз від початкового
                        </span>
                    </div>
                </div>
                <span style="background:#FFFFFF; border:1px solid #BFDBFE; color:#1D4ED8; font-size:0.72rem; font-weight:800; padding:0.25rem 0.7rem; border-radius:999px; white-space:nowrap;">
                    {mode_tag_txt}
                </span>
            </div>
            """)

            if not is_clinical_mode:
                c_w1, c_w2, c_w3 = st.columns(3, gap="medium")
                with c_w1:
                    with st.container(border=True, key="whatif_card_scr_1", height="stretch"):
                        render_html("""
                        <div class="whatif-domain-hdr" style="background:#FFF1F2; border-color:#FECDD3;">
                            <span class="whatif-domain-title">🫀 Фактори ризику</span>
                            <span class="whatif-domain-tag" style="background:#FFE4E6; color:#BE123C;">Базові</span>
                        </div>
                        """)
                        st.checkbox(
                            "Нормалізація тиску (<130/80)",
                            value=(high_bp == 0),
                            key="res_sim_control_bp",
                            help="Статус артеріального тиску: знято — гіпертензія (≥140/90), позначено — нормальний тиск (<130/80)."
                        )
                        st.checkbox(
                            "Контроль холестерину (<5.2)",
                            value=(high_chol == 0),
                            key="res_sim_control_chol",
                            help="Статус холестерину: позначено — холестерин у нормі."
                        )
                        st.checkbox(
                            "Нормалізація глікемії (без діабету)",
                            value=(diabetes == 0),
                            key="res_sim_control_diab",
                            help="Статус вуглеводного обміну: знято — діабет/предіабет, позначено — норма."
                        )
                with c_w2:
                    with st.container(border=True, key="whatif_card_scr_2", height="stretch"):
                        render_html("""
                        <div class="whatif-domain-hdr" style="background:#EEF2FF; border-color:#C7D2FE;">
                            <span class="whatif-domain-title">🚭 Звички та раціон</span>
                            <span class="whatif-domain-tag" style="background:#E0E7FF; color:#4338CA;">Профілактика</span>
                        </div>
                        """)
                        st.checkbox(
                            "Повна відмова від куріння",
                            value=(smoker == 0),
                            key="res_sim_quit_smoke",
                            help="Позначено — не палить (відмова від куріння), знято — регулярне паління."
                        )
                        st.checkbox(
                            "Без надмірного алкоголю",
                            value=(hvy_alcohol == 0),
                            key="res_sim_quit_alco",
                            help="Позначено — помірне споживання або відмова, знято — надмірне вживання алкоголю."
                        )
                        st.checkbox(
                            "Кардіодієта DASH (мало солі)",
                            value=False,
                            key="res_sim_dash_screening",
                            help="Додаткове дотримання антигіпертензивного раціону DASH."
                        )
                with c_w3:
                    with st.container(border=True, key="whatif_card_scr_3", height="stretch"):
                        render_html("""
                        <div class="whatif-domain-hdr" style="background:#ECFDF5; border-color:#A7F3D0;">
                            <span class="whatif-domain-title">🏃 Вага та активність</span>
                            <span class="whatif-domain-tag" style="background:#D1FAE5; color:#047857;">ІМТ / Рух</span>
                        </div>
                        """)
                        st.checkbox(
                            "Регулярні тренування (≥150 хв)",
                            value=bool(phys_activity),
                            key="res_sim_add_sport",
                            help="Щонайменше 150 хвилин рухової активності помірної інтенсивності на тиждень."
                        )
                        scr_max_w = max(160.0, float(round(w_val + 20.0, 1)))
                        s_scr_w = st.slider(
                            "Цільова маса тіла (кг)",
                            min_value=35.0,
                            max_value=scr_max_w,
                            value=float(round(w_val * 2) / 2),
                            step=0.5,
                            key="res_target_scr_weight",
                            help="Поточна/цільова вага пацієнта. Зниження нижче ІМТ 18.5 чи збільшення вище ІМТ 25 підвищує ризик (U-крива)."
                        )
                        s_scr_bmi = round(s_scr_w / ((h_val / 100.0) ** 2), 1)
                        if s_scr_bmi < 18.5:
                            scr_bmi_bg, scr_bmi_bd, scr_bmi_clr, scr_bmi_lbl = "#E0F2FE", "#7DD3FC", "#0369A1", "⚠️ Дефіцит маси (ризик ↑)"
                        elif s_scr_bmi >= 30.0:
                            scr_bmi_bg, scr_bmi_bd, scr_bmi_clr, scr_bmi_lbl = "#FEF2F2", "#FCA5A5", "#B91C1C", "🔴 Ожиріння (ризик ↑)"
                        elif s_scr_bmi >= 25.0:
                            scr_bmi_bg, scr_bmi_bd, scr_bmi_clr, scr_bmi_lbl = "#FFFBEB", "#FCD34D", "#B45309", "🔸 Надлишкова вага"
                        else:
                            scr_bmi_bg, scr_bmi_bd, scr_bmi_clr, scr_bmi_lbl = "#ECFDF5", "#86EFAC", "#047857", "✅ Норма ВООЗ"
                        render_html(f"""
                        <div class="whatif-live-strip" style="background:{scr_bmi_bg}; border-color:{scr_bmi_bd}; color:{scr_bmi_clr};">
                            <span>ІМТ: <b>{s_scr_bmi} кг/м²</b></span>
                            <span>{scr_bmi_lbl}</span>
                        </div>
                        """)
                slider_specs = [
                    ("res_target_scr_weight", 35.0, scr_max_w, float(round(w_val * 2) / 2), s_scr_w, False),
                ]
            else:
                # ЗБАЛАНСОВАНА 2x2 BENTO-СІТКА ДЛЯ КЛІНІЧНИХ ВАЖЕЛІВ (23 ОЗНАКИ)
                r1_c1, r1_c2 = st.columns(2, gap="medium")

                with r1_c1:
                    with st.container(border=True, key="whatif_card_hemo", height="stretch"):
                        render_html("""
                        <div class="whatif-domain-hdr" style="background:#FFF1F2; border-color:#FECDD3;">
                            <span class="whatif-domain-title">🫀 Гемодинаміка та ритм серця</span>
                            <span class="whatif-domain-tag" style="background:#FFE4E6; color:#BE123C;">АТ + ЧСС</span>
                        </div>
                        <div class="whatif-sublabel">Артеріальний тиск</div>
                        """)
                        st.checkbox(
                            "Швидка корекція АТ (ESC 120/76)",
                            value=init_sim_clin_bp,
                            key="res_sim_clin_bp",
                            on_change=_on_toggle_bp_opt,
                            help="Швидко виставляє цільовий тиск на 120/76 мм рт. ст. або повертає початкові значення. Повзунки САТ і ДАТ завжди можна вільно регулювати вручну (від 80/45 при гіпотензії до 230/140 при гіпертензії)."
                        )
                        bp_s1, bp_s2 = st.columns(2, gap="small")
                        with bp_s1:
                            live_sbp = st.slider(
                                "Цільовий САТ (мм рт. ст.)",
                                min_value=80,
                                max_value=max(230, int(round(clin_ap_hi))),
                                value=init_target_sbp,
                                step=1,
                                key="res_sim_target_sbp",
                                help="Систолічний артеріальний тиск. Норма ESC 2024: 115–129 мм рт. ст. Значення <105 (гіпотензія) або ≥130 підвищують серцевий ризик (J-крива)."
                            )
                        with bp_s2:
                            live_dbp = st.slider(
                                "Цільовий ДАТ (мм рт. ст.)",
                                min_value=45,
                                max_value=max(140, int(round(clin_ap_lo))),
                                value=init_target_dbp,
                                step=1,
                                key="res_sim_target_dbp",
                                help="Діастолічний артеріальний тиск. Норма: 70–79 мм рт. ст. Значення <65 (коронарна гіпоперфузія) або ≥85 підвищують ризик."
                            )
                        render_html('<div class="whatif-sublabel" style="border-top:1px solid #F1F5F9; padding-top:0.4rem;">Частота серцевих скорочень</div>')
                        st.checkbox(
                            "Швидка нормалізація пульсу (65 уд/хв)",
                            value=init_sim_clin_hr,
                            key="res_sim_clin_hr",
                            on_change=_on_toggle_hr_opt,
                            help="Автоматично встановлює оптимальну ЧСС (65 уд/хв) як при тахікардії, так і при брадикардії."
                        )
                        live_hr = st.slider(
                            "Цільовий пульс у спокої (уд/хв)",
                            min_value=45,
                            max_value=max(135, int(round(clin_heart_rate))),
                            value=init_target_hr,
                            step=1,
                            key="res_sim_target_hr",
                            help="Частота серцевих скорочень у спокої. Оптимум: 60–72 уд/хв. Значення <60 (брадикардія) або >80 (тахікардія) збільшують ризик за J-кривою."
                        )
                        if live_sbp < 100 or live_dbp < 60 or live_hr < 55:
                            hm_bg, hm_bd, hm_clr, hm_st = "#E0F2FE", "#7DD3FC", "#0369A1", "⚠️ Гіпотензія / Брадикардія"
                        elif live_sbp >= 140 or live_dbp >= 90 or live_hr >= 90:
                            hm_bg, hm_bd, hm_clr, hm_st = "#FEF2F2", "#FCA5A5", "#B91C1C", "🔴 Високе навантаження"
                        elif live_sbp >= 130 or live_dbp >= 85 or live_hr >= 76:
                            hm_bg, hm_bd, hm_clr, hm_st = "#FFFBEB", "#FCD34D", "#B45309", "🔸 Прикордонна зона"
                        else:
                            hm_bg, hm_bd, hm_clr, hm_st = "#ECFDF5", "#86EFAC", "#047857", "✅ Гемодинаміка в нормі"
                        render_html(f"""
                        <div class="whatif-live-strip" style="background:{hm_bg}; border-color:{hm_bd}; color:{hm_clr};">
                            <span>АТ: <b>{live_sbp}/{live_dbp}</b> • ЧСС: <b>{live_hr}</b></span>
                            <span>{hm_st}</span>
                        </div>
                        """)

                with r1_c2:
                    with st.container(border=True, key="whatif_card_lipid", height="stretch"):
                        render_html("""
                        <div class="whatif-domain-hdr" style="background:#EEF2FF; border-color:#C7D2FE;">
                            <span class="whatif-domain-title">🧪 Ліпідний спектр крові</span>
                            <span class="whatif-domain-tag" style="background:#E0E7FF; color:#4338CA;">4 фракції</span>
                        </div>
                        <div class="whatif-sublabel">Корекція дисліпідемії</div>
                        """)
                        st.checkbox(
                            "Корекція ліпідограми (Статини ESC)",
                            value=init_sim_clin_ldl,
                            key="res_sim_clin_ldl",
                            on_change=_on_toggle_ldl_opt,
                            help="Автоматично приводить ЛПНЩ, ЗХ, ТГ та ЛПВЩ до цільових кардіопротективних рівнів (або повертає вихідні значення)."
                        )
                        lp1_c1, lp1_c2 = st.columns(2, gap="small")
                        with lp1_c1:
                            live_ldl = st.slider(
                                "Цільовий ЛПНЩ (ммоль/л)",
                                min_value=0.8,
                                max_value=max(9.0, float(round(ldl_chol, 1))),
                                value=init_target_ldl,
                                step=0.1,
                                key="res_sim_target_ldl",
                                help="Ліпопротеїди низької щільності («поганий» холестерин). Ціль ESC: 1.4–1.8 ммоль/л. Екстремально низькі значення <1.0 або високі >2.6 підвищують ризик."
                            )
                        with lp1_c2:
                            live_tc = st.slider(
                                "Загальний ХС (ммоль/л)",
                                min_value=2.4,
                                max_value=max(12.0, float(round(tot_chol, 1))),
                                value=init_target_tot_chol,
                                step=0.1,
                                key="res_sim_target_tot_chol",
                                help="Загальний холестерин сироватки. Безпечна норма: 3.5–5.0 ммоль/л. Як високі (>5.2), так і наднизькі (<3.4) значення несуть ризик (U-крива)."
                            )
                        lp2_c1, lp2_c2 = st.columns(2, gap="small")
                        with lp2_c1:
                            live_hdl = st.slider(
                                "ЛПВЩ («хороший», ммоль/л)",
                                min_value=0.4,
                                max_value=max(3.5, float(round(hdl_chol, 2))),
                                value=init_target_hdl,
                                step=0.05,
                                key="res_sim_target_hdl",
                                help="Оптимум: 1.3–2.1 ммоль/л. Як дефіцит ЛПВЩ (<1.2), так і парадоксальний надлишок (>2.4, Копенгагенське дослідження) підвищують ризик."
                            )
                        with lp2_c2:
                            live_trig = st.slider(
                                "Тригліцериди (ммоль/л)",
                                min_value=0.4,
                                max_value=max(8.0, float(round(trig_val, 1))),
                                value=init_target_trig,
                                step=0.1,
                                key="res_sim_target_trig",
                                help="Оптимум: 0.8–1.5 ммоль/л. Ризик зростає як при гіпертригліцеридемії (>1.7), так і при критичному виснаженні (<0.6)."
                            )
                        if live_tc < 3.4 or live_ldl < 1.0 or live_trig < 0.55:
                            lp_bg, lp_bd, lp_clr, lp_st = "#E0F2FE", "#7DD3FC", "#0369A1", "⚠️ Гіпохолестеринемія"
                        elif live_ldl > 3.0 or live_tc > 5.2 or live_trig > 2.0 or live_hdl < 1.0 or live_hdl > 2.5:
                            lp_bg, lp_bd, lp_clr, lp_st = "#FFFBEB", "#FCD34D", "#B45309", "🔸 Поза цільовим спектром"
                        else:
                            lp_bg, lp_bd, lp_clr, lp_st = "#ECFDF5", "#86EFAC", "#047857", "✅ Цільова ліпідограма"
                        render_html(f"""
                        <div class="whatif-live-strip" style="background:{lp_bg}; border-color:{lp_bd}; color:{lp_clr};">
                            <span>ЛПНЩ: <b>{live_ldl:.1f}</b> • ЗХ: <b>{live_tc:.1f}</b> • ЛПВЩ: <b>{live_hdl:.2f}</b></span>
                            <span>{lp_st}</span>
                        </div>
                        """)

                st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)
                r2_c1, r2_c2 = st.columns(2, gap="medium")

                with r2_c1:
                    with st.container(border=True, key="whatif_card_glyc", height="stretch"):
                        render_html("""
                        <div class="whatif-domain-hdr" style="background:#FFFBEB; border-color:#FDE68A;">
                            <span class="whatif-domain-title">🩸 Глікемія та маса тіла</span>
                            <span class="whatif-domain-tag" style="background:#FEF3C7; color:#B45309;">Метаболізм</span>
                        </div>
                        <div class="whatif-sublabel">Вуглеводний обмін</div>
                        """)
                        st.checkbox(
                            "Корекція глікемії (норма 4.9 / 5.2%)",
                            value=init_sim_clin_gluc,
                            key="res_sim_clin_gluc",
                            on_change=_on_toggle_gluc_opt,
                            help="Швидке приведення глюкози та HbA1c до безпечної норми (допомагає як при діабеті, так і при гіпоглікемії)."
                        )
                        gl_c1, gl_c2 = st.columns(2, gap="small")
                        with gl_c1:
                            live_glu = st.slider(
                                "Глюкоза натще (ммоль/л)",
                                min_value=2.8,
                                max_value=max(18.0, float(round(glucose_fasting, 1))),
                                value=init_target_glu,
                                step=0.1,
                                key="res_sim_target_glu",
                                help="Фізіологічна норма ADA: 4.0–5.5 ммоль/л. Гіпоглікемія (<3.9) та гіперглікемія (>5.6) підвищують кардіоваскулярну летальність (U-крива)."
                            )
                        with gl_c2:
                            live_hba = st.slider(
                                "Глікований HbA1c (%)",
                                min_value=3.9,
                                max_value=max(13.0, float(round(hba1c, 1))),
                                value=init_target_hba1c,
                                step=0.1,
                                key="res_sim_target_hba1c",
                                help="Здорова норма: 4.8–5.6%. Ризик зростає при діабеті (>5.7%) і при надто низькому HbA1c (<4.7%)."
                            )
                        render_html('<div class="whatif-sublabel" style="border-top:1px solid #F1F5F9; padding-top:0.4rem;">Антропометрія (U-крива ІМТ)</div>')
                        clin_max_w = max(160.0, float(round(clin_weight + 15.0, 1)))
                        s_clin_w = st.slider(
                            "Цільова маса тіла (кг)",
                            min_value=35.0,
                            max_value=clin_max_w,
                            value=init_clin_weight_val,
                            step=0.5,
                            key="res_sim_clin_weight",
                            help="Маса тіла пацієнта (початково = введеній у калькуляторі). Можна як знижувати вагу при ожирінні, так і набирати при її дефіциті (U-крива ІМТ 18.5–24.9)."
                        )
                        s_clin_bmi = round(s_clin_w / ((clin_height / 100.0) ** 2), 1)
                        if s_clin_bmi < 18.5:
                            bmi_bg, bmi_bd, bmi_clr, bmi_st = "#E0F2FE", "#7DD3FC", "#0369A1", "⚠️ Дефіцит маси (ризик ↑)"
                        elif s_clin_bmi >= 30.0:
                            bmi_bg, bmi_bd, bmi_clr, bmi_st = "#FEF2F2", "#FCA5A5", "#B91C1C", "🔴 Ожиріння (ризик ↑)"
                        elif s_clin_bmi >= 25.0:
                            bmi_bg, bmi_bd, bmi_clr, bmi_st = "#FFFBEB", "#FCD34D", "#B45309", "🔸 Надлишкова вага"
                        else:
                            bmi_bg, bmi_bd, bmi_clr, bmi_st = "#ECFDF5", "#86EFAC", "#047857", "✅ Норма ВООЗ"
                        render_html(f"""
                        <div class="whatif-live-strip" style="background:{bmi_bg}; border-color:{bmi_bd}; color:{bmi_clr};">
                            <span>ІМТ: <b>{s_clin_bmi} кг/м²</b> • Глюкоза: <b>{live_glu:.1f}</b></span>
                            <span>{bmi_st}</span>
                        </div>
                        """)

                with r2_c2:
                    with st.container(border=True, key="whatif_card_life", height="stretch"):
                        render_html("""
                        <div class="whatif-domain-hdr" style="background:#ECFDF5; border-color:#A7F3D0;">
                            <span class="whatif-domain-title">🏃 Спосіб життя та звички</span>
                            <span class="whatif-domain-tag" style="background:#D1FAE5; color:#047857;">Поведінка</span>
                        </div>
                        <div class="whatif-sublabel">Тютюнопаління та рух</div>
                        """)
                        lf_c1, lf_c2 = st.columns(2, gap="small")
                        with lf_c1:
                            st.checkbox(
                                "Повна відмова від куріння",
                                value=init_sim_clin_smoke,
                                key="res_sim_clin_smoke",
                                on_change=_on_toggle_smoke,
                                help="Повне припинення паління. Взаємовиключно блокує та обнуляє повзунок сигарет на добу."
                            )
                            smoke_quit = st.session_state.get("res_sim_clin_smoke", init_sim_clin_smoke)
                            live_cigs = st.slider(
                                "Сигарет на добу",
                                min_value=0,
                                max_value=max(60, int(round(cigs_per_day))),
                                value=0 if smoke_quit else init_cigs_val,
                                step=1,
                                key="res_sim_cigs_slider",
                                disabled=smoke_quit,
                                help="Кількість викурених сигарет на добу. Блокується при активній відмові від куріння."
                            )
                        with lf_c2:
                            st.checkbox(
                                "Аеробні кардіотренування",
                                value=init_sim_clin_act,
                                key="res_sim_clin_act",
                                on_change=_on_toggle_act,
                                help="Регулярні тренування (≥150 хв/тиждень). Взаємовиключно блокує повзунок активності при гіподинамії."
                            )
                            act_active = st.session_state.get("res_sim_clin_act", init_sim_clin_act)
                            live_act = st.slider(
                                "Активність (хв/тижд)",
                                min_value=0,
                                max_value=300,
                                value=init_act_mins if act_active else 0,
                                step=15,
                                key="res_sim_act_mins",
                                disabled=not act_active,
                                help="Сумарна тривалість тренувань (норма ESC ≥150 хв/тижд). Блокується без активних тренувань."
                            )
                        render_html('<div class="whatif-sublabel" style="border-top:1px solid #F1F5F9; padding-top:0.4rem;">Харчування та протективні звички</div>')
                        hb_c1, hb_c2 = st.columns(2, gap="small")
                        with hb_c1:
                            live_dash = st.checkbox(
                                "Дієта DASH (мало солі)",
                                value=init_sim_clin_dash,
                                key="res_sim_clin_dash",
                                help="Кардіопротективна дієта DASH зі зменшеним вмістом солі (<5 г/добу), збагаченням калієм і магнієм. М’яко стабілізує підвищений тиск (при гіпотензії не знижує тиск додатково)."
                            )
                        with hb_c2:
                            live_alco_q = st.checkbox(
                                "Повна відмова від алкоголю",
                                value=init_sim_clin_alco_quit,
                                key="res_sim_clin_alco_quit",
                                help="Повне усунення надмірного алкоголю для профілактики аритмій та кардіоміопатії."
                            )
                        habits_score = int(bool(smoke_quit or live_cigs == 0)) + int(bool(act_active and live_act >= 150)) + int(bool(live_dash)) + int(bool(live_alco_q))
                        if habits_score == 4:
                            lf_bg, lf_bd, lf_clr, lf_st = "#ECFDF5", "#86EFAC", "#047857", "✅ 4/4 захисних звичок"
                        elif habits_score >= 2:
                            lf_bg, lf_bd, lf_clr, lf_st = "#FFFBEB", "#FCD34D", "#B45309", f"🔸 {habits_score}/4 активних звичок"
                        else:
                            lf_bg, lf_bd, lf_clr, lf_st = "#FEF2F2", "#FCA5A5", "#B91C1C", f"🔴 {habits_score}/4 (потрібна корекція)"
                        smoke_lbl = "Не палить" if (smoke_quit or live_cigs == 0) else f"{live_cigs} сиг/добу"
                        act_lbl = f"{live_act} хв/тижд" if act_active else "Сидячий режим"
                        render_html(f"""
                        <div class="whatif-live-strip" style="background:{lf_bg}; border-color:{lf_bd}; color:{lf_clr};">
                            <span>{smoke_lbl} • {act_lbl}</span>
                            <span>{lf_st}</span>
                        </div>
                        """)
                slider_specs = [
                    ("res_sim_target_sbp", 80, max(230, int(round(clin_ap_hi))), init_target_sbp, live_sbp, False),
                    ("res_sim_target_dbp", 45, max(140, int(round(clin_ap_lo))), init_target_dbp, live_dbp, False),
                    ("res_sim_target_hr", 45, max(135, int(round(clin_heart_rate))), init_target_hr, live_hr, False),
                    ("res_sim_target_ldl", 0.8, max(9.0, float(round(ldl_chol, 1))), init_target_ldl, live_ldl, False),
                    ("res_sim_target_tot_chol", 2.4, max(12.0, float(round(tot_chol, 1))), init_target_tot_chol, live_tc, False),
                    ("res_sim_target_hdl", 0.4, max(3.5, float(round(hdl_chol, 2))), init_target_hdl, live_hdl, False),
                    ("res_sim_target_trig", 0.4, max(8.0, float(round(trig_val, 1))), init_target_trig, live_trig, False),
                    ("res_sim_target_glu", 2.8, max(18.0, float(round(glucose_fasting, 1))), init_target_glu, live_glu, False),
                    ("res_sim_target_hba1c", 3.9, max(13.0, float(round(hba1c, 1))), init_target_hba1c, live_hba, False),
                    ("res_sim_clin_weight", 35.0, clin_max_w, init_clin_weight_val, s_clin_w, False),
                    ("res_sim_cigs_slider", 0, max(60, int(round(cigs_per_day))), 0 if init_sim_clin_smoke else init_cigs_val, 0 if smoke_quit else live_cigs, smoke_quit),
                    ("res_sim_act_mins", 0, 300, init_act_mins, live_act if act_active else 0, not act_active),
                ]

            # ── КНОПКИ ШВИДКОГО КЕРУВАННЯ СИМУЛЯЦІЄЮ (ЗАКРІПЛЕНІ ВНИЗУ ПАНЕЛІ) ──
            st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)
            b_sim_c1, b_sim_c2 = st.columns([1.6, 1], gap="medium")
            with b_sim_c1:
                st.button(
                    "🎯 Встановити всі значення на оптимальні (Максимальне зниження ризику)",
                    type="primary",
                    use_container_width=True,
                    on_click=apply_optimal_simulation,
                    help="Автоматично вмикає всі кардіопротективні втручання та встановлює біомаркери на цільові нормативні рівні (ESC 2024 / AHA) для досягнення мінімально можливого серцево-судинного ризику."
                )
            with b_sim_c2:
                st.button(
                    "🔄 Скинути до вихідних параметрів",
                    use_container_width=True,
                    on_click=reset_simulation_to_baseline,
                    help="Повертає всі повзунки та перемикачі симуляції до початкових клінічних показників пацієнта."
                )

            if st.session_state.get("simulation_optimized_applied", False):
                render_html("""
                <div style="background:#ECFDF5; border:1px solid #A7F3D0; border-radius:10px; padding:0.65rem 0.95rem; margin-top:0.6rem; display:flex; align-items:center; gap:0.6rem;">
                    <span style="font-size:1.15rem;">✨</span>
                    <span style="font-size:0.83rem; color:#065F46; font-weight:600; line-height:1.4;">
                        <b>Активовано максимальну кардіопротекцію:</b> усі модифіковані фактори ризику, гемодинаміку, ліпіди та глікемію налаштовано на цільові орієнтири за європейськими стандартами ESC 2024.
                    </span>
                </div>
                """)

        # Ін'єкція триколірних стилів для слайдерів без створення додаткового відступу всередині панелі
        st.markdown(f"<style>{_build_slider_delta_css(slider_specs)}</style><hr style='margin:1rem 0; border-color:#E2E8F0;'>", unsafe_allow_html=True)
        st.markdown("###### 🏆 Персоналізований рейтинг найефективніших дій:")
        if candidate_actions:
            for i, (act_name, act_diff, act_reason) in enumerate(candidate_actions[:4], 1):
                render_html(f"""
                <div class="action-item-card">
                    <div>
                        <div style="font-size:0.86rem; font-weight:700; color:#1E293B;">{i}. {act_name}</div>
                        <div style="font-size:0.75rem; color:#64748B;">{act_reason}</div>
                    </div>
                    <div style="font-size:1.15rem; font-weight:800; color:#059669; white-space:nowrap;">
                        -{act_diff*100:.1f}%
                    </div>
                </div>
                """)
        else:
            st.success("Усі модифіковані фактори вже знаходяться в цільових фізіологічних межах.")

    # ── TAB 4: THERAPY & PHARMACOECONOMICS ──
    with res_tab4:
        if is_doctor_view:
            render_html("""
            <div class="audience-banner">
                <span>🩺 <b>Режим лікаря-кардіолога:</b> Клінічні стандарти ESC/AHA 2024, цільові рівні ЛПНЩ, коди МКХ-10 та дозування препаратів.</span>
            </div>
            """)
        else:
            render_html("""
            <div class="audience-banner">
                <span>👤 <b>Режим для пацієнта:</b> Доступні щоденні рекомендації, дієта DASH та отримання безкоштовних ліків за програмою «Доступні ліки».</span>
            </div>
            """)

        # Screening diagnostic pathway
        if not is_clinical_mode:
            high_bp_flag = int(input_data['HighBP'].iloc[0])
            high_chol_flag = int(input_data['HighChol'].iloc[0])
            diabetes_flag = int(input_data['Diabetes'].iloc[0])
            bmi_flag = float(input_data['BMI'].iloc[0])
            age_flag = float(input_data['age_years'].iloc[0])

            tests_needed = []
            if high_bp_flag or prob >= 0.18:
                tests_needed.append(("🫀 Електрокардіографія (ЕКГ спокою)", "Виключення ішемії міокарда, аритмій та гіпертрофії лівого шлуночка (ГЛШ).", "Терміново"))
            if high_chol_flag or prob >= 0.18:
                tests_needed.append(("🧪 Розгорнута ліпідограма крові", "ЗХ, ЛПНЩ (ціль <2.6 ммоль/л), ЛПВЩ, тригліцериди для оцінки коефіцієнта атерогенності.", "Обов'язково"))
            if diabetes_flag or bmi_flag >= 25.0 or prob >= 0.18:
                tests_needed.append(("🩸 Глікемічний профіль (Глюкоза + HbA1c)", "Оцінка глікованого гемоглобіну для виключення прихованого предіабету.", "Обов'язково"))
            if prob >= 0.18 or age_flag >= 50:
                tests_needed.append(("🧬 Нирковий профіль (Креатинін + ШКФ)", "Розрахунок швидкості клубочкової фільтрації (eGFR) для оцінки кардіоренального статусу.", "Бажано"))

            if tests_needed:
                st.markdown("<b style='color:#2563EB; font-size:0.85rem;'>🌳 Дерево клінічного аналізу та рекомендований маршрут дообстеження:</b>", unsafe_allow_html=True)
                for t_name, t_desc, t_urg in tests_needed:
                    urg_color = "#DC2626" if t_urg == "Терміново" else "#2563EB"
                    render_html(f"""
                    <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-left:4px solid {urg_color}; border-radius:8px; padding:0.6rem 0.9rem; margin-bottom:0.4rem;">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <b style="color:#1E293B; font-size:0.86rem;">{t_name}</b>
                            <span style="font-size:0.72rem; font-weight:700; color:{urg_color}; background:#FFFFFF; padding:0.15rem 0.5rem; border-radius:4px; border:1px solid #E2E8F0;">{t_urg}</span>
                        </div>
                        <div style="font-size:0.78rem; color:#64748B; margin-top:0.2rem;">{t_desc}</div>
                    </div>
                    """)
                st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)

            st.markdown("<hr style='margin:1.2rem 0; border-color:#E2E8F0;'>", unsafe_allow_html=True)

        # Doctor vs Patient views
        if is_doctor_view:
            st.markdown("##### 🩺 Клінічний протокол та ведення пацієнта (ESC / AHA 2024):")
            c_p1, c_p2 = st.columns(2)
            with c_p1:
                render_html("""
                <div style="background:#EFF6FF; border:1px solid #BFDBFE; border-radius:12px; padding:0.95rem; height:100%;">
                    <b style="color:#1D4ED8; font-size:0.88rem;">Клінічні мішені та коди МКХ-10:</b>
                    <ul style="font-size:0.8rem; color:#334155; margin-top:0.4rem; padding-left:1.1rem; line-height:1.55;">
                        <li><b>МКХ-10 I10:</b> Артеріальна гіпертензія. Цільовий САТ: 120–129 мм рт. ст., ДАТ: 70–79 мм рт. ст.</li>
                        <li><b>МКХ-10 E78.0:</b> Гіперхолестеринемія. Цільовий ЛПНЩ: &lt;1.4 ммоль/л (дуже високий ризик) або &lt;1.8 ммоль/л (високий).</li>
                        <li><b>МКХ-10 E11:</b> Цукровий діабет 2 типу. Цільовий HbA1c: &lt;6.5–7.0% без гіпоглікемій.</li>
                        <li><b>МКХ-10 N18:</b> Хронічна хвороба нирок. Контроль ШКФ (CKD-EPI) та альбумінурії.</li>
                    </ul>
                </div>
                """)
            with c_p2:
                render_html("""
                <div style="background:#ECFDF5; border:1px solid #A7F3D0; border-radius:12px; padding:0.95rem; height:100%;">
                    <b style="color:#059669; font-size:0.88rem;">Рекомендовані фармакотерапевтичні схеми:</b>
                    <ul style="font-size:0.8rem; color:#334155; margin-top:0.4rem; padding-left:1.1rem; line-height:1.55;">
                        <li><b>Гіпотензивна:</b> Подвійна фіксована комбінація в 1 табл. (іАПФ/БРА + дигідропіридиновий АК).</li>
                        <li><b>Гіполіпідемічна:</b> Високоінтенсивні статини (Аторвастатин 40–80 мг або Розувастатин 20–40 мг) ± Езетиміб 10 мг.</li>
                        <li><b>Органопротекція:</b> SGLT2-інгібітори (Дапагліфлозин 10 мг) при супутньому діабеті або eGFR &lt;60.</li>
                        <li><b>Моніторинг:</b> Контрольна ліпідограма та АЛТ/АСТ через 8–12 тижнів від початку терапії.</li>
                    </ul>
                </div>
                """)
        else:
            st.markdown("##### 👤 Персональні кроки для збереження здоров'я серця:")
            c_p1, c_p2 = st.columns(2)
            with c_p1:
                render_html("""
                <div style="background:#ECFDF5; border:1px solid #A7F3D0; border-radius:12px; padding:0.95rem; height:100%;">
                    <b style="color:#059669; font-size:0.88rem;">Щоденні звички та спосіб життя:</b>
                    <ul style="font-size:0.8rem; color:#334155; margin-top:0.4rem; padding-left:1.1rem; line-height:1.55;">
                        <li><b>Рух — це ліки:</b> 8 000–10 000 щоденних кроків або 30 хвилин швидкої ходьби знижують ризик на 12%.</li>
                        <li><b>Дієта DASH:</b> Зменшіть вживання кухонної солі до &lt;1 чайної ложки на день, додайте рибу, горіхи та зелень.</li>
                        <li><b>Контроль ваги:</b> Зниження маси навіть на 5 кг знижує систолічний тиск на 4–5 мм рт. ст.</li>
                        <li><b>Чисте дихання:</b> Кожен день без тютюнового диму відновлює еластичність судин.</li>
                    </ul>
                </div>
                """)
            with c_p2:
                render_html("""
                <div style="background:#FEF2F2; border:1px solid #FECACA; border-radius:12px; padding:0.95rem; height:100%;">
                    <b style="color:#DC2626; font-size:0.88rem;">Тривожні симптоми (Коли терміново до лікаря):</b>
                    <ul style="font-size:0.8rem; color:#334155; margin-top:0.4rem; padding-left:1.1rem; line-height:1.55;">
                        <li><b>Стискаючий біль за грудиною:</b> Особливо якщо віддає в ліву руку, шию чи під лопатку.</li>
                        <li><b>Раптова задишка:</b> Відчуття нестачі повітря при звичному навантаженні або у спокої.</li>
                        <li><b>Симптоми інсульту (тест FAST):</b> Асиметрія обличчя, раптова слабкість у руці, нечітке мовлення.</li>
                        <li><b>Нерегулярний пульс:</b> Раптове сильне серцебиття або перебої в роботі серця.</li>
                    </ul>
                </div>
                """)

        # ── НЕМЕДИКАМЕНТОЗНІ ЗАХОДИ ЗАТРИМКИ РОЗВИТКУ ХВОРОБ (Вимога керівника) ──
        st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)
        st.markdown("##### 🌿 Немедикаментозні заходи затримки прогресування та оздоровлення:")
        st.caption("Клінічно доведені методи зниження тиску, тонусу судин та кардіопротекції за настановами ESC 2024:")

        c_nm1, c_nm2 = st.columns(2)
        with c_nm1:
            br_info = non_pharm_guide['breathing']
            render_html(f"""
            <div style="background:#F0FDF4; border:1px solid #BBF7D0; border-radius:12px; padding:0.95rem; height:100%;">
                <div style="display:flex; align-items:center; gap:0.4rem;">
                    <span style="font-size:1.15rem;">🫁</span>
                    <b style="color:#166534; font-size:0.88rem;">{br_info['title']}</b>
                </div>
                <div style="font-size:0.77rem; color:#15803D; margin-top:0.35rem; line-height:1.45;">
                    <b>Патофізіологія:</b> {br_info['mechanism']}
                </div>
                <div style="margin-top:0.45rem; background:#FFFFFF; border:1px solid #DCFCE7; border-radius:8px; padding:0.5rem 0.7rem; font-size:0.76rem; color:#334155; line-height:1.45;">
                    {'<br>'.join(br_info['steps'])}
                </div>
                <div style="font-size:0.72rem; font-weight:700; color:#166534; margin-top:0.4rem;">
                    ⏱️ Регулярність: {br_info['frequency']}
                </div>
            </div>
            """)

        with c_nm2:
            ph_info = non_pharm_guide['physical']
            phyto_info = non_pharm_guide['phytotherapy']
            render_html(f"""
            <div style="background:#EFF6FF; border:1px solid #BFDBFE; border-radius:12px; padding:0.95rem; height:100%;">
                <div style="display:flex; align-items:center; gap:0.4rem;">
                    <span style="font-size:1.15rem;">🏃</span>
                    <b style="color:#1E40AF; font-size:0.88rem;">{ph_info['title']}</b>
                </div>
                <div style="font-size:0.77rem; color:#1D4ED8; margin-top:0.35rem; line-height:1.45;">
                    <b>Цільова зона пульсу:</b> <span style="background:#DBEAFE; font-weight:800; padding:0.1rem 0.4rem; border-radius:4px;">{ph_info['target_hr_range']}</span> (за формулою Карвонена).
                </div>
                <ul style="font-size:0.76rem; color:#334155; margin-top:0.4rem; padding-left:1.1rem; line-height:1.45;">
                    {''.join([f'<li>{r}</li>' for r in ph_info['recommendations'][1:]])}
                </ul>
                <div style="margin-top:0.45rem; padding-top:0.4rem; border-top:1px dashed #BFDBFE;">
                    <b style="font-size:0.77rem; color:#1E40AF;">🌿 Рослинні кардіопротектори (фітотерапія):</b>
                    <div style="font-size:0.74rem; color:#475569; margin-top:0.2rem; line-height:1.4;">
                        • <b>Екстракт глоду (Crataegus):</b> поліпшує коронарний кровообіг.<br>
                        • <b>Собача кропива (Пустирник):</b> м'яка седація та контроль тахікардії.<br>
                        • <b>Омега-3 та Коензим Q10:</b> стабілізація ендотелію та енергозахист міокарда.
                    </div>
                </div>
            </div>
            """)

        # ── ПЕРСОНАЛІЗОВАНИЙ ПЛАН ФАРМАКОТЕРАПІЇ, «ДОСТУПНІ ЛІКИ» ТА ДМС ──
        st.markdown("<div style='height:0.9rem;'></div>", unsafe_allow_html=True)

        with st.container(border=True, key="tab4_therapy_shell"):
            render_html("""
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem; margin-bottom:0.85rem; padding-bottom:0.65rem; border-bottom:1px solid #CBD5E1;">
                <div>
                    <div style="font-size:1.02rem; font-weight:800; color:#0F172A;">
                        💊 Персональний підбір ліків в Україні та розрахунок реімбурсації
                    </div>
                    <div style="font-size:0.79rem; color:#475569; margin-top:0.15rem;">
                        Призначення формуються суто за вашими показниками й активними цілями What-If (без зайвих препаратів при нормі). Показується повна ціна в аптеці, компенсація та чиста доплата пацієнта.
                    </div>
                </div>
                <span style="background:#FFFFFF; border:1px solid #BFDBFE; color:#1D4ED8; font-size:0.72rem; font-weight:800; padding:0.25rem 0.7rem; border-radius:999px; white-space:nowrap;">
                    Реєстр НСЗУ • Аптеки України
                </span>
            </div>
            """)

            t4_c1, t4_c2 = st.columns([1.2, 1], gap="medium")
            with t4_c1:
                with st.container(border=True, key="tab4_cov_card", height="stretch"):
                    render_html("""
                    <div class="whatif-domain-hdr" style="background:#EFF6FF; border-color:#BFDBFE;">
                        <span class="whatif-domain-title">🏛️ Універсальні умови покриття</span>
                        <span class="whatif-domain-tag" style="background:#DBEAFE; color:#1D4ED8;">Україна</span>
                    </div>
                    """)
                    use_nszu = st.checkbox(
                        "🏛️ Використовувати е-рецепт «Доступні ліки» (НСЗУ)",
                        value=bool(st.session_state.get("res_tab4_use_nszu", user_store.get("use_nszu_program", True))),
                        key="res_tab4_use_nszu",
                        help="Базова державна програма України: безоплатно або з фіксованою компенсацією держави. Препарати, яких немає в реєстрі НСЗУ, залишаються у схемі за потреби з прозорою повною оплатою пацієнтом."
                    )
                    use_dms = st.checkbox(
                        "🛡️ Додатковий поліс ДМС / корпоративне страхування",
                        value=bool(st.session_state.get("res_tab4_use_dms", user_store.get("use_dms_insurance", False))),
                        key="res_tab4_use_dms",
                        help="Універсальний модифікатор для пацієнтів із приватним або корпоративним полісом: задайте відсоток покриття залишку суми після «Доступних ліків»."
                    )
                    if use_dms:
                        dms_pct = st.slider(
                            "Покриття ДМС залишку вартості (%)",
                            min_value=20,
                            max_value=100,
                            value=int(st.session_state.get("res_tab4_dms_pct", user_store.get("dms_coverage_pct", 80))),
                            step=5,
                            key="res_tab4_dms_pct",
                            help="Частка витрат на доплати та непокриті державою препарати, яку відшкодовує ваша страхова компанія."
                        )
                    else:
                        dms_pct = 0
                    if 'user_store' in st.session_state:
                        st.session_state['user_store']['use_nszu_program'] = use_nszu
                        st.session_state['user_store']['use_dms_insurance'] = use_dms
                        if use_dms:
                            st.session_state['user_store']['dms_coverage_pct'] = dms_pct

            with t4_c2:
                with st.container(border=True, key="tab4_dur_card", height="stretch"):
                    render_html("""
                    <div class="whatif-domain-hdr" style="background:#ECFDF5; border-color:#A7F3D0;">
                        <span class="whatif-domain-title">📅 Тривалість курсу лікування</span>
                        <span class="whatif-domain-tag" style="background:#D1FAE5; color:#047857;">ESC 2024</span>
                    </div>
                    """)
                    duration_labels = [
                        "1 місяць (30 днів — стартова титрація дози)",
                        "6 місяців (півріччя — стабілізація гемодинаміки)",
                        "12 місяців (1 рік — довгострокова вторинна профілактика)"
                    ]
                    chosen_duration = st.radio(
                        "Період курсу лікування:",
                        options=duration_labels,
                        index=2,
                        key="res_treatment_period_radio",
                        horizontal=False,
                        label_visibility="collapsed"
                    )
                    render_html("""
                    <div class="whatif-live-strip" style="background:#F0FDF4; border-color:#BBF7D0; color:#166534;">
                        <span>💡 Безперервна терапія запобігає 4 з 5 повторних ускладнень.</span>
                    </div>
                    """)

            # Зонд для визначення обов'язкових призначень, застережень та каталогу опціональних засобів
            probe_plan = build_personalized_therapy_plan(
                input_data=input_data,
                sim_patient=sim_patient,
                prob=prob,
                is_clinical_mode=is_clinical_mode,
                whatif_state=whatif_cov_state,
                use_nszu=use_nszu,
                use_dms=use_dms,
                dms_pct=dms_pct,
                enabled_optional_ids=[]
            )

            # Клінічні застереження щодо занижених значень (протипоказання)
            if probe_plan['warnings']:
                warn_items = "".join(
                    f"<li><b>{w['title']}:</b> {w['text']}</li>"
                    for w in probe_plan['warnings']
                )
                render_html(f"""
                <div style="background:#EFF6FF; border:1px solid #93C5FD; border-left:5px solid #0284C7; border-radius:10px; padding:0.75rem 1rem; margin:0.65rem 0;">
                    <div style="font-size:0.84rem; font-weight:800; color:#0369A1; margin-bottom:0.25rem;">
                        🛡️ Безпековий фільтр призначень (враховано занижені показники):
                    </div>
                    <ul style="margin:0; padding-left:1.15rem; font-size:0.78rem; color:#1E3A8A; line-height:1.5;">
                        {warn_items}
                    </ul>
                </div>
                """)

            if probe_plan['required_count'] == 0:
                render_html("""
                <div style="background:#ECFDF5; border:1px solid #A7F3D0; border-left:5px solid #059669; border-radius:10px; padding:0.75rem 1rem; margin:0.65rem 0;">
                    <b style="color:#065F46; font-size:0.86rem;">✅ Обов’язкова медикаментозна терапія зараз не потрібна:</b>
                    <div style="font-size:0.78rem; color:#047857; margin-top:0.2rem; line-height:1.45;">
                        За вашими результатами та поточними положеннями What-If показники перебувають у безпечних межах (наприклад, нормальний тиск, ліпіди та глюкоза). Пріоритет — немедикаментозна профілактика. За бажанням ви можете увімкнути додаткові необов’язкові опції нижче.
                    </div>
                </div>
                """)

            # Керовані додаткові (необов'язкові) опції підтримки
            enabled_optional_live = []
            if probe_plan['optional_meds']:
                with st.container(border=True, key="tab4_opt_card"):
                    render_html("""
                    <div class="whatif-domain-hdr" style="background:#FFFBEB; border-color:#FDE68A;">
                        <span class="whatif-domain-title">➕ Додаткові (необов’язкові) опції лікування та підтримки</span>
                        <span class="whatif-domain-tag" style="background:#FEF3C7; color:#B45309;">За бажанням</span>
                    </div>
                    """)
                    st.caption("Ці засоби не є обов’язковими, якщо ваші показники в нормі. Позначте потрібні позиції, щоб включити їх у персональну таблицю та фінансовий розрахунок:")
                    opt_cols = st.columns(2, gap="small")
                    for idx, opt in enumerate(probe_plan['optional_meds']):
                        with opt_cols[idx % 2]:
                            cov_hint = "НСЗУ" if opt['nszu_comp_base'] > 0 else "поза НСЗУ"
                            short_name = opt['name'].split(" (")[0].strip()
                            checked = st.checkbox(
                                f"{short_name} • {opt['price_month']} грн/міс ({cov_hint})",
                                value=bool(st.session_state.get(f"res_tab4_opt_{opt['id']}", False)),
                                key=f"res_tab4_opt_{opt['id']}",
                                help=f"{opt['name']}. {opt['action']}. {opt['reason']}"
                            )
                            if checked:
                                enabled_optional_live.append(opt['id'])

            # Фінальний розрахунок схеми з урахуванням обраних опціональних чекбоксів
            therapy_plan = build_personalized_therapy_plan(
                input_data=input_data,
                sim_patient=sim_patient,
                prob=prob,
                is_clinical_mode=is_clinical_mode,
                whatif_state=whatif_cov_state,
                use_nszu=use_nszu,
                use_dms=use_dms,
                dms_pct=dms_pct,
                enabled_optional_ids=enabled_optional_live
            )

            # Синхронізація підсумків із PDF-генератором (Tab 5 виконується нижче)
            st.session_state['_latest_therapy_plan'] = therapy_plan
            patient_info['insurance_title'] = therapy_plan['title']
            patient_info['insurance_cost'] = therapy_plan['cost_patient']
            patient_info['insurance_covered_pct'] = therapy_plan['covered_pct']
            patient_info['insurance_plan_desc'] = therapy_plan['desc']
            patient_info['therapy_market_cost'] = f"{therapy_plan['monthly_market_total']:,.0f} грн / міс".replace(",", " ")
            patient_info['therapy_comp_cost'] = f"-{therapy_plan['monthly_comp_total']:,.0f} грн / міс".replace(",", " ")

            months_mult = 1 if "1 місяць" in chosen_duration else (6 if "6 місяців" in chosen_duration else 12)
            period_text = "1 місяць (30 днів)" if months_mult == 1 else ("6 місяців (півріччя)" if months_mult == 6 else "12 місяців (1 рік)")
            period_col_hdr = "1 міс" if months_mult == 1 else ("6 міс" if months_mult == 6 else "1 рік")

            calc_market_total = therapy_plan['monthly_market_total'] * months_mult
            calc_nszu_total = therapy_plan['monthly_nszu_total'] * months_mult
            calc_dms_total = therapy_plan['monthly_dms_total'] * months_mult
            calc_comp_total = therapy_plan['monthly_comp_total'] * months_mult
            calc_patient_total = therapy_plan['monthly_patient_total'] * months_mult

            comp_parts = []
            if calc_nszu_total > 0:
                comp_parts.append(f"«Доступні ліки»: −{calc_nszu_total:,.0f} грн".replace(",", " "))
            if calc_dms_total > 0:
                comp_parts.append(f"ДМС ({int(dms_pct)}%): −{calc_dms_total:,.0f} грн".replace(",", " "))
            comp_subtxt = " + ".join(comp_parts) if comp_parts else ("0 грн (без компенсації)" if calc_market_total > 0 else "Препарати не застосовуються")

            comp_display = f"−{calc_comp_total:,.0f} грн".replace(",", " ") if calc_comp_total > 0 else "0 грн"
            market_display = f"{calc_market_total:,.0f} грн".replace(",", " ")
            patient_display = f"{calc_patient_total:,.0f} грн".replace(",", " ")

            # 3-крокова фінансова картка
            render_html(f"""
            <div class="savings-card" style="background:#FFFFFF; margin-top:0.7rem;">
                <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:0.6rem;">
                    <div style="flex:1; min-width:240px;">
                        <span class="savings-tag">🏛️ {therapy_plan['title']}</span>
                        <div style="font-size:1.1rem; font-weight:800; color:#0F172A; margin-top:0.25rem;">
                            Прозорий розрахунок вартості лікування в Україні ({period_text})
                        </div>
                        <div style="font-size:0.78rem; color:#475569; margin-top:0.15rem;">
                            {therapy_plan['desc']}
                        </div>
                    </div>
                    <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:10px; padding:0.4rem 0.75rem; text-align:right; white-space:nowrap;">
                        <div style="font-size:0.68rem; color:#64748B; text-transform:uppercase; font-weight:700;">Активних позицій:</div>
                        <div style="font-size:0.86rem; font-weight:800; color:{therapy_plan['badge_color']};">
                            {therapy_plan['required_count']} за показами + {therapy_plan['optional_enabled_count']} опційно
                        </div>
                    </div>
                </div>
                <div class="savings-metric-box" style="margin-top:0.8rem;">
                    <div>
                        <div style="font-size:0.71rem; color:#475569; text-transform:uppercase; font-weight:700;">1️⃣ Загальна аптечна ціна ({period_col_hdr}):</div>
                        <div style="font-size:1.45rem; font-weight:800; color:#334155;">{market_display}</div>
                    </div>
                    <div>
                        <div style="font-size:0.71rem; color:#047857; text-transform:uppercase; font-weight:700;">2️⃣ Компенсовано державою / полісом:</div>
                        <div class="savings-big-number" style="color:#059669; font-size:1.55rem;">{comp_display}</div>
                        <div style="font-size:0.71rem; color:#047857; font-weight:600;">{comp_subtxt}</div>
                    </div>
                    <div>
                        <div style="font-size:0.71rem; color:#1E293B; text-transform:uppercase; font-weight:700;">3️⃣ До сплати пацієнтом ({period_col_hdr}):</div>
                        <div style="font-size:1.65rem; font-weight:900; color:{'#059669' if calc_patient_total == 0 else '#1D4ED8'};">{patient_display}</div>
                    </div>
                </div>
                {f'''
                <div style="background:#FFFBEB; border:1px solid #FDE68A; border-radius:8px; padding:0.55rem 0.75rem; margin-top:0.65rem; font-size:0.76rem; color:#92400E; line-height:1.45;">
                    ℹ️ <b>Е-рецепт вимкнено:</b> зараз враховано 100% аптечну самооплату. Увімкніть перемикач <b>«Доступні ліки (НСЗУ)»</b> вище, щоб побачити компенсацію держави за електронним рецептом.
                </div>
                ''' if (not use_nszu and calc_market_total > 0) else ''}
                {f'''
                <div style="background:#F8FAFC; border:1px solid #CBD5E1; border-radius:8px; padding:0.55rem 0.75rem; margin-top:0.65rem; font-size:0.76rem; color:#334155; line-height:1.45;">
                    💡 <b>Чому є доплата при активних «Доступних ліках»?</b> Частина препаратів у схемі (наприклад, оригінальні фіксовані комбінації, рецептурна Омега-3 чи нутрицевтики) <b>не входять до реєстру НСЗУ</b> або мають <b>фіксоване державне відшкодування</b> (як Форксіга при ЦД2) — система чесно показує повну суму, суму компенсації та реальний чек на касі.
                </div>
                ''' if (use_nszu and calc_patient_total > 0) else ''}
                <div style="margin-top:0.9rem; padding-top:0.75rem; border-top:1px solid #E2E8F0;">
                    <b style="font-size:0.83rem; color:#1E293B;">Покроковий маршрут отримання препаратів за програмою «Доступні ліки» (4 кроки):</b>
                    <div style="display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:0.6rem; margin-top:0.5rem;">
                        {''.join([f'''
                        <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; padding:0.6rem 0.75rem;">
                            <div style="display:flex; align-items:center; gap:0.35rem;">
                                <span style="background:#2563EB; color:#FFFFFF; font-size:0.68rem; font-weight:800; width:18px; height:18px; display:inline-flex; align-items:center; justify-content:center; border-radius:50%;">{s['step_num']}</span>
                                <span style="font-size:0.9rem;">{s['icon']}</span>
                                <b style="font-size:0.77rem; color:#1E293B;">Крок {s['step_num']}</b>
                            </div>
                            <div style="font-size:0.73rem; color:#475569; margin-top:0.3rem; line-height:1.4;">
                                {s['desc']}
                            </div>
                        </div>
                        ''' for s in reimburse_guide['steps']])}
                    </div>
                </div>
            </div>
            """)

            # Деталізована адаптивна таблиця по кожному препарату (без горизонтального обрізання)
            if therapy_plan['meds']:
                st.markdown(f"<div style='margin-top:0.85rem; margin-bottom:0.2rem; font-size:0.88rem; font-weight:800; color:#1E293B;'>Деталізація призначених препаратів в аптеках України на період «{period_text}»:</div>", unsafe_allow_html=True)
                rows_html = []
                for m in therapy_plan['meds']:
                    p_period = m['price_month'] * months_mult
                    c_period = m['total_comp_month'] * months_mult
                    pay_period = m['copay_month'] * months_mult
                    status_tag = "Опціонально" if m.get('is_optional') else m['category']
                    if m['reimb_badge'] == 'nszu_full':
                        pill_s = "background:#ECFDF5; border-color:#86EFAC; color:#047857;"
                    elif m['reimb_badge'] == 'nszu_part':
                        pill_s = "background:#EFF6FF; border-color:#BFDBFE; color:#1D4ED8;"
                    else:
                        pill_s = "background:#FFFBEB; border-color:#FCD34D; color:#B45309;"
                    p_txt = f"{p_period:,.0f} грн".replace(",", " ")
                    c_txt = f"−{c_period:,.0f} грн".replace(",", " ") if c_period > 0 else "0 грн"
                    pay_txt = f"{pay_period:,.0f} грн".replace(",", " ")
                    pay_clr = "#059669" if pay_period == 0 else "#0F172A"
                    rows_html.append(f"""
                    <tr>
                        <td><b>{m['name']}</b></td>
                        <td style="color:#475569;">{status_tag}</td>
                        <td><span class="reimb-pill" style="{pill_s}">{m['reimb_label']}</span></td>
                        <td style="text-align:right; white-space:nowrap;">{p_txt}</td>
                        <td style="text-align:right; white-space:nowrap; color:#059669; font-weight:700;">{c_txt}</td>
                        <td style="text-align:right; white-space:nowrap; color:{pay_clr}; font-weight:800;">{pay_txt}</td>
                    </tr>
                    """)
                render_html(f"""
                <div class="therapy-table-wrap">
                    <table class="therapy-table">
                        <thead>
                            <tr>
                                <th>Препарат / Форма (Україна)</th>
                                <th>Призначення</th>
                                <th>Статус «Доступні ліки»</th>
                                <th style="text-align:right;">Заг. ціна</th>
                                <th style="text-align:right;">Компенс.</th>
                                <th style="text-align:right;">До сплати</th>
                            </tr>
                        </thead>
                        <tbody>
                            {''.join(rows_html)}
                            <tr>
                                <td>РАЗОМ за {period_col_hdr}</td>
                                <td style="color:#475569;">{len(therapy_plan['meds'])} позицій</td>
                                <td><span style="font-size:0.72rem; color:#334155;">{therapy_plan['title']}</span></td>
                                <td style="text-align:right; white-space:nowrap;">{market_display}</td>
                                <td style="text-align:right; white-space:nowrap; color:#059669;">{comp_display}</td>
                                <td style="text-align:right; white-space:nowrap; color:{'#059669' if calc_patient_total == 0 else '#1D4ED8'}; font-size:0.86rem;">{patient_display}</td>
                            </tr>
                        </tbody>
                    </table>
                </div>
                """)

                with st.expander("📋 Клінічне обґрунтування кожної позиції та аптечні аналоги"):
                    for m in therapy_plan['meds']:
                        st.markdown(f"- **{m['name']}** (*{m.get('brand_example', 'Аптеки України')}*): {m['action']}. **Чому в схемі:** {m['reason']}")

        st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
        render_html("""
        <div style="background:#F8FAFC; border:1px dashed #CBD5E1; border-radius:8px; padding:0.75rem; font-size:0.78rem; color:#64748B; line-height:1.5;">
            <b style="color:#2563EB;">⚖️ Принцип етичного ШІ (Algorithmic Fairness):</b>
            Оцінка ризику розраховується виключно на основі об'єктивних біомаркерів пацієнта без впливу фінансового або страхового статусу. Механізм компенсації використовується суто для прозорого підбору лікування за стандартами МОЗ / НСЗУ України.
        </div>
        """)

    # ── TAB 5: PDF REPORT ──
    with res_tab5:
        st.markdown("##### Офіційний медичний висновок (CDSS Clinical Summary):")
        st.caption("Згенерований протокол містить повний антропометричний профіль, оцінку ризику, факторний аналіз TreeSHAP та персоналізований план лікування.")

        st.download_button(
            label="📄 Завантажити офіційний кардіологічний висновок (PDF)",
            data=generate_pdf_report_bytes,
            file_name=f"CardioRisk_Report_{patient_info.get('sex_str','Patient')}_{patient_info.get('bmi',0)}BMI.pdf",
            mime="application/pdf",
            help="Завантажити повний консультативний висновок для медичної картки пацієнта",
            use_container_width=True,
            type="primary"
        )

        st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)
        render_html("""
        <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:12px; padding:1.1rem; font-size:0.83rem; color:#334155; line-height:1.6;">
            <b>Структура клінічного 2-сторінкового PDF-звіту:</b><br>
            • Повний клініко-лабораторний профіль за 23 біомаркерами з індикацією відхилень від норми ESC / ВООЗ<br>
            • Стратифікація 10-річного кардіоваскулярного ризику за стандартами ESC / AHA<br>
            • Чіткий двонаправлений графік впливу факторів (TreeSHAP) із реальними показниками пацієнта<br>
            • Окремі таблиці 5 нозологій (МКХ-10), часових горизонтів (1/5/10 років) та активний сценарій What-If<br>
            • Персоналізований план терапії та розрахунок відшкодування за програмою «Доступні ліки» (НСЗУ / ДМС)<br>
            • Засвідчення лікарем та місце для печатки закладу охорони здоров'я
        </div>
        """)

    # ── BOTTOM SCIENTIFIC BENCHMARKING BLOCK (COLLAPSIBLE) ──
    st.markdown("<div style='height:1.5rem;'></div>", unsafe_allow_html=True)
    with st.expander("🔬 Клінічна валідація моделі та науковий бенчмаркінг (клініка N = 78 899; XAI-бенчмарк BRFSS N = 253 680)"):
        st.markdown("<b style='color:#2563EB; font-size:0.88rem;'>1. Порівняння моделей на бойовій клінічній вибірці (23 біомаркери, N = 78 899):</b>", unsafe_allow_html=True)
        bench_models_data = pd.DataFrame([
            {"Модель ML": "XGBoost (Фінальна модель + Monotone)", "ROC-AUC": "0.8239", "PR-AUC": "0.8599", "Accuracy": "74.75%", "Brier Score": "0.1700", "Швидкість XAI": "TreeSHAP ~0.7 мс (ТОЧНИЙ)"},
            {"Модель ML": "Нейромережа (MLP 128→64)", "ROC-AUC": "0.8208", "PR-AUC": "0.8574", "Accuracy": "74.28%", "Brier Score": "0.1722", "Швидкість XAI": "KernelSHAP ~7.9 мс (наближений)"},
            {"Модель ML": "Random Forest (120 дерев)", "ROC-AUC": "0.8130", "PR-AUC": "0.8481", "Accuracy": "73.54%", "Brier Score": "0.1768", "Швидкість XAI": "TreeSHAP ~3–6 мс"},
            {"Модель ML": "Логістична регресія (Linear Baseline)", "ROC-AUC": "0.7966", "PR-AUC": "0.8392", "Accuracy": "72.14%", "Brier Score": "0.1840", "Швидкість XAI": "Лінійні ваги <0.1 мс"}
        ])
        st.dataframe(bench_models_data, use_container_width=True, hide_index=True)

        st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)
        st.markdown("<b style='color:#2563EB; font-size:0.88rem;'>2. Бенчмаркінг методів пояснюваного ШІ (на популяційному масиві CDC BRFSS, N = 253 680):</b>", unsafe_allow_html=True)
        bench_xai_data = pd.DataFrame([
            {"Метод XAI": "TreeSHAP (Застосовано в системі)", "Латентність (мс/пацієнт)": "1.11 мс", "Faithfulness (Deletion-AUC)": "0.0795", "Рангова стабільність (ρ Спірмена)": "0.7110", "Особливість": "Точний розрахунок за поліноміальний час"},
            {"Метод XAI": "EBM Local Explain", "Латентність (мс/пацієнт)": "0.09 мс", "Faithfulness (Deletion-AUC)": "0.0762", "Рангова стабільність (ρ Спірмена)": "0.8240", "Особливість": "Пряма адитивна функція ознак"},
            {"Метод XAI": "LIME (Surrogate)", "Латентність (мс/пацієнт)": "15.95 мс", "Faithfulness (Deletion-AUC)": "0.0741", "Рангова стабільність (ρ Спірмена)": "0.2048", "Особливість": "Локальна апроксимація, висока дисперсія"},
            {"Метод XAI": "KernelSHAP (Sampling)", "Латентність (мс/пацієнт)": "19.17 мс", "Faithfulness (Deletion-AUC)": "0.0780", "Рангова стабільність (ρ Спірмена)": "0.6850", "Особливість": "Повільний через семплювання перестановок"}
        ])
        st.dataframe(bench_xai_data, use_container_width=True, hide_index=True)

        st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)
        st.markdown("<b style='color:#2563EB; font-size:0.88rem;'>3. Склад клінічної вибірки (78 899) та зовнішній популяційний бенчмарк (253 680):</b>", unsafe_allow_html=True)
        cohort_val_data = pd.DataFrame([
            {"Когорта": "Cardio Train (Європа, клінічна)", "Записів після очищення": "68,427 (з 70,000)", "Позитивні (%)": "49.49%", "Роль у системі": "Основа навчання клінічної моделі (23 біомаркери)"},
            {"Когорта": "CDC NHANES 2017–2020 (США, лабораторна)", "Записів після очищення": "6,721", "Позитивні (%)": "11.37%", "Роль у системі": "Реальні ЛПНЩ, ЛПВЩ, HbA1c, глюкоза, ШКФ нирок"},
            {"Когорта": "Framingham Heart Study (США, 10-річне спостереж.)", "Записів після очищення": "3,751 (з 4,240)", "Позитивні (%)": "15.25%", "Роль у системі": "Проспективна динаміка, ЧСС, ліки + зовнішній тест"},
            {"Когорта": "CDC BRFSS 2015 (США, телефонне опитування)", "Записів після очищення": "253,680", "Позитивні (%)": "9.42%", "Роль у системі": "Окремий бенчмарк методів XAI та переносимості"}
        ])
        st.dataframe(cohort_val_data, use_container_width=True, hide_index=True)


render_results_page()
