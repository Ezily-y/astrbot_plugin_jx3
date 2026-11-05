"""One scope policy for shared plugin data; never rewrite message destinations."""

from typing import Any


class SessionScope:
    SHARED = "__jx3_shared__"

    def __init__(self, sql, config: dict | None = None):
        self.sql = sql
        self.config = config if config is not None else {}

    @property
    def isolated(self) -> bool:
        return self.config.get("session_isolation", True) is not False

    def key(self, session_id: Any) -> str:
        value = str(session_id or "").strip()
        if not value or len(value) > 512:
            raise ValueError("会话 ID 不能为空且不能超过 512 个字符")
        return value if self.isolated else self.SHARED

    async def owner(self, table: str, record_id: Any, session_id: Any) -> str:
        """Resolve the stored owner so old records remain usable without migration."""
        if table not in {"raid_teams", "bilei"}:
            raise ValueError("不支持的数据范围")
        value = str(session_id or "").strip()
        self.key(value)
        if self.isolated:
            return value
        row = await self.sql.fetch_one(
            f"SELECT session_id FROM {table} WHERE id=?", (record_id,)
        )
        return str(row["session_id"]) if row else value
