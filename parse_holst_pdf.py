import re
import json
import requests
import pdfplumber
from collections import defaultdict

# ------------------------------------------------------------
# Загрузка конфигурации
# ------------------------------------------------------------
with open('config.json', 'r', encoding='utf-8') as f:
    config = json.load(f)

GITHUB_TOKEN = config['github_token']
REPO_OWNER = config['repo_owner']
REPO_NAME = config['repo_name']

# ------------------------------------------------------------
# 1. Извлечение текста с координатами и группировка по колонкам
# ------------------------------------------------------------
def extract_text_by_columns(pdf_path, col_threshold=100):
    """
    Извлекает текст из PDF, группируя слова по страницам и колонкам.
    col_threshold – минимальный горизонтальный промежуток между колонками (в пунктах).
    Возвращает список блоков текста (каждый блок соответствует одной колонке на странице).
    """
    all_blocks = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            # Извлекаем слова с координатами
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            if not words:
                continue

            # Сортируем слова по y (сверху вниз), затем по x (слева направо)
            words.sort(key=lambda w: (w['top'], w['x0']))

            # Определяем границы колонок на основе промежутков по x
            x_coords = sorted(set([w['x0'] for w in words] + [w['x1'] for w in words]))
            if not x_coords:
                continue

            # Находим большие промежутки между координатами
            gaps = []
            for i in range(len(x_coords)-1):
                gap = x_coords[i+1] - x_coords[i]
                gaps.append((gap, i))

            # Сортируем промежутки по убыванию и берём те, что больше порога
            gaps.sort(reverse=True)
            significant_gaps = [g for g, idx in gaps if g > col_threshold]
            if not significant_gaps:
                # Если нет больших промежутков, вся страница – одна колонка
                col_ranges = [(min(x_coords), max(x_coords))]
            else:
                # Определяем границы колонок по разрывам
                # Берём индексы самых больших промежутков
                cut_indices = []
                for g, idx in gaps:
                    if g > col_threshold:
                        cut_indices.append(idx)
                    else:
                        break
                cut_indices.sort()
                # Формируем интервалы
                col_ranges = []
                prev = 0
                for idx in cut_indices:
                    col_ranges.append((x_coords[prev], x_coords[idx]))
                    prev = idx + 1
                col_ranges.append((x_coords[prev], x_coords[-1]))

            # Группируем слова по колонкам
            col_blocks = []
            for x_min, x_max in col_ranges:
                # Собираем все слова, попадающие в этот диапазон x
                col_words = [w for w in words if x_min <= w['x0'] < x_max or x_min < w['x1'] <= x_max]
                # Сортируем слова внутри колонки по y, потом по x
                col_words.sort(key=lambda w: (w['top'], w['x0']))
                # Собираем текст, объединяя слова в строки
                # Для простоты просто собираем все тексты в одну строку
                # Но лучше сгруппировать по строкам, используя top/y
                # Сгруппируем по top (вертикальная позиция) с порогом 5 пунктов
                lines = []
                current_line = []
                current_top = None
                for w in col_words:
                    if current_top is None or abs(w['top'] - current_top) < 5:
                        current_line.append(w['text'])
                    else:
                        lines.append(' '.join(current_line))
                        current_line = [w['text']]
                        current_top = w['top']
                if current_line:
                    lines.append(' '.join(current_line))
                # Объединяем строки в один блок
                block_text = '\n'.join(lines)
                col_blocks.append(block_text)

            all_blocks.extend(col_blocks)

    return all_blocks

# Получаем блоки текста (по колонкам)
blocks = extract_text_by_columns('ЦИР.pdf', col_threshold=80)
print(f"Найдено блоков текста (по колонкам): {len(blocks)}")

# Объединяем все блоки в один текст для обработки (но лучше обрабатывать каждый блок отдельно)
# Для простоты мы будем обрабатывать каждый блок как потенциальную карточку.
# Однако если блок содержит несколько карточек, нам нужно разбить его по ID.
# Поэтому мы соберём все блоки, но затем разобьём каждый по ID.

all_card_texts = []
for block in blocks:
    # Разбиваем блок по ID проблемы
    id_pattern = re.compile(r'ID проблемы[:：]', re.IGNORECASE)
    matches = list(id_pattern.finditer(block))
    if not matches:
        # Если ID нет, пропускаем (или добавляем весь блок как одну карточку? лучше пропустить)
        continue
    for i, match in enumerate(matches):
        start = match.start()
        end = matches[i+1].start() if i+1 < len(matches) else len(block)
        card_text = block[start:end].strip()
        all_card_texts.append(card_text)

print(f"Найдено карточек после разбивки: {len(all_card_texts)}")

# Если карточек меньше, чем ожидалось, выведем предупреждение
if len(all_card_texts) < 4:
    print(f"⚠️ Найдено только {len(all_card_texts)} карточек, ожидалось 4. Проверьте PDF.")

# ------------------------------------------------------------
# 2. Парсинг полей карточки (как раньше)
# ------------------------------------------------------------
def parse_problem_card(text):
    fields = {
        'id': '',
        'title': '',
        'description': '',
        'context': '',
        'expected_effect': '',
        'priority': '',
        'initiator': '',
        'status': '',
        'created_date': ''
    }
    patterns = {
        'id': r'ID проблемы[:：]\s*(.+?)(?=\s*(?:Название|Описание|Бизнес-контекст|Ожидаемый эффект|Приоритет|Инициатор|Статус|Дата создания|$))',
        'title': r'Название[:：]\s*(.+?)(?=\s*(?:Описание|Бизнес-контекст|Ожидаемый эффект|Приоритет|Инициатор|Статус|Дата создания|$))',
        'description': r'Описание[:：]\s*(.+?)(?=\s*(?:Бизнес-контекст|Ожидаемый эффект|Приоритет|Инициатор|Статус|Дата создания|$))',
        'context': r'Бизнес-контекст[:：]\s*(.+?)(?=\s*(?:Ожидаемый эффект|Приоритет|Инициатор|Статус|Дата создания|$))',
        'expected_effect': r'Ожидаемый эффект[:：]\s*(.+?)(?=\s*(?:Приоритет|Инициатор|Статус|Дата создания|$))',
        'priority': r'Приоритет[:：]\s*(.+?)(?=\s*(?:Инициатор|Статус|Дата создания|$))',
        'initiator': r'Инициатор[:：]\s*(.+?)(?=\s*(?:Статус|Дата создания|$))',
        'status': r'Статус[:：]\s*(.+?)(?=\s*(?:Дата создания|$))',
        'created_date': r'Дата создания[:：]\s*(.+?)(?=\s*$)'
    }
    for key, pattern in patterns.items():
        matches = re.findall(pattern, text, re.IGNORECASE | re.DOTALL)
        if matches:
            # Если несколько совпадений, берём первое (или объединяем)
            fields[key] = matches[0].strip()
    return fields

problems_data = []
for card_text in all_card_texts:
    parsed = parse_problem_card(card_text)
    if parsed['id']:
        problems_data.append(parsed)
    else:
        print(f"⚠️ Пропущен блок без ID: {card_text[:100]}...")

print(f"Обработано валидных карточек: {len(problems_data)}")

# ------------------------------------------------------------
# 3. Сохранение в JSON
# ------------------------------------------------------------
with open('problems.json', 'w', encoding='utf-8') as f:
    json.dump(problems_data, f, ensure_ascii=False, indent=2)

print("Данные сохранены в problems.json")

# ------------------------------------------------------------
# 4. Очистка ID и получение существующих Issue
# ------------------------------------------------------------
def clean_id(raw_id):
    if not raw_id:
        return None
    cleaned = re.sub(r'[^a-zA-Z0-9]', '', raw_id)
    return cleaned.upper()

def get_existing_issues():
    url = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/issues?state=open"
    headers = {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json"
    }
    response = requests.get(url, headers=headers)
    if response.status_code != 200:
        print(f"❌ Ошибка получения Issues: {response.status_code}")
        return {}
    issues = response.json()
    existing = {}
    for issue in issues:
        body = issue.get('body', '')
        match = re.search(r'\*\*ID проблемы в Holst:\*\*\s*([^\n]+)', body, re.IGNORECASE)
        if not match:
            match = re.search(r'ID проблемы в Holst:\s*([^\n]+)', body, re.IGNORECASE)
        if match:
            raw_id = match.group(1).strip()
            cleaned = clean_id(raw_id)
            if cleaned:
                existing[cleaned] = issue['number']
        else:
            print(f"⚠️ В Issue #{issue['number']} не найден ID.")
    return existing

existing_issues = get_existing_issues()
print(f"Найдено существующих Issues с ID: {len(existing_issues)}")

# ------------------------------------------------------------
# 5. Создание/обновление Issue
# ------------------------------------------------------------
headers = {
    "Authorization": f"token {GITHUB_TOKEN}",
    "Accept": "application/vnd.github.v3+json"
}

def create_or_update_issue(problem):
    id_raw = problem.get('id')
    if not id_raw:
        print("⚠️ Пропущена карточка без ID")
        return

    id_cleaned = clean_id(id_raw)
    if not id_cleaned:
        print(f"⚠️ Не удалось распознать ID: {id_raw}")
        return

    title = f"{id_raw} {problem.get('title', 'Проблема без названия')}"

    body = f"""
### Проблема из Holst

**Описание:** {problem.get('description', 'Не указано')}

**Бизнес-контекст:** {problem.get('context', 'Не указан')}

**Ожидаемый эффект:** {problem.get('expected_effect', 'Не указан')}

**Приоритет:** {problem.get('priority', 'Средний')}

**Инициатор:** {problem.get('initiator', 'Не указан')}

**Статус:** {problem.get('status', 'Новая')}

**Дата создания:** {problem.get('created_date', 'Не указана')}

**ID проблемы в Holst:** {id_raw}

---
*Эта задача создана автоматически из карточки проблематики в Holst. Для генерации гипотез используйте этот Issue как основу.*
"""

    if id_cleaned in existing_issues:
        issue_number = existing_issues[id_cleaned]
        url = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/issues/{issue_number}"
        data = {"title": title, "body": body, "state": "open"}
        response = requests.patch(url, headers=headers, json=data)
        if response.status_code == 200:
            print(f"✅ Issue #{issue_number} обновлён")
        else:
            print(f"❌ Ошибка обновления #{issue_number}: {response.status_code}")
    else:
        url = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/issues"
        data = {"title": title, "body": body, "labels": ["problem"]}
        response = requests.post(url, headers=headers, json=data)
        if response.status_code == 201:
            print(f"✅ Issue создан: {response.json()['html_url']}")
        else:
            print(f"❌ Ошибка создания: {response.status_code}")

for problem in problems_data:
    create_or_update_issue(problem)

print("Готово!")