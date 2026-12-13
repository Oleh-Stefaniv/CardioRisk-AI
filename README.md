# CardioRisk AI 🫀
### Інтелектуальна система оцінки ризиків захворювань на основі методів пояснюваного штучного інтелекту (Explainable AI)

Проєкт магістерської роботи зі спеціальності **F3 «Комп’ютерні науки»** (ДВНЗ «Ужгородський національний університет», ФІТ, кафедра ІУСТ).  
Автор: **Стефанів Олег Тарасович** | Керівник: **к.ф.-м.н., доц. Ніколенко В. В.**

---

## 📁 Структура проєкту

Усі матеріали проєкту впорядковано у 3 головні директорії:

1. **`Website/`** — Веб-застосунок **CardioRisk AI** (Streamlit):
   - `app.py`, `pdf_generator.py`, `Запустити_сайт.bat`
   - `pages/` — сторінки «Головна», «Калькулятор» (23 біомаркери), «Результати» (TreeSHAP, «Шестикутник здоров’я», 5 класів МКХ-10, 1/5/10 років, What-If, НСЗУ «Доступні ліки» + ДМС, PDF А4), «Презентація»
   - `components/` — рушій ризиків `risk_engine.py`, графіки Plotly `charts.py`, стилі, навігація
   - `Dockerfile`, `docker-compose.yml`, `requirements.txt`

2. **`ML_Models_and_Data/`** — Машинне навчання, нейромережі, датасети, дослідження:
   - `Datasets/` — клінічні когорти (`CardioTrain`, `Framingham`, `CDC NHANES 2017–2020`, `CDC BRFSS 2015`, `processed/`)
   - `models/` — збережені моделі:
     - `clinical_heart_disease_xgb.joblib` / `.json` + `clinical_model_metrics.json` (основна U/J-калібрована модель **XGBoost**)
     - `best_heart_disease_xgb.joblib`, `best_heart_disease_ebm.joblib`
     - **`tabular_resnet.pt`**, **`tabular_resnet_scaler.joblib`**, **`nn_benchmark_results.json`** (порівняльна глибока нейронна мережа **PyTorch Tabular ResNet**, `214 401` параметр)
   - `train_unified_platform.py` — навчання основної платформи **XGBoost**
   - **`train_tabular_resnet.py`** — навчання й бенчмарк **PyTorch Tabular ResNet** проти LR, Random Forest, MLP та XGBoost + розрахунок обчислювальної вартості на реальних хмарних тарифах **AWS EC2 `c6i.xlarge`** (`$0.194/год`, курс НБУ `45.2543` = `8.78 грн/год`)
   - `xai_benchmark.py`, `external_validation.py` — науковий бенчмаркінг XAI (TreeSHAP vs EBM vs LIME vs KernelSHAP) та крос-когортна валідація
   - **`Notebooks/CardioRisk_AI_Complete_Pipeline.ipynb`** — **єдиний повний конвеєр дослідження** (EDA/об’єднання БД → створення всіх моделей → навчання та збереження ваг у `models/` → створення й запуск XAI → зведені таблиці, AWS-вартість і графіки; попередні 5 окремих етапів збережено в `Notebooks/archive_5_stage_notebooks/`)
   - `reports/` — графіки та JSON-звіти експериментів

3. **`Документи/`** — Усі текстові матеріали та документація:
   - **`01_Захист_і_Магістерська_ФІНАЛ/`** — актуальні чистові файли для захисту (`Магістерська_робота_Стефанів_виправлена`, `Презентація_захист_Стефанів_оновлена`, `Питання_та_відповіді_захист_Стефанів_оновлена` у `.docx`/`.pptx`/`.pdf`) + `Архів_попередніх_версій/`
   - `02_Тези_конференція_ЖДУ/` — матеріали конференції (19–20 листопада 2026 р.)
   - `03_Практика_і_Щоденники/`, `04_Бакалавр/`, `05_Відео/`, `06_Робочі_чернетки/`

---

## 🚀 Швидкий запуск

### 1. Запуск веб-сайту локально
З будь-якої папки (або подвійним кліком на `Website/Запустити_сайт.bat`):
```bash
streamlit run Website/app.py
```
Відкрийте у браузері: `http://localhost:8501`

### 2. Перенавчання або редагування моделей ML / PyTorch Tabular ResNet
```bash
# Основна модель XGBoost (CardioRisk AI)
python ML_Models_and_Data/train_unified_platform.py

# Нейронна мережа PyTorch Tabular ResNet + порівняння 5 моделей і вартості
python ML_Models_and_Data/train_tabular_resnet.py
```

### 3. Запуск через Docker (з папки `Website/`)
```bash
cd Website
docker compose up -d
```
