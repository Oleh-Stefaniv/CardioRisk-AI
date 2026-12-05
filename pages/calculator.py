import pandas as pd
import streamlit as st
from components.styles import render_html


def render_calculator_page():
    # ── 1. СТІЙКЕ СХОВИЩЕ ДАНИХ (ПЕРСИСТЕНТНЕ МІЖ УСІМА СТОРІНКАМИ) ──
    if 'user_store' not in st.session_state:
        st.session_state['user_store'] = {
            'mode_selection': "🩺 Клініка (23 маркери)",
            'persp_selection': "👤 Для пацієнта",
            # Скринінг
            'scr_sex': "Жінка",
            'scr_age': 54,
            'scr_h': 175,
            'scr_w': 82.0,
            'scr_hbp': "Ні",
            'scr_hchol': "Ні",
            'scr_diab': "Ні (глікемія в нормі)",
            'scr_smk': "Не палю",
            'scr_act': "Так (≥150 хв/тиждень)",
            'scr_alco': "Помірно або не вживаю",
            'scr_fam': "Ні (або невідомо)",
            # Клініка
            'clin_sex': "Чоловік",
            'clin_age': 54,
            'clin_h': 175,
            'clin_w': 82.0,
            'clin_sbp': 140,
            'clin_dbp': 88,
            'clin_hr': 74,
            'clin_bp_meds': "Ні (без ліків)",
            'clin_ecg': 0,
            'clin_cp': 0,
            'clin_units_lip': "ммоль/л (Україна / ЄС)",
            'clin_tc': 5.2,
            'clin_ldl': 3.2,
            'clin_hdl': 1.25,
            'clin_tg': 1.6,
            'clin_tc_mg': 201.0,
            'clin_ldl_mg': 124.0,
            'clin_hdl_mg': 48.0,
            'clin_tg_mg': 142.0,
            'clin_glu': 5.4,
            'clin_hba': 5.6,
            'clin_egfr': 88.0,
            'clin_smk': "Не палю",
            'clin_cigs': 15,
            'clin_alco': "Помірно або не вживаю",
            'clin_act': "Так (≥150 хв/тиждень)",
            'clin_fam': "Ні",
            'use_nszu_program': True,
            'use_dms_insurance': False,
            'dms_coverage_pct': 80
        }
    store = st.session_state['user_store']

    # Відновлюємо віджетні ключі з user_store, якщо вони були скинуті Streamlit при перемиканні сторінок
    for k, v in store.items():
        w_k = f"w_{k}"
        if w_k not in st.session_state:
            st.session_state[w_k] = v

    # ── 2. НАВІГАЦІЙНИЙ РЯДОК ──
    col_nav1, col_nav2 = st.columns([1, 1])
    with col_nav1:
        if st.button("← Повернутися на головну", key="calc_back_home"):
            st.switch_page("pages/home.py")
    with col_nav2:
        render_html("""
        <div style="text-align:right; font-size:0.83rem; color:#64748B; font-weight:600; padding-top:0.4rem;">
            Крок 1 з 2: <span style="color:#2563EB; font-weight:700;">Введення показників</span> ➔ Крок 2: Результати
        </div>
        """)

    st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)

    # ── 3. БЛОК ПРОТОКОЛУ ТА АУДИТОРІЇ (Скринінг прихований — активний клінічний аналіз) ──
    conf_c1, conf_c2 = st.columns(2, gap="medium")
    with conf_c1:
        st.markdown("<div style='font-size:0.75rem; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:#475569; margin-bottom:0.35rem;'>1. Протокол діагностики:</div>", unsafe_allow_html=True)
        mode_selection = "🩺 Клініка (23 маркери)"
        store['mode_selection'] = mode_selection
        st.session_state['is_clinical_mode'] = True
        st.query_params['mode'] = 'clinical'
        render_html("""
        <div style="display:flex; align-items:center; justify-content:space-between; gap:0.5rem; background:#EFF6FF; border:1px solid #BFDBFE; border-radius:10px; padding:0.48rem 0.85rem;">
            <span style="font-size:0.86rem; font-weight:700; color:#1E40AF;">🩺 Клініка (23 біомаркери)</span>
            <span style="font-size:0.7rem; font-weight:700; color:#1D4ED8; background:#DBEAFE; padding:0.16rem 0.5rem; border-radius:999px;">CDSS Expert</span>
        </div>
        """)

    with conf_c2:
        st.markdown("<div style='font-size:0.75rem; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:#475569; margin-bottom:0.35rem;'>2. Аудиторія подання висновку:</div>", unsafe_allow_html=True)
        persp_opts = ["👤 Для пацієнта", "🩺 Для лікаря"]
        persp_idx = persp_opts.index(store['persp_selection']) if store['persp_selection'] in persp_opts else 0
        if "w_persp_selection" not in st.session_state:
            st.session_state["w_persp_selection"] = store['persp_selection']
        persp_selection = st.radio(
            "Аудиторія подання:",
            options=persp_opts,
            index=persp_idx,
            horizontal=True,
            key="w_persp_selection",
            label_visibility="collapsed",
            help="Для пацієнта: доступна мова, практичні звички, «Доступні ліки». Для лікаря: ESC 2024, МКХ-10, цільові рівні ЛПНЩ та АТ."
        )
        store['persp_selection'] = persp_selection
        st.session_state['is_doctor_view'] = ("Для лікаря" in persp_selection)
        st.query_params['persp'] = 'doctor' if "Для лікаря" in persp_selection else 'patient'

    is_clinical_mode = True
    is_doctor_view = "Для лікаря" in persp_selection

    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)

    # Активний режим — банер
    if is_clinical_mode:
        render_html("""
        <div class="mode-banner-clinical">
            <div>
                <b style="color:#1D4ED8; font-size:0.92rem;">🩺 Поглиблений клінічний режим (CDSS Expert)</b><br>
                <span style="font-size:0.8rem; color:#475569;">
                    23 лабораторно-інструментальні біомаркери: розширена ліпідограма, глікемічний профіль, ШКФ (eGFR), тонометрія та ЕКГ.
                </span>
            </div>
            <div style="font-size:0.75rem; font-weight:700; color:#1E40AF; background:#DBEAFE; padding:0.25rem 0.65rem; border-radius:6px; border:1px solid #BFDBFE;">
                ESC / AHA Protocols
            </div>
        </div>
        """)
    else:
        render_html("""
        <div class="mode-banner-screening">
            <div>
                <b style="color:#059669; font-size:0.92rem;">🟢 Експрес-скринінговий режим (Для пацієнта)</b><br>
                <span style="font-size:0.8rem; color:#475569;">
                    12 ключових факторів: швидка самооцінка ризику інфаркту та інсульту на основі способу життя, симптомів та базових вимірювань.
                </span>
            </div>
            <div style="font-size:0.75rem; font-weight:700; color:#065F46; background:#D1FAE5; padding:0.25rem 0.65rem; border-radius:6px; border:1px solid #A7F3D0;">
                Первинна оцінка
            </div>
        </div>
        """)

    # ── 4. ФОРМА ВВЕДЕННЯ ПАРАМЕТРІВ (ПЕРСИСТЕНТНИЙ СТАН) ──
    if not is_clinical_mode:
        # ==========================================
        # РЕЖИМ 1: СКРИНІНГ (12 ФАКТОРІВ)
        # ==========================================
        scr_tab1, scr_tab2, scr_tab3 = st.tabs([
            "👤 Демографія та тіло",
            "🩺 Базове здоров'я",
            "🏃 Спосіб життя та симптоми"
        ])

        with scr_tab1:
            c_s_sex, c_s_age = st.columns(2, gap="large")
            with c_s_sex:
                sex_opts = ["Жінка", "Чоловік"]
                sex_idx = sex_opts.index(store['scr_sex']) if store['scr_sex'] in sex_opts else 0
                sex_choice = st.radio("Біологічна стать", options=sex_opts, index=sex_idx, horizontal=True, key="w_scr_sex")
                store['scr_sex'] = sex_choice
                sex = 1 if sex_choice == "Чоловік" else 0

            with c_s_age:
                scr_age = st.number_input("Вік (років)", min_value=18, max_value=95, value=int(store['scr_age']), step=1, key="w_scr_age")
                store['scr_age'] = scr_age

            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
            c_h, c_w = st.columns(2, gap="large")
            with c_h:
                height = st.number_input("Зріст (см)", min_value=120, max_value=220, value=int(store['scr_h']), step=1, key="w_scr_h")
                store['scr_h'] = height
            with c_w:
                weight = st.number_input("Вага (кг)", min_value=35.0, max_value=220.0, value=float(store['scr_w']), step=0.5, key="w_scr_w")
                store['scr_w'] = weight

            bmi = round(weight / ((height / 100) ** 2), 1)
            if bmi < 18.5:
                bmi_status = ("Дефіцит маси", "#0284C7", "#E0F2FE")
            elif bmi < 25.0:
                bmi_status = ("Норма (ВООЗ)", "#059669", "#ECFDF5")
            elif bmi < 30.0:
                bmi_status = ("Надлишкова маса", "#D97706", "#FFFBEB")
            else:
                bmi_status = ("Ожиріння", "#DC2626", "#FEF2F2")

            render_html(f"""
            <div class="status-pill-bar" style="background:{bmi_status[2]}; border-color:{bmi_status[1]}55; color:{bmi_status[1]};">
                <span><b>Індекс маси тіла (ІМТ):</b> {bmi} кг/м²</span>
                <span>{bmi_status[0]}</span>
            </div>
            """)

        with scr_tab2:
            col_b1, col_b2 = st.columns(2, gap="large")
            with col_b1:
                hbp_opts = ["Ні", "Так"]
                hbp_idx = hbp_opts.index(store['scr_hbp']) if store['scr_hbp'] in hbp_opts else 0
                if "w_scr_hbp" not in st.session_state:
                    st.session_state["w_scr_hbp"] = store['scr_hbp']
                high_bp_choice = st.radio(
                    "🩺 Підвищений АТ (≥140/90 мм рт. ст.):",
                    options=hbp_opts,
                    index=hbp_idx,
                    horizontal=True,
                    key="w_scr_hbp",
                    help="Артеріальна гіпертензія створює хронічне перевантаження судин."
                )
                store['scr_hbp'] = high_bp_choice
                high_bp = 1 if high_bp_choice == "Так" else 0

                st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)

                hchol_opts = ["Ні", "Так"]
                hchol_idx = hchol_opts.index(store['scr_hchol']) if store['scr_hchol'] in hchol_opts else 0
                if "w_scr_hchol" not in st.session_state:
                    st.session_state["w_scr_hchol"] = store['scr_hchol']
                high_chol_choice = st.radio(
                    "🧪 Підвищений холестерин (>5.2 ммоль/л):",
                    options=hchol_opts,
                    index=hchol_idx,
                    horizontal=True,
                    key="w_scr_hchol",
                    help="Гіперхолестеринемія є провідною причиною атеросклеротичних бляшок."
                )
                store['scr_hchol'] = high_chol_choice
                high_chol = 1 if high_chol_choice == "Так" else 0

            with col_b2:
                diab_opts = ["Ні (норма)", "Так (діабет/предіабет)"]
                cur_diab = store.get('scr_diab', "Ні")
                diab_idx = 0 if "Ні" in cur_diab else 1
                if "w_scr_diab" not in st.session_state:
                    st.session_state["w_scr_diab"] = diab_opts[diab_idx]
                diabetes_choice = st.radio(
                    "🩸 Цукровий діабет або підвищений цукор:",
                    options=diab_opts,
                    index=diab_idx,
                    horizontal=True,
                    key="w_scr_diab",
                    help="Гіперглікемія викликає ангіопатію та прискорює судинні зміни."
                )
                store['scr_diab'] = diabetes_choice
                diabetes = 1 if "Так" in diabetes_choice else 0

        with scr_tab3:
            col_l1, col_l2 = st.columns(2, gap="large")
            with col_l1:
                smk_opts = ["Не палю", "Палю регулярно"]
                smk_idx = smk_opts.index(store['scr_smk']) if store['scr_smk'] in smk_opts else 0
                if "w_scr_smk" not in st.session_state:
                    st.session_state["w_scr_smk"] = store['scr_smk']
                smoker_choice = st.radio(
                    "🚬 Статус тютюнопаління:",
                    options=smk_opts,
                    index=smk_idx,
                    horizontal=True,
                    key="w_scr_smk"
                )
                store['scr_smk'] = smoker_choice
                smoker = 1 if "регулярно" in smoker_choice else 0

                st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)

                alco_opts = ["Помірно або не вживаю", "Надмірно / регулярно"]
                alco_idx = alco_opts.index(store['scr_alco']) if store['scr_alco'] in alco_opts else 0
                if "w_scr_alco" not in st.session_state:
                    st.session_state["w_scr_alco"] = store['scr_alco']
                hvy_alcohol_choice = st.radio(
                    "🍷 Вживання алкоголю:",
                    options=alco_opts,
                    index=alco_idx,
                    horizontal=True,
                    key="w_scr_alco"
                )
                store['scr_alco'] = hvy_alcohol_choice
                hvy_alcohol = 1 if "Надмірно" in hvy_alcohol_choice else 0

            with col_l2:
                act_opts = ["Так (≥150 хв/тиждень)", "Ні (сидячий спосіб)"]
                cur_act = store.get('scr_act', "Так")
                act_idx = 0 if "Так" in cur_act else 1
                if "w_scr_act" not in st.session_state:
                    st.session_state["w_scr_act"] = act_opts[act_idx]
                phys_choice = st.radio(
                    "🏃 Регулярна рухова активність:",
                    options=act_opts,
                    index=act_idx,
                    horizontal=True,
                    key="w_scr_act"
                )
                store['scr_act'] = phys_choice
                phys_activity = 1 if "Так" in phys_choice else 0

                st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)

                fam_opts = ["Ні (або невідомо)", "Так"]
                fam_idx = fam_opts.index(store['scr_fam']) if store['scr_fam'] in fam_opts else 0
                if "w_scr_fam" not in st.session_state:
                    st.session_state["w_scr_fam"] = store['scr_fam']
                fam_choice = st.radio(
                    "🧬 Сімейний анамнез ранніх ССЗ (<55–65 р.):",
                    options=fam_opts,
                    index=fam_idx,
                    horizontal=True,
                    key="w_scr_fam"
                )
                store['scr_fam'] = fam_choice
                fam_history = 1 if "Так" in fam_choice else 0

        input_data = pd.DataFrame([{
            'age_years': float(scr_age),
            'gender_male': float(sex),
            'height': float(height),
            'weight': float(weight),
            'BMI': float(bmi),
            'HighBP': float(high_bp),
            'HighChol': float(high_chol),
            'Diabetes': float(diabetes),
            'Smoker': float(smoker),
            'Alcohol': float(hvy_alcohol),
            'PhysActivity': float(phys_activity),
            'FamilyHistory': float(fam_history)
        }])

        patient_summary = {
            'is_clinical': False,
            'sex_str': sex_choice,
            'age_str': f"{scr_age} років",
            'height': height,
            'weight': weight,
            'bmi': bmi,
            'bmi_status': bmi_status[0],
            'HighBP': high_bp,
            'HighChol': high_chol,
            'diabetes_str': "Діабет / предіабет" if diabetes else "Норма",
            'Stroke': 0,
            'Smoker': smoker,
            'PhysActivity': phys_activity,
            'Fruits': 1,
            'Veggies': 1,
            'HvyAlcoholConsump': hvy_alcohol,
            'GenHlth_str': 'Задовільне',
            'FamilyHistory': fam_history
        }

    else:
        # ==========================================
        # РЕЖИМ 2: КЛІНІЧНИЙ CDSS (23 БІОМАРКЕРИ)
        # ==========================================
        clin_tab1, clin_tab2, clin_tab3, clin_tab4 = st.tabs([
            "👤 Гемодинаміка та скарги",
            "🧪 Розширена ліпідограма",
            "🩸 Глікемія та нирки",
            "🏃 Спосіб життя та анамнез"
        ])

        with clin_tab1:
            c_sex, c_age = st.columns(2, gap="large")
            with c_sex:
                c_sex_opts = ["Жінка", "Чоловік"]
                c_sex_idx = c_sex_opts.index(store['clin_sex']) if store['clin_sex'] in c_sex_opts else 1
                c_sex_choice = st.radio(
                    "Біологічна стать",
                    c_sex_opts,
                    index=c_sex_idx,
                    horizontal=True,
                    key="w_clin_sex",
                    help="Біологічна стать впливає на вікову динаміку ризику: у чоловіків серцево-судинні події зазвичай виникають раніше, у жінок ризик суттєво зростає після менопаузи."
                )
                store['clin_sex'] = c_sex_choice
                clin_gender_male = 1 if c_sex_choice == "Чоловік" else 0

            with c_age:
                clin_age = st.number_input(
                    "Точний вік (років)",
                    min_value=18,
                    max_value=95,
                    value=int(store['clin_age']),
                    step=1,
                    key="w_clin_age",
                    help="Повний вік пацієнта (18–95 років). Вік є одним із провідних базових предикторів судинного старіння."
                )
                store['clin_age'] = clin_age

            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
            c_h, c_w = st.columns(2, gap="large")
            with c_h:
                clin_height = st.number_input(
                    "Зріст (см)",
                    min_value=135,
                    max_value=220,
                    value=int(store['clin_h']),
                    step=1,
                    key="w_clin_h",
                    help="Використовується разом із масою тіла для точного розрахунку індексу маси тіла (ІМТ)."
                )
                store['clin_h'] = clin_height
            with c_w:
                clin_weight = st.number_input(
                    "Маса тіла (кг)",
                    min_value=35.0,
                    max_value=220.0,
                    value=float(store['clin_w']),
                    step=0.5,
                    key="w_clin_w",
                    help="Поточна вага пацієнта. Оцінюється за U-кривою ІМТ: як ожиріння (ІМТ ≥30), так і дефіцит маси (<18.5 кг/м²) підвищують ризик ускладнень."
                )
                store['clin_w'] = clin_weight

            clin_bmi = round(clin_weight / ((clin_height / 100) ** 2), 1)
            if clin_bmi < 18.5:
                bmi_status = ("Дефіцит маси", "#0284C7", "#E0F2FE")
            elif clin_bmi < 25.0:
                bmi_status = ("Норма (ВООЗ)", "#059669", "#ECFDF5")
            elif clin_bmi < 30.0:
                bmi_status = ("Надлишкова маса", "#D97706", "#FFFBEB")
            else:
                bmi_status = ("Ожиріння", "#DC2626", "#FEF2F2")

            render_html(f"""
            <div class="status-pill-bar" style="background:{bmi_status[2]}; border-color:{bmi_status[1]}55; color:{bmi_status[1]};">
                <span><b>ІМТ:</b> {clin_bmi} кг/м²</span>
                <span>{bmi_status[0]}</span>
            </div>
            """)

            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
            c_sbp, c_dbp, c_hr = st.columns(3, gap="medium")
            with c_sbp:
                clin_ap_hi = st.number_input(
                    "САТ (мм рт. ст.)",
                    min_value=80,
                    max_value=230,
                    value=int(store['clin_sbp']),
                    step=1,
                    key="w_clin_sbp",
                    help="Систолічний артеріальний тиск («верхній»). Норма за ESC: 110–129 мм рт. ст. (оптимально ~120); ≥140 — гіпертензія, <100 — гіпотензія."
                )
                store['clin_sbp'] = clin_ap_hi
            with c_dbp:
                max_dbp_allowed = min(140, int(clin_ap_hi - 15))
                clin_ap_lo = st.number_input(
                    "ДАТ (мм рт. ст.)",
                    min_value=45,
                    max_value=max_dbp_allowed,
                    value=min(int(store['clin_dbp']), max_dbp_allowed),
                    step=1,
                    key="w_clin_dbp",
                    help="Діастолічний артеріальний тиск («нижній»). Норма: 70–84 мм рт. ст. (оптимально 70–79); ≥90 — гіпертензія, <60 — знижує коронарну перфузію серця (J-крива)."
                )
                store['clin_dbp'] = clin_ap_lo
            with c_hr:
                clin_heart_rate = st.number_input(
                    "ЧСС (пульс, уд/хв)",
                    min_value=45,
                    max_value=135,
                    value=int(store['clin_hr']),
                    step=1,
                    key="w_clin_hr",
                    help="Частота серцевих скорочень у стані спокою. Норма дорослої людини: 60–80 уд/хв (оптимум 60–70); <55 — брадикардія, >95 — тахікардія."
                )
                store['clin_hr'] = clin_heart_rate

            clin_pulse_pressure = clin_ap_hi - clin_ap_lo
            if clin_ap_hi < 100 or clin_ap_lo < 60:
                bp_cat = ("Гіпотензія (знижений АТ — ризик гіпоперфузії)", "#DC2626")
            elif clin_ap_hi < 105 or clin_ap_lo < 65:
                bp_cat = ("Прикордонно низький АТ", "#D97706")
            elif clin_ap_hi < 120 and clin_ap_lo < 80:
                bp_cat = ("Оптимальний АТ", "#059669")
            elif clin_ap_hi < 130 and clin_ap_lo < 85:
                bp_cat = ("Нормальний АТ", "#059669")
            elif clin_ap_hi < 140 and clin_ap_lo < 90:
                bp_cat = ("Високий нормальний АТ", "#D97706")
            else:
                bp_cat = ("Артеріальна гіпертензія", "#DC2626")

            hr_note = ""
            if clin_heart_rate < 55:
                hr_note = " · <span style='color:#DC2626; font-weight:700;'>⚠️ Брадикардія (&lt;55 уд/хв)</span>"
            elif clin_heart_rate < 60:
                hr_note = " · <span style='color:#D97706; font-weight:700;'>Брадикардія (&lt;60 уд/хв)</span>"
            elif clin_heart_rate > 95:
                hr_note = " · <span style='color:#DC2626; font-weight:700;'>⚠️ Тахікардія (&gt;95 уд/хв)</span>"

            st.caption(f"ПТ: **{clin_pulse_pressure} мм рт. ст.** · Категорія: <span style='color:{bp_cat[1]}; font-weight:700;'>{bp_cat[0]}</span>{hr_note}", unsafe_allow_html=True)

            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
            c_meds, c_ecg = st.columns(2, gap="large")
            with c_meds:
                bp_meds_opts = ["Ні (без ліків)", "Так (приймає ліки від тиску)"]
                bp_meds_idx = bp_meds_opts.index(store['clin_bp_meds']) if store['clin_bp_meds'] in bp_meds_opts else 0
                bp_meds_choice = st.radio(
                    "Антигіпертензивна терапія",
                    bp_meds_opts,
                    index=bp_meds_idx,
                    key="w_clin_bp_meds",
                    help="Вкажіть, чи приймає пацієнт зараз препарати для зниження артеріального тиску. Медикаментозно стримувана гіпертензія сигналізує про вищий базовий судинний ризик."
                )
                store['clin_bp_meds'] = bp_meds_choice
                clin_bp_meds = 1 if "Так" in bp_meds_choice else 0
            with c_ecg:
                ecg_labels = {
                    0: "0: Норма (без ішемії)",
                    1: "1: ST-T зміни (неспецифічні)",
                    2: "2: Гіпертрофія ЛШ (ГЛШ)"
                }
                clin_ecg = st.selectbox(
                    "ЕКГ спокою",
                    options=[0, 1, 2],
                    index=int(store['clin_ecg']),
                    format_func=lambda x: ecg_labels[x],
                    key="w_clin_ecg",
                    help="Висновок електрокардіограми у спокої: 0 — синусовий ритм без ішемії; 1 — неспецифічні зміни сегмента ST чи зубця T; 2 — ознаки гіпертрофії міокарда лівого шлуночка (ГЛШ)."
                )
                store['clin_ecg'] = clin_ecg

            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
            cp_labels = {
                0: "0: Без болю в грудях (безсимптомний)",
                1: "1: Неангінальний біль (торакалгія)",
                2: "2: Атипова стенокардія",
                3: "3: Типова стенокардія напруги"
            }
            clin_chest_pain = st.selectbox(
                "Стенокардія / Біль за грудиною",
                options=[0, 1, 2, 3],
                index=int(store['clin_cp']),
                format_func=lambda x: cp_labels[x],
                key="w_clin_cp",
                help="Клінічна характеристика болю в грудній клітці: 0 — відсутній; 1 — позасерцевий (м’язовий/реберний); 2 — атиповий дискомфорт; 3 — типова стенокардія (стискаючий загрудинний біль при навантаженні, що минає в спокої або від нітрогліцерину)."
            )
            store['clin_cp'] = clin_chest_pain

        with clin_tab2:
            units_opts = ["ммоль/л (Україна / ЄС)", "мг/дл (US протокол)"]
            units_idx = units_opts.index(store['clin_units_lip']) if store['clin_units_lip'] in units_opts else 0
            c_unit_choice = st.radio(
                "Одиниці вимірювання ліпідів:",
                units_opts,
                index=units_idx,
                horizontal=True,
                key="w_clin_units_lip",
                help="Оберіть одиниці з вашого бланку біохімічного аналізу крові: в Україні та ЄС застосовується ммоль/л, у США — мг/дл (система автоматично перерахує показники)."
            )
            store['clin_units_lip'] = c_unit_choice
            use_mgdl = "мг/дл" in c_unit_choice

            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
            c_tc, c_ldl = st.columns(2, gap="large")
            with c_tc:
                if not use_mgdl:
                    tot_chol = st.number_input(
                        "Загальний холестерин (ммоль/л)",
                        min_value=2.5,
                        max_value=14.0,
                        value=float(store['clin_tc']),
                        step=0.1,
                        key="w_clin_tc",
                        help="Сумарний рівень усіх фракцій холестерину крові. Оптимальний діапазон: 3.6–5.0 ммоль/л. Значення >5.2 прискорюють атеросклероз, а <3.4 можуть вказувати на виснаження."
                    )
                    store['clin_tc'] = tot_chol
                else:
                    tot_chol_mg = st.number_input(
                        "Загальний холестерин (мг/дл)",
                        min_value=90.0,
                        max_value=550.0,
                        value=float(store['clin_tc_mg']),
                        step=1.0,
                        key="w_clin_tc_mg",
                        help="Сумарний рівень холестерину у мг/дл. Оптимум: 140–193 мг/дл (відповідає 3.6–5.0 ммоль/л)."
                    )
                    store['clin_tc_mg'] = tot_chol_mg
                    tot_chol = round(tot_chol_mg / 38.67, 2)
            with c_ldl:
                if not use_mgdl:
                    ldl_chol = st.number_input(
                        "ЛПНЩ / LDL ('поганий', ммоль/л)",
                        min_value=1.0,
                        max_value=9.0,
                        value=float(store['clin_ldl']),
                        step=0.1,
                        key="w_clin_ldl",
                        help="Ліпопротеїди низької щільності — головний драйвер росту атеросклеротичних бляшок у судинах. Ціль за ESC: <2.6 ммоль/л (при високому ризику — <1.8 або <1.4 ммоль/л)."
                    )
                    store['clin_ldl'] = ldl_chol
                else:
                    ldl_mg = st.number_input(
                        "ЛПНЩ / LDL (мг/дл)",
                        min_value=40.0,
                        max_value=350.0,
                        value=float(store['clin_ldl_mg']),
                        step=1.0,
                        key="w_clin_ldl_mg",
                        help="«Поганий» холестерин у мг/дл. Цільовий поріг за ESC: <100 мг/дл (при високому ризику — <70 мг/дл)."
                    )
                    store['clin_ldl_mg'] = ldl_mg
                    ldl_chol = round(ldl_mg / 38.67, 2)

            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
            c_hdl, c_tg = st.columns(2, gap="large")
            with c_hdl:
                if not use_mgdl:
                    hdl_chol = st.number_input(
                        "ЛПВЩ / HDL ('хороший', ммоль/л)",
                        min_value=0.5,
                        max_value=3.5,
                        value=float(store['clin_hdl']),
                        step=0.05,
                        key="w_clin_hdl",
                        help="Ліпопротеїди високої щільності очищають стінки артерій від надлишку холестерину. Норма: >1.0 (чол.) / >1.2 (жін.) ммоль/л; оптимум 1.4–2.1 ммоль/л."
                    )
                    store['clin_hdl'] = hdl_chol
                else:
                    hdl_mg = st.number_input(
                        "ЛПВЩ / HDL (мг/дл)",
                        min_value=20.0,
                        max_value=135.0,
                        value=float(store['clin_hdl_mg']),
                        step=1.0,
                        key="w_clin_hdl_mg",
                        help="«Хороший» холестерин у мг/дл. Захисний рівень: >40 мг/дл (чол.) / >46 мг/дл (жін.), оптимум 55–80 мг/дл."
                    )
                    store['clin_hdl_mg'] = hdl_mg
                    hdl_chol = round(hdl_mg / 38.67, 2)
            with c_tg:
                if not use_mgdl:
                    triglycerides = st.number_input(
                        "Тригліцериди (ммоль/л)",
                        min_value=0.4,
                        max_value=10.0,
                        value=float(store['clin_tg']),
                        step=0.1,
                        key="w_clin_tg",
                        help="Нейтральні жири плазми крові (показник ліпідно-вуглеводного обміну). Норма натще: 0.7–1.7 ммоль/л; >1.7 підвищує ризик атеросклерозу та метаболічного синдрому."
                    )
                    store['clin_tg'] = triglycerides
                else:
                    tg_mg = st.number_input(
                        "Тригліцериди (мг/дл)",
                        min_value=35.0,
                        max_value=850.0,
                        value=float(store['clin_tg_mg']),
                        step=1.0,
                        key="w_clin_tg_mg",
                        help="Нейтральні жири крові у мг/дл. Норма натще: <150 мг/дл."
                    )
                    store['clin_tg_mg'] = tg_mg
                    triglycerides = round(tg_mg / 88.57, 2)

            ka = round((tot_chol - hdl_chol) / hdl_chol, 2)
            ka_status = ("Норма (<3.0)", "#059669") if ka < 3.0 else (("Помірний ризик (3.0–4.0)", "#D97706") if ka <= 4.0 else ("Високий ризик (>4.0)", "#DC2626"))
            render_html(f"""
            <div class="status-pill-bar" style="background:#FFFFFF; border-color:#CBD5E1; color:#334155;">
                <span><b>Коефіцієнт атерогенності:</b> {ka}</span>
                <span style="color:{ka_status[1]}; font-weight:700;">{ka_status[0]}</span>
            </div>
            """)

        with clin_tab3:
            c_glu, c_hba = st.columns(2, gap="large")
            with c_glu:
                glucose_fasting = st.number_input(
                    "Глюкоза натще (ммоль/л)",
                    min_value=2.8,
                    max_value=20.0,
                    value=float(store['clin_glu']),
                    step=0.1,
                    key="w_clin_glu",
                    help="Рівень цукру крові натще. Фізіологічна норма: 4.0–5.5 ммоль/л; 5.6–6.9 — переддіабет; ≥7.0 — діабет; <3.9 — гіпоглікемія (ризик аритмій)."
                )
                store['clin_glu'] = glucose_fasting
                if glucose_fasting < 3.9:
                    st.caption("<span style='color:#DC2626; font-weight:700;'>⚠️ Гіпоглікемія (&lt;3.9 ммоль/л) — підвищений ризик аритмій!</span>", unsafe_allow_html=True)
            with c_hba:
                hba1c = st.number_input(
                    "Глікований гемоглобін HbA1c (%)",
                    min_value=4.0,
                    max_value=14.0,
                    value=float(store['clin_hba']),
                    step=0.1,
                    key="w_clin_hba",
                    help="Відображає середній рівень глюкози крові за останні 2–3 місяці. Фізіологічна норма: 4.8–5.6%; 5.7–6.4% — переддіабет; ≥6.5% — критерій цукрового діабету."
                )
                store['clin_hba'] = hba1c
                if hba1c < 4.7:
                    st.caption("<span style='color:#D97706; font-weight:700;'>⚠️ Занижений HbA1c (&lt;4.7%) — ризик прихованих гіпоглікемій.</span>", unsafe_allow_html=True)

            st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)
            clin_egfr = st.number_input(
                "ШКФ / eGFR (CKD-EPI, мл/хв/1.73м²)",
                min_value=15.0,
                max_value=130.0,
                value=float(store['clin_egfr']),
                step=1.0,
                key="w_clin_egfr",
                help="Швидкість клубочкової фільтрації — ключовий маркер очисної функції нирок (за креатиніном, віком і статтю). Норма: ≥90 мл/хв; зниження <60 вказує на хронічну хворобу нирок і підсилює кардіоренальний ризик."
            )
            store['clin_egfr'] = clin_egfr
            if clin_egfr >= 90:
                egfr_desc = ("G1: Нормальна функція нирок", "#059669")
            elif clin_egfr >= 60:
                egfr_desc = ("G2: Легке зниження ШКФ", "#D97706")
            elif clin_egfr >= 30:
                egfr_desc = ("G3: Помірне/тяжке зниження (Високий ризик ССЗ)", "#DC2626")
            else:
                egfr_desc = ("G4-G5: Тяжка ниркова недостатність", "#DC2626")

            render_html(f"""
            <div class="status-pill-bar" style="background:#FFFFFF; border-color:#CBD5E1; color:#334155;">
                <span><b>Статус нирок:</b> {clin_egfr} мл/хв</span>
                <span style="color:{egfr_desc[1]}; font-weight:700;">{egfr_desc[0]}</span>
            </div>
            """)

        with clin_tab4:
            col_c_l1, col_c_l2 = st.columns(2, gap="large")
            with col_c_l1:
                c_smk_opts = ["Не палю", "Палю регулярно"]
                c_smk_idx = c_smk_opts.index(store['clin_smk']) if store['clin_smk'] in c_smk_opts else 0
                if "w_clin_smk" not in st.session_state:
                    st.session_state["w_clin_smk"] = store['clin_smk']
                c_smk_choice = st.radio(
                    "🚬 Статус куріння:",
                    c_smk_opts,
                    index=c_smk_idx,
                    horizontal=True,
                    key="w_clin_smk",
                    help="Тютюнопаління та вейпінг спричиняють спазм судин, пошкодження ендотелію та підвищують ризик гострого коронарного тромбозу."
                )
                store['clin_smk'] = c_smk_choice
                clin_smoke = 1 if "регулярно" in c_smk_choice else 0
                if clin_smoke:
                    cigs_per_day = st.slider(
                        "Кількість сигарет на добу",
                        min_value=1,
                        max_value=60,
                        value=int(store['clin_cigs']),
                        step=1,
                        key="w_clin_cigs",
                        help="Середня кількість викурених сигарет за день (модель враховує дозозалежну токсичність нікотину)."
                    )
                    store['clin_cigs'] = cigs_per_day
                else:
                    cigs_per_day = 0

                st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)

                c_alco_opts = ["Помірно або не вживаю", "Надмірно (>14 порцій/тижд)"]
                cur_alco = store.get('clin_alco', "Помірно або не вживаю")
                c_alco_idx = 0 if "Помірно" in cur_alco else 1
                if "w_clin_alco" not in st.session_state:
                    st.session_state["w_clin_alco"] = c_alco_opts[c_alco_idx]
                c_alco_choice = st.radio(
                    "🍷 Вживання алкоголю:",
                    c_alco_opts,
                    index=c_alco_idx,
                    horizontal=True,
                    key="w_clin_alco",
                    help="Регулярне зловживання (>14 стандартних доз на тиждень) провокує підйом АТ, гіпертригліцеридемію, фібриляцію передсердь та кардіоміопатію."
                )
                store['clin_alco'] = c_alco_choice
                clin_alco = 1 if "Надмірно" in c_alco_choice else 0

            with col_c_l2:
                c_act_opts = ["Так (≥150 хв/тиждень)", "Ні (сидячий спосіб)"]
                cur_act = store.get('clin_act', "Так")
                c_act_idx = 0 if "Так" in cur_act else 1
                if "w_clin_act" not in st.session_state:
                    st.session_state["w_clin_act"] = c_act_opts[c_act_idx]
                c_act_choice = st.radio(
                    "🏃 Регулярні аеробні тренування:",
                    c_act_opts,
                    index=c_act_idx,
                    horizontal=True,
                    key="w_clin_act",
                    help="Цільовий стандарт ВООЗ та ESC: мінімум 150 хв помірної аеробної активності на тиждень (швидка ходьба, плавання, велосипед) знижує судинний ризик на 20–30%."
                )
                store['clin_act'] = c_act_choice
                clin_active = 1 if "Так" in c_act_choice else 0

                st.markdown("<div style='height:0.4rem;'></div>", unsafe_allow_html=True)

                c_fam_opts = ["Ні", "Так (інфаркт/інсульт у батьків)"]
                cur_fam = store.get('clin_fam', "Ні")
                c_fam_idx = 0 if "Ні" in cur_fam else 1
                if "w_clin_fam" not in st.session_state:
                    st.session_state["w_clin_fam"] = c_fam_opts[c_fam_idx]
                c_fam_choice = st.radio(
                    "🧬 Сімейний анамнез ранніх ССЗ:",
                    c_fam_opts,
                    index=c_fam_idx,
                    horizontal=True,
                    key="w_clin_fam",
                    help="Обтяжена спадковість: наявність інфаркту міокарда або мозкового інсульту у близьких родичів 1-ї лінії (батьки, брат/сестра) у віці <55 років (чоловіки) або <65 років (жінки)."
                )
                store['clin_fam'] = c_fam_choice
                clin_fam = 1 if "Так" in c_fam_choice else 0

        input_data = pd.DataFrame([{
            'age_years': float(clin_age),
            'gender_male': float(clin_gender_male),
            'height': float(clin_height),
            'weight': float(clin_weight),
            'BMI': float(clin_bmi),
            'ap_hi': float(clin_ap_hi),
            'ap_lo': float(clin_ap_lo),
            'pulse_pressure': float(clin_pulse_pressure),
            'heart_rate': float(clin_heart_rate),
            'bp_meds': float(clin_bp_meds),
            'tot_chol': float(tot_chol),
            'ldl_chol': float(ldl_chol),
            'hdl_chol': float(hdl_chol),
            'triglycerides': float(triglycerides),
            'glucose_fasting': float(glucose_fasting),
            'hba1c': float(hba1c),
            'cigs_per_day': float(cigs_per_day),
            'alcohol_status': float(clin_alco),
            'physical_activity': float(clin_active),
            'resting_ecg': float(clin_ecg),
            'chest_pain_type': float(clin_chest_pain),
            'egfr_renal': float(clin_egfr),
            'family_history': float(clin_fam)
        }])

        patient_summary = {
            'is_clinical': True,
            'sex_str': "Чоловік" if clin_gender_male else "Жінка",
            'age_str': f"{int(clin_age)} років",
            'age_years': int(clin_age),
            'height': clin_height,
            'weight': clin_weight,
            'bmi': clin_bmi,
            'bmi_status': bmi_status[0],
            'sbp': clin_ap_hi,
            'dbp': clin_ap_lo,
            'pulse_pressure': clin_pulse_pressure,
            'heart_rate': clin_heart_rate,
            'bp_meds': clin_bp_meds,
            'bp_cat': bp_cat[0],
            'bp_str': f"{clin_ap_hi}/{clin_ap_lo} мм рт. ст. (ПТ: {clin_pulse_pressure}, ЧСС: {clin_heart_rate})",
            'HighBP': 1 if clin_ap_hi >= 140 or clin_ap_lo >= 90 else 0,
            'HighChol': 1 if tot_chol >= 5.2 or ldl_chol >= 3.0 else 0,
            'tot_chol': tot_chol,
            'ldl_chol': ldl_chol,
            'hdl_chol': hdl_chol,
            'triglycerides': triglycerides,
            'ka': ka,
            'chol_str': f"ЗХ {tot_chol} / ЛПНЩ {ldl_chol} / ЛПВЩ {hdl_chol} / ТГ {triglycerides} ммоль/л (КА {ka})",
            'glucose_fasting': glucose_fasting,
            'hba1c': hba1c,
            'egfr_renal': clin_egfr,
            'diabetes_val': 1 if (glucose_fasting >= 7.0 or hba1c >= 6.5) else 0,
            'gluc_str': f"Глюкоза {glucose_fasting} ммоль/л / HbA1c {hba1c}%",
            'resting_ecg': clin_ecg,
            'resting_ecg_str': ecg_labels[clin_ecg].split(': ')[-1],
            'chest_pain_type': clin_chest_pain,
            'chest_pain_str': cp_labels[clin_chest_pain].split(': ')[-1],
            'Smoker': 1 if cigs_per_day > 0 else 0,
            'cigs_per_day': cigs_per_day,
            'PhysActivity': clin_active,
            'HvyAlcoholConsump': clin_alco,
            'FamilyHistory': clin_fam,
            'GenHlth_str': f"ЕКГ: {ecg_labels[clin_ecg].split(': ')[-1]}, ШКФ: {clin_egfr} мл/хв",
        }

    # ── 5. АВТОМАТИЧНИЙ РОЗРАХУНОК У ФОНІ ──
    st.session_state['input_data'] = input_data
    st.session_state['is_clinical_mode'] = is_clinical_mode
    st.session_state['is_doctor_view'] = is_doctor_view
    st.session_state['patient_summary'] = patient_summary
    st.session_state['calculation_done'] = True
    st.caption("ℹ️ *Розрахунок ризику виконується виключно за біомаркерами (Algorithmic Fairness). Підбір ліків за програмою «Доступні ліки» та опціональним ДМС доступний на сторінці результатів у вкладці «План терапії & Ліки».*")

    # ── 6. ГОЛОВНА CTA-КНОПКА ──
    st.markdown("<div style='height:1.2rem;'></div>", unsafe_allow_html=True)
    btn_c1, btn_c2, btn_c3 = st.columns([1, 1.8, 1])
    with btn_c2:
        if st.button("🫀 Розрахувати кардіоваскулярний ризик", type="primary", use_container_width=True):
            st.switch_page("pages/results.py")


render_calculator_page()
