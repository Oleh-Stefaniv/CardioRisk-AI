"""
Модуль генерації офіційного клінічного PDF-звіту (Clinical Decision Support Report)
для системи CardioRisk AI.
"""

import io
import datetime
import threading
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image,
    KeepTogether, PageBreak, HRFlowable
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from components.charts import format_feature_label_with_value
from components.risk_engine import evaluate_patient_biomarkers

# Глобальний блокувальник для запобігання гонкам (race conditions) у matplotlib
matplotlib_lock = threading.RLock()


def _init_fonts():
    try:
        regular_path = fm.findfont('DejaVu Sans')
        bold_path = fm.findfont('DejaVu Sans:weight=bold')
        italic_path = fm.findfont('DejaVu Sans:style=italic')
        pdfmetrics.registerFont(TTFont('DejaVuSans', regular_path))
        pdfmetrics.registerFont(TTFont('DejaVuSans-Bold', bold_path))
        pdfmetrics.registerFont(TTFont('DejaVuSans-Oblique', italic_path))
        return True
    except Exception as e:
        print(f"Помилка реєстрації шрифтів: {e}")
        return False


_FONTS_INITIALIZED = _init_fonts()


class NumberedCanvas:
    """Канва для нумерації сторінок 'Сторінка X з Y' та колонтитулів."""

    @staticmethod
    def create_canvas_class():
        from reportlab.pdfgen import canvas

        class CustomCanvas(canvas.Canvas):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._saved_page_states = []

            def showPage(self):
                self._saved_page_states.append(dict(self.__dict__))
                self._startPage()

            def save(self):
                num_pages = len(self._saved_page_states)
                for state in self._saved_page_states:
                    self.__dict__.update(state)
                    self.draw_page_decorations(num_pages)
                    super().showPage()
                super().save()

            def draw_page_decorations(self, page_count):
                self.saveState()
                self.setFont("DejaVuSans", 7.5)
                self.setFillColor(colors.HexColor("#64748B"))

                # Верхній колонтитул
                self.drawString(34, 818, "CardioRisk CDSS • Клінічна система підтримки прийняття рішень")
                self.drawRightString(561, 818, "Конфіденційно • Протокол ESC / AHA • МОЗ України")
                self.setStrokeColor(colors.HexColor("#CBD5E1"))
                self.setLineWidth(0.6)
                self.line(34, 811, 561, 811)

                # Нижній колонтитул
                self.line(34, 38, 561, 38)
                self.drawString(34, 26, "Модель: XGBoost + TreeSHAP (клінічна когорта N = 78,899: CardioTrain + Framingham + NHANES).")
                self.drawRightString(561, 26, f"Сторінка {self._pageNumber} з {page_count}")
                self.restoreState()

        return CustomCanvas


def _extract_shap_items(shap_val_display, input_row=None, translations=None, max_display=8):
    """Витягує топ-фактори SHAP із зрозумілими підписами та реальними значеннями."""
    translations = translations or {}
    try:
        vals = list(shap_val_display.values)
        names = list(shap_val_display.feature_names)
        data_vals = list(shap_val_display.data) if getattr(shap_val_display, "data", None) is not None else [0.0] * len(vals)
    except Exception:
        return []

    raw_keys = list(input_row.index) if input_row is not None else names
    items = []
    for i, s_v in enumerate(vals):
        f_key = raw_keys[i] if i < len(raw_keys) else names[i]
        ua_name = translations.get(f_key, names[i] if i < len(names) else str(f_key))
        f_val = float(input_row.get(f_key, data_vals[i])) if input_row is not None else float(data_vals[i])
        label = format_feature_label_with_value(str(f_key), str(ua_name), f_val)
        items.append((label, float(s_v)))

    items.sort(key=lambda x: abs(x[1]), reverse=True)
    return items[:max_display]


def generate_shap_chart_bytes(shap_val_display, input_row=None, translations=None):
    """Будує чистий двонаправлений графік впливу факторів (TreeSHAP) у PNG."""
    items = _extract_shap_items(shap_val_display, input_row=input_row, translations=translations, max_display=8)
    if not items:
        return None

    # Найсильніший фактор — зверху
    plot_items = list(reversed(items))
    labels = [x[0] for x in plot_items]
    vals = [x[1] for x in plot_items]
    colors_bar = ["#EF4444" if v > 0 else "#2563EB" for v in vals]

    with matplotlib_lock:
        plt.close('all')
        plt.rcParams['font.sans-serif'] = 'DejaVu Sans'
        plt.rcParams['font.family'] = 'sans-serif'
        plt.rcParams['text.usetex'] = False

        try:
            fig, ax = plt.subplots(figsize=(8.2, 3.05), dpi=180)
            fig.patch.set_facecolor('#FFFFFF')
            ax.set_facecolor('#FFFFFF')

            y_pos = range(len(labels))
            ax.barh(y_pos, vals, color=colors_bar, height=0.62, edgecolor='none', alpha=0.92, zorder=3)
            ax.axvline(0.0, color='#64748B', linewidth=1.1, zorder=4)

            max_abs = max([abs(v) for v in vals] + [0.15])
            ax.set_xlim(-(max_abs * 1.32), max_abs * 1.32)

            for idx, v in enumerate(vals):
                txt = f"+{v:.2f}" if v > 0 else f"{v:.2f}"
                offset = max_abs * 0.03
                ha = 'left' if v >= 0 else 'right'
                x_txt = v + offset if v >= 0 else v - offset
                clr = '#B91C1C' if v > 0 else '#1D4ED8'
                ax.text(x_txt, idx, txt, va='center', ha=ha, fontsize=8.5, fontweight='bold', color=clr, zorder=5)

            ax.set_yticks(list(y_pos))
            ax.set_yticklabels(labels, fontsize=8.8, color='#1E293B')
            ax.tick_params(axis='x', labelsize=8.0, colors='#64748B')
            ax.tick_params(axis='y', length=0, pad=6)
            ax.grid(axis='x', linestyle='--', linewidth=0.6, color='#E2E8F0', zorder=0)
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.spines['left'].set_visible(False)
            ax.spines['bottom'].set_color('#CBD5E1')
            ax.set_xlabel(
                "← Знижують ризик (захисні)      |      Внесок фактора (TreeSHAP)      |      Підвищують ризик →",
                fontsize=8.2,
                color='#475569',
                labelpad=6
            )

            plt.tight_layout()
            img_buf = io.BytesIO()
            plt.savefig(img_buf, format='png', dpi=180, bbox_inches='tight', facecolor='#FFFFFF')
            plt.close('all')
            img_buf.seek(0)
            return img_buf
        except Exception:
            plt.close('all')
            return None


def _format_uah(val: float) -> str:
    return f"{val:,.0f} грн".replace(",", " ")


def build_clinical_report_pdf(
    patient_info: dict,
    prob: float,
    risk_label: str,
    risk_color_hex: str,
    risk_desc: str,
    shap_val_display,
    top_risks: list,
    top_protect: list,
    opt_prob: float,
    delta_total: float,
    candidate_actions: list,
    sim_patient_data: dict = None,
    subdisease_risks: dict = None,
    time_horizons: dict = None,
    input_row=None,
    is_clinical: bool = True,
    translations: dict = None,
    therapy_plan: dict = None,
) -> io.BytesIO:
    """
    Генерує структурований 2-сторінковий клінічний PDF-висновок CDSS.
    """
    pdf_buffer = io.BytesIO()
    translations = translations or {}

    doc = SimpleDocTemplate(
        pdf_buffer,
        pagesize=A4,
        leftMargin=34,
        rightMargin=34,
        topMargin=38,
        bottomMargin=44
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='DejaVuSans-Bold',
        fontSize=12.2,
        leading=15,
        textColor=colors.HexColor('#0F172A'),
        alignment=0,
    )
    h2_style = ParagraphStyle(
        'SectionHeader',
        parent=styles['Normal'],
        fontName='DejaVuSans-Bold',
        fontSize=9.8,
        leading=12.5,
        textColor=colors.HexColor('#1E3A8A'),
        spaceBefore=5,
        spaceAfter=4
    )
    body_style = ParagraphStyle(
        'CustomBody',
        parent=styles['Normal'],
        fontName='DejaVuSans',
        fontSize=8.0,
        leading=10.5,
        textColor=colors.HexColor('#1E293B')
    )
    body_small = ParagraphStyle(
        'CustomSmall',
        parent=styles['Normal'],
        fontName='DejaVuSans',
        fontSize=7.4,
        leading=9.6,
        textColor=colors.HexColor('#334155')
    )
    body_bold = ParagraphStyle(
        'CustomBodyBold',
        parent=styles['Normal'],
        fontName='DejaVuSans-Bold',
        fontSize=8.0,
        leading=10.5,
        textColor=colors.HexColor('#0F172A')
    )
    caption_style = ParagraphStyle(
        'CustomCaption',
        parent=styles['Normal'],
        fontName='DejaVuSans',
        fontSize=7.3,
        leading=9.5,
        textColor=colors.HexColor('#64748B')
    )

    elements = []

    # ── ЗАГОЛОВНИЙ БЛОК ──────────────────────────────────────────────────────
    now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    report_id = f"CR-{datetime.datetime.now().strftime('%Y%m%d')}-{abs(hash(str(patient_info))) % 10000:04d}"

    header_table_data = [[
        Paragraph(
            "<b>КЛІНІЧНИЙ КОНСУЛЬТАТИВНИЙ ВИСНОВОК</b><br/>"
            "<font size='8' color='#475569'>Персоналізована стратифікація кардіоваскулярного ризику (CDSS • Explainable AI)</font>",
            title_style
        ),
        Paragraph(
            f"<b>Протокол:</b> {report_id}<br/><b>Дата формування:</b> {now_str}<br/>"
            f"<b>Режим:</b> {'Клініка (23 маркери)' if is_clinical else 'Скринінг'}",
            ParagraphStyle('HeadMeta', parent=body_small, alignment=2)
        )
    ]]
    t_head = Table(header_table_data, colWidths=[345, 182])
    t_head.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    elements.append(t_head)
    elements.append(HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#1E3A8A"), spaceBefore=3, spaceAfter=6))

    # ── СТОРІНКА 1, РОЗДІЛ 1: КЛІНІКО-ЛАБОРАТОРНИЙ ПРОФІЛЬ (23 МАРКЕРИ) ───────
    elements.append(Paragraph("1. КЛІНІКО-ЛАБОРАТОРНИЙ ПРОФІЛЬ ПАЦІЄНТА ТА ВІДХИЛЕННЯ ВІД НОРМИ", h2_style))

    flat_metrics = []
    if input_row is not None:
        groups = evaluate_patient_biomarkers(input_row, is_clinical=is_clinical)
        for grp in groups:
            for itm in grp['items']:
                flat_metrics.append(itm)
    else:
        # Запасне заповнення за словником patient_info без фейкових BRFSS-полів
        flat_metrics = [
            {'label': 'Стать / Вік', 'value': f"{patient_info.get('sex_str', '-')}, {patient_info.get('age_str', '-')}", 'norm': 'Базові дані', 'status': 'Уточнено', 'color': '#475569'},
            {'label': 'Зріст / Вага', 'value': f"{patient_info.get('height', '-')} см / {patient_info.get('weight', '-')} кг", 'norm': f"ІМТ {patient_info.get('bmi', '-')}", 'status': patient_info.get('bmi_status', '-'), 'color': '#1E293B'},
            {'label': 'Тиск та пульс', 'value': patient_info.get('bp_str', '-'), 'norm': '110–129 / 70–84', 'status': patient_info.get('bp_cat', 'Оцінено'), 'color': '#DC2626' if patient_info.get('HighBP') else '#059669'},
            {'label': 'Ліпідограма', 'value': patient_info.get('chol_str', '-'), 'norm': 'ЛПНЩ <2.6', 'status': 'Підвищено' if patient_info.get('HighChol') else 'Норма', 'color': '#DC2626' if patient_info.get('HighChol') else '#059669'},
            {'label': 'Глікемія', 'value': patient_info.get('gluc_str', '-'), 'norm': '4.0–5.5 / <5.7%', 'status': 'Перевірено', 'color': '#475569'},
            {'label': 'ЕКГ та ШКФ', 'value': patient_info.get('GenHlth_str', '-'), 'norm': 'ШКФ ≥90', 'status': 'Оцінено', 'color': '#475569'},
        ]

    # Двоколонковий парний макет таблиці профілю (6 колонок, рівномірно та компактно)
    half = (len(flat_metrics) + 1) // 2
    profile_rows = [[
        Paragraph("<b>Показник</b>", body_bold),
        Paragraph("<b>Значення (норма)</b>", body_bold),
        Paragraph("<b>Статус</b>", body_bold),
        Paragraph("<b>Показник</b>", body_bold),
        Paragraph("<b>Значення (норма)</b>", body_bold),
        Paragraph("<b>Статус</b>", body_bold),
    ]]
    for idx in range(half):
        left_m = flat_metrics[idx]
        right_m = flat_metrics[idx + half] if (idx + half) < len(flat_metrics) else None
        l_row = [
            Paragraph(f"<b>{left_m['label']}</b>", body_small),
            Paragraph(f"{left_m['value']}<br/><font size='6.5' color='#64748B'>Норма: {left_m['norm']}</font>", body_small),
            Paragraph(f"<font color='{left_m['color']}'><b>{left_m['status']}</b></font>", ParagraphStyle('SCol', parent=body_small, alignment=1)),
        ]
        if right_m:
            r_row = [
                Paragraph(f"<b>{right_m['label']}</b>", body_small),
                Paragraph(f"{right_m['value']}<br/><font size='6.5' color='#64748B'>Норма: {right_m['norm']}</font>", body_small),
                Paragraph(f"<font color='{right_m['color']}'><b>{right_m['status']}</b></font>", ParagraphStyle('SCol', parent=body_small, alignment=1)),
            ]
        else:
            r_row = [Paragraph("—", body_small), Paragraph("—", body_small), Paragraph("—", body_small)]
        profile_rows.append(l_row + r_row)

    t_profile = Table(profile_rows, colWidths=[80, 120, 63, 80, 120, 64])
    t_style_cmds = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F1F5F9')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#0F172A')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('INNERGRID', (0, 0), (-1, -1), 0.45, colors.HexColor('#E2E8F0')),
        ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#CBD5E1')),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]
    for r_i in range(2, len(profile_rows), 2):
        t_style_cmds.append(('BACKGROUND', (0, r_i), (-1, r_i), colors.HexColor('#F8FAFC')))
    t_profile.setStyle(TableStyle(t_style_cmds))
    elements.append(t_profile)

    # ── СТОРІНКА 1, РОЗДІЛ 2: СТРАТИФІКАЦІЯ РИЗИКУ ───────────────────────────
    elements.append(Spacer(1, 5))
    elements.append(Paragraph("2. РЕЗУЛЬТАТИ СТРАТИФІКАЦІЇ КАРДІОВАСКУЛЯРНОГО РИЗИКУ", h2_style))

    risk_box_color = colors.HexColor(risk_color_hex)
    score_cell_p = Paragraph(
        f"<font size='18' color='{risk_color_hex}'><b>{prob:.1%}</b></font><br/>"
        f"<font size='8' color='{risk_color_hex}'><b>{risk_label.upper()}</b></font>",
        ParagraphStyle('ScoreBox', parent=body_style, alignment=1, leading=16)
    )
    desc_cell_p = Paragraph(
        f"<b>Клінічна інтерпретація за протоколами ESC / AHA:</b> {risk_desc}<br/>"
        f"<font color='#64748B' size='7.2'><i>*Розраховано ансамблем XGBoost (23 маркери, U/J-калібрування) "
        f"із локальною інтерпретацією TreeSHAP.</i></font>",
        body_style
    )
    t_risk = Table([[score_cell_p, desc_cell_p]], colWidths=[135, 392])
    t_risk.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 1.0, risk_box_color),
        ('LINELEFT', (0, 0), (0, 0), 4.5, risk_box_color),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    elements.append(t_risk)

    # ── СТОРІНКА 1, РОЗДІЛ 3: ФАКТОРНИЙ XAI-АНАЛІЗ (COMPACT + NON-OVERFLOW) ──
    elements.append(Spacer(1, 5))
    elements.append(Paragraph("3. ФАКТОРНИЙ XAI-АНАЛІЗ ВПЛИВУ ПОКАЗНИКІВ (TREESHAP)", h2_style))
    elements.append(Paragraph(
        "Візуалізація сили впливу топ-8 біомаркерів пацієнта на розрахований серцево-судинний ризик "
        "(червоні — підвищують ризик, сині — захисна дія):",
        caption_style
    ))
    elements.append(Spacer(1, 3))

    shap_img_buf = generate_shap_chart_bytes(shap_val_display, input_row=input_row, translations=translations)
    if shap_img_buf:
        shap_img = Image(shap_img_buf, width=518, height=188)
        elements.append(shap_img)

    # Текстове резюме факторів із перекладеними людськими назвами (залишається на Сторінці 1!)
    col_l = ["<b>▲ Фактори, що підвищують ризик:</b>"]
    if top_risks:
        for f_key, s_v, f_val in top_risks[:3]:
            ua_name = translations.get(f_key, f_key)
            lbl = format_feature_label_with_value(str(f_key), str(ua_name), float(f_val))
            col_l.append(f"• {lbl}: <font color='#DC2626'><b>+{s_v:.3f}</b></font>")
    else:
        col_l.append("<i>Виражених факторів підвищеного навантаження не виявлено.</i>")

    col_r = ["<b>▼ Захисні (протективні) фактори:</b>"]
    if top_protect:
        for f_key, s_v, f_val in top_protect[:3]:
            ua_name = translations.get(f_key, f_key)
            lbl = format_feature_label_with_value(str(f_key), str(ua_name), float(f_val))
            col_r.append(f"• {lbl}: <font color='#2563EB'><b>{s_v:.3f}</b></font>")
    else:
        col_r.append("<i>Захисні фактори перебувають на базовому рівні.</i>")

    t_shap_desc = Table([[
        Paragraph("<br/>".join(col_l), body_small),
        Paragraph("<br/>".join(col_r), body_small),
    ]], colWidths=[263, 264])
    t_shap_desc.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, 0), colors.HexColor('#FEF2F2')),
        ('BACKGROUND', (1, 0), (1, 0), colors.HexColor('#EFF6FF')),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.6, colors.HexColor('#CBD5E1')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 7),
        ('RIGHTPADDING', (0, 0), (-1, -1), 7),
    ]))
    elements.append(Spacer(1, 3))
    elements.append(t_shap_desc)

    # ========================== СТОРІНКА 2 ==========================
    elements.append(PageBreak())

    # ── СТОРІНКА 2, РОЗДІЛ 4: НОЗОЛОГІЇ, ГОРИЗОНТИ ТА WHAT-IF ─────────────────
    elements.append(Paragraph("4. СТРУКТУРА РИЗИКУ (МКХ-10), ЧАСОВІ ГОРИЗОНТИ ТА ПЛАН ОПТИМІЗАЦІЇ", h2_style))

    kpi_p1 = Paragraph(
        f"<font size='7.8' color='#475569'><b>Поточний ризик (10 р.)</b></font><br/>"
        f"<font size='13.5' color='#DC2626'><b>{prob:.1%}</b></font>",
        ParagraphStyle('K1', parent=body_style, alignment=1, leading=16)
    )
    kpi_p2 = Paragraph(
        f"<font size='7.8' color='#475569'><b>Досяжний мінімум (ESC)</b></font><br/>"
        f"<font size='13.5' color='#059669'><b>{opt_prob:.1%}</b></font>",
        ParagraphStyle('K2', parent=body_style, alignment=1, leading=16)
    )
    kpi_p3 = Paragraph(
        f"<font size='7.8' color='#475569'><b>Потенціал зниження</b></font><br/>"
        f"<font size='13.5' color='#2563EB'><b>-{max(0.0, delta_total)*100:.1f}%</b></font>",
        ParagraphStyle('K3', parent=body_style, alignment=1, leading=16)
    )
    t_plan_card = Table([[kpi_p1, kpi_p2, kpi_p3]], colWidths=[175, 176, 176])
    t_plan_card.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('BOX', (0, 0), (-1, -1), 0.9, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    elements.append(t_plan_card)
    elements.append(Spacer(1, 5))

    # Дві окремі чисті таблиці поруч: (ліворуч МКХ-10 на 5 рядків | праворуч Горизонти на 3 рядки — без прочерків!)
    if subdisease_risks:
        sub_rows = [[
            Paragraph("<b>Клас патології (МКХ-10)</b>", body_small),
            Paragraph("<b>Ймовірн.</b>", ParagraphStyle('HdrR', parent=body_small, alignment=2)),
        ]]
        for d in subdisease_risks.values():
            sub_rows.append([
                Paragraph(f"{d['short_name']} ({d['code']})", body_small),
                Paragraph(f"<font color='{d['color']}'><b>{d['prob']:.1%}</b></font>", ParagraphStyle('ValR', parent=body_small, alignment=2)),
            ])
        t_left_sub = Table(sub_rows, colWidths=[215, 58])
        t_left_sub.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F1F5F9')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('INNERGRID', (0, 0), (-1, -1), 0.45, colors.HexColor('#E2E8F0')),
            ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#CBD5E1')),
            ('TOPPADDING', (0, 0), (-1, -1), 2.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ]))

        hor_rows = [[
            Paragraph("<b>Горизонт часу</b>", body_small),
            Paragraph("<b>Зараз</b>", ParagraphStyle('HdrR', parent=body_small, alignment=1)),
            Paragraph("<b>Ціль</b>", ParagraphStyle('HdrR', parent=body_small, alignment=1)),
        ]]
        for h in (time_horizons or {}).values():
            hor_rows.append([
                Paragraph(h['title'].split('(')[0].strip(), body_small),
                Paragraph(f"<b>{h['current']:.1%}</b>", ParagraphStyle('HC', parent=body_small, alignment=1)),
                Paragraph(f"<font color='#059669'><b>{h['optimized']:.1%}</b></font>", ParagraphStyle('HO', parent=body_small, alignment=1)),
            ])
        t_right_hor = Table(hor_rows, colWidths=[116, 62, 62])
        t_right_hor.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F1F5F9')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('INNERGRID', (0, 0), (-1, -1), 0.45, colors.HexColor('#E2E8F0')),
            ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#CBD5E1')),
            ('TOPPADDING', (0, 0), (-1, -1), 3.0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.0),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ]))

        t_split = Table([[t_left_sub, "", t_right_hor]], colWidths=[273, 14, 240])
        t_split.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        elements.append(t_split)
        elements.append(Spacer(1, 5))

    # Активний сценарій What-If (тільки при реальних змінах, без фейкового 0.0%!)
    if sim_patient_data and sim_patient_data.get('is_modified'):
        sim_col_hex = sim_patient_data.get('color', '#059669')
        sim_diff = float(sim_patient_data.get('diff', 0.0)) * 100
        diff_txt = f"зниження на <b>{sim_diff:.1f}%</b>" if sim_diff >= 0 else f"підвищення на <b>{abs(sim_diff):.1f}%</b>"
        sim_box = [[Paragraph(
            f"<b>Активний сценарій What-If симуляції:</b> змінено <i>{sim_patient_data.get('selected_steps')}</i>. "
            f"Оновлений прогнозований ризик: <font color='{sim_col_hex}'><b>{sim_patient_data.get('new_prob', 0):.1%}</b></font> "
            f"({diff_txt}, категорія: <b>{sim_patient_data.get('category', '')}</b>).",
            body_small
        )]]
        t_sim = Table(sim_box, colWidths=[527])
        t_sim.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F0FDF4') if sim_diff >= 0 else colors.HexColor('#FEF2F2')),
            ('BOX', (0, 0), (-1, -1), 0.9, colors.HexColor(sim_col_hex)),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        elements.append(t_sim)
        elements.append(Spacer(1, 5))

    # Пріоритетні клінічні заходи What-If (Топ-4)
    action_table_rows = [[
        Paragraph("<b>№</b>", body_small),
        Paragraph("<b>Пріоритетний коригувальний захід</b>", body_small),
        Paragraph("<b>Патофізіологічний ефект</b>", body_small),
        Paragraph("<b>Ефект</b>", ParagraphStyle('EA', parent=body_small, alignment=1)),
    ]]
    if candidate_actions:
        for idx, (act_name, act_diff, act_reason) in enumerate(candidate_actions[:4], 1):
            action_table_rows.append([
                Paragraph(str(idx), body_small),
                Paragraph(f"<b>{act_name}</b>", body_small),
                Paragraph(act_reason, body_small),
                Paragraph(f"<font color='#059669'><b>-{act_diff*100:.1f}%</b></font>", ParagraphStyle('DiffS', parent=body_small, alignment=1)),
            ])
    else:
        action_table_rows.append([
            Paragraph("—", body_small),
            Paragraph("Усі керовані маркери перебувають у цільовому діапазоні.", body_small),
            Paragraph("Підтримання поточного фізіологічного балансу.", body_small),
            Paragraph("0.0%", ParagraphStyle('DiffS', parent=body_small, alignment=1)),
        ])

    t_actions = Table(action_table_rows, colWidths=[22, 225, 220, 60])
    t_actions.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F1F5F9')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('INNERGRID', (0, 0), (-1, -1), 0.45, colors.HexColor('#E2E8F0')),
        ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#CBD5E1')),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))
    elements.append(t_actions)

    # ── СТОРІНКА 2, РОЗДІЛ 5: ПЕРСОНАЛЬНА ТЕРАПІЯ ТА «ДОСТУПНІ ЛІКИ» ─────────
    elements.append(Spacer(1, 5))
    elements.append(Paragraph("5. ПЕРСОНАЛІЗОВАНІ КЛІНІЧНІ РЕКОМЕНДАЦІЇ ТА ФАРМАКОЕКОНОМІКА («ДОСТУПНІ ЛІКИ»)", h2_style))

    recs_list = []
    sbp_val = float(input_row.get('ap_hi', 140)) if input_row is not None else (140 if patient_info.get('HighBP') else 120)
    dbp_val = float(input_row.get('ap_lo', 88)) if input_row is not None else (90 if patient_info.get('HighBP') else 80)
    ldl_val = float(input_row.get('ldl_chol', 3.2)) if input_row is not None else 3.2
    tc_val = float(input_row.get('tot_chol', 5.2)) if input_row is not None else 5.2
    glu_val = float(input_row.get('glucose_fasting', 5.4)) if input_row is not None else 5.4
    hba_val = float(input_row.get('hba1c', 5.6)) if input_row is not None else 5.6
    hr_val = float(input_row.get('heart_rate', 74)) if input_row is not None else 74.0
    bmi_val = float(input_row.get('BMI', patient_info.get('bmi', 24.0))) if input_row is not None else float(patient_info.get('bmi', 24.0))
    cigs_val = float(input_row.get('cigs_per_day', 0)) if input_row is not None else (10 if patient_info.get('Smoker') else 0)
    act_val = float(input_row.get('physical_activity', 1)) if input_row is not None else float(patient_info.get('PhysActivity', 1))

    if sbp_val >= 135 or dbp_val >= 85:
        recs_list.append("• <b>Контроль АТ:</b> регулярний моніторинг, дієта DASH (<5 г солі/добу), титрація антигіпертензивної терапії до цілі &lt;130/80 мм рт. ст.")
    elif sbp_val < 105 or dbp_val < 64:
        recs_list.append("• <b>Гіпотензія (низький АТ):</b> уникати посилення гіпотензивних препаратів; забезпечити гідратацію та контроль коронарної перфузії.")
    if ldl_val > 2.6 or tc_val > 5.2:
        recs_list.append("• <b>Ліпідний профіль:</b> корекція атерогенних фракцій (обмеження трансжирів), розгляд статин-терапії до цільового ЛПНЩ &lt;1.8–2.6 ммоль/л.")
    if bmi_val >= 25.0:
        recs_list.append(f"• <b>Маса тіла (ІМТ {bmi_val:.1f} кг/м²):</b> поступове зниження маси на 5–10% через дефіцит калорійності та аеробне навантаження.")
    elif bmi_val < 18.5:
        recs_list.append(f"• <b>Дефіцит маси (ІМТ {bmi_val:.1f} кг/м²):</b> нутритивна корекція раціону з акцентом на білок для профілактики серцевої кахексії.")
    if cigs_val > 0:
        recs_list.append("• <b>Тютюнопаління:</b> повна відмова від тютюну/вейпінгу; нікотинзамісна підтримка за потреби.")
    if glu_val >= 6.1 or hba_val >= 6.0:
        recs_list.append("• <b>Вуглеводний обмін:</b> контроль HbA1c (&lt;7.0%), скринінг кардіонефропротекторів (інгібітори SGLT2).")
    elif glu_val < 3.9:
        recs_list.append("• <b>Профілактика гіпоглікемії:</b> регулярне харчування та перегляд цукрознижувальної дози для запобігання аритміям.")
    if hr_val < 55:
        recs_list.append("• <b>Брадикардія (ЧСС &lt;55):</b> утриматися від бета-блокаторів без контролю ЕКГ/Холтера.")
    if act_val < 0.5:
        recs_list.append("• <b>Фізична активність:</b> аеробна ходьба від 150 хв/тиждень у цільовій зоні пульсу (55–70% від макс. ЧСС).")
    if not recs_list:
        recs_list.append("• <b>Профілактичний режим:</b> ключові біомаркери у безпечних межах. Рекомендовано щорічний скринінговий контроль.")

    elements.append(Paragraph("<br/>".join(recs_list), ParagraphStyle('Recs', parent=body_small, leading=10.5)))
    elements.append(Spacer(1, 5))

    # Таблиця призначених ліків та реімбурсації НСЗУ / ДМС (синхронізована з вкладкою «План терапії»)
    if therapy_plan and therapy_plan.get('meds'):
        med_rows = [[
            Paragraph("<b>Препарат (Україна)</b>", body_small),
            Paragraph("<b>Статус НСЗУ / ДМС</b>", body_small),
            Paragraph("<b>Аптека/міс</b>", ParagraphStyle('PR', parent=body_small, alignment=2)),
            Paragraph("<b>Компенс.</b>", ParagraphStyle('CR', parent=body_small, alignment=2)),
            Paragraph("<b>До сплати</b>", ParagraphStyle('OR', parent=body_small, alignment=2)),
        ]]
        for m in therapy_plan['meds'][:5]:
            short_n = m['name'].split('(')[0].strip()
            comp_str = f"-{_format_uah(m['total_comp_month'])}" if m['total_comp_month'] > 0 else "0 грн"
            med_rows.append([
                Paragraph(f"<b>{short_n}</b> <font size='6.5' color='#64748B'>({m['category']})</font>", body_small),
                Paragraph(m['reimb_label'], body_small),
                Paragraph(_format_uah(m['price_month']), ParagraphStyle('PR', parent=body_small, alignment=2)),
                Paragraph(f"<font color='#059669'>{comp_str}</font>", ParagraphStyle('CR', parent=body_small, alignment=2)),
                Paragraph(f"<b>{_format_uah(m['copay_month'])}</b>", ParagraphStyle('OR', parent=body_small, alignment=2)),
            ])
        med_rows.append([
            Paragraph(f"<b>РАЗОМ / МІС.</b> ({therapy_plan.get('title', 'План')})", body_small),
            Paragraph(f"{len(therapy_plan['meds'])} позицій", body_small),
            Paragraph(f"<b>{_format_uah(therapy_plan['monthly_market_total'])}</b>", ParagraphStyle('PR', parent=body_small, alignment=2)),
            Paragraph(f"<font color='#059669'><b>-{_format_uah(therapy_plan['monthly_comp_total'])}</b></font>", ParagraphStyle('CR', parent=body_small, alignment=2)),
            Paragraph(f"<font color='#1D4ED8'><b>{therapy_plan['cost_patient']}</b></font>", ParagraphStyle('OR', parent=body_small, alignment=2)),
        ])
        t_meds = Table(med_rows, colWidths=[185, 130, 68, 70, 74])
        t_meds.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F1F5F9')),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#EFF6FF')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('INNERGRID', (0, 0), (-1, -1), 0.45, colors.HexColor('#E2E8F0')),
            ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#CBD5E1')),
            ('TOPPADDING', (0, 0), (-1, -1), 2.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ]))
        elements.append(t_meds)
    else:
        t_nomed = Table([[Paragraph(
            f"<b>Фармакоплан ({patient_info.get('insurance_title', 'Програма «Доступні ліки»')}):</b> "
            "Обов’язкова медикаментозна терапія на основі поточних показників не потрібна; "
            f"до сплати пацієнтом: <b>{patient_info.get('insurance_cost', '0 грн / міс')}</b>.",
            body_small
        )]], colWidths=[527])
        t_nomed.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#ECFDF5')),
            ('BOX', (0, 0), (-1, -1), 0.8, colors.HexColor('#A7F3D0')),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        elements.append(t_nomed)

    # ── СТОРІНКА 2, РОЗДІЛ 6: ЮРИДИЧНИЙ СТАТУС ТА ПІДПИС ЛІКАРЯ ──────────────
    legal_block = [
        Spacer(1, 6),
        Paragraph("6. ЮРИДИЧНИЙ СТАТУС ТА ЗАСВІДЧЕННЯ ЛІКАРЕМ", h2_style),
        Paragraph(
            "<b>Застереження CDSS:</b> Звіт сформовано системою підтримки прийняття клінічних рішень CardioRisk. "
            "Матеріал має дорадчо-консультативний характер, не є остаточним медичним діагнозом і потребує верифікації "
            "лікарем-кардіологом у комплексі з даними обстежень (ЕКГ, ЕхоКГ, лабораторна панель).",
            caption_style
        ),
        Spacer(1, 8),
        Table([[
            Paragraph("<b>Лікар-консультант:</b><br/><br/>________________________________________", body_small),
            Paragraph("<b>Місце для печатки:</b><br/><br/>[ М. П. ]", ParagraphStyle('Seal', parent=body_small, alignment=1)),
            Paragraph("<b>Підпис лікаря:</b> _______________________<br/><br/><b>Дата:</b> «____» _____________ 2026 р.", body_small),
        ]], colWidths=[195, 117, 215], style=TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ]))
    ]
    elements.append(KeepTogether(legal_block))

    canvas_class = NumberedCanvas.create_canvas_class()
    doc.build(elements, canvasmaker=canvas_class)
    pdf_buffer.seek(0)
    return pdf_buffer
