import plotly.graph_objects as go
from plotly.subplots import make_subplots


def create_radial_gauge(prob, risk_color, risk_label, delta_total):
    """Create a precision semi-circular risk gauge (light theme)."""
    fig = go.Figure(go.Indicator(
        mode='gauge+number',
        value=prob * 100,
        number={
            'suffix': '%',
            'font': {'size': 44, 'family': 'Plus Jakarta Sans', 'color': '#1E293B', 'weight': 800}
        },
        gauge={
            'axis': {
                'range': [0, 100],
                'tickwidth': 1,
                'tickcolor': '#94A3B8',
                'tickvals': [0, 10, 20, 35, 50, 75, 100],
                'ticktext': ['0%', '10%', '20%', '35%', '50%', '75%', '100%'],
                'tickfont': {'size': 10, 'color': '#64748B'}
            },
            'bar': {'color': risk_color, 'thickness': 0.28},
            'bgcolor': '#F1F5F9',
            'borderwidth': 0,
            'steps': [
                {'range': [0, 10], 'color': '#DCFCE7'},
                {'range': [10, 20], 'color': '#FEF3C7'},
                {'range': [20, 35], 'color': '#FFEDD5'},
                {'range': [35, 100], 'color': '#FEE2E2'}
            ]
        }
    ))
    fig.update_layout(
        height=195,
        margin=dict(l=20, r=20, t=10, b=10),
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        font=dict(family='Plus Jakarta Sans, sans-serif')
    )
    return fig


def calculate_radar_scores(input_row, is_clinical):
    """Map patient factors into 6 normalized health dimensions."""
    if not is_clinical:
        bp_score = 40.0 if input_row['HighBP'].iloc[0] == 1 else 95.0
        chol_score = 45.0 if input_row['HighChol'].iloc[0] == 1 else 95.0
        gluc_score = 40.0 if input_row['Diabetes'].iloc[0] == 1 else 95.0
        bmi = float(input_row['BMI'].iloc[0])
        if bmi < 16.5: bmi_score = 45.0
        elif bmi < 18.5: bmi_score = 65.0
        elif bmi < 25.0: bmi_score = 95.0
        elif bmi < 27.5: bmi_score = 75.0
        elif bmi < 30.0: bmi_score = 60.0
        else: bmi_score = 35.0
        act_score = 95.0 if input_row['PhysActivity'].iloc[0] == 1 else 40.0
        life_score = 95.0
        if input_row['Smoker'].iloc[0] == 1: life_score -= 35.0
        if input_row['Alcohol'].iloc[0] == 1: life_score -= 25.0
    else:
        sbp = float(input_row['ap_hi'].iloc[0])
        dbp = float(input_row['ap_lo'].iloc[0])
        if sbp < 95 or dbp < 58: bp_score = 38.0
        elif sbp < 105 or dbp < 65: bp_score = 65.0
        elif sbp < 125 and dbp < 80: bp_score = 98.0
        elif sbp < 130 and dbp < 85: bp_score = 85.0
        elif sbp < 140 and dbp < 90: bp_score = 65.0
        else: bp_score = 35.0

        ldl = float(input_row['ldl_chol'].iloc[0])
        tc = float(input_row['tot_chol'].iloc[0])
        hdl = float(input_row['hdl_chol'].iloc[0])
        if tc < 3.2 or ldl < 0.9: chol_score = 55.0
        elif tc < 3.5 or hdl > 2.5 or hdl < 1.0: chol_score = 65.0
        elif ldl < 1.8: chol_score = 98.0
        elif ldl < 2.6: chol_score = 80.0
        elif ldl < 3.0: chol_score = 60.0
        else: chol_score = 35.0

        glu = float(input_row['glucose_fasting'].iloc[0])
        hba = float(input_row['hba1c'].iloc[0])
        if glu < 3.6 or hba < 4.4: gluc_score = 40.0
        elif glu < 4.0 or hba < 4.8: gluc_score = 68.0
        elif glu < 5.6 and hba < 5.7: gluc_score = 98.0
        elif glu < 6.5 and hba < 6.0: gluc_score = 70.0
        else: gluc_score = 35.0

        bmi = float(input_row['BMI'].iloc[0])
        if bmi < 16.5: bmi_score = 42.0
        elif bmi < 18.5: bmi_score = 65.0
        elif bmi < 25.0: bmi_score = 95.0
        elif bmi < 27.5: bmi_score = 75.0
        elif bmi < 30.0: bmi_score = 60.0
        else: bmi_score = 35.0

        act = float(input_row['physical_activity'].iloc[0])
        act_score = 95.0 if act == 1 else 40.0

        cigs = float(input_row['cigs_per_day'].iloc[0])
        alco = float(input_row['alcohol_status'].iloc[0])
        life_score = 95.0
        if cigs > 0: life_score -= min(40.0, 15.0 + cigs)
        if alco == 1: life_score -= 25.0

    return [max(15.0, min(100.0, s)) for s in [bp_score, chol_score, gluc_score, bmi_score, act_score, life_score]]


def create_radar_chart(scores):
    """Create a 6-axis radar chart comparing patient vs ESC target (light theme)."""
    categories = [
        'Артеріальний тиск',
        'Ліпідний статус',
        'Глікемія',
        'Маса тіла (ІМТ)',
        'Рухова активність',
        'Спосіб життя'
    ]
    fig = go.Figure()

    # Target Safe Zone (100% ideal)
    fig.add_trace(go.Scatterpolar(
        r=[100, 100, 100, 100, 100, 100],
        theta=categories,
        fill='toself',
        name='Цільова норма (ESC)',
        line=dict(color='#10B981', width=1.5, dash='dot'),
        fillcolor='rgba(16, 185, 129, 0.08)'
    ))

    avg_score = sum(scores) / len(scores)
    patient_color = '#059669' if avg_score >= 80 else ('#D97706' if avg_score >= 60 else '#DC2626')
    fill_rgba = 'rgba(5, 150, 105, 0.15)' if avg_score >= 80 else ('rgba(217, 119, 6, 0.15)' if avg_score >= 60 else 'rgba(220, 38, 38, 0.15)')

    fig.add_trace(go.Scatterpolar(
        r=scores,
        theta=categories,
        fill='toself',
        name='Профіль пацієнта',
        line=dict(color=patient_color, width=2.5),
        fillcolor=fill_rgba
    ))

    fig.update_layout(
        polar=dict(
            radialaxis=dict(
                visible=True,
                range=[0, 100],
                tickfont=dict(size=9, color='#94A3B8'),
                gridcolor='#E2E8F0'
            ),
            angularaxis=dict(
                tickfont=dict(size=11, color='#475569', family='Plus Jakarta Sans'),
                linecolor='#CBD5E1',
                gridcolor='#E2E8F0'
            ),
            bgcolor='#FFFFFF'
        ),
        showlegend=True,
        legend=dict(
            orientation='h',
            yanchor='bottom',
            y=-0.22,
            xanchor='center',
            x=0.5,
            font=dict(size=11, color='#64748B')
        ),
        height=320,
        margin=dict(l=45, r=45, t=25, b=35),
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        font=dict(family='Plus Jakarta Sans, sans-serif')
    )
    return fig


def create_whatif_comparison_chart(prob, sim_new_prob):
    """Create dual before/after gauges with delta (light theme)."""
    p_orig = prob * 100
    p_sim = sim_new_prob * 100
    p_diff = p_orig - p_sim
    rel_diff = (p_diff / p_orig * 100) if p_orig > 0 else 0

    sim_clr = "#059669" if sim_new_prob < 0.18 else ("#D97706" if sim_new_prob < 0.35 else "#DC2626")
    orig_clr = "#059669" if prob < 0.18 else ("#D97706" if prob < 0.35 else "#DC2626")

    fig = make_subplots(
        rows=1, cols=2,
        specs=[[{'type': 'indicator'}, {'type': 'indicator'}]],
        column_widths=[0.5, 0.5]
    )

    fig.add_trace(
        go.Indicator(
            mode='gauge+number',
            value=p_orig,
            title={'text': 'Вихідний ризик', 'font': {'size': 13, 'color': '#64748B', 'family': 'Plus Jakarta Sans'}},
            number={'suffix': '%', 'font': {'size': 32, 'color': orig_clr, 'weight': 800}},
            gauge={
                'axis': {'range': [0, 100], 'tickvals': [0, 20, 50, 100], 'tickfont': {'size': 9, 'color': '#94A3B8'}},
                'bar': {'color': orig_clr, 'thickness': 0.3},
                'bgcolor': '#F1F5F9',
                'borderwidth': 0
            }
        ),
        row=1, col=1
    )

    fig.add_trace(
        go.Indicator(
            mode='gauge+number+delta',
            value=p_sim,
            title={'text': 'Модифікований ризик', 'font': {'size': 13, 'color': '#64748B', 'family': 'Plus Jakarta Sans'}},
            delta={
                'reference': p_orig,
                'valueformat': '.1f',
                'suffix': '%',
                'decreasing': {'color': '#059669'},
                'increasing': {'color': '#DC2626'},
                'font': {'size': 13, 'weight': 700}
            },
            number={'suffix': '%', 'font': {'size': 32, 'color': sim_clr, 'weight': 800}},
            gauge={
                'axis': {'range': [0, 100], 'tickvals': [0, 20, 50, 100], 'tickfont': {'size': 9, 'color': '#94A3B8'}},
                'bar': {'color': sim_clr, 'thickness': 0.3},
                'bgcolor': '#F1F5F9',
                'borderwidth': 0
            }
        ),
        row=1, col=2
    )

    fig.update_layout(
        height=185,
        margin=dict(l=15, r=15, t=25, b=10),
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        font=dict(family='Plus Jakarta Sans, sans-serif')
    )
    return fig, p_diff, rel_diff


def format_feature_label_with_value(feat_key: str, ua_name: str, val: float) -> str:
    """Формує зрозумілий підпис параметра з реальним клінічним значенням для графіків і PDF."""
    v = float(val)
    if feat_key == 'age_years':
        return f"Вік ({int(round(v))} р.)"
    if feat_key == 'gender_male':
        return f"Стать ({'Чоловік' if v >= 0.5 else 'Жінка'})"
    if feat_key == 'height':
        return f"Зріст ({int(round(v))} см)"
    if feat_key == 'weight':
        return f"Маса тіла ({v:.1f} кг)"
    if feat_key == 'BMI':
        return f"ІМТ ({v:.1f} кг/м²)"
    if feat_key == 'ap_hi':
        return f"Систолічний тиск ({int(round(v))} мм рт. ст.)"
    if feat_key == 'ap_lo':
        return f"Діастолічний тиск ({int(round(v))} мм рт. ст.)"
    if feat_key == 'pulse_pressure':
        return f"Пульсовий тиск ({int(round(v))} мм рт. ст.)"
    if feat_key == 'heart_rate':
        return f"Пульс у спокої ({int(round(v))} уд/хв)"
    if feat_key == 'bp_meds':
        return f"Гіпотензивні ліки ({'Приймає' if v >= 0.5 else 'Без ліків'})"
    if feat_key == 'tot_chol':
        return f"Заг. холестерин ({v:.2f} ммоль/л)"
    if feat_key == 'ldl_chol':
        return f"ЛПНЩ «поганий» ({v:.2f} ммоль/л)"
    if feat_key == 'hdl_chol':
        return f"ЛПВЩ «хороший» ({v:.2f} ммоль/л)"
    if feat_key == 'triglycerides':
        return f"Тригліцериди ({v:.2f} ммоль/л)"
    if feat_key == 'glucose_fasting':
        return f"Глюкоза натще ({v:.1f} ммоль/л)"
    if feat_key == 'hba1c':
        return f"Глікований HbA1c ({v:.1f}%)"
    if feat_key == 'cigs_per_day':
        return f"Куріння ({f'{int(round(v))} сиг./добу' if v > 0 else 'Не палить'})"
    if feat_key == 'alcohol_status':
        return f"Алкоголь ({'Надмірно' if v >= 0.5 else 'Помірно / ні'})"
    if feat_key in ('physical_activity', 'PhysActivity'):
        return f"Активність ({'≥150 хв/тижд' if v >= 0.5 else 'Гіподинамія'})"
    if feat_key == 'resting_ecg':
        ecg_map = {0: "Норма", 1: "ST-T зміни", 2: "Гіпертрофія ЛШ"}
        return f"ЕКГ спокою ({ecg_map.get(int(round(v)), 'Норма')})"
    if feat_key == 'chest_pain_type':
        cp_map = {0: "Без болю", 1: "Неангінальний біль", 2: "Атипова стенок.", 3: "Стенокардія"}
        return f"Біль за грудиною ({cp_map.get(int(round(v)), 'Без болю')})"
    if feat_key == 'egfr_renal':
        return f"Нирки ШКФ ({int(round(v))} мл/хв)"
    if feat_key in ('family_history', 'FamilyHistory'):
        return f"Сімейний анамнез ({'Є' if v >= 0.5 else 'Немає'})"
    if feat_key == 'HighBP':
        return f"Підвищений АТ ({'Так' if v >= 0.5 else 'Ні'})"
    if feat_key == 'HighChol':
        return f"Холестерин ({'Підвищений' if v >= 0.5 else 'Норма'})"
    if feat_key == 'Diabetes':
        return f"Діабет ({'Так' if v >= 0.5 else 'Ні'})"
    if feat_key == 'Smoker':
        return f"Куріння ({'Так' if v >= 0.5 else 'Ні'})"
    if feat_key == 'Alcohol':
        return f"Алкоголь ({'Надмірно' if v >= 0.5 else 'Ні'})"
    return f"{ua_name} ({v:g})"


def create_shap_bar_chart(factors, translations, max_display=8):
    """Інтерактивний двонаправлений графік впливу клінічних факторів (TreeSHAP) у стилі UI."""
    sorted_factors = sorted(factors, key=lambda x: abs(float(x[1])), reverse=True)[:max_display]
    # Найсильніший фактор зверху
    items = list(reversed(sorted_factors))

    labels = [
        format_feature_label_with_value(f_key, translations.get(f_key, f_key), f_val)
        for f_key, _, f_val in items
    ]
    vals = [float(s_v) for _, s_v, _ in items]
    bar_colors = ['#EF4444' if v > 0 else '#2563EB' for v in vals]
    line_colors = ['#DC2626' if v > 0 else '#1D4ED8' for v in vals]
    val_texts = [f"+{v:.2f}" if v > 0 else f"{v:.2f}" for v in vals]
    hover_dirs = [
        "Підвищує оцінений ризик" if v > 0 else "Знижує оцінений ризик (захисний фактор)"
        for v in vals
    ]

    max_abs = max([abs(v) for v in vals] + [0.15])
    x_pad = max_abs * 0.28

    fig = go.Figure(
        go.Bar(
            x=vals,
            y=labels,
            orientation='h',
            marker=dict(
                color=bar_colors,
                line=dict(color=line_colors, width=1),
                opacity=0.92,
            ),
            text=val_texts,
            textposition='outside',
            textfont=dict(size=11, color='#1E293B', family='JetBrains Mono, Plus Jakarta Sans'),
            cliponaxis=False,
            customdata=hover_dirs,
            hovertemplate="<b>%{y}</b><br>Внесок TreeSHAP: <b>%{text}</b><br>%{customdata}<extra></extra>",
        )
    )

    fig.add_vline(x=0, line_width=1.4, line_color='#64748B')

    fig.update_layout(
        height=345,
        margin=dict(l=12, r=42, t=18, b=34),
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='#FFFFFF',
        font=dict(family='Plus Jakarta Sans, sans-serif', color='#334155'),
        xaxis=dict(
            range=[-(max_abs + x_pad), max_abs + x_pad],
            zeroline=False,
            gridcolor='#F1F5F9',
            tickfont=dict(size=10, color='#64748B'),
            title=dict(
                text='← Знижує ризик (захист)  |  Вплив фактора  |  Підвищує ризик →',
                font=dict(size=10.5, color='#64748B'),
                standoff=8,
            ),
        ),
        yaxis=dict(
            tickfont=dict(size=11.5, color='#1E293B'),
            automargin=True,
        ),
        bargap=0.32,
        showlegend=False,
    )
    return fig
