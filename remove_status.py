from pathlib import Path

p = Path("main.py")
s = p.read_text()

start_marker = "# STATUS_MONITOR_V1"
end_marker = "# END STATUS_MONITOR_V1"

start = s.find(start_marker)
end = s.find(end_marker, start)

if start == -1 or end == -1:
    raise SystemExit("❌ Не найдены границы старого статуса. Отмена.")

end += len(end_marker)

block = s[start:end]

diag_start = block.find("# DIAGNOSTICS_V2")
diag_end = block.find("# END DIAGNOSTICS_V2", diag_start)

if diag_start == -1 or diag_end == -1:
    raise SystemExit("❌ DIAGNOSTICS V2 не найдена. Отмена.")

diag_end += len("# END DIAGNOSTICS_V2")

diagnostics = block[diag_start:diag_end]

if "async def diagnostics_command" not in diagnostics:
    raise SystemExit("❌ Функция диагностики не найдена.")

if "status_command" in diagnostics:
    raise SystemExit("❌ Обнаружена зависимость от status_command.")

# Собственный таймер диагностики
diagnostics = diagnostics.replace(
    "STATUS_STARTED",
    "_DIAGNOSTICS_STARTED"
)

replacement = (
    "_DIAGNOSTICS_STARTED = __import__('time').monotonic()\n\n"
    + diagnostics
)

# Удаляем старый статус целиком,
# сохраняя только диагностику.
s = s[:start] + replacement + s[end:]

# Проверяем отсутствие старого обработчика вне блока.
if "status_command" in s:
    raise SystemExit(
        "⚠️ Остались упоминания status_command вне удалённого блока. "
        "Файл записан не был."
    )

p.write_text(s)

print("✅ Команда /status удалена")
print("✅ Функция status_command удалена")
print("✅ DIAGNOSTICS V2 сохранена")
print("✅ Таймер диагностики сохранён")
