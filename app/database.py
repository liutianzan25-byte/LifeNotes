"""本地数据存储层。

所有数据（分组 / 文档 / 图片）都保存在单个 SQLite 文件 ``lifenotes.db`` 中，
因此迁移数据只需要复制这一个文件（或整个数据目录）。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import uuid
import zipfile
from datetime import datetime
from typing import Any, Optional

SCHEMA_VERSION = 5
DB_FILENAME = "lifenotes.db"
ANY_PARENT = object()          # list_folders(parent_id=ANY_PARENT) 表示不筛选父级

IMAGE_URL_PREFIX = "lnimg://"
ROW_URL_PREFIX = "lnrow://"
_IMAGE_RE = re.compile(r"lnimg://([A-Za-z0-9_\-]+)")
_ROW_RE = re.compile(r"lnrow://([A-Za-z0-9_\-]+)")
SET_RE = re.compile(r"lnset://([A-Za-z0-9_\-]+)")


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class DuplicateNameError(Exception):
    """同一文件夹下出现重名。"""


class FolderMoveError(Exception):
    """文件夹移动到了自己或自己的子文件夹里。"""


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = os.path.abspath(db_path)
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = DELETE")
        self._create_schema()

    # ------------------------------------------------------------------ 基础
    def _create_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key   TEXT PRIMARY KEY,
                value TEXT
            );
            CREATE TABLE IF NOT EXISTS groups (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT NOT NULL,
                parent_id  INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notes (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id     INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                title        TEXT NOT NULL DEFAULT '',
                content_html TEXT NOT NULL DEFAULT '',
                content_text TEXT NOT NULL DEFAULT '',
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS images (
                id         TEXT PRIMARY KEY,
                mime       TEXT NOT NULL,
                data       BLOB NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS image_rows (
                id         TEXT PRIMARY KEY,
                note_id    INTEGER,
                data       TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS text_sets (
                id         TEXT PRIMARY KEY,
                note_id    INTEGER,
                title      TEXT NOT NULL DEFAULT '',
                html       TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_notes_group   ON notes(group_id);
            CREATE INDEX IF NOT EXISTS idx_notes_updated ON notes(updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_rows_note     ON image_rows(note_id);
            CREATE INDEX IF NOT EXISTS idx_sets_note     ON text_sets(note_id);
            """
        )
        self._migrate_folder_hierarchy()
        # v4.0 移除标签：旧库把 tags 列和值一起删掉；SQLite 不支持 DROP COLUMN 时
        # 至少清空数据，代码不再读取这一列。
        columns = [r["name"] for r in self.conn.execute("PRAGMA table_info(notes)").fetchall()]
        if "tags" in columns:
            try:
                self.conn.execute("ALTER TABLE notes DROP COLUMN tags")
            except sqlite3.OperationalError:
                self.conn.execute("UPDATE notes SET tags = ''")
        cur.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self.conn.commit()

    def _migrate_folder_hierarchy(self) -> None:
        """把 v6 的扁平分组升级成可以无限嵌套的文件夹。

        旧表的 ``name`` 带全局 UNIQUE 约束，兄弟文件夹无法重名之外的场景也会被限制；
        这里重建 groups 表并保留全部 id，notes.group_id 不需要改动。
        """
        columns = [r["name"] for r in self.conn.execute("PRAGMA table_info(groups)").fetchall()]
        needs_migration = "parent_id" not in columns
        if needs_migration:
            # 结构升级前留一份同目录备份；已有同名备份时不覆盖，保证可回退。
            backup = self.db_path + ".before-v2"
            if os.path.exists(self.db_path) and not os.path.exists(backup):
                try:
                    self.conn.commit()
                    shutil.copy2(self.db_path, backup)
                except OSError:
                    # 备份失败不阻塞升级：数据库本身仍可写，旧版本也已有各自备份。
                    pass
            # PRAGMA foreign_keys 只能在事务外切换。关闭后重建表，最后再把外键打开。
            self.conn.commit()
            self.conn.execute("PRAGMA foreign_keys = OFF")
            try:
                self.conn.executescript(
                    """
                    BEGIN;
                    CREATE TABLE groups_new (
                        id         INTEGER PRIMARY KEY AUTOINCREMENT,
                        name       TEXT NOT NULL,
                        parent_id  INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                        sort_order INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL
                    );
                    INSERT INTO groups_new(id, name, parent_id, sort_order, created_at)
                        SELECT id, name, NULL, sort_order, created_at FROM groups;
                    DROP TABLE groups;
                    ALTER TABLE groups_new RENAME TO groups;
                    COMMIT;
                    """
                )
            finally:
                self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_groups_parent ON groups(parent_id);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_groups_parent_name
                ON groups(COALESCE(parent_id, 0), name COLLATE NOCASE);
            """
        )
        self.conn.commit()


    def close(self) -> None:
        try:
            self.conn.commit()
        finally:
            self.conn.close()

    def commit(self) -> None:
        self.conn.commit()

    def is_empty(self) -> bool:
        return self.conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 0

    # ------------------------------------------------------------- 首次初始化
    def bootstrap_welcome(self) -> int:
        """数据库为空时创建默认分组和一篇使用说明文档，返回文档 id。"""
        if not self.is_empty():
            self._refresh_welcome_hint()
            return -1
        gid = self.create_group("默认分组")
        html, text = _welcome_content()
        return self.create_note(gid, title="欢迎使用 · 生活笔记", html=html, text=text)

    def _refresh_welcome_hint(self) -> None:
        """把旧版自动生成的欢迎文档里的快捷键提示更新为 v4.0 的提示。

        只处理标题和旧提示文字都完全匹配的自动欢迎文档，用户自己改过的笔记不会被碰。
        """
        old_hint = "提示：按 Ctrl+B 加粗，Ctrl+U 加下划线，Ctrl+S 保存，Ctrl+F 查找。"
        new_hint = "提示：Ctrl+S 保存；Ctrl+滚轮 缩放整页。"
        row = self.conn.execute(
            "SELECT id, content_html FROM notes WHERE title = ? AND content_html LIKE ?",
            ("欢迎使用 · 生活笔记", f"%{old_hint}%"),
        ).fetchone()
        if row is None:
            return
        html = (row["content_html"] or "").replace(old_hint, new_hint)
        self.conn.execute(
            "UPDATE notes SET content_html = ?, updated_at = ? WHERE id = ?",
            (html, now_str(), row["id"]),
        )
        self.conn.commit()

    # ------------------------------------------------------------------ 文件夹
    def list_groups(self) -> list[dict]:
        """列出全部文件夹（保留旧名字，供导入导出与兼容代码使用）。"""
        rows = self.conn.execute(
            """
            SELECT g.id, g.name, g.parent_id, g.sort_order, g.created_at,
                   (SELECT COUNT(*) FROM notes n WHERE n.group_id = g.id) AS note_count,
                   (SELECT COUNT(*) FROM groups c WHERE c.parent_id = g.id) AS folder_count
            FROM groups g
            ORDER BY COALESCE(g.parent_id, 0), g.sort_order, g.id
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def list_folders(self, parent_id=ANY_PARENT) -> list[dict]:
        """列出一个目录下的直接子文件夹；parent_id=None 表示根目录。"""
        sql = """
            SELECT g.id, g.name, g.parent_id, g.sort_order, g.created_at,
                   (SELECT COUNT(*) FROM notes n WHERE n.group_id = g.id) AS note_count,
                   (SELECT COUNT(*) FROM groups c WHERE c.parent_id = g.id) AS folder_count
            FROM groups g
        """
        args: list[Any] = []
        if parent_id is not ANY_PARENT:
            if parent_id is None:
                sql += " WHERE g.parent_id IS NULL"
            else:
                sql += " WHERE g.parent_id = ?"
                args.append(int(parent_id))
        sql += " ORDER BY g.sort_order, g.id"
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def get_group(self, group_id: int) -> Optional[dict]:
        row = self.conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
        return dict(row) if row else None

    def get_folder(self, folder_id: int) -> Optional[dict]:
        return self.get_group(folder_id)

    def folder_path(self, folder_id: Optional[int]) -> list[dict]:
        """从根到当前文件夹的路径（不含根伪目录）。"""
        if folder_id is None:
            return []
        path: list[dict] = []
        seen: set[int] = set()
        current = int(folder_id)
        while current and current not in seen:
            seen.add(current)
            row = self.conn.execute(
                "SELECT id, name, parent_id FROM groups WHERE id = ?", (current,)
            ).fetchone()
            if row is None:
                break
            path.append(dict(row))
            current = row["parent_id"]
        path.reverse()
        return path

    def folder_path_text(self, folder_id: Optional[int], sep: str = " / ") -> str:
        return sep.join(item["name"] for item in self.folder_path(folder_id)) or "我的文件"

    def _parent_exists(self, parent_id: Optional[int]) -> bool:
        if parent_id is None:
            return True
        return self.conn.execute("SELECT 1 FROM groups WHERE id = ?", (int(parent_id),)).fetchone() is not None

    def _find_sibling(self, name: str, parent_id: Optional[int],
                      exclude_id: Optional[int] = None) -> Optional[int]:
        sql = ("SELECT id FROM groups WHERE name = ? COLLATE NOCASE "
               "AND COALESCE(parent_id, 0) = COALESCE(?, 0)")
        args: list[Any] = [name, parent_id]
        if exclude_id is not None:
            sql += " AND id <> ?"
            args.append(int(exclude_id))
        row = self.conn.execute(sql, args).fetchone()
        return int(row["id"]) if row else None

    def create_group(self, name: str, parent_id: Optional[int] = None) -> int:
        name = (name or "").strip()
        if not name:
            raise DuplicateNameError("文件夹名称不能为空")
        if not self._parent_exists(parent_id):
            raise DuplicateNameError("上一级文件夹不存在")
        if self._find_sibling(name, parent_id):
            raise DuplicateNameError(f"这个位置已经有“{name}”文件夹")
        if parent_id is None:
            order = self.conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM groups WHERE parent_id IS NULL"
            ).fetchone()[0]
        else:
            order = self.conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM groups WHERE parent_id = ?",
                (int(parent_id),),
            ).fetchone()[0]
        cur = self.conn.execute(
            "INSERT INTO groups(name, parent_id, sort_order, created_at) VALUES(?, ?, ?, ?)",
            (name, parent_id, order, now_str()),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def create_folder(self, name: str, parent_id: Optional[int] = None) -> int:
        return self.create_group(name, parent_id)

    def rename_group(self, group_id: int, name: str) -> None:
        name = (name or "").strip()
        if not name:
            raise DuplicateNameError("文件夹名称不能为空")
        group = self.get_group(group_id)
        if not group:
            raise DuplicateNameError("文件夹不存在")
        if self._find_sibling(name, group["parent_id"], exclude_id=group_id):
            raise DuplicateNameError(f"这个位置已经有“{name}”文件夹")
        self.conn.execute("UPDATE groups SET name = ? WHERE id = ?", (name, group_id))
        self.conn.commit()

    def descendant_folder_ids(self, folder_id: int, include_self: bool = False) -> set[int]:
        result: set[int] = {int(folder_id)} if include_self else set()
        frontier = [int(folder_id)]
        while frontier:
            current = frontier.pop()
            rows = self.conn.execute(
                "SELECT id FROM groups WHERE parent_id = ?", (current,)
            ).fetchall()
            for row in rows:
                child = int(row["id"])
                if child not in result:
                    result.add(child)
                    frontier.append(child)
        return result

    def can_move_folder(self, folder_id: int, parent_id: Optional[int]) -> bool:
        if int(folder_id) == (int(parent_id) if parent_id is not None else -1):
            return False
        if parent_id is not None and not self._parent_exists(parent_id):
            return False
        if parent_id is not None and int(parent_id) in self.descendant_folder_ids(folder_id):
            return False
        return True

    def move_folder(self, folder_id: int, parent_id: Optional[int]) -> None:
        group = self.get_group(folder_id)
        if not group:
            raise FolderMoveError("文件夹不存在")
        if not self.can_move_folder(folder_id, parent_id):
            raise FolderMoveError("不能把文件夹移动到它自己或它的子文件夹里")
        if self._find_sibling(group["name"], parent_id, exclude_id=folder_id):
            raise DuplicateNameError(f"目标位置已经有“{group['name']}”文件夹")
        if parent_id is None:
            order = self.conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM groups WHERE parent_id IS NULL"
            ).fetchone()[0]
        else:
            order = self.conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM groups WHERE parent_id = ?",
                (int(parent_id),),
            ).fetchone()[0]
        self.conn.execute(
            "UPDATE groups SET parent_id = ?, sort_order = ? WHERE id = ?",
            (parent_id, order, folder_id),
        )
        self.conn.commit()

    def delete_group(self, group_id: int) -> None:
        """删除文件夹：里面的文档和子文件夹移到上一级，绝不删除内容。"""
        group = self.get_group(group_id)
        if not group:
            return
        parent_id = group.get("parent_id")
        for child in self.list_folders(group_id):
            name = child.get("name") or "未命名文件夹"
            unique = name
            index = 2
            while self._find_sibling(unique, parent_id, exclude_id=int(child["id"])):
                unique = f"{name} ({index})"
                index += 1
            self.conn.execute(
                "UPDATE groups SET parent_id = ?, name = ?, sort_order = ? WHERE id = ?",
                (parent_id, unique, int(child.get("sort_order") or 0), int(child["id"])),
            )
        self.conn.execute("UPDATE notes SET group_id = ? WHERE group_id = ?",
                          (parent_id, group_id))
        self.conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
        self.conn.commit()

    def count_folders(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM groups").fetchone()[0])


    # ------------------------------------------------------------------ 文档
    def create_note(self, group_id: Optional[int], title: str = "",
                    html: str = "", text: str = "") -> int:
        ts = now_str()
        cur = self.conn.execute(
            """INSERT INTO notes(group_id, title, content_html, content_text, created_at, updated_at)
               VALUES(?, ?, ?, ?, ?, ?)""",
            (group_id, title or "未命名文档", html, text, ts, ts),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def get_note(self, note_id: int) -> Optional[dict]:
        row = self.conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        if not row:
            return None
        note = dict(row)
        note["group_name"] = None
        note["folder_path"] = "我的文件"
        if note["group_id"] is not None:
            path = self.folder_path(int(note["group_id"]))
            if path:
                note["group_name"] = path[-1]["name"]
                note["folder_path"] = " / ".join(item["name"] for item in path)
        return note

    def update_note(self, note_id: int, title: str, html: str, text: str) -> None:
        self.conn.execute(
            """UPDATE notes SET title = ?, content_html = ?, content_text = ?, updated_at = ?
               WHERE id = ?""",
            (title, html, text, now_str(), note_id),
        )
        self.conn.commit()

    def delete_note(self, note_id: int) -> None:
        self.conn.execute("DELETE FROM image_rows WHERE note_id = ?", (note_id,))
        self.conn.execute("DELETE FROM text_sets WHERE note_id = ?", (note_id,))
        self.conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        self.conn.commit()

    def move_note(self, note_id: int, group_id: Optional[int]) -> None:
        if group_id is not None and not self._parent_exists(group_id):
            raise FolderMoveError("目标文件夹不存在")
        self.conn.execute(
            "UPDATE notes SET group_id = ?, updated_at = ? WHERE id = ?",
            (group_id, now_str(), note_id),
        )
        self.conn.commit()

    def list_notes(self, group_id: Optional[int] = None, ungrouped: bool = False,
                   root_only: bool = False) -> list[dict]:
        sql = """SELECT id, group_id, title, created_at, updated_at,
                        SUBSTR(content_text, 1, 300) AS snippet,
                        LENGTH(content_text) AS text_len
                 FROM notes"""
        args: list[Any] = []
        if root_only:
            sql += " WHERE group_id IS NULL"
        elif ungrouped:
            sql += " WHERE group_id IS NULL"
        elif group_id is not None:
            sql += " WHERE group_id = ?"
            args.append(group_id)
        sql += " ORDER BY updated_at DESC, id DESC"
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def list_notes_in_tree(self, folder_id: Optional[int]) -> list[dict]:
        """文件夹（含所有子文件夹）里的文档；folder_id=None 返回全部文档。"""
        if folder_id is None:
            return self.list_notes()
        ids = self.descendant_folder_ids(folder_id, include_self=True)
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        sql = f"""SELECT id, group_id, title, created_at, updated_at,
                         SUBSTR(content_text, 1, 300) AS snippet,
                         LENGTH(content_text) AS text_len
                  FROM notes WHERE group_id IN ({placeholders})
                  ORDER BY updated_at DESC, id DESC"""
        args = [int(i) for i in ids]
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def folder_note_count(self, folder_id: Optional[int], recursive: bool = False) -> int:
        if folder_id is None:
            return self.count_notes() if recursive else self.count_ungrouped()
        if not recursive:
            return int(self.conn.execute(
                "SELECT COUNT(*) FROM notes WHERE group_id = ?", (int(folder_id),)
            ).fetchone()[0])
        ids = self.descendant_folder_ids(folder_id, include_self=True)
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        return int(self.conn.execute(
            f"SELECT COUNT(*) FROM notes WHERE group_id IN ({placeholders})",
            [int(i) for i in ids],
        ).fetchone()[0])

    def note_folder_text(self, note: dict) -> str:
        group_id = note.get("group_id")
        if group_id is None:
            return "我的文件"
        return self.folder_path_text(int(group_id))

    def count_ungrouped(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM notes WHERE group_id IS NULL").fetchone()[0])

    def count_notes(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0])

    # ------------------------------------------------------------------ 搜索
    def search(self, query: str, folder_id: Optional[int] = None,
               recursive: bool = True) -> list[dict]:
        """全局搜索：标题、正文、文字集内容；可限定某个文件夹范围。"""
        q = (query or "").strip()
        if not q:
            return []
        esc = _like_escape(q)
        like = f"%{esc}%"
        sql = """SELECT id, group_id, title, content_text, updated_at
                  FROM notes
                 WHERE (title LIKE ? ESCAPE '\\' OR content_text LIKE ? ESCAPE '\\'
                        OR EXISTS(SELECT 1 FROM text_sets s WHERE s.note_id = notes.id
                                  AND s.html LIKE ? ESCAPE '\\'))"""
        args: list[Any] = [like, like, like]
        if folder_id is not None:
            ids = self.descendant_folder_ids(folder_id, include_self=True) if recursive \
                else {int(folder_id)}
            if not ids:
                return []
            placeholders = ",".join("?" for _ in ids)
            sql += f" AND group_id IN ({placeholders})"
            args.extend(int(i) for i in ids)
        sql += " ORDER BY updated_at DESC, id DESC"
        results = []
        for row in self.conn.execute(sql, args).fetchall():
            d = dict(row)
            d["snippet"] = make_snippet(d.get("content_text") or "", q)
            d["title_hit"] = q.lower() in (d["title"] or "").lower()
            d["folder_path"] = self.note_folder_text(d)
            results.append(d)
        results.sort(key=lambda d: (not d["title_hit"],))
        return results

    # ------------------------------------------------------------------ 图片
    def add_image(self, mime: str, data: bytes) -> str:
        img_id = uuid.uuid4().hex
        self.conn.execute(
            "INSERT INTO images(id, mime, data, created_at) VALUES(?, ?, ?, ?)",
            (img_id, mime or "image/png", sqlite3.Binary(data), now_str()),
        )
        self.conn.commit()
        return img_id

    def get_image(self, image_id: str) -> Optional[tuple[str, bytes]]:
        row = self.conn.execute("SELECT mime, data FROM images WHERE id = ?", (image_id,)).fetchone()
        if not row:
            return None
        return row["mime"], bytes(row["data"])

    def image_count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM images").fetchone()[0])

    def referenced_image_ids(self) -> set[str]:
        """被文档正文或图片行引用到的图片 id。"""
        ids: set[str] = set()
        for row in self.conn.execute("SELECT content_html FROM notes").fetchall():
            ids.update(_IMAGE_RE.findall(row["content_html"] or ""))
        for row in self.conn.execute("SELECT data FROM image_rows").fetchall():
            try:
                payload = json.loads(row["data"] or "{}")
            except ValueError:
                continue
            for item in payload.get("items", []):
                if item.get("type") == "image" and item.get("id"):
                    ids.add(str(item["id"]))
        return ids

    def gc_images(self) -> int:
        used = self.referenced_image_ids()
        rows = self.conn.execute("SELECT id FROM images").fetchall()
        dead = [r["id"] for r in rows if r["id"] not in used]
        for img_id in dead:
            self.conn.execute("DELETE FROM images WHERE id = ?", (img_id,))
        self.conn.commit()
        return len(dead)

    # ---------------------------------------------------------------- 图片行
    def create_image_row(self, note_id: Optional[int], data: dict) -> str:
        row_id = uuid.uuid4().hex
        self.conn.execute(
            "INSERT INTO image_rows(id, note_id, data, updated_at) VALUES(?, ?, ?, ?)",
            (row_id, note_id, json.dumps(data, ensure_ascii=False), now_str()),
        )
        self.conn.commit()
        return row_id

    def get_image_row(self, row_id: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT id, note_id, data FROM image_rows WHERE id = ?", (row_id,)
        ).fetchone()
        if not row:
            return None
        try:
            payload = json.loads(row["data"] or "{}")
        except ValueError:
            payload = {}
        payload.setdefault("items", [])
        payload["id"] = row["id"]
        payload["note_id"] = row["note_id"]
        return payload

    def update_image_row(self, row_id: str, data: dict, note_id: Optional[int] = None) -> None:
        if note_id is not None:
            self.conn.execute(
                "UPDATE image_rows SET data = ?, note_id = ?, updated_at = ? WHERE id = ?",
                (json.dumps(data, ensure_ascii=False), note_id, now_str(), row_id),
            )
        else:
            self.conn.execute(
                "UPDATE image_rows SET data = ?, updated_at = ? WHERE id = ?",
                (json.dumps(data, ensure_ascii=False), now_str(), row_id),
            )
        self.conn.commit()

    def delete_image_row(self, row_id: str) -> None:
        self.conn.execute("DELETE FROM image_rows WHERE id = ?", (row_id,))
        self.conn.commit()

    def referenced_row_ids(self) -> set[str]:
        ids: set[str] = set()
        for row in self.conn.execute("SELECT content_html FROM notes").fetchall():
            ids.update(_ROW_RE.findall(row["content_html"] or ""))
        return ids

    def gc_rows(self) -> int:
        """删除没有被任何文档引用的图片行。"""
        used = self.referenced_row_ids()
        rows = self.conn.execute("SELECT id FROM image_rows").fetchall()
        dead = [r["id"] for r in rows if r["id"] not in used]
        for row_id in dead:
            self.conn.execute("DELETE FROM image_rows WHERE id = ?", (row_id,))
        self.conn.commit()
        return len(dead)

    def row_count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM image_rows").fetchone()[0])

    # ---------------------------------------------------------------- 文字集
    def create_text_set(self, note_id: Optional[int], title: str, html: str) -> str:
        set_id = uuid.uuid4().hex
        stamp = now_str()
        self.conn.execute(
            "INSERT INTO text_sets(id, note_id, title, html, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (set_id, note_id, title or "", html or "", stamp, stamp),
        )
        self.conn.commit()
        return set_id

    def get_text_set(self, set_id: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT id, note_id, title, html FROM text_sets WHERE id = ?", (set_id,)
        ).fetchone()
        return dict(row) if row else None

    def update_text_set(self, set_id: str, title: str, html: str,
                        note_id: Optional[int] = None) -> None:
        if note_id is not None:
            self.conn.execute(
                "UPDATE text_sets SET title = ?, html = ?, note_id = ?, updated_at = ? WHERE id = ?",
                (title or "", html or "", note_id, now_str(), set_id),
            )
        else:
            self.conn.execute(
                "UPDATE text_sets SET title = ?, html = ?, updated_at = ? WHERE id = ?",
                (title or "", html or "", now_str(), set_id),
            )
        self.conn.commit()

    def delete_text_set(self, set_id: str) -> None:
        self.conn.execute("DELETE FROM text_sets WHERE id = ?", (set_id,))
        self.conn.commit()

    def referenced_text_set_ids(self) -> set[str]:
        ids: set[str] = set()
        for row in self.conn.execute("SELECT content_html FROM notes").fetchall():
            ids.update(SET_RE.findall(row["content_html"] or ""))
        return ids

    def gc_text_sets(self) -> int:
        """删除没有被任何文档引用的文字集。"""
        used = self.referenced_text_set_ids()
        rows = self.conn.execute("SELECT id FROM text_sets").fetchall()
        dead = [r["id"] for r in rows if r["id"] not in used]
        for set_id in dead:
            self.conn.execute("DELETE FROM text_sets WHERE id = ?", (set_id,))
        self.conn.commit()
        return len(dead)

    def text_set_count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM text_sets").fetchone()[0])

    # -------------------------------------------------------------- 统计/导出
    def stats(self) -> dict:
        return {
            "notes": self.count_notes(),
            "groups": len(self.list_groups()),
            "folders": self.count_folders(),
            "images": self.image_count(),
            "rows": self.row_count(),
            "sets": self.text_set_count(),
            "db_path": self.db_path,
            "db_size": os.path.getsize(self.db_path) if os.path.exists(self.db_path) else 0,
        }

    def export_data(self) -> dict:
        import base64

        groups = self.list_groups()
        notes = []
        for row in self.conn.execute("SELECT * FROM notes ORDER BY id").fetchall():
            n = dict(row)
            notes.append(n)
        images = {}
        for row in self.conn.execute("SELECT id, mime, data FROM images").fetchall():
            images[row["id"]] = {
                "mime": row["mime"],
                "data_base64": base64.b64encode(bytes(row["data"])).decode("ascii"),
            }
        image_rows = {}
        for row in self.conn.execute("SELECT id, note_id, data FROM image_rows").fetchall():
            try:
                payload = json.loads(row["data"] or "{}")
            except ValueError:
                payload = {}
            image_rows[row["id"]] = {"note_id": row["note_id"], "data": payload}
        text_sets = {}
        for row in self.conn.execute(
            "SELECT id, note_id, title, html FROM text_sets"
        ).fetchall():
            text_sets[row["id"]] = {
                "note_id": row["note_id"],
                "title": row["title"],
                "html": row["html"],
            }
        return {
            "app": "LifeNotes",
            "schema_version": SCHEMA_VERSION,
            "exported_at": now_str(),
            "groups": groups,
            "notes": notes,
            "images": images,
            "image_rows": image_rows,
            "text_sets": text_sets,
        }

    def export_json(self, path: str) -> str:
        payload = self.export_data()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        return path

    def import_data(self, payload: dict, mode: str = "merge") -> dict:
        import base64

        if not isinstance(payload, dict) or "notes" not in payload:
            raise ValueError("文件格式不正确：缺少 notes 字段")
        created_notes = 0
        created_groups = 0
        old_to_new: dict[Any, Optional[int]] = {}
        with self.conn:
            if mode == "replace":
                self.conn.execute("DELETE FROM notes")
                self.conn.execute("DELETE FROM groups")
                self.conn.execute("DELETE FROM images")
                self.conn.execute("DELETE FROM image_rows")
                self.conn.execute("DELETE FROM text_sets")

            # 文件夹按父子顺序落库。旧版 JSON 没有 parent_id，会全部落在根目录。
            payload_groups = [dict(g) for g in payload.get("groups", []) if isinstance(g, dict)]
            old_ids = {g.get("id") for g in payload_groups if g.get("id") is not None}
            pending = [g for g in payload_groups if (g.get("name") or "").strip()]
            while pending:
                progressed = False
                remaining = []
                for g in pending:
                    old_parent = g.get("parent_id")
                    if old_parent is not None and old_parent in old_ids \
                            and old_parent not in old_to_new:
                        remaining.append(g)
                        continue
                    parent_new = old_to_new.get(old_parent) if old_parent is not None else None
                    if parent_new is None:
                        parent_new = None
                    name = (g.get("name") or "").strip()
                    existing = self._find_sibling(name, parent_new)
                    if existing is not None:
                        new_id = existing
                    else:
                        if parent_new is None:
                            order = self.conn.execute(
                                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM groups "
                                "WHERE parent_id IS NULL"
                            ).fetchone()[0]
                        else:
                            order = self.conn.execute(
                                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM groups "
                                "WHERE parent_id = ?", (parent_new,)
                            ).fetchone()[0]
                        cur = self.conn.execute(
                            "INSERT INTO groups(name, parent_id, sort_order, created_at) "
                            "VALUES(?, ?, ?, ?)",
                            (name, parent_new, int(g.get("sort_order") or order),
                             g.get("created_at") or now_str()),
                        )
                        new_id = int(cur.lastrowid)
                        created_groups += 1
                    old_to_new[g.get("id")] = new_id
                    progressed = True
                if not progressed:
                    # 数据里有环 / 父级缺失：剩余文件夹全部放到根目录，确保能导入。
                    for g in remaining:
                        name = (g.get("name") or "").strip()
                        existing = self._find_sibling(name, None)
                        if existing is None:
                            order = self.conn.execute(
                                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM groups "
                                "WHERE parent_id IS NULL"
                            ).fetchone()[0]
                            cur = self.conn.execute(
                                "INSERT INTO groups(name, parent_id, sort_order, created_at) "
                                "VALUES(?, NULL, ?, ?)",
                                (name, int(g.get("sort_order") or order),
                                 g.get("created_at") or now_str()),
                            )
                            existing = int(cur.lastrowid)
                            created_groups += 1
                        old_to_new[g.get("id")] = existing
                    break
                pending = remaining

            for img_id, img in (payload.get("images") or {}).items():
                data = base64.b64decode(img.get("data_base64", ""))
                self.conn.execute(
                    "INSERT OR REPLACE INTO images(id, mime, data, created_at) VALUES(?, ?, ?, ?)",
                    (img_id, img.get("mime", "image/png"), sqlite3.Binary(data), now_str()),
                )

            for row_id, row in (payload.get("image_rows") or {}).items():
                self.conn.execute(
                    "INSERT OR REPLACE INTO image_rows(id, note_id, data, updated_at) "
                    "VALUES(?, ?, ?, ?)",
                    (row_id, row.get("note_id"), json.dumps(row.get("data") or {},
                                                            ensure_ascii=False), now_str()),
                )

            for set_id, entry in (payload.get("text_sets") or {}).items():
                stamp = now_str()
                self.conn.execute(
                    "INSERT OR REPLACE INTO text_sets(id, note_id, title, html, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?)",
                    (set_id, entry.get("note_id"), entry.get("title") or "",
                     entry.get("html") or "", stamp, stamp),
                )

            for note in payload.get("notes", []):
                raw_gid = note.get("group_id")
                gname = note.get("group_name")
                gid = old_to_new.get(raw_gid) if raw_gid is not None else None
                if gid is None and gname:
                    row = self.conn.execute(
                        "SELECT id FROM groups WHERE name = ? COLLATE NOCASE ORDER BY id LIMIT 1",
                        (gname,),
                    ).fetchone()
                    gid = int(row["id"]) if row else None
                title = note.get("title") or "未命名文档"
                if mode == "merge":
                    exists = self.conn.execute(
                        "SELECT id FROM notes WHERE title = ? AND content_text = ?",
                        (title, note.get("content_text", "")),
                    ).fetchone()
                    if exists:
                        continue
                self.conn.execute(
                    """INSERT INTO notes(group_id, title, content_html, content_text,
                                         created_at, updated_at)
                       VALUES(?, ?, ?, ?, ?, ?)""",
                    (gid, title, note.get("content_html", ""), note.get("content_text", ""),
                     note.get("created_at") or now_str(), note.get("updated_at") or now_str()),
                )
                created_notes += 1
        return {"notes": created_notes, "groups": created_groups,
                "folders": created_groups, "mode": mode}

    def backup_zip(self, zip_path: str) -> str:
        """把数据库和一份 JSON 快照一起打包，便于备份/迁移。"""
        self.conn.commit()
        json_path = os.path.join(os.path.dirname(self.db_path), "_backup_snapshot.json")
        self.export_json(json_path)
        try:
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(self.db_path, DB_FILENAME)
                zf.write(json_path, "lifenotes_export.json")
                zf.writestr(
                    "README_迁移说明.txt",
                    "LifeNotes 数据备份\r\n"
                    "==================\r\n"
                    "1) lifenotes.db 是完整数据库（分组、文档、图片全在里面）。\r\n"
                    "   把它放到任意目录，然后让程序指向该目录即可完成迁移。\r\n"
                    "2) lifenotes_export.json 是可读的 JSON 快照，可在“数据 -> 导入数据”中恢复。\r\n",
                )
        finally:
            if os.path.exists(json_path):
                os.remove(json_path)
        return zip_path


def make_snippet(text: str, query: str, width: int = 70) -> str:
    if not text:
        return ""
    flat = re.sub(r"\s+", " ", text)
    idx = flat.lower().find(query.lower())
    if idx < 0:
        return flat[: width * 2] + ("…" if len(flat) > width * 2 else "")
    start = max(0, idx - width)
    end = min(len(flat), idx + len(query) + width)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(flat) else ""
    return f"{prefix}{flat[start:end]}{suffix}"


def _welcome_content() -> tuple[str, str]:
    text = (
        "欢迎使用「生活笔记」\n"
        "1. 点左侧的分组，就会在编辑区左侧弹出该分组的文档列表；点文档即可打开。\n"
        "2. 上方工具栏可以做粗体、下划线，以及黑 / 红 / 蓝 / 绿四种文字颜色。\n"
        "3. “插入表格”“插入图片”可以在正文任意位置插入；表格单元格内也能插入图片。\n"
        "4. 左上角搜索框会同时查找标题、正文和文字集内容，结果显示在文档列表浮层里。\n"
        "5. 所有内容都保存在本地数据目录的 lifenotes.db 文件中，复制该文件即可迁移。\n"
    )
    html = (
        "<h2>欢迎使用「生活笔记」</h2>"
        "<p><b>这是一个完全本地的生活记录与经验笔记软件。</b></p>"
        "<ol>"
        "<li>左侧按<b>分组</b>整理文档；<b>点分组即可查看该分组的文档列表</b>。</li>"
        "<li>工具栏支持<b>粗体</b>、<u>下划线</u>与"
        "<span style=\"color:#000000;\">黑</span> / "
        "<span style=\"color:#d0021b;\">红</span> / "
        "<span style=\"color:#1a73e8;\">蓝</span> / "
        "<span style=\"color:#1e8e3e;\">绿</span> 四种颜色。</li>"
        "<li>可以插入表格与图片，<b>表格单元格内同样可以插入图片</b>。</li>"
        "<li>左上角搜索框会同时查找<b>标题、正文和文字集内容</b>。</li>"
        "<li>数据全部保存在本地，复制数据目录即可迁移到另一台电脑。</li>"
        "</ol>"
        "<p><u>提示：Ctrl+S 保存；Ctrl+滚轮 缩放整页。</u></p>"
    )
    return html, text
