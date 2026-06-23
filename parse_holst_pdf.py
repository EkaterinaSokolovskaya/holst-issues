import re
import json
import requests
import pdfplumber

# ------------------------------------------------------------
# 1. Извлечение текста из PDF
# ------------------------------------------------------------

def extract_text_from_pdf(pdf_path):
    """Извлекает весь текст из PDF-файла и возвращает как одну строку."""
    full_text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                full_text += text + "\n"
    return full_text

pdf_path = "board_problems.pdf"  # укажите имя вашего PDF-файла
raw_text = extract_text_from_pdf(pdf_path)

if not raw_text.strip():
    print("❌ Текст из PDF не извлечён. Проверьте файл.")
    exit()

print(f"✅ Извлечено символов: {len(raw_text)}")

# ------------------------------------------------------------
# 2. Разбиение текста на отдельные карточки
# ------------------------------------------------------------

# Ищем все блоки, начинающиеся с "ID проблемы:" или "НАЗВАНИЕ ПРОБЛЕМЫ:"
# Будем использовать регулярное выражение для поиска карточек.
# Каждая карточка начинается с ключевого слова, а заканчивается перед следующей карточкой.

# Шаблон: ищем "ID проблемы:" (или "НАЗВАНИЕ ПРОБЛЕМЫ:") и берём текст до следующего такого же вхождения.
# Используем флаг re.DOTALL, чтобы захватывать переносы строк внутри карточки.

pattern = r'(?:(?:ID проблемы|НАЗВАНИЕ ПРОБЛЕМЫ)[:：]\s*)(.*?)(?=(?:ID проблемы|НАЗВАНИЕ ПРОБЛЕМЫ)[:：]|$)'
matches = re.finditer(pattern, raw_text, re.IGNORECASE | re.DOTALL)

cards = []
for match in matches:
    card_text = match.group(1).strip()
    if card_text:
        # Добавляем ключевое слово обратно, чтобы парсер мог найти поля
        # Предположим, что в начале было "ID проблемы" или "НАЗВАНИЕ ПРОБЛЕМЫ"
        # Но чтобы не потерять, просто добавим префикс, который есть в исходнике
        # Лучше сохранить полный текст карточки, включая ключевое слово
        start = match.start()
        # Найдём конец карточки (до следующего совпадения)
        end = match.end()
        full_card = raw_text[start:end].strip()
        cards.append(full_card)

print(f"Найдено карточек: {len(cards)}")

# ------------------------------------------------------------
# 3. Парсинг полей карточки (как раньше)
# ------------------------------------------------------------

def parse_problem_card(text):
    fields = {
        'title': None,
        'description': None,
        'context': None,
        'expected_effect': None,
        'priority': None,
        'initiator': None,
        'status': None,
        'id': None
    }
    patterns = {
        'title': r'НАЗВАНИЕ ПРОБЛЕМЫ[:\s]+(.+?)(?=\s*(?:Описание|Бизнес-контекст|Ожидаемый эффект|Приоритет|Инициатор|Статус|ID проблемы|$))',
        'description': r'Описание[:\s]+(.+?)(?=\s*(?:Бизнес-контекст|Ожидаемый эффект|Приоритет|Инициатор|Статус|ID проблемы|$))',
        'context': r'Бизнес-контекст[:\s]+(.+?)(?=\s*(?:Ожидаемый эффект|Приоритет|Инициатор|Статус|ID проблемы|$))',
        'expected_effect': r'Ожидаемый эффект[:\s]+(.+?)(?=\s*(?:Приоритет|Инициатор|Статус|ID проблемы|$))',
        'priority': r'Приоритет[:\s]+(.+?)(?=\s*(?:Инициатор|Статус|ID проблемы|$))',
        'initiator': r'Инициатор[:\s]+(.+?)(?=\s*(?:Статус|ID проблемы|$))',
        'status': r'Статус[:\s]+(.+?)(?=\s*(?:ID проблемы|$))',
        'id': r'ID проблемы[:\s]+(.+?)(?=\s*$)'
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        if match:
            fields[key] = match.group(1).strip()
    return fields

problems_data = []
for card_text in cards:
    parsed = parse_problem_card(card_text)
    # Если есть ID, считаем карточку валидной
    if parsed['id']:
        problems_data.append(parsed)
    else:
        print("⚠️ Пропущена карточка без ID")

print(f"Обработано валидных карточек: {len(problems_data)}")

# ------------------------------------------------------------
# 4. Сохранение в JSON (опционально)
# ------------------------------------------------------------

with open('problems.json', 'w', encoding='utf-8') as f:
    json.dump(problems_data, f, ensure_ascii=False, indent=2)

print("Данные сохранены в problems.json")

# ------------------------------------------------------------
# 5. Создание Issue в GitHub
# ------------------------------------------------------------

GITHUB_TOKEN = 'ваш_токен_здесь'
REPO_OWNER = 'ваш_владелец'
REPO_NAME = 'ваш_репозиторий'

def create_issue_for_problem(problem):
    title = problem.get('title', 'Проблема без названия')
    body = f"""
### Проблема из Holst

**Описание:** {problem.get('description', 'Не указано')}

**Бизнес-контекст:** {problem.get('context', 'Не указан')}

**Ожидаемый эффект:** {problem.get('expected_effect', 'Не указан')}

**Приоритет:** {problem.get('priority', 'Средний')}

**Инициатор:** {problem.get('initiator', 'Не указан')}

**Статус:** {problem.get('status', 'Новая')}

**ID проблемы в Holst:** {problem.get('id', 'Не указан')}

---
*Эта задача создана автоматически из карточки проблематики в Holst. Для генерации гипотез используйте этот Issue как основу.*
"""
    url = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/issues"
    headers = {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json"
    }
    data = {
        "title": title,
        "body": body,
        "labels": ["problem"]
    }
    response = requests.post(url, headers=headers, json=data)
    if response.status_code == 201:
        print(f"✅ Issue создан: {response.json()['html_url']}")
    else:
        print(f"❌ Ошибка {response.status_code}: {response.text}")

for problem in problems_data:
    create_issue_for_problem(problem)