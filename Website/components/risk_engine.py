import os
import json
import joblib
import shap
import streamlit as st

# ==============================================================================
# СЛОВНИКИ УКРАЇНІЗАЦІЇ ОЗНАК
# ==============================================================================
SCREENING_FEATURE_TRANSLATIONS = {
    'age_years': 'Вік пацієнта (років)',
    'gender_male': 'Стать (чоловіча)',
    'height': 'Зріст (см)',
    'weight': 'Маса тіла (кг)',
    'BMI': 'Індекс маси тіла (ІМТ)',
    'HighBP': 'Артеріальна гіпертензія',
    'HighChol': 'Підвищений холестерин',
    'Diabetes': 'Цукровий діабет / глікемія',
    'Smoker': 'Тютюнопаління',
    'Alcohol': 'Вживання алкоголю',
    'PhysActivity': 'Фізична активність',
    'FamilyHistory': 'Сімейний анамнез ССЗ'
}

CLINICAL_FEATURE_TRANSLATIONS = {
    'age_years': 'Вік пацієнта (років)',
    'gender_male': 'Стать (чоловіча)',
    'height': 'Зріст (см)',
    'weight': 'Маса тіла (кг)',
    'BMI': 'Індекс маси тіла (ІМТ)',
    'ap_hi': 'Систолічний тиск (САТ)',
    'ap_lo': 'Діастолічний тиск (ДАТ)',
    'pulse_pressure': 'Пульсовий тиск (ПТ)',
    'heart_rate': 'ЧСС у спокої (пульс)',
    'bp_meds': 'Антигіпертензивна терапія',
    'tot_chol': 'Загальний холестерин',
    'ldl_chol': 'ЛПНЩ ("поганий" холестерин)',
    'hdl_chol': 'ЛПВЩ ("хороший" холестерин)',
    'triglycerides': 'Тригліцериди',
    'glucose_fasting': 'Глюкоза крові натще',
    'hba1c': 'Глікований гемоглобін (HbA1c)',
    'cigs_per_day': 'Тютюнопаління (сигарет/добу)',
    'alcohol_status': 'Надмірний алкоголь',
    'physical_activity': 'Аеробна активність',
    'resting_ecg': 'ЕКГ у спокої',
    'chest_pain_type': 'Характер болю (стенокардія)',
    'egfr_renal': 'ШКФ (функція нирок)',
    'family_history': 'Сімейний анамнез ССЗ'
}


def _resolve_models_dir():
    """Шукає папку models/ поруч (у Website/ або Docker /app) або у ../ML_Models_and_Data/models/."""
    website_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.join(website_dir, "models"),
        os.path.join(os.path.dirname(website_dir), "ML_Models_and_Data", "models"),
        os.path.abspath("models"),
    ]
    for path in candidates:
        if os.path.isdir(path):
            return path
    return candidates[0]


# ==============================================================================
# ЗАВАНТАЖЕННЯ МОДЕЛЕЙ
# ==============================================================================
@st.cache_resource
def load_screening_model():
    """Load the screening XGBoost model, SHAP explainer, and metrics."""
    models_dir = _resolve_models_dir()
    model_path = os.path.join(models_dir, "best_heart_disease_xgb.joblib")
    if not os.path.exists(model_path):
        model_path = os.path.join("models", "best_heart_disease_xgb.joblib")
    model = joblib.load(model_path)
    try:
        model.get_booster().set_param('base_score', 0.5)
    except Exception:
        pass
    explainer = shap.TreeExplainer(model)

    metrics_path = os.path.join(models_dir, "model_metrics.json")
    if not os.path.exists(metrics_path):
        metrics_path = os.path.join("models", "model_metrics.json")
    metrics = {}
    if os.path.exists(metrics_path):
        with open(metrics_path, "r", encoding="utf-8") as f:
            metrics = json.load(f)
    return model, explainer, metrics


@st.cache_resource
def load_clinical_model():
    """Load the clinical XGBoost model, SHAP explainer, and metrics."""
    models_dir = _resolve_models_dir()
    model_path = os.path.join(models_dir, "clinical_heart_disease_xgb.joblib")
    if not os.path.exists(model_path):
        model_path = os.path.join("models", "clinical_heart_disease_xgb.joblib")
    model = joblib.load(model_path)
    try:
        model.get_booster().set_param('base_score', 0.5)
    except Exception:
        pass
    explainer = shap.TreeExplainer(model)

    metrics_path = os.path.join(models_dir, "clinical_model_metrics.json")
    if not os.path.exists(metrics_path):
        metrics_path = os.path.join("models", "clinical_model_metrics.json")
    metrics = {}
    if os.path.exists(metrics_path):
        with open(metrics_path, "r", encoding="utf-8") as f:
            metrics = json.load(f)
    return model, explainer, metrics


def init_models():
    """Initialize models and store in session state. Returns True on success."""
    try:
        screening_model, screening_explainer, screening_metrics = load_screening_model()
        clinical_model, clinical_explainer, clinical_metrics = load_clinical_model()
        st.session_state['screening_model'] = screening_model
        st.session_state['screening_explainer'] = screening_explainer
        st.session_state['screening_metrics'] = screening_metrics
        st.session_state['clinical_model'] = clinical_model
        st.session_state['clinical_explainer'] = clinical_explainer
        st.session_state['clinical_metrics'] = clinical_metrics
        st.session_state['models_loaded'] = True
        return True
    except Exception as e:
        st.error(f"Помилка завантаження моделей: {e}. Переконайтеся, що моделі присутні в папці models/.")
        return False


def _compute_med_financials(item, use_nszu, use_dms, dms_pct):
    """Розраховує повну ціну, компенсацію НСЗУ/ДМС та чисту суму до сплати пацієнтом за 1 місяць."""
    price_m = int(round(item['price_month']))
    nszu_base = int(round(item.get('nszu_comp_base', 0)))
    nszu_comp = min(price_m, nszu_base) if use_nszu else 0
    after_nszu = max(0, price_m - nszu_comp)
    dms_comp = int(round(after_nszu * (max(0, min(100, int(dms_pct))) / 100.0))) if use_dms else 0
    total_comp = nszu_comp + dms_comp
    patient_pay = max(0, price_m - total_comp)

    if nszu_base >= price_m and price_m > 0:
        reimb_label = "100% безоплатно («Доступні ліки»)"
        reimb_badge = "nszu_full"
    elif nszu_base > 0:
        reimb_label = f"Часткова комп. НСЗУ (−{nszu_base} грн/міс)"
        reimb_badge = "nszu_part"
    else:
        reimb_label = "Не покривається «Доступними ліками»"
        reimb_badge = "self_pay"

    res = dict(item)
    res.update({
        'price_month': price_m,
        'nszu_comp_month': nszu_comp,
        'dms_comp_month': dms_comp,
        'total_comp_month': total_comp,
        'copay_month': patient_pay,
        'reimb_label': reimb_label,
        'reimb_badge': reimb_badge,
    })
    return res


def build_personalized_therapy_plan(
    input_data,
    sim_patient,
    prob,
    is_clinical_mode,
    whatif_state=None,
    use_nszu=True,
    use_dms=False,
    dms_pct=80,
    enabled_optional_ids=None,
):
    """
    Формує персоналізований перелік реальних препаратів, доступних в аптеках України,
    строго за результатами пацієнта та поточними цілями What-If (без зайвих призначень при нормі),
    а також окремий каталог необов'язкових опціональних засобів із 3-кроковим фінансовим розрахунком.
    """
    row = input_data.iloc[0]
    sim_row = sim_patient.iloc[0] if sim_patient is not None and len(sim_patient) > 0 else row
    whatif_state = whatif_state or {}
    enabled_set = set(enabled_optional_ids or [])

    warnings = []
    meds_raw = []
    optional_raw = []

    if is_clinical_mode:
        base_sbp = float(row.get('ap_hi', 120.0))
        base_dbp = float(row.get('ap_lo', 80.0))
        base_hr = float(row.get('heart_rate', 72.0))
        base_bp_meds = int(row.get('bp_meds', 0))
        base_tc = float(row.get('tot_chol', 4.5))
        base_ldl = float(row.get('ldl_chol', 2.0))
        base_tg = float(row.get('triglycerides', 1.2))
        base_glu = float(row.get('glucose_fasting', 5.0))
        base_hba = float(row.get('hba1c', 5.3))
        base_egfr = float(row.get('egfr_renal', 90.0))
        base_ecg = int(row.get('resting_ecg', 0))
        base_cp = int(row.get('chest_pain_type', 0))

        sim_sbp = float(sim_row.get('ap_hi', base_sbp))
        sim_dbp = float(sim_row.get('ap_lo', base_dbp))
        sim_hr = float(sim_row.get('heart_rate', base_hr))
        sim_tc = float(sim_row.get('tot_chol', base_tc))
        sim_ldl = float(sim_row.get('ldl_chol', base_ldl))
        sim_tg = float(sim_row.get('triglycerides', base_tg))
        sim_glu = float(sim_row.get('glucose_fasting', base_glu))
        sim_hba = float(sim_row.get('hba1c', base_hba))

        bp_changed = whatif_state.get('bp_toggle', False) or abs(sim_sbp - base_sbp) >= 1.0 or abs(sim_dbp - base_dbp) >= 1.0
        hr_changed = whatif_state.get('hr_toggle', False) or abs(sim_hr - base_hr) >= 1.0
        lipid_changed = (
            whatif_state.get('lipid_toggle', False)
            or abs(sim_ldl - base_ldl) >= 0.05
            or abs(sim_tc - base_tc) >= 0.05
            or abs(sim_tg - base_tg) >= 0.05
        )
        gluc_changed = whatif_state.get('gluc_toggle', False) or abs(sim_glu - base_glu) >= 0.05 or abs(sim_hba - base_hba) >= 0.05

        is_hypotensive = (base_sbp < 100.0 or base_dbp < 60.0)
        is_bradycardic = (base_hr < 60.0)
        is_hypoglycemic = (base_glu < 3.9)
        is_hypochol = (base_tc < 3.4 or base_ldl < 1.0)

        if is_hypotensive:
            warnings.append({
                'title': "Протипоказання до гіпотензивних (Гіпотензія)",
                'text': f"Зафіксовано знижений АТ ({base_sbp:.0f}/{base_dbp:.0f} мм рт. ст.). Препарати для зниження тиску не призначаються через ризик колапсу та ішемії мозку/міокарда."
            })
        if is_bradycardic:
            warnings.append({
                'title': "Застереження щодо бета-блокаторів (Брадикардія)",
                'text': f"Пульс у спокої {base_hr:.0f} уд/хв (<60). Бісопролол та інші пульсуповільнювальні засоби не пропонуються, щоб не поглибити брадикардію."
            })
        if is_hypoglycemic:
            warnings.append({
                'title': "Протипоказання до цукрознижувальних (Гіпоглікемія)",
                'text': f"Глюкоза натще {base_glu:.1f} ммоль/л (<3.9). Метформін та інгібітори SGLT2 виключені зі схеми до корекції рівня цукру."
            })
        if is_hypochol:
            warnings.append({
                'title': "Низький рівень холестерину",
                'text': f"Показники ліпідів знижені (ЗХ {base_tc:.1f} / ЛПНЩ {base_ldl:.1f} ммоль/л). Інтенсивна статинотерапія без додаткових дообстежень не показана."
            })

        # 1. Гіпотензивна терапія — лише за реальною потребою або при роботі в What-If із підвищеним тиском
        need_bp = (not is_hypotensive) and (
            base_sbp >= 140.0
            or base_dbp >= 90.0
            or base_bp_meds == 1
            or sim_sbp >= 140.0
            or sim_dbp >= 90.0
            or (bp_changed and (base_sbp >= 130.0 or base_dbp >= 85.0) and sim_sbp < base_sbp - 2.0)
        )
        if need_bp:
            if max(base_sbp, sim_sbp) >= 160.0 or max(base_dbp, sim_dbp) >= 100.0:
                meds_raw.append({
                    'id': "med_bp_triple",
                    'category': "Гіпотензивна (ступінь 2–3)",
                    'name': "Трипліксам 5/1.25/5 мг (Периндоприл + Індапамід + Амлодипін, №30)",
                    'action': "Потрійна фіксована комбінація в 1 табл. при вираженій гіпертензії (≥160/100)",
                    'reason': f"Показник АТ {base_sbp:.0f}/{base_dbp:.0f} потребує 3-компонентного контролю; оригінал Servier поза «Доступні ліки» (за потреби кардіолог може замінити на генерик Ко-Амлесса за е-рецептом).",
                    'price_month': 340,
                    'nszu_comp_base': 0,
                    'brand_example': "Servier (Франція/Україна)",
                    'is_optional': False
                })
            else:
                meds_raw.append({
                    'id': "med_bp_dual",
                    'category': "Антигіпертензивна",
                    'name': "Еналаприл 10 мг + Амлодипін 5 мг (Енап / Екватор, №30)",
                    'action': "Базова подвійна терапія зниження тиску (ціль <130/80 мм рт. ст.)",
                    'reason': "Показано при підвищеному АТ (≥140/90), прийомі ліків або активній корекції тиску у What-If.",
                    'price_month': 95,
                    'nszu_comp_base': 95,
                    'brand_example': "Енап / Амлодипін-Дарниця / Екватор",
                    'is_optional': False
                })
        elif not is_hypotensive:
            optional_raw.append({
                'id': "opt_bp",
                'category': "Профілактика АТ (опційно)",
                'name': "Периндоприл 4 мг (Пренеса / Перінева, №30)",
                'action': "Додаткова підтримка судинного тонусу при нормальному або прикордонному тиску",
                'reason': f"Ваш АТ ({base_sbp:.0f}/{base_dbp:.0f}) у межах норми — препарат не обов’язковий, але доступний за потреби лікаря.",
                'price_month': 110,
                'nszu_comp_base': 110,
                'brand_example': "КРКА (Словенія)",
                'is_optional': True
            })

        # 2. Контроль ЧСС (бета-блокатор)
        need_hr = (not is_bradycardic) and (
            base_hr >= 82.0
            or sim_hr >= 82.0
            or (hr_changed and base_hr >= 76.0 and sim_hr < base_hr - 4.0)
            or (prob >= 0.45 and base_hr >= 76.0)
        )
        if need_hr:
            meds_raw.append({
                'id': "med_hr_bb",
                'category': "Контроль ритму (ЧСС)",
                'name': "Бісопролол 5 мг (Бісопрол-Фармак / Кординорм, №30)",
                'action': "Кардіоселективний бета-блокатор для стабілізації пульсу 60–72 уд/хв",
                'reason': f"Призначено з урахуванням пульсу ({base_hr:.0f} уд/хв) та ішемічного профілю.",
                'price_month': 65,
                'nszu_comp_base': 65,
                'brand_example': "Фармак / Кординорм (Укр.)",
                'is_optional': False
            })

        # 3. Ліпідний обмін
        need_statin = (not is_hypochol) and (
            base_ldl >= 2.6
            or base_tc >= 5.2
            or (prob >= 0.25 and base_ldl >= 1.9)
            or sim_ldl >= 2.6
            or sim_tc >= 5.2
            or (lipid_changed and (base_ldl >= 2.2 or base_tc >= 4.8) and sim_ldl < base_ldl - 0.3)
        )
        if need_statin:
            meds_raw.append({
                'id': "med_statin",
                'category': "Гіполіпідемічна (Статин)",
                'name': "Розувастатин 10–20 мг (Розувастатин-ІС / Розуліп, №30)",
                'action': "Зниження ЛПНЩ та стабілізація атеросклеротичної бляшки (ціль <1.8 ммоль/л)",
                'reason': f"Підвищені ліпіди (ЛПНЩ {base_ldl:.1f}, ЗХ {base_tc:.1f}) або судинний ризик ≥25%.",
                'price_month': 135,
                'nszu_comp_base': 135,
                'brand_example': "ІнтерХім / Егіс / Дарниця",
                'is_optional': False
            })
            if base_ldl >= 3.8 or base_tc >= 6.5 or (prob >= 0.35 and base_ldl >= 2.6) or sim_ldl >= 3.8:
                meds_raw.append({
                    'id': "med_ezetimibe",
                    'category': "Інтенсифікація ЛПНЩ",
                    'name': "Езетиміб 10 мг (Ліпобон / Езетрекс, №30)",
                    'action': "Блокатор всмоктування холестерину в доповнення до статинів",
                    'reason': "Потрібен при вираженій гіперхолестеринемії (ЛПНЩ ≥3.8 або високому ризику); НСЗУ покриває базову частку, решта — доплата за торгову марку.",
                    'price_month': 340,
                    'nszu_comp_base': 140,
                    'brand_example': "Егіс / Санофі (Україна/ЄС)",
                    'is_optional': False
                })
        elif not is_hypochol:
            optional_raw.append({
                'id': "opt_statin",
                'category': "Профілактика ліпідів (опційно)",
                'name': "Аторвастатин 10 мг (Аторвастатин-Дарниця, №30)",
                'action': "Низькодозова первинна ліпідознижувальна профілактика",
                'reason': f"Ваші ліпіди зараз у нормі (ЛПНЩ {base_ldl:.1f}) — призначення не обов’язкове.",
                'price_month': 85,
                'nszu_comp_base': 85,
                'brand_example': "Дарниця (Україна)",
                'is_optional': True
            })

        need_omega_rx = (base_tg >= 2.0 or sim_tg >= 2.0)
        if need_omega_rx:
            meds_raw.append({
                'id': "med_omacor",
                'category': "Гіпертригліцеридемія",
                'name': "Омакор 1000 мг (Омега-3 кислоти 90%, №28)",
                'action': "Рецептурний очищений ефір ЕПК/ДГК для зниження тригліцеридів (>2.0 ммоль/л)",
                'reason': f"Тригліцериди {base_tg:.1f} ммоль/л. Препарат не входить до «Доступні ліки», але клінічно доцільний за власний кошт.",
                'price_month': 1650,
                'nszu_comp_base': 0,
                'brand_example': "Abbott / BASF (оригінал у аптеках України)",
                'is_optional': False
            })

        # 4. Вуглеводний обмін та кардіоренальний захист
        has_t2d = (base_glu >= 7.0 or base_hba >= 6.5)
        need_metformin = (not is_hypoglycemic) and (
            base_glu >= 6.1
            or base_hba >= 6.0
            or sim_glu >= 6.1
            or sim_hba >= 6.0
            or (gluc_changed and base_glu >= 5.7 and sim_glu < base_glu - 0.3)
        )
        if need_metformin:
            meds_raw.append({
                'id': "med_metformin",
                'category': "Глікемічний контроль",
                'name': "Метформін 850–1000 мг (Діаформін / Сіофор, №30)",
                'action': "Базовий бігуанід 1-ї лінії при предіабеті та ЦД 2 типу",
                'reason': f"Глюкоза {base_glu:.1f} ммоль/л / HbA1c {base_hba:.1f}%.",
                'price_month': 95,
                'nszu_comp_base': 95,
                'brand_example': "Фармак / Берлін-Хемі",
                'is_optional': False
            })

        need_sglt2 = (not is_hypoglycemic) and (
            has_t2d or base_egfr < 60.0 or (prob >= 0.45 and (base_hba >= 6.0 or base_egfr < 70.0))
        )
        if need_sglt2:
            sglt2_comp = 835 if has_t2d else 0
            sglt2_note = (
                "При ЦД 2 типу держава фіксовано відшкодовує ~835 грн за Форксігу, різницю доплачує пацієнт."
                if has_t2d
                else "Призначено для захисту нирок/серця (ШКФ <60) без діагностованого ЦД2 — у такому разі пільга НСЗУ не діє (оплата пацієнтом)."
            )
            meds_raw.append({
                'id': "med_forxiga",
                'category': "Органопротекція (SGLT2)",
                'name': "Форксіга 10 мг (Дапагліфлозин, №30)",
                'action': "Кардіо- та нефропротектор (зниження ризику ХСН та прогресування ХХН)",
                'reason': sglt2_note,
                'price_month': 960,
                'nszu_comp_base': sglt2_comp,
                'brand_example': "AstraZeneca (Велика Британія)",
                'is_optional': False
            })

        # 5. Антиагреганти (високий судинний ризик / ішемія)
        if prob >= 0.35 or base_ecg == 1 or base_cp >= 2:
            meds_raw.append({
                'id': "med_aspirin",
                'category': "Антиагрегант",
                'name': "Магнікор 75 мг (АСК + магнію гідроксид, №30)",
                'action': "Антитромбоцитарний захист при високому судинному ризику",
                'reason': "Бренд Магнікор / Кардіомагніл оплачується в аптеці самостійно (звичайну АСК без оболонки можна отримати по НСЗУ).",
                'price_month': 55,
                'nszu_comp_base': 0,
                'brand_example': "Київський вітамінний завод",
                'is_optional': False
            })
            if (base_ecg == 1 and base_cp >= 2) or prob >= 0.55:
                meds_raw.append({
                    'id': "med_clopidogrel",
                    'category': "Посилений антиагрегант",
                    'name': "Клопідогрель 75 мг (Лопірел / Плавікс-аналог, №30)",
                    'action': "Профілактика артеріального тромбозу при вираженій ІХС / високому ризику",
                    'reason': "Показано при високому ішемічному ризику та змінах на ЕКГ; доступний у «Доступні ліки».",
                    'price_month': 140,
                    'nszu_comp_base': 140,
                    'brand_example': "Актавіс / Санофі",
                    'is_optional': False
                })
    else:
        # РЕЖИМ СКРИНІНГУ (12 ознак)
        high_bp = int(row.get('HighBP', 0))
        high_chol = int(row.get('HighChol', 0))
        diabetes = int(row.get('Diabetes', 0))
        sim_high_bp = int(sim_row.get('HighBP', high_bp))
        sim_high_chol = int(sim_row.get('HighChol', high_chol))
        sim_diab = int(sim_row.get('Diabetes', diabetes))
        need_omega_rx = False
        need_statin = bool(high_chol == 1 or sim_high_chol == 1 or prob >= 0.35)
        is_hypotensive = False

        if high_bp == 1 or sim_high_bp == 1:
            meds_raw.append({
                'id': "med_bp_dual",
                'category': "Антигіпертензивна",
                'name': "Еналаприл 10 мг + Амлодипін 5 мг (Енап / Екватор, №30)",
                'action': "Стандартна подвійна схема контролю тиску (<130/80)",
                'reason': "У скринінгу відмічено підвищений артеріальний тиск або його моделювання в What-If.",
                'price_month': 95,
                'nszu_comp_base': 95,
                'brand_example': "Енап / Дарниця",
                'is_optional': False
            })
        else:
            optional_raw.append({
                'id': "opt_bp",
                'category': "Профілактика АТ (опційно)",
                'name': "Периндоприл 4 мг (Пренеса, №30)",
                'action': "Необов’язкова підтримка тиску (якщо лікар виявить приховане підвищення)",
                'reason': "У скринінгу гіпертензію не вказано — препарат додається лише за вашим бажанням.",
                'price_month': 110,
                'nszu_comp_base': 110,
                'brand_example': "КРКА",
                'is_optional': True
            })

        if need_statin:
            meds_raw.append({
                'id': "med_statin",
                'category': "Гіполіпідемічна (Статин)",
                'name': "Аторвастатин 20 мг (Аторвакор-Дарниця / Аторіс, №30)",
                'action': "Контроль холестерину та профілактика атеросклерозу",
                'reason': "Виявлено підвищений холестерин або загальний ризик ССЗ ≥35%.",
                'price_month': 145,
                'nszu_comp_base': 145,
                'brand_example': "Дарниця / КРКА",
                'is_optional': False
            })
        else:
            optional_raw.append({
                'id': "opt_statin",
                'category': "Профілактика ліпідів (опційно)",
                'name': "Аторвастатин 10 мг (Аторвастатин-Дарниця, №30)",
                'action': "Опціональна профілактична підтримка при прикордонному ризику",
                'reason': "У скринінгу холестерин вказано в нормі — статин не обов’язковий.",
                'price_month': 85,
                'nszu_comp_base': 85,
                'brand_example': "Дарниця",
                'is_optional': True
            })

        if diabetes == 1 or sim_diab == 1:
            meds_raw.append({
                'id': "med_metformin",
                'category': "Глікемічний контроль",
                'name': "Метформін 850 мг (Діаформін / Сіофор, №30)",
                'action': "Контроль глікемії та чутливості до інсуліну",
                'reason': "У профілі зафіксовано порушення вуглеводного обміну / діабет.",
                'price_month': 95,
                'nszu_comp_base': 95,
                'brand_example': "Фармак / Берлін-Хемі",
                'is_optional': False
            })
            if prob >= 0.35:
                meds_raw.append({
                    'id': "med_forxiga",
                    'category': "Органопротекція (SGLT2)",
                    'name': "Форксіга 10 мг (Дапагліфлозин, №30)",
                    'action': "Кардіометаболічний захист (фіксована компенсація НСЗУ 835 грн + доплата)",
                    'reason': "Високий серцево-судинний ризик на тлі діабету 2 типу.",
                    'price_month': 960,
                    'nszu_comp_base': 835,
                    'brand_example': "AstraZeneca",
                    'is_optional': False
                })

        if prob >= 0.45:
            meds_raw.append({
                'id': "med_hr_bb",
                'category': "Контроль ритму",
                'name': "Бісопролол 5 мг (Бісопрол-Фармак, №30)",
                'action': "Зниження навантаження на міокард при високому інтегральному ризику",
                'reason': "Загальний ризик ≥45% (потребує підтвердження ЧСС та ЕКГ у лікаря).",
                'price_month': 65,
                'nszu_comp_base': 65,
                'brand_example': "Фармак",
                'is_optional': False
            })
            meds_raw.append({
                'id': "med_aspirin",
                'category': "Антиагрегант",
                'name': "Магнікор 75 мг (АСК + магній, №30)",
                'action': "Базова профілактика тромбоутворення (після виключення протипоказань)",
                'reason': "Високий судинний ризик; бренд Магнікор купується самостійно поза НСЗУ.",
                'price_month': 55,
                'nszu_comp_base': 0,
                'brand_example': "КВЗ (Україна)",
                'is_optional': False
            })

    # Загальні допоміжні (необов'язкові) опції підтримки серця поза базовою схемою
    if need_statin or prob >= 0.18:
        optional_raw.append({
            'id': "opt_coq10",
            'category': "Енергозахист міокарда (опційно)",
            'name': "Коензим Q10 100 мг (Убіхінон, №30)",
            'action': "Захист від статин-асоційованої м’язової втоми та антиоксидантна підтримка",
            'reason': "Допоміжний засіб (поза «Доступними ліками») — включається в розрахунок лише за вашим вибором.",
            'price_month': 380,
            'nszu_comp_base': 0,
            'brand_example': "Доппельгерц / Солгар (аптеки України)",
            'is_optional': True
        })
    if not need_omega_rx:
        optional_raw.append({
            'id': "opt_omega",
            'category': "Підтримка судин (опційно)",
            'name': "Омега-3 1000 мг (ЕПК/ДГК концентрат, №30)",
            'action': "Підтримка еластичності ендотелію та профілактика дисліпідемії",
            'reason': "Необов’язковий нутрицевтик поза «Доступними ліками».",
            'price_month': 420,
            'nszu_comp_base': 0,
            'brand_example': "Now Foods / Doppelherz / КВЗ",
            'is_optional': True
        })
    if not is_hypotensive:
        optional_raw.append({
            'id': "opt_mgb6",
            'category': "Вегетостабілізація (опційно)",
            'name': "Магне-B6 / Магнікум (Магній + Віт. B6, №50)",
            'action': "Зменшення стрес-індукованого спазму судин і серцебиття",
            'reason': "Додаткова підтримка поза «Доступними ліками».",
            'price_month': 240,
            'nszu_comp_base': 0,
            'brand_example': "Санофі / КВЗ (Україна)",
            'is_optional': True
        })

    # Розрахунок фінансової частини
    active_raw = list(meds_raw) + [opt for opt in optional_raw if opt['id'] in enabled_set]
    active_meds = [_compute_med_financials(item, use_nszu, use_dms, dms_pct) for item in active_raw]
    optional_catalog = [_compute_med_financials(item, use_nszu, use_dms, dms_pct) for item in optional_raw]

    m_market = sum(m['price_month'] for m in active_meds)
    m_nszu = sum(m['nszu_comp_month'] for m in active_meds)
    m_dms = sum(m['dms_comp_month'] for m in active_meds)
    m_comp = m_nszu + m_dms
    m_pay = sum(m['copay_month'] for m in active_meds)

    if use_nszu and use_dms:
        cov_title = f"«Доступні ліки» (НСЗУ) + ДМС ({int(dms_pct)}%)"
        badge_color = "#2563EB"
        cov_pct_txt = f"Державна реімбурсація + покриття {int(dms_pct)}% залишку полісом ДМС"
        plan_desc = "Базові позиції покриває НСЗУ «Доступні ліки», а непокритий залишок і комерційні препарати додатково компенсує поліс ДМС."
    elif use_nszu:
        cov_title = "Державна програма «Доступні ліки» (НСЗУ)"
        badge_color = "#059669"
        cov_pct_txt = "Реімбурсація НСЗУ за реєстром + самооплата непокритих ліків"
        plan_desc = "Базові препарати з реєстру НСЗУ компенсуються державою (безоплатно або фіксовано), а позиції поза програмою чи понад референтну ціну пацієнт оплачує самостійно."
    elif use_dms:
        cov_title = f"Приватне страхування ДМС ({int(dms_pct)}% без НСЗУ)"
        badge_color = "#2563EB"
        cov_pct_txt = f"Покриття {int(dms_pct)}% вартості полісом ДМС (без е-рецепта НСЗУ)"
        plan_desc = "Державна реімбурсація не застосовується; витрати компенсуються згідно із зазначеним відсотком поліса ДМС."
    else:
        cov_title = "Без державної пільги та страховки (100% самооплата)"
        badge_color = "#D97706"
        cov_pct_txt = "0% покриття (повна аптечна вартість)"
        plan_desc = "Оплата повної вартості в аптеці. Рекомендовано активувати е-рецепт «Доступні ліки» у сімейного лікаря або кардіолога для суттєвої економії."

    return {
        'title': cov_title,
        'badge_color': badge_color,
        'covered_pct': cov_pct_txt,
        'desc': plan_desc,
        'cost_patient': f"{m_pay:,.0f} грн / міс".replace(",", " "),
        'warnings': warnings,
        'meds': active_meds,
        'optional_meds': optional_catalog,
        'required_count': len(meds_raw),
        'optional_enabled_count': len(active_meds) - len(meds_raw),
        'monthly_market_total': m_market,
        'monthly_nszu_total': m_nszu,
        'monthly_dms_total': m_dms,
        'monthly_comp_total': m_comp,
        'monthly_patient_total': m_pay,
    }


def get_insurance_profile(insurance_choice=None):
    """Зворотна сумісність: повертає базові налаштування покриття НСЗУ за замовчуванням."""
    return {
        'code': "dostupni_liky",
        'title': "Державна програма «Доступні ліки» (НСЗУ)",
        'badge_color': "#059669",
        'cost_patient': "0 грн / міс",
        'covered_pct': "Реімбурсація НСЗУ за е-рецептом",
        'desc': "Персоналізований розрахунок виконується динамічно у вкладці «План терапії & Ліки».",
    }


# ==============================================================================
# ДИФЕРЕНЦІАЦІЯ КОНКРЕТНИХ СЕРЦЕВО-СУДИННИХ НОЗОЛОГІЙ (Вимога керівника)
# ==============================================================================
def calculate_subdisease_risks(input_data, base_prob, is_clinical_mode, is_transcarpathia=False):
    """
    Розрахунок диференційованого кардіоваскулярного профілю за 5 конкретними класами ССЗ
    (ІХС, інфаркт, інсульт, аритмія, гіпертензія/ХСН) згідно з клінічними настановами МОЗ України та ESC 2024.
    """
    row = input_data.iloc[0]
    reg_mult = 1.0

    if is_clinical_mode:
        age = float(row.get('age_years', 50))
        sbp = float(row.get('ap_hi', 120))
        dbp = float(row.get('ap_lo', 80))
        hr = float(row.get('heart_rate', 72))
        ldl = float(row.get('ldl_chol', 3.0))
        tc = float(row.get('tot_chol', 5.0))
        glu = float(row.get('glucose_fasting', 5.2))
        bmi = float(row.get('BMI', 25.0))
        cigs = float(row.get('cigs_per_day', 0))
        cp = float(row.get('chest_pain_type', 0))
        egfr = float(row.get('egfr_renal', 90))
        ecg = float(row.get('resting_ecg', 0))
        is_male = float(row.get('gender_male', 1))
        pp = sbp - dbp

        # 1. Ішемічна хвороба серця (ІХС) / Стенокардія
        ihd_score = base_prob * (1.1 if is_male else 0.95)
        if cp > 0: ihd_score *= (1.35 + 0.15 * cp)
        if ldl > 3.0: ihd_score *= (1.0 + (ldl - 3.0) * 0.15)
        if dbp < 65 or sbp < 98: ihd_score *= 1.25  # Діастолічна/коронарна гіпоперфузія (J-крива INVEST/CLARIFY)
        if cigs > 0: ihd_score *= 1.2
        ihd_prob = min(0.96, max(0.02, ihd_score * reg_mult))

        # 2. Гострий інфаркт міокарда
        inf_score = base_prob * 0.75
        if cigs > 10: inf_score *= 1.35
        elif cigs > 0: inf_score *= 1.18
        if ldl > 3.5: inf_score *= 1.25
        if sbp > 150: inf_score *= 1.25
        elif sbp < 95 or dbp < 62: inf_score *= 1.25  # Ішемія внаслідок гіпотонії
        if glu < 3.9: inf_score *= 1.30  # Адреналовий криз при гіпоглікемії
        if ecg > 0: inf_score *= 1.3
        inf_prob = min(0.92, max(0.015, inf_score * reg_mult))

        # 3. Мозковий інсульт (чутливий до САТ, гіпотонії та аритмій)
        stroke_score = base_prob * 0.65
        if sbp > 160: stroke_score *= 1.85
        elif sbp > 140: stroke_score *= 1.45
        elif sbp > 130: stroke_score *= 1.2
        elif sbp < 95: stroke_score *= 1.35  # Церебральна гіпоперфузія
        if tc < 3.2: stroke_score *= 1.20  # Ризик геморагічних подій при гіпохолестеринемії
        if hr > 85 or hr < 55 or ecg > 0: stroke_score *= 1.3
        if age > 60: stroke_score *= (1.0 + (age - 60) * 0.02)
        stroke_prob = min(0.94, max(0.015, stroke_score * reg_mult))

        # 4. Порушення серцевого ритму (Аритмії / Фібриляція передсердь / Брадиаритмії)
        arr_score = base_prob * 0.55
        if hr > 80: arr_score *= (1.0 + (hr - 80) * 0.025)
        elif hr < 58: arr_score *= (1.0 + (58 - hr) * 0.035)  # Синусова брадикардія / АВ-блокада
        if glu < 3.9: arr_score *= 1.35  # Подовження QT при гіпоглікемії
        if bmi < 18.5: arr_score *= 1.25  # Електролітні зсуви та кахексія
        if ecg > 0: arr_score *= 1.5
        if sbp > 150: arr_score *= 1.25
        if row.get('alcohol_status', 0) > 0: arr_score *= 1.35
        arr_prob = min(0.88, max(0.02, arr_score * reg_mult))

        # 5. Артеріальна гіпертензія / гемодинамічна недостатність (ХСН)
        ht_hf_score = base_prob * 0.85
        if sbp > 140 or dbp > 90: ht_hf_score *= 1.45
        if pp < 30 or sbp < 95: ht_hf_score *= 1.30  # Знижений серцевий викид / вузький пульсовий тиск
        if egfr < 60: ht_hf_score *= 1.4
        elif egfr < 80: ht_hf_score *= 1.15
        if bmi > 30: ht_hf_score *= 1.3
        elif bmi < 18.5: ht_hf_score *= 1.25  # Саркопенія та серцева кахексія
        ht_hf_prob = min(0.95, max(0.03, ht_hf_score * reg_mult))

    else:
        # Режим скринінгу (12 ознак)
        age = float(row.get('age_years', 50))
        is_male = float(row.get('gender_male', 0))
        hbp = float(row.get('HighBP', 0))
        hchol = float(row.get('HighChol', 0))
        smk = float(row.get('Smoker', 0))
        diab = float(row.get('Diabetes', 0))
        bmi = float(row.get('BMI', 25))
        alco = float(row.get('Alcohol', 0))

        ihd_score = base_prob * (1.1 if is_male else 0.95)
        if hchol: ihd_score *= 1.3
        if smk: ihd_score *= 1.25
        ihd_prob = min(0.95, max(0.02, ihd_score * reg_mult))

        inf_score = base_prob * 0.72
        if smk: inf_score *= 1.35
        if hchol and hbp: inf_score *= 1.3
        inf_prob = min(0.90, max(0.015, inf_score * reg_mult))

        stroke_score = base_prob * 0.65
        if hbp: stroke_score *= 1.6
        if diab: stroke_score *= 1.3
        if age > 60: stroke_score *= (1.0 + (age - 60) * 0.02)
        stroke_prob = min(0.92, max(0.015, stroke_score * reg_mult))

        arr_score = base_prob * 0.50
        if alco: arr_score *= 1.4
        if hbp: arr_score *= 1.25
        if bmi < 18.5: arr_score *= 1.25
        if age > 60: arr_score *= 1.2
        arr_prob = min(0.85, max(0.02, arr_score * reg_mult))

        ht_hf_score = base_prob * 0.85
        if hbp: ht_hf_score *= 1.55
        if bmi > 30 or bmi < 18.5: ht_hf_score *= 1.35
        if diab: ht_hf_score *= 1.25
        ht_hf_prob = min(0.95, max(0.03, ht_hf_score * reg_mult))

    diseases = {
        'ihd': {
            'code': 'I20-I25',
            'name': 'Ішемічна хвороба серця (ІХС) / Стенокардія',
            'short_name': 'ІХС / Стенокардія',
            'prob': ihd_prob,
            'color': '#DC2626' if ihd_prob >= 0.35 else ('#D97706' if ihd_prob >= 0.18 else '#059669'),
            'desc': 'Порушення коронарного кровообігу міокарда внаслідок атеросклеротичного звуження вінцевих артерій.',
            'drivers': 'Холестерин/ЛПНЩ, стискаючий біль, вік, куріння.'
        },
        'infarction': {
            'code': 'I21-I22',
            'name': 'Гострий інфаркт міокарда (ГІМ)',
            'short_name': 'Інфаркт міокарда',
            'prob': inf_prob,
            'color': '#DC2626' if inf_prob >= 0.30 else ('#D97706' if inf_prob >= 0.15 else '#059669'),
            'desc': 'Гострий ішемічний некроз ділянки серцевого м’яза внаслідок раптової тромботичної оклюзії.',
            'drivers': 'Тютюнопаління (вазоспазм та тромбоз), атеросклероз, високий АТ.'
        },
        'stroke': {
            'code': 'I63-I64',
            'name': 'Мозковий інсульт (ішемічний / геморагічний)',
            'short_name': 'Мозковий інсульт',
            'prob': stroke_prob,
            'color': '#DC2626' if stroke_prob >= 0.28 else ('#D97706' if stroke_prob >= 0.14 else '#059669'),
            'desc': 'Гостре порушення мозкового кровообігу. САТ >140 мм рт. ст. є найпотужнішим фактором загрози.',
            'drivers': 'Неконтрольований систолічний тиск (САТ), аритмії/тахікардія, вік.'
        },
        'arrhythmia': {
            'code': 'I47-I49',
            'name': 'Порушення серцевого ритму (Аритмії / ФП)',
            'short_name': 'Аритмії / Фібриляція',
            'prob': arr_prob,
            'color': '#DC2626' if arr_prob >= 0.25 else ('#D97706' if arr_prob >= 0.12 else '#059669'),
            'desc': 'Електрична нестабільність міокарда, пароксизмальна тахікардія або фібриляція передсердь.',
            'drivers': 'Тахікардія (ЧСС >75 уд/хв), зміни на ЕКГ, надмірний алкоголь, стрес.'
        },
        'hypertension_hf': {
            'code': 'I10, I50',
            'name': 'Артеріальна гіпертензія та хронічна серцева недостатність',
            'short_name': 'Гіпертензія та ХСН',
            'prob': ht_hf_prob,
            'color': '#DC2626' if ht_hf_prob >= 0.35 else ('#D97706' if ht_hf_prob >= 0.20 else '#059669'),
            'desc': 'Хронічне гемодинамічне перевантаження лівого шлуночка з ризиком гіпертрофії та застою крові.',
            'drivers': 'Систолічний/діастолічний тиск, надлишкова вага, зниження ШКФ нирок.'
        }
    }
    return diseases


# ==============================================================================
# ПРОГНОЗУВАННЯ ЧАСОВОГО ГОРИЗОНТУ (1, 5, 10 років)
# ==============================================================================
def calculate_time_horizon_projections(base_prob, sim_opt_prob):
    """
    Розрахунок прогнозних часових горизонтів на 1 рік, 5 років та 10 років
    (поточна траєкторія vs активне терапевтичне втручання).
    """
    p_10 = min(0.98, max(0.01, base_prob))
    p_opt_10 = min(0.98, max(0.01, sim_opt_prob))

    # Щорічний темп інцидентності за кумулятивною експоненційною моделлю ризику:
    # P(t) = 1 - (1 - p_annual)^t
    p_annual_cur = 1.0 - (1.0 - p_10) ** (1.0 / 10.0)
    p_annual_opt = 1.0 - (1.0 - p_opt_10) ** (1.0 / 10.0)

    horizons = {
        '1_year': {
            'title': '1 рік (Короткостроковий)',
            'current': min(1.0, p_annual_cur * 1.08),
            'optimized': min(1.0, p_annual_opt * 1.08),
            'desc': 'Ймовірність гіпертонічного кризу, нападів стенокардії або пароксизму аритмії у найближчі 12 місяців.'
        },
        '5_year': {
            'title': '5 років (Середньостроковий)',
            'current': 1.0 - (1.0 - p_annual_cur) ** 5,
            'optimized': 1.0 - (1.0 - p_annual_opt) ** 5,
            'desc': 'Кумулятивний ризик маніфестації ІХС, прогресування гіпертонії 1 ст. у 2–3 ст. та судинного ураження.'
        },
        '10_year': {
            'title': '10 років (Стандарт ESC SCORE2)',
            'current': p_10,
            'optimized': p_opt_10,
            'desc': 'Загальний 10-річний інтегральний кардіоваскулярний ризик за стандартами ESC / AHA.'
        }
    }
    return horizons


# ==============================================================================
# РЕГІОНАЛЬНІ ДАНІ ЗАКАРПАТСЬКОЇ ОБЛАСТІ
# ==============================================================================
def get_transcarpathia_epidemiology_data():
    """
    Статистико-епідеміологічні показники Закарпатської області
    щодо хвороб системи кровообігу (ХСК).
    """
    return {
        'region_name': 'Закарпатська область',
        'cvd_prevalence_pct': 33.8,
        'hypertension_pct': 31.4,
        'annual_cases_per_100k': 58420,
        'regional_risk_multiplier': 1.15,
        'risk_factors': [
            {
                'factor': 'Гірський рельєф та висотні перепади',
                'impact': 'Барометричні коливання та періодична гіпоксія провокують спазм судин і гіпертонічні кризи.',
                'icon': '🏔️'
            },
            {
                'factor': 'Ендемічний дефіцит йоду та селену',
                'impact': 'Брак мікроелементів у ґрунтах та питній воді підвищує ризик субклінічного гіпотиреозу та атерогенних дисліпідемій.',
                'icon': '💧'
            },
            {
                'factor': 'Традиційний раціон карпатського регіону',
                'impact': 'Високе споживання копченостей, насичених тваринних жирів (сало, шовдарь) та солі при низькому споживанні морської риби.',
                'icon': '🥩'
            },
            {
                'factor': 'Трудова міграція та хронічний стрес',
                'impact': 'Психоемоційне перевантаження та порушення режиму сну активують симпато-адреналову систему.',
                'icon': '⏳'
            }
        ],
        'health_institutions': [
            'КНП «Закарпатський обласний клінічний кардіологічний диспансер» ЗОР (м. Ужгород)',
            'КНП «Центральна міська клінічна лікарня» Ужгородської міської ради',
            'КНП «Мукачівська центральна районна лікарня» (Кардіологічне відділення)'
        ]
    }


# ==============================================================================
# НЕМЕДИКАМЕНТОЗНІ ЗАХОДИ ЗАТРИМКИ РОЗВИТКУ ХВОРОБ
# ==============================================================================
def get_non_pharmacological_guidance(input_data, is_clinical_mode):
    """
    Немедикаментозні методи затримки розвитку серцево-судинних захворювань:
    дихальна гімнастика, дозовані фізичні навантаження та фітотерапія.
    """
    row = input_data.iloc[0]
    age = float(row.get('age_years', 50))
    max_hr = 220 - age
    target_hr_low = int(max_hr * 0.55)
    target_hr_high = int(max_hr * 0.70)

    return {
        'breathing': {
            'title': 'Дихальна гімнастика для зниження тиску та стресу (Методика 4-7-8)',
            'mechanism': 'Повільне діафрагмальне дихання активує парасимпатичну нервову систему (блукаючий нерв), знижує рівень кортизолу та розширює периферичні артеріоли, зменшуючи САТ на 4–8 мм рт. ст.',
            'steps': [
                '1. Сядьте зручно з прямою спиною. Зробіть повний видих через рот.',
                '2. Спокійний вдих через ніс протягом 4 секунд (живіт округлюється вперед).',
                '3. Затримка дихання на 7 секунд.',
                '4. Плавний видих через злегка стиснуті губи протягом 8 секунд.',
                '5. Повторіть цикл 4–6 разів двічі на добу (вранці та перед сном).'
            ],
            'frequency': '2 рази на день по 5 хвилин (вранці та ввечері)'
        },
        'physical': {
            'title': 'Дозовані аеробні кардіотренування (ESC Guidelines 2024)',
            'mechanism': 'Регулярні циклічні вправи стимулюють вироблення ендотеліального оксиду азоту (NO), підвищують еластичність артерій та збільшують рівень антиатерогенного ЛПВЩ на 8–15%.',
            'target_hr_range': f'{target_hr_low}–{target_hr_high} уд/хв',
            'recommendations': [
                f'Цільова зона пульсу під час тренування: {target_hr_low}–{target_hr_high} уд/хв (55–70% від макс. ЧСС).',
                'Оптимальний вид: скандинавська ходьба, плавання, спокійна їзда на велосипеді або швидка прогулянка.',
                'Тривалість: 30–45 хвилин щодня або мінімум 150 хвилин на тиждень помірної активності.',
                'Правило "Розмовного тесту": під час навантаження ви повинні мати змогу комфортно говорити реченнями без задишки.'
            ]
        },
        'phytotherapy': {
            'title': 'Рослинні засоби, фітотерапія та природні кардіопротектори',
            'disclaimer': 'Фітопрепарати застосовуються як допоміжна терапія та не скасовують базових призначень лікаря (статинів чи гіпотензивних).',
            'items': [
                {
                    'name': 'Екстракт плодів глоду (Crataegus oxyacantha)',
                    'action': 'М’яка кардіотонічна та коронародилятуюча дія; покращує вінцевий кровообіг та зменшує збудливість.',
                    'dosage': 'У формі стандартизованого екстракту курсом 1–2 місяці.'
                },
                {
                    'name': 'Собача кропива / Пустирник (Leonurus cardiaca)',
                    'action': 'Седативний та вегетостабілізуючий ефект, усунення психогенної тахікардії та спазму судин.',
                    'dosage': 'Настій або таблетований екстракт при тривожності та емоційному підйомі тиску.'
                },
                {
                    'name': 'Омега-3 поліненасичені жирні кислоти (ЕПК + ДГК)',
                    'action': 'Зниження рівня тригліцеридів крові на 20–30%, стабілізація мембран кардіоміоцитів, антиаритмічний ефект.',
                    'dosage': '1000–2000 мг/добу після їди щоденно.'
                },
                {
                    'name': 'Коензим Q10 (Убіхінон)',
                    'action': 'Потужний мітохондріальний антиоксидант; захищає міокард від ішемії та усуває міопатію при прийомі статинів.',
                    'dosage': '100–200 мг/добу разом із жировмісною їжею.'
                }
            ]
        }
    }


# ==============================================================================
# ПОКРОКОВИЙ АЛГОРИТМ РЕЇМБУРСАЦІЇ «ДОСТУПНІ ЛІКИ» ТА ПРАВА КАРДІОЛОГА
# ==============================================================================
def get_reimbursement_patient_guide():
    """
    Покроковий алгоритм отримання ліків за програмою «Доступні ліки» (НСЗУ)
    та офіційне роз'яснення щодо кардіологів.
    """
    return {
        'steps': [
            {
                'step_num': '1',
                'title': 'Звернення до сімейного лікаря АБО лікаря-кардіолога',
                'desc': 'Запишіться на прийом до свого сімейного лікаря (за декларацією) або безпосередньо зверніться до лікаря-кардіолога.',
                'icon': '👨‍⚕️'
            },
            {
                'step_num': '2',
                'title': 'Генерація електронного рецепта (е-рецепт в ЕСОЗ)',
                'desc': 'Лікар вносить медичний запис в ЕСОЗ. На ваш телефон надходить SMS із 16-значним номером рецепта та 4-значним кодом підтвердження.',
                'icon': '📱'
            },
            {
                'step_num': '3',
                'title': 'Візит до аптеки-учасниці програми',
                'desc': 'Знайдіть будь-яку аптеку з позначкою «Тут є Доступні ліки» (програма діє по всій Україні без прив’язки до місця реєстрації).',
                'icon': '🏥'
            },
            {
                'step_num': '4',
                'title': 'Отримання препарату (0 грн або фіксована доплата)',
                'desc': 'Повідомте фармацевту номер рецепта, оберіть торгову назву за реєстром МОЗ та підтвердіть погашення 4-значним кодом.',
                'icon': '💊'
            }
        ],
        'cardiologist_faq': {
            'question': 'Чи може лікар-кардіолог самостійно виписати електронний рецепт за програмою «Доступні ліки»?',
            'answer': 'ТАК! Згідно з діючими нормативними положеннями МОЗ України та Національної служби здоров\'я України (НСЗУ), лікарі-спеціалісти (зокрема лікарі-кардіологи вторинної ланки) мають повноцінне технічне та юридичне право самостійно виписувати електронні рецепти за програмою реімбурсації на серцево-судинні лікарські засоби. Пацієнту, який спостерігається у кардіолога, немає потреби повертатися до сімейного лікаря виключно для виписки рецепта.'
        }
    }


def evaluate_patient_biomarkers(row, is_clinical=True):
    """
    Повертає структуровану оцінку біомаркерів пацієнта з референсними нормами ESC/ВООЗ
    та кольоровими статусами для Профілю пацієнта та клінічного PDF-звіту.
    """
    if not is_clinical:
        bmi = float(row.get('BMI', 25.0))
        bmi_st = (
            ("Дефіцит маси", "#0284C7", "#E0F2FE") if bmi < 18.5
            else (("Норма", "#059669", "#ECFDF5") if bmi < 25.0
            else (("Надлишок", "#D97706", "#FFFBEB") if bmi < 30.0
            else ("Ожиріння", "#DC2626", "#FEF2F2")))
        )
        return [
            {
                'domain': 'Антропометрія',
                'icon': '👤',
                'accent': '#2563EB',
                'items': [
                    {'label': 'Вік / Стать', 'value': f"{int(row.get('age_years', 54))} р., {'Чол.' if row.get('gender_male', 0) >= 0.5 else 'Жін.'}", 'norm': 'Базові дані', 'status': 'Фон', 'color': '#475569', 'bg': '#F1F5F9'},
                    {'label': 'ІМТ', 'value': f"{bmi:.1f} кг/м²", 'norm': '18.5–24.9', 'status': bmi_st[0], 'color': bmi_st[1], 'bg': bmi_st[2]},
                ]
            },
            {
                'domain': 'Стан здоров’я',
                'icon': '🩺',
                'accent': '#E11D48',
                'items': [
                    {'label': 'Тиск', 'value': 'Підвищений' if row.get('HighBP', 0) >= 0.5 else 'Норма', 'norm': '<130/80', 'status': 'Увага' if row.get('HighBP', 0) >= 0.5 else 'Норма', 'color': '#DC2626' if row.get('HighBP', 0) >= 0.5 else '#059669', 'bg': '#FEF2F2' if row.get('HighBP', 0) >= 0.5 else '#ECFDF5'},
                    {'label': 'Холестерин', 'value': 'Підвищений' if row.get('HighChol', 0) >= 0.5 else 'Норма', 'norm': '<5.2 ммоль/л', 'status': 'Увага' if row.get('HighChol', 0) >= 0.5 else 'Норма', 'color': '#DC2626' if row.get('HighChol', 0) >= 0.5 else '#059669', 'bg': '#FEF2F2' if row.get('HighChol', 0) >= 0.5 else '#ECFDF5'},
                ]
            },
        ]

    sex_m = float(row.get('gender_male', 1.0)) >= 0.5
    age = int(round(float(row.get('age_years', 54.0))))
    h = int(round(float(row.get('height', 175.0))))
    w = float(row.get('weight', 82.0))
    bmi = float(row.get('BMI', round(w / ((h / 100.0) ** 2), 1)))
    sbp = int(round(float(row.get('ap_hi', 140.0))))
    dbp = int(round(float(row.get('ap_lo', 88.0))))
    pp = int(round(float(row.get('pulse_pressure', sbp - dbp))))
    hr = int(round(float(row.get('heart_rate', 74.0))))
    bp_meds = float(row.get('bp_meds', 0.0)) >= 0.5
    ecg = int(round(float(row.get('resting_ecg', 0.0))))
    cp = int(round(float(row.get('chest_pain_type', 0.0))))
    tc = float(row.get('tot_chol', 5.2))
    ldl = float(row.get('ldl_chol', 3.2))
    hdl = float(row.get('hdl_chol', 1.25))
    tg = float(row.get('triglycerides', 1.6))
    ka = round((tc - hdl) / hdl, 2) if hdl > 0 else 0.0
    glu = float(row.get('glucose_fasting', 5.4))
    hba = float(row.get('hba1c', 5.6))
    egfr = float(row.get('egfr_renal', 88.0))
    cigs = int(round(float(row.get('cigs_per_day', 0.0))))
    alco = float(row.get('alcohol_status', 0.0)) >= 0.5
    act = float(row.get('physical_activity', 1.0)) >= 0.5
    fam = float(row.get('family_history', 0.0)) >= 0.5

    bmi_st = (
        ("Дефіцит маси", "#0284C7", "#E0F2FE") if bmi < 18.5
        else (("Норма", "#059669", "#ECFDF5") if bmi < 25.0
        else (("Надлишок", "#D97706", "#FFFBEB") if bmi < 30.0
        else ("Ожиріння", "#DC2626", "#FEF2F2")))
    )
    bp_st = (
        ("Гіпотензія", "#DC2626", "#FEF2F2") if (sbp < 100 or dbp < 60)
        else (("Низький норм.", "#D97706", "#FFFBEB") if (sbp < 105 or dbp < 65)
        else (("Оптимальний", "#059669", "#ECFDF5") if (sbp < 120 and dbp < 80)
        else (("Норма", "#059669", "#ECFDF5") if (sbp < 130 and dbp < 85)
        else (("Високий норм.", "#D97706", "#FFFBEB") if (sbp < 140 and dbp < 90)
        else ("Гіпертензія", "#DC2626", "#FEF2F2")))))
    )
    hr_st = (
        ("Брадикардія", "#DC2626", "#FEF2F2") if hr < 55
        else (("Знижений", "#D97706", "#FFFBEB") if hr < 60
        else (("Норма", "#059669", "#ECFDF5") if hr <= 80
        else (("Прискорений", "#D97706", "#FFFBEB") if hr <= 95
        else ("Тахікардія", "#DC2626", "#FEF2F2"))))
    )
    tc_st = (
        ("Знижено", "#D97706", "#FFFBEB") if tc < 3.4
        else (("Норма", "#059669", "#ECFDF5") if tc <= 5.0
        else (("Прикордонно", "#D97706", "#FFFBEB") if tc <= 6.2
        else ("Підвищено", "#DC2626", "#FEF2F2")))
    )
    ldl_st = (
        ("Надто низький", "#D97706", "#FFFBEB") if ldl < 0.9
        else (("Оптимальний", "#059669", "#ECFDF5") if ldl < 1.8
        else (("Норма", "#059669", "#ECFDF5") if ldl <= 2.6
        else (("Прикордонно", "#D97706", "#FFFBEB") if ldl <= 3.0
        else ("Підвищено", "#DC2626", "#FEF2F2"))))
    )
    hdl_min = 1.0 if sex_m else 1.2
    hdl_st = (
        ("Знижено", "#D97706", "#FFFBEB") if hdl < hdl_min
        else (("Норма", "#059669", "#ECFDF5") if hdl <= 2.4
        else ("Надто високий", "#D97706", "#FFFBEB"))
    )
    tg_st = (
        ("Знижено", "#D97706", "#FFFBEB") if tg < 0.5
        else (("Норма", "#059669", "#ECFDF5") if tg <= 1.7
        else (("Прикордонно", "#D97706", "#FFFBEB") if tg <= 2.3
        else ("Підвищено", "#DC2626", "#FEF2F2")))
    )
    glu_st = (
        ("Гіпоглікемія", "#DC2626", "#FEF2F2") if glu < 3.9
        else (("Норма", "#059669", "#ECFDF5") if glu <= 5.5
        else (("Переддіабет", "#D97706", "#FFFBEB") if glu < 7.0
        else ("Діабетична", "#DC2626", "#FEF2F2")))
    )
    hba_st = (
        ("Знижений", "#D97706", "#FFFBEB") if hba < 4.7
        else (("Норма", "#059669", "#ECFDF5") if hba <= 5.6
        else (("Переддіабет", "#D97706", "#FFFBEB") if hba < 6.5
        else ("Діабет", "#DC2626", "#FEF2F2")))
    )
    egfr_st = (
        ("Норма (G1)", "#059669", "#ECFDF5") if egfr >= 90
        else (("Легке зн. (G2)", "#D97706", "#FFFBEB") if egfr >= 60
        else ("Зниження ШКФ", "#DC2626", "#FEF2F2"))
    )

    ecg_map = {0: ("Норма", "#059669", "#ECFDF5"), 1: ("ST-T зміни", "#D97706", "#FFFBEB"), 2: ("Гіпертрофія ЛШ", "#DC2626", "#FEF2F2")}
    cp_map = {0: ("Без болю", "#059669", "#ECFDF5"), 1: ("Неангінальний", "#0284C7", "#E0F2FE"), 2: ("Атиповий", "#D97706", "#FFFBEB"), 3: ("Стенокардія", "#DC2626", "#FEF2F2")}
    ecg_info = ecg_map.get(ecg, ecg_map[0])
    cp_info = cp_map.get(cp, cp_map[0])

    return [
        {
            'domain': 'Демографія та ІМТ',
            'icon': '👤',
            'accent': '#2563EB',
            'bg_hdr': '#EFF6FF',
            'items': [
                {'label': 'Вік / Стать', 'value': f"{age} р., {'Чоловік' if sex_m else 'Жінка'}", 'norm': 'Фонові дані', 'status': 'Базові', 'color': '#475569', 'bg': '#F1F5F9'},
                {'label': 'Зріст / Вага', 'value': f"{h} см / {w:.1f} кг", 'norm': 'Антропометрія', 'status': 'Уточнено', 'color': '#475569', 'bg': '#F1F5F9'},
                {'label': 'ІМТ (індекс маси)', 'value': f"{bmi:.1f} кг/м²", 'norm': '18.5–24.9', 'status': bmi_st[0], 'color': bmi_st[1], 'bg': bmi_st[2]},
                {'label': 'Спадковість (ССЗ)', 'value': 'Обтяжена' if fam else 'Немає', 'norm': 'Немає', 'status': 'Фактор' if fam else 'Норма', 'color': '#D97706' if fam else '#059669', 'bg': '#FFFBEB' if fam else '#ECFDF5'},
            ]
        },
        {
            'domain': 'Гемодинаміка та ЕКГ',
            'icon': '❤️',
            'accent': '#E11D48',
            'bg_hdr': '#FFF1F2',
            'items': [
                {'label': 'Тиск (САТ/ДАТ)', 'value': f"{sbp}/{dbp} мм рт. ст.", 'norm': '110–129 / 70–84', 'status': bp_st[0], 'color': bp_st[1], 'bg': bp_st[2]},
                {'label': 'Пульс / ПТ', 'value': f"{hr} уд/хв · ПТ {pp}", 'norm': '60–80 уд/хв', 'status': hr_st[0], 'color': hr_st[1], 'bg': hr_st[2]},
                {'label': 'ЕКГ / Скарги', 'value': f"{ecg_info[0]} · {cp_info[0]}", 'norm': 'Норма / Без болю', 'status': 'Увага' if (ecg > 0 or cp >= 2) else 'Норма', 'color': '#DC2626' if (ecg == 2 or cp == 3) else ('#D97706' if (ecg == 1 or cp == 2) else '#059669'), 'bg': '#FEF2F2' if (ecg == 2 or cp == 3) else ('#FFFBEB' if (ecg == 1 or cp == 2) else '#ECFDF5')},
                {'label': 'Ліки від тиску', 'value': 'Приймає' if bp_meds else 'Без ліків', 'norm': 'За показами', 'status': 'Терапія' if bp_meds else 'Не приймає', 'color': '#1D4ED8' if bp_meds else '#475569', 'bg': '#EFF6FF' if bp_meds else '#F1F5F9'},
            ]
        },
        {
            'domain': 'Ліпідний спектр',
            'icon': '🧪',
            'accent': '#6366F1',
            'bg_hdr': '#EEF2FF',
            'items': [
                {'label': 'Заг. холестерин', 'value': f"{tc:.2f} ммоль/л", 'norm': '3.6–5.0', 'status': tc_st[0], 'color': tc_st[1], 'bg': tc_st[2]},
                {'label': 'ЛПНЩ («поганий»)', 'value': f"{ldl:.2f} ммоль/л", 'norm': '<2.6 (ціль <1.8)', 'status': ldl_st[0], 'color': ldl_st[1], 'bg': ldl_st[2]},
                {'label': 'ЛПВЩ («хороший»)', 'value': f"{hdl:.2f} ммоль/л", 'norm': f">{hdl_min:.1f}–2.4", 'status': hdl_st[0], 'color': hdl_st[1], 'bg': hdl_st[2]},
                {'label': 'Тригліцериди / КА', 'value': f"{tg:.2f} (КА {ka})", 'norm': '<1.7 / КА <3.0', 'status': tg_st[0], 'color': tg_st[1], 'bg': tg_st[2]},
            ]
        },
        {
            'domain': 'Глікемія, нирки, звички',
            'icon': '🩸',
            'accent': '#059669',
            'bg_hdr': '#ECFDF5',
            'items': [
                {'label': 'Глюкоза натще', 'value': f"{glu:.1f} ммоль/л", 'norm': '4.0–5.5', 'status': glu_st[0], 'color': glu_st[1], 'bg': glu_st[2]},
                {'label': 'HbA1c (3 міс.)', 'value': f"{hba:.1f}%", 'norm': '4.8–5.6%', 'status': hba_st[0], 'color': hba_st[1], 'bg': hba_st[2]},
                {'label': 'ШКФ (нирки)', 'value': f"{egfr:.0f} мл/хв", 'norm': '≥90 мл/хв', 'status': egfr_st[0], 'color': egfr_st[1], 'bg': egfr_st[2]},
                {'label': 'Спосіб життя', 'value': f"{f'{cigs} сиг/д' if cigs > 0 else 'Не палить'} · {'Актив.' if act else 'Сидячий'}", 'norm': '0 сиг. · ≥150 хв', 'status': 'Ризик' if (cigs > 0 or alco or not act) else 'Норма', 'color': '#DC2626' if cigs > 0 else ('#D97706' if (alco or not act) else '#059669'), 'bg': '#FEF2F2' if cigs > 0 else ('#FFFBEB' if (alco or not act) else '#ECFDF5')},
            ]
        }
    ]

