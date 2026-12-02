"""Безопасная передача контекста работающего приложения в Project Core."""

MAIN_NAMESPACE_KEYS = (
    "client",
    "OWNER_ID",
    "START_TIME",
    "is_owner_event",
    "ALLOWED_CHATS",
    "KNOWN_COMMANDS",
    "RESTRICTED_COMMANDS",
    "WHITELIST_DB",
    "COMMAND_RIGHTS_DB",
)


def build_runtime_context(main_namespace, access_runtime=None):
    if not isinstance(main_namespace, dict):
        raise TypeError("main_namespace должен быть словарём")

    if access_runtime is None:
        access_runtime = main_namespace.get("_access_runtime", {})

    if not isinstance(access_runtime, dict):
        raise TypeError("access_runtime должен быть словарём")

    # Создаём копии, не изменяя исходные словари.
    main_snapshot = {
        key: main_namespace[key]
        for key in MAIN_NAMESPACE_KEYS
        if key in main_namespace
    }

    access_snapshot = dict(access_runtime)

    client = main_snapshot.get("client")
    if client is None:
        client = access_snapshot.get("client")

    owner_id = main_snapshot.get("OWNER_ID")
    if owner_id is None:
        owner_id = access_snapshot.get("OWNER_ID")

    start_time = main_snapshot.get("START_TIME")
    if start_time is None:
        start_time = access_snapshot.get("START_TIME")

    if client is not None:
        access_snapshot.setdefault("client", client)

    if owner_id is not None:
        access_snapshot.setdefault("OWNER_ID", owner_id)

    if start_time is not None:
        access_snapshot.setdefault("START_TIME", start_time)

    return {
        "client": client,
        "OWNER_ID": owner_id,
        "START_TIME": start_time,
        "client_id": getattr(client, "_self_id", None),
        "main_namespace": main_snapshot,
        "access_runtime": access_snapshot,
    }
