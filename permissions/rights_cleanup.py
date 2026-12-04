import sqlite3


def prune_stale_rights(db_path, valid_commands, min_valid=5):
    """Удаляет из command_rights записи о командах, которых больше нет."""
    valid = {str(c).lower() for c in valid_commands}
    if len(valid) < min_valid:
        return []

    with sqlite3.connect(db_path, timeout=10) as db:
        rows = db.execute("SELECT chat_id, command FROM command_rights").fetchall()
        stale = [(chat_id, cmd) for chat_id, cmd in rows if cmd.lower() not in valid]
        for chat_id, cmd in stale:
            db.execute(
                "DELETE FROM command_rights WHERE chat_id=? AND command=?",
                (chat_id, cmd),
            )
    return stale
