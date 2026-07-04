#!/usr/bin/env python3
"""
Telegram File Downloader — self-bootstrapping single-file edition.

Один файл, який при першому запуску сам:
  - перевіряє та встановлює потрібні бібліотеки (telethon, tqdm);
  - створює config.json (з правами доступу тільки для власника);
  - створює LICENSE з дисклеймером про відповідальність;
  - створює .gitignore, щоб чутливі файли не потрапили у git.

Автор не зберігає, не передає і не має доступу до жодних даних
користувача. Усі дані (API-ключі, файл сесії, завантажені файли)
залишаються ЛОКАЛЬНО на пристрої користувача. Дивіться LICENSE.
"""

import asyncio
import importlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 0. Константи та шляхи
# ---------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = SCRIPT_DIR / "config.json"
SESSION_FILE = str(SCRIPT_DIR / "telegram_session")
LICENSE_FILE = SCRIPT_DIR / "LICENSE"
GITIGNORE_FILE = SCRIPT_DIR / ".gitignore"

REQUIRED_PACKAGES = {
    "telethon": "telethon>=1.36",
    "tqdm": "tqdm>=4.66",
}

LICENSE_TEXT = """MIT License

Copyright (c) 2026 Telegram File Downloader Contributors

Дозволяється безкоштовно використовувати, копіювати, змінювати,
об'єднувати, публікувати, розповсюджувати, продавати копії цього
програмного забезпечення та/або поширювати його за умови збереження
цього повідомлення про авторські права та дозволу у всіх копіях
або суттєвих частинах програмного забезпечення.

ПРОГРАМНЕ ЗАБЕЗПЕЧЕННЯ НАДАЄТЬСЯ "ЯК Є", БЕЗ БУДЬ-ЯКИХ ГАРАНТІЙ,
ЯВНИХ АБО НЕЯВНИХ, ВКЛЮЧАЮЧИ, АЛЕ НЕ ОБМЕЖУЮЧИСЬ ГАРАНТІЯМИ
ТОВАРНОЇ ПРИДАТНОСТІ, ВІДПОВІДНОСТІ ПЕВНІЙ МЕТІ ТА ВІДСУТНОСТІ
ПОРУШЕНЬ ПРАВ. У ЖОДНОМУ ВИПАДКУ АВТОРИ АБО ВЛАСНИКИ АВТОРСЬКИХ
ПРАВ НЕ НЕСУТЬ ВІДПОВІДАЛЬНОСТІ ЗА БУДЬ-ЯКІ ПРЕТЕНЗІЇ, ЗБИТКИ АБО
ІНШІ ЗОБОВ'ЯЗАННЯ, ЧИ ТО В РАМКАХ ДОГОВОРУ, ДЕЛІКТУ АБО ІНШИМ
ЧИНОМ, ЩО ВИНИКАЮТЬ ІЗ, АБО У ЗВ'ЯЗКУ З ПРОГРАМНИМ ЗАБЕЗПЕЧЕННЯМ
АБО ВИКОРИСТАННЯМ АБО ІНШИМИ ДІЯМИ З ПРОГРАМНИМ ЗАБЕЗПЕЧЕННЯМ.

---------------------------------------------------------------
ДОДАТКОВИЙ ДИСКЛЕЙМЕР ЩОДО ДАНИХ КОРИСТУВАЧА
---------------------------------------------------------------

Це програмне забезпечення з відкритим вихідним кодом (open source)
надається "як є", без будь-яких гарантій. Використовуючи цей
інструмент, ви розумієте та погоджуєтесь із наступним:

1. Скрипт створює та зберігає ЛОКАЛЬНО на вашому пристрої такі
   чутливі файли: config.json (ваші api_id, api_hash, номер
   телефону) та telegram_session (файл активної сесії Telegram,
   що дає повний доступ до вашого акаунту без пароля і коду
   підтвердження).

2. Автори та контриб'ютори цього проєкту НЕ мають доступу до цих
   файлів, НЕ збирають, НЕ передають і НЕ зберігають жодних ваших
   даних на будь-яких сторонніх серверах. Уся мережева взаємодія
   відбувається виключно між вашим пристроєм та офіційними
   серверами Telegram.

3. Відповідальність за збереження config.json та файлів сесії
   (*.session) у таємниці, за їх видалення при потребі, за
   резервне копіювання та за будь-які наслідки їх втрати,
   викрадення чи випадкового поширення (наприклад, публікація у
   публічному git-репозиторії) — ПОВНІСТЮ лежить на користувачі.

4. Автори НЕ несуть відповідальності за будь-які збитки, втрату
   доступу до акаунту, порушення умов використання Telegram або
   інші наслідки, що виникли внаслідок використання цього
   інструменту.

5. Перед публікацією свого коду чи форку цього проєкту в
   публічному репозиторії ОБОВ'ЯЗКОВО перевірте, що файли
   config.json, *.session та *.session-journal виключені за
   допомогою .gitignore і не потрапили в історію git.

Використовуючи цей скрипт, ви підтверджуєте, що ознайомились із
цими умовами та приймаєте на себе всі пов'язані ризики.
"""

GITIGNORE_TEXT = """\
# Чутливі дані — НІКОЛИ не публікуйте ці файли
config.json
*.session
*.session-journal

# Завантажені користувачем файли
telegram_downloads/

# Python
__pycache__/
*.pyc
.venv/
venv/
"""

FIRST_RUN_WARNING = """
======================================================================
  ПОПЕРЕДЖЕННЯ ПРО БЕЗПЕКУ / SECURITY WARNING
======================================================================
Цей скрипт зараз створить файли:
  - config.json           (ваші api_id / api_hash / номер телефону)
  - telegram_session       (файл активної сесії Telegram)
  - LICENSE, .gitignore

Файли config.json та telegram_session.session дають ПОВНИЙ доступ
до вашого Telegram-акаунту. НІКОМУ їх не передавайте і НІКОЛИ не
завантажуйте у публічні репозиторії (.gitignore вже це враховує).

Автори проєкту не мають доступу до цих файлів і не несуть
відповідальності за їх втрату чи витік (детальніше — LICENSE).
======================================================================
"""


# ---------------------------------------------------------------------------
# 1. Bootstrap: встановлення залежностей
# ---------------------------------------------------------------------------

def ensure_dependencies():
    """Перевіряє наявність потрібних бібліотек і встановлює відсутні через pip."""
    missing = []
    for module_name in REQUIRED_PACKAGES:
        try:
            importlib.import_module(module_name)
        except ImportError:
            missing.append(module_name)

    if not missing:
        return

    print("📦 Виявлено відсутні залежності: " + ", ".join(missing))
    print("   Встановлюємо автоматично через pip...")
    pip_args = [REQUIRED_PACKAGES[m] for m in missing]
    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "--user", *pip_args]
        )
    except subprocess.CalledProcessError:
        print("❌ Не вдалося встановити залежності автоматично.")
        print("   Спробуйте вручну:")
        print(f"   {sys.executable} -m pip install {' '.join(pip_args)}")
        sys.exit(1)

    # Перезапуск процесу, щоб підхопити щойно встановлені пакети
    print("🔄 Перезапуск скрипта для завантаження нових бібліотек...\n")
    os.execv(sys.executable, [sys.executable, *sys.argv])


# ---------------------------------------------------------------------------
# 2. Bootstrap: створення допоміжних файлів (LICENSE, .gitignore)
# ---------------------------------------------------------------------------

def ensure_support_files():
    created_any = False

    if not LICENSE_FILE.exists():
        LICENSE_FILE.write_text(LICENSE_TEXT, encoding="utf-8")
        created_any = True

    if not GITIGNORE_FILE.exists():
        GITIGNORE_FILE.write_text(GITIGNORE_TEXT, encoding="utf-8")
        created_any = True

    return created_any


def _restrict_permissions(path: Path):
    """Встановлює права доступу 0600 (тільки власник) там, де це підтримується (Linux/macOS)."""
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except (OSError, NotImplementedError):
        # Windows або файлова система без підтримки — просто ігноруємо
        pass


# ---------------------------------------------------------------------------
# 3. Конфігурація користувача
# ---------------------------------------------------------------------------

def load_config():
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def save_config(config):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=4, ensure_ascii=False)
    _restrict_permissions(CONFIG_FILE)


def get_api_credentials():
    print("Це перший запуск. Будь ласка, введіть дані для підключення до Telegram API.")
    print("(Отримати api_id та api_hash можна на https://my.telegram.org/apps)\n")
    api_id = input("API ID: ").strip()
    api_hash = input("API Hash: ").strip()
    phone = input("Номер телефону у міжнародному форматі (напр. +380XXXXXXXXX): ").strip()
    return api_id, api_hash, phone


# ---------------------------------------------------------------------------
# 4. Логіка розбору URL та завантаження (як в оригінальному скрипті)
# ---------------------------------------------------------------------------

def parse_channel_url(url):
    """
    Розбирає URL каналу або теми з веб-версії Telegram.
    Приклад: https://web.telegram.org/a/#-1003629569984
    або: https://web.telegram.org/a/#-1002414382799_7434
    Повертає (chat_id, thread_id), де thread_id може бути None.
    """
    match = re.search(r"#(-?\d+)(?:_(\d+))?", url)
    if not match:
        raise ValueError("Не вдалося розпізнати URL. Очікується формат: #-100... або #-100..._...")

    chat_id = int(match.group(1))
    thread_id = int(match.group(2)) if match.group(2) else None
    return chat_id, thread_id


def get_file_extension(message):
    media = message.media
    if not media:
        return None

    if hasattr(media, "document") and media.document:
        doc = media.document
        for attr in doc.attributes:
            if hasattr(attr, "file_name") and attr.file_name:
                ext = os.path.splitext(attr.file_name)[1].lower().lstrip(".")
                if ext:
                    return ext
        if doc.mime_type:
            mime_to_ext = {
                "application/pdf": "pdf",
                "application/zip": "zip",
                "text/plain": "txt",
                "text/html": "html",
                "audio/mpeg": "mp3",
                "audio/ogg": "ogg",
                "video/mp4": "mp4",
                "image/jpeg": "jpg",
                "image/png": "png",
            }
            return mime_to_ext.get(doc.mime_type, "unknown")
        return "unknown"

    if hasattr(media, "photo") and media.photo:
        return "jpg"
    if hasattr(media, "audio") and media.audio:
        return "mp3"
    if hasattr(media, "video") and media.video:
        return "mp4"
    if hasattr(media, "voice") and media.voice:
        return "ogg"

    return "unknown"


def get_file_size(message):
    media = message.media
    if not media:
        return 0
    if hasattr(media, "document") and media.document:
        return media.document.size
    if hasattr(media, "audio") and media.audio:
        return media.audio.size
    if hasattr(media, "video") and media.video:
        return media.video.size
    if hasattr(media, "voice") and media.voice:
        return media.voice.size
    return 0


def get_original_filename(message):
    media = message.media
    if not media:
        return None
    if hasattr(media, "document") and media.document:
        for attr in media.document.attributes:
            if hasattr(attr, "file_name") and attr.file_name:
                return os.path.basename(attr.file_name)
    return None


async def download_file(client, file_info, target_dir, sem, pbar):
    async with sem:
        msg = file_info["message"]
        ext = file_info["extension"]
        ext_folder = os.path.join(target_dir, ext)
        os.makedirs(ext_folder, exist_ok=True)

        orig_name = get_original_filename(msg)
        if orig_name:
            base, ext_orig = os.path.splitext(orig_name)
            if ext_orig.lstrip(".").lower() != ext.lower():
                filename = f"{base}_{msg.id}.{ext}"
            else:
                filename = f"{base}_{msg.id}{ext_orig}"
        else:
            filename = f"file_{msg.id}.{ext}"

        file_path = os.path.join(ext_folder, filename)

        if os.path.exists(file_path):
            pbar.set_description(f"Файлів: (пропущено) {msg.id}")
            return False

        try:
            await client.download_media(msg, file=file_path)
            size = file_info["size"]
            if size > 0:
                pbar.update(size)
            pbar.set_description(f"Файлів: ✓ {msg.id}")
            return True
        except Exception as e:
            print(f"\n❌ Помилка завантаження файлу {msg.id}: {e}")
            return False


# ---------------------------------------------------------------------------
# 5. Основна програма
# ---------------------------------------------------------------------------

async def main():
    from telethon import TelegramClient
    from tqdm import tqdm

    config = load_config()
    if not config:
        api_id, api_hash, phone = get_api_credentials()
        config = {"api_id": api_id, "api_hash": api_hash, "phone": phone}
        save_config(config)
        print(f"✅ Дані збережено у {CONFIG_FILE.name} (доступ обмежено лише для вас).\n")
    else:
        api_id = config["api_id"]
        api_hash = config["api_hash"]
        phone = config["phone"]

    client = TelegramClient(SESSION_FILE, api_id, api_hash)

    await client.start(phone=phone)
    print("✅ Підключено до Telegram.")

    # Файл сесії з'явиться після client.start() — обмежуємо доступ до нього
    session_path = Path(SESSION_FILE + ".session")
    if session_path.exists():
        _restrict_permissions(session_path)

    url = input("Введіть URL каналу або теми (з https://web.telegram.org/a/#...): ").strip()
    try:
        chat_id, thread_id = parse_channel_url(url)
    except ValueError as e:
        print(f"❌ {e}")
        return

    print(f"📡 Отримуємо повідомлення з каналу {chat_id}" + (f", тема {thread_id}" if thread_id else ""))

    messages = []
    async for msg in client.iter_messages(chat_id, reply_to=thread_id):
        if msg.media:
            messages.append(msg)

    if not messages:
        print("❌ Не знайдено жодного повідомлення з медіа.")
        return

    print(f"📄 Знайдено {len(messages)} повідомлень з медіа.")

    files_info = []
    extension_counts = {}

    for msg in messages:
        ext = get_file_extension(msg)
        if ext is None:
            continue
        size = get_file_size(msg)
        files_info.append({"message": msg, "extension": ext, "size": size, "id": msg.id})
        extension_counts[ext] = extension_counts.get(ext, 0) + 1

    if not files_info:
        print("❌ Не знайдено жодного файлу для завантаження.")
        return

    print("\n📊 Статистика за типами файлів:")
    for ext, count in extension_counts.items():
        print(f"  {ext}: {count}")

    print("\n🔽 Що бажаєте завантажити?")
    print("  1 - завантажити всі файли")
    print("  або введіть розширення через пробіл (наприклад: txt mp3 html)")
    choice = input("Ваш вибір: ").strip().lower()

    if choice == "1" or choice == "все":
        files_to_download = files_info
    else:
        extensions = set(choice.split())
        files_to_download = [f for f in files_info if f["extension"].lower() in extensions]
        if not files_to_download:
            print("❌ Не знайдено файлів з такими розширеннями.")
            return

    base_path = input("Введіть шлях до папки, де створити підпапку (залиште порожнім для поточної): ").strip()
    if not base_path:
        base_path = "."
    folder_name = input("Введіть назву папки для збереження: ").strip()
    if not folder_name:
        folder_name = "telegram_downloads"

    target_dir = os.path.join(base_path, folder_name)
    os.makedirs(target_dir, exist_ok=True)
    print(f"📁 Файли будуть збережені в: {target_dir}")

    files_to_actually_download = []
    skipped_existing = 0
    for file_info in files_to_download:
        ext = file_info["extension"]
        ext_folder = os.path.join(target_dir, ext)
        msg = file_info["message"]
        orig_name = get_original_filename(msg)
        if orig_name:
            base, ext_orig = os.path.splitext(orig_name)
            if ext_orig.lstrip(".").lower() != ext.lower():
                filename = f"{base}_{msg.id}.{ext}"
            else:
                filename = f"{base}_{msg.id}{ext_orig}"
        else:
            filename = f"file_{msg.id}.{ext}"
        file_path = os.path.join(ext_folder, filename)

        if os.path.exists(file_path):
            skipped_existing += 1
            continue
        files_to_actually_download.append(file_info)

    if skipped_existing > 0:
        print(f"⏭️ Пропущено {skipped_existing} файлів, які вже існують.")

    if not files_to_actually_download:
        print("✅ Всі файли вже завантажені. Робота завершена.")
        await client.disconnect()
        return

    total_files = len(files_to_actually_download)
    total_size_selected = sum(f["size"] for f in files_to_actually_download)
    size_mb = total_size_selected / (1024 * 1024)
    print(f"📦 Завантаження {total_files} файлів (загальний розмір: {size_mb:.2f} МБ)")

    pbar = tqdm(total=total_size_selected, unit="B", unit_scale=True, desc=f"Файлів: 0/{total_files}")

    sem = asyncio.Semaphore(3)

    tasks = [
        asyncio.create_task(download_file(client, file_info, target_dir, sem, pbar))
        for file_info in files_to_actually_download
    ]

    results = await asyncio.gather(*tasks)
    downloaded_files = sum(1 for r in results if r is True)

    pbar.close()
    print(f"\n✅ Завантаження завершено! Завантажено {downloaded_files} файлів з {total_files}.")

    await client.disconnect()


def bootstrap():
    """Готує середовище: залежності + допоміжні файли. Виконується перед main()."""
    ensure_dependencies()
    files_created = ensure_support_files()
    is_first_run = not CONFIG_FILE.exists()

    if is_first_run or files_created:
        print(FIRST_RUN_WARNING)


if __name__ == "__main__":
    bootstrap()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n⏹️ Перервано користувачем.")
