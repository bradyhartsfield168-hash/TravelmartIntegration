# -*- coding: utf-8 -*-
"""Тесты резервного копирования и технического журнала. Запуск: python test_backup.py"""
import io, logging, shutil, sqlite3, sys, tempfile
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from app.core.logs import setup_logging, LOG_FILE
from app.services import backup as bk

ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"  [OK] {name}")
    else: fail += 1; print(f"  [FAIL] {name} {extra}")

# Работаем ТОЛЬКО во временных каталогах — реальные база и копии не затрагиваются.
tmp = Path(tempfile.mkdtemp(prefix="portal_backup_"))
tmp2 = Path(tempfile.mkdtemp(prefix="portal_cleanup_"))

print("=== 1. Копия делается ===")
out = bk.make_backup(dest=tmp)
db_copy = out / bk._db_path().name
check("каталог копии создан", out.is_dir(), out)
check("файл базы скопирован", db_copy.is_file())
tables = 0
try:
    con = sqlite3.connect(str(db_copy))
    tables = con.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    con.close()
except Exception as exc:
    print(f"    (ошибка чтения копии: {exc})")
check("копия базы открывается и содержит таблицы", tables > 0, tables)
storage_exists = (bk.BACKEND_DIR / "storage").is_dir()
check("документы заархивированы", (out / "storage.zip").is_file() or not storage_exists)

print("=== 2. Чистка оставляет ровно 14 копий ===")
for i in range(1, 17):
    (tmp2 / f"2026-07-{i:02d}_1200").mkdir()
removed = bk.cleanup(keep=14, dest=tmp2)
left = sorted(p.name for p in tmp2.iterdir())
check("удалено 2 самых старых", removed == 2, removed)
check("осталось 14", len(left) == 14, len(left))
check("удалены именно старые", left[0] == "2026-07-03_1200", left[0])

print("=== 3. Чистка трогает только свои каталоги, файлы не ломает, keep<=0 = хранить все ===")
tmp3 = Path(tempfile.mkdtemp(prefix="portal_cleanup_safe_"))
for i in range(1, 4):
    (tmp3 / f"2026-07-{i:02d}_1200").mkdir()
(tmp3 / "мои_заметки").mkdir()
(tmp3 / "мусорный_файл.txt").write_text("не трогать", encoding="utf-8")
removed = bk.cleanup(keep=1, dest=tmp3)
left = sorted(p.name for p in tmp3.iterdir())
check("посторонний каталог остался, лишние свои удалены", "мои_заметки" in left and removed == 2, (left, removed))
check("файл не удалён и чистку не сломал", "мусорный_файл.txt" in left, left)
removed0 = bk.cleanup(keep=0, dest=tmp3)
left0 = sorted(p.name for p in tmp3.iterdir())
check("keep=0 ничего не удаляет", removed0 == 0 and left0 == left, (removed0, left0))
shutil.rmtree(tmp3, ignore_errors=True)

print("=== 4. Копия атомарна: временный .part не остаётся и не считается копией ===")
tmp4 = Path(tempfile.mkdtemp(prefix="portal_atomic_"))
out4 = bk.make_backup(dest=tmp4)
left4 = sorted(p.name for p in tmp4.iterdir())
check("готовый каталог без .part в имени", ".part" not in out4.name, out4.name)
check("временных .part каталогов не осталось", not any(n.endswith(".part") for n in left4), left4)
check("BACKUP_NAME_RE не пропускает .part", bk.BACKUP_NAME_RE.match(out4.name + ".part") is None)
# повторный запуск в ту же минуту не падает на «каталог уже существует»
out4b = bk.make_backup(dest=tmp4)
check("повторная копия в ту же минуту не падает", out4b.is_dir())
shutil.rmtree(tmp4, ignore_errors=True)

print("=== 5. Возраст самой свежей копии (для пропуска стартовой) ===")
tmp5 = Path(tempfile.mkdtemp(prefix="portal_age_"))
check("копий нет — возраст None", bk._latest_backup_age_hours(dest=tmp5) is None)
(tmp5 / "2020-01-01_0000").mkdir()
age_old = bk._latest_backup_age_hours(dest=tmp5)
check("старая копия — возраст большой (> суток)", age_old is not None and age_old > 24, age_old)
from datetime import datetime as _dt
fresh_name = _dt.now().strftime("%Y-%m-%d_%H%M")
(tmp5 / fresh_name).mkdir()
age_fresh = bk._latest_backup_age_hours(dest=tmp5)
check("свежая копия — возраст меньше часа", age_fresh is not None and age_fresh < 1, age_fresh)
shutil.rmtree(tmp5, ignore_errors=True)

print("=== 6. Журнал пишется в файл ===")
setup_logging()
logging.getLogger("portal.test").warning("проверка журнала")
for h in logging.getLogger().handlers:
    h.flush()
text = LOG_FILE.read_text(encoding="utf-8") if LOG_FILE.exists() else ""
check("строка попала в portal.log", "проверка журнала" in text)

shutil.rmtree(tmp, ignore_errors=True)
shutil.rmtree(tmp2, ignore_errors=True)
print(f"\nИТОГО: OK={ok}, FAIL={fail}")
sys.exit(1 if fail else 0)
