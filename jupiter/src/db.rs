//! SQLite storage layer. Schema v5 is intentionally byte-for-byte compatible
//! with LifeNotes 2.x, so users can switch between both builds on the same DB.

use anyhow::{Context, Result, anyhow, bail};
use base64::Engine;
use chrono::Local;
use rusqlite::{Connection, OptionalExtension, params, types::ValueRef};
use serde_json::{Map, Value, json};
use std::collections::{HashMap, HashSet, VecDeque};
use std::fs;
use std::path::{Path, PathBuf};

pub const SCHEMA_VERSION: i64 = 5;

pub fn now_str() -> String {
    Local::now().format("%Y-%m-%d %H:%M:%S").to_string()
}

pub fn new_id() -> String {
    uuid::Uuid::new_v4().simple().to_string()
}

pub fn strip_html(html: &str) -> String {
    let mut out = String::new();
    let lower = html.to_ascii_lowercase();
    let bytes = html.as_bytes();
    let mut i = 0usize;
    while i < html.len() {
        if bytes[i] == b'<' {
            let Some(rel_end) = html[i..].find('>') else { break; };
            let end = i + rel_end;
            let inside = lower[i + 1..end].trim();
            let closing = inside.starts_with('/');
            let name: String = inside
                .trim_start_matches('/')
                .chars()
                .take_while(|c| c.is_ascii_alphanumeric() || *c == '!' || *c == '-')
                .collect::<String>()
                .to_ascii_lowercase();
            // Skip the *contents* of non-visible elements (legacy Qt HTML carries a
            // large <style> block in its <head>; copying it into excerpts looks terrible).
            if !closing && matches!(name.as_str(), "style" | "script" | "head" | "title") {
                let closing_tag = format!("</{name}");
                if let Some(rel_close) = lower[end + 1..].find(&closing_tag) {
                    let close_start = end + 1 + rel_close;
                    if let Some(rel_gt) = html[close_start..].find('>') {
                        i = close_start + rel_gt + 1;
                        continue;
                    }
                }
                break;
            }
            if name == "br" || name == "p" || name == "div" || name == "li" || name == "tr" || name.starts_with('h') || name == "blockquote" {
                if !out.ends_with(' ') && !out.is_empty() { out.push(' '); }
            }
            i = end + 1;
        } else {
            let next = html[i..].find('<').map(|p| i + p).unwrap_or(html.len());
            out.push_str(&html[i..next]);
            i = next;
        }
    }
    let out = out
        .replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", "\"")
        .replace("&#39;", "'");
    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

pub struct Db {
    pub conn: Connection,
    pub path: PathBuf,
}

fn table_columns(conn: &Connection, table: &str) -> Result<Vec<String>> {
    let mut stmt = conn.prepare(&format!("PRAGMA table_info({table})"))?;
    let cols = stmt
        .query_map([], |r| r.get::<_, String>(1))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(cols)
}

impl Db {
    pub fn open(path: &Path) -> Result<Self> {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent).with_context(|| format!("无法创建目录 {}", parent.display()))?;
        }
        let existed = path.exists();
        let conn = Connection::open(path).with_context(|| format!("无法打开数据库 {}", path.display()))?;
        conn.busy_timeout(std::time::Duration::from_secs(5))?;
        conn.pragma_update(None, "foreign_keys", "ON")?;
        let _ = conn.query_row("PRAGMA journal_mode=DELETE", [], |r| r.get::<_, String>(0));

        let groups_exists: bool = conn
            .query_row("SELECT 1 FROM sqlite_master WHERE type='table' AND name='groups'", [], |_| Ok(true))
            .optional()?
            .unwrap_or(false);
        if groups_exists {
            let cols = table_columns(&conn, "groups")?;
            if !cols.iter().any(|c| c == "parent_id") {
                if existed {
                    let backup = PathBuf::from(format!("{}.before-v2", path.display()));
                    if !backup.exists() {
                        let _ = fs::copy(path, &backup);
                    }
                }
                conn.execute_batch(
                    "PRAGMA foreign_keys = OFF;
                     BEGIN;
                     CREATE TABLE groups_new (
                         id INTEGER PRIMARY KEY AUTOINCREMENT,
                         name TEXT NOT NULL,
                         parent_id INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                         sort_order INTEGER NOT NULL DEFAULT 0,
                         created_at TEXT NOT NULL
                     );
                     INSERT INTO groups_new(id,name,parent_id,sort_order,created_at)
                         SELECT id,name,NULL,sort_order,created_at FROM groups;
                     DROP TABLE groups;
                     ALTER TABLE groups_new RENAME TO groups;
                     COMMIT;
                     PRAGMA foreign_keys = ON;",
                )?;
            }
        }

        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
             CREATE TABLE IF NOT EXISTS groups (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 name TEXT NOT NULL,
                 parent_id INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                 sort_order INTEGER NOT NULL DEFAULT 0,
                 created_at TEXT NOT NULL
             );
             CREATE TABLE IF NOT EXISTS notes (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 group_id INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                 title TEXT NOT NULL DEFAULT '',
                 content_html TEXT NOT NULL DEFAULT '',
                 content_text TEXT NOT NULL DEFAULT '',
                 created_at TEXT NOT NULL,
                 updated_at TEXT NOT NULL
             );
             CREATE TABLE IF NOT EXISTS images (
                 id TEXT PRIMARY KEY,
                 mime TEXT NOT NULL,
                 data BLOB NOT NULL,
                 created_at TEXT NOT NULL
             );
             CREATE TABLE IF NOT EXISTS image_rows (
                 id TEXT PRIMARY KEY,
                 note_id INTEGER,
                 data TEXT NOT NULL,
                 updated_at TEXT NOT NULL
             );
             CREATE TABLE IF NOT EXISTS text_sets (
                 id TEXT PRIMARY KEY,
                 note_id INTEGER,
                 title TEXT NOT NULL DEFAULT '',
                 html TEXT NOT NULL DEFAULT '',
                 created_at TEXT NOT NULL,
                 updated_at TEXT NOT NULL
             );
             CREATE TABLE IF NOT EXISTS edit_records (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 note_id INTEGER NOT NULL,
                 edited_at TEXT NOT NULL,
                 description TEXT NOT NULL DEFAULT '',
                 created_at TEXT NOT NULL,
                 updated_at TEXT NOT NULL
             );
             CREATE INDEX IF NOT EXISTS idx_notes_group ON notes(group_id);
             CREATE INDEX IF NOT EXISTS idx_notes_updated ON notes(updated_at DESC);
             CREATE INDEX IF NOT EXISTS idx_rows_note ON image_rows(note_id);
             CREATE INDEX IF NOT EXISTS idx_sets_note ON text_sets(note_id);
             CREATE INDEX IF NOT EXISTS idx_groups_parent ON groups(parent_id);
             CREATE UNIQUE INDEX IF NOT EXISTS idx_groups_parent_name
                 ON groups(COALESCE(parent_id, 0), name COLLATE NOCASE);",
        )?;

        // v3.1.0 shipped a single-record edit_records table keyed by note_id.
        // v3.1.1 allows several edit times per note; migrate that table in place
        // (keeping any existing record) by rebuilding it with an auto id.
        let edit_cols = table_columns(&conn, "edit_records")?;
        if !edit_cols.iter().any(|c| c == "id") {
            conn.execute_batch(
                "BEGIN IMMEDIATE;
                 ALTER TABLE edit_records RENAME TO edit_records_single_old;
                 CREATE TABLE edit_records (
                     id INTEGER PRIMARY KEY AUTOINCREMENT,
                     note_id INTEGER NOT NULL,
                     edited_at TEXT NOT NULL,
                     description TEXT NOT NULL DEFAULT '',
                     created_at TEXT NOT NULL,
                     updated_at TEXT NOT NULL
                 );
                 INSERT INTO edit_records(note_id,edited_at,description,created_at,updated_at)
                     SELECT note_id,edited_at,description,created_at,updated_at FROM edit_records_single_old;
                 DROP TABLE edit_records_single_old;
                 COMMIT;",
            ).context("升级编辑时间记录表失败")?;
        }
        conn.execute("CREATE INDEX IF NOT EXISTS idx_edit_records_note ON edit_records(note_id)", [])?;

        // Old versions used a tag column that is no longer part of the schema.
        let note_cols = table_columns(&conn, "notes")?;
        if note_cols.iter().any(|c| c == "tags") {
            let _ = conn.execute("ALTER TABLE notes DROP COLUMN tags", []);
        }
        conn.execute(
            "INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version',?)",
            params![SCHEMA_VERSION.to_string()],
        )?;
        Ok(Self { conn, path: path.to_path_buf() })
    }

    pub fn ensure_welcome(&mut self) -> Result<Option<i64>> {
        let count: i64 = self.conn.query_row("SELECT COUNT(*) FROM notes", [], |r| r.get(0))?;
        if count > 0 {
            return Ok(None);
        }
        let group_count: i64 = self.conn.query_row("SELECT COUNT(*) FROM groups", [], |r| r.get(0))?;
        let gid = if group_count == 0 {
            let stamp = now_str();
            self.conn.execute(
                "INSERT INTO groups(name,parent_id,sort_order,created_at) VALUES('默认分组',NULL,1,?)",
                params![stamp],
            )?;
            self.conn.last_insert_rowid()
        } else {
            self.conn
                .query_row("SELECT id FROM groups ORDER BY id LIMIT 1", [], |r| r.get(0))?
        };
        let html = "<h2>欢迎来到木星书房</h2>\
<p>这是属于你的本地笔记空间。所有文字与图片都安静地存放在本机的 <b>lifenotes.db</b> 中，不联网，也不需要账号。</p>\
<ul><li>在「我的文件」里整理文件夹，支持无限层级；把卡片拖到文件夹上即可移动。</li>\
<li>工具栏可以设置<b>粗体</b>、<i>斜体</i>、<u>下划线</u>与文字颜色，也可以插入表格和列表。</li>\
<li><b>图片行</b>是一块可以自由排版的画布：右键图片行进入编辑，可以摆放、缩放、旋转多张图片；行高由左侧的小把手调整。</li>\
<li><b>文字集</b>把大段资料折成一张小卡片，卡片可随时双击展开编辑。</li>\
<li>选中文字时是温暖的琥珀色，而不是刺眼的灰色；祝你写得开心。</li></ul>\
<p>顶部的「快捷键」可以查看全部键盘操作，右侧的「设置」可以备份或切换数据目录。Ctrl+S 可随时保存，不过我们也会自动保存。右键文档还能记录这篇文档的编辑时间与说明。</p>";
        let text = strip_html(html);
        let stamp = now_str();
        self.conn.execute(
            "INSERT INTO notes(group_id,title,content_html,content_text,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            params![gid, "欢迎使用 · 木星书房", html, text, stamp, stamp],
        )?;
        Ok(Some(self.conn.last_insert_rowid()))
    }

    pub fn stats(&self) -> Result<Value> {
        let scalar = |sql: &str| -> rusqlite::Result<i64> { self.conn.query_row(sql, [], |r| r.get(0)) };
        let db_size = fs::metadata(&self.path).map(|m| m.len()).unwrap_or(0);
        Ok(json!({
            "notes": scalar("SELECT COUNT(*) FROM notes")?,
            "folders": scalar("SELECT COUNT(*) FROM groups")?,
            "images": scalar("SELECT COUNT(*) FROM images")?,
            "rows": scalar("SELECT COUNT(*) FROM image_rows")?,
            "sets": scalar("SELECT COUNT(*) FROM text_sets")?,
            "db_size": db_size,
            "db_path": self.path.to_string_lossy(),
        }))
    }

    pub fn all_folders_raw(&self) -> Result<Vec<Map<String, Value>>> {
        let mut stmt = self.conn.prepare(
            "SELECT g.id,g.name,g.parent_id,g.sort_order,g.created_at,
                    (SELECT COUNT(*) FROM notes n WHERE n.group_id=g.id) AS note_count,
                    (SELECT COUNT(*) FROM groups c WHERE c.parent_id=g.id) AS folder_count
             FROM groups g ORDER BY COALESCE(g.parent_id,0),g.sort_order,g.id",
        )?;
        let rows = stmt
            .query_map([], |r| {
                let id: i64 = r.get(0)?;
                let name: String = r.get(1)?;
                let parent_id: Option<i64> = r.get(2)?;
                let sort_order: i64 = r.get(3)?;
                let created_at: String = r.get(4)?;
                let note_count: i64 = r.get(5)?;
                let folder_count: i64 = r.get(6)?;
                let mut m = Map::new();
                m.insert("id".into(), json!(id));
                m.insert("name".into(), json!(name));
                m.insert("parent_id".into(), json!(parent_id));
                m.insert("sort_order".into(), json!(sort_order));
                m.insert("created_at".into(), json!(created_at));
                m.insert("note_count".into(), json!(note_count));
                m.insert("folder_count".into(), json!(folder_count));
                Ok(m)
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        Ok(rows)
    }

    fn folder_map(&self) -> Result<HashMap<i64, (String, Option<i64>, i64)>> {
        let mut stmt = self.conn.prepare("SELECT id,name,parent_id,sort_order FROM groups")?;
        let rows = stmt.query_map([], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?, r.get::<_, Option<i64>>(2)?, r.get::<_, i64>(3)?)))?;
        let mut map = HashMap::new();
        for row in rows {
            let (id, name, parent, order) = row?;
            map.insert(id, (name, parent, order));
        }
        Ok(map)
    }

    fn folder_path_from_map(&self, map: &HashMap<i64, (String, Option<i64>, i64)>, id: Option<i64>) -> (String, Option<String>) {
        let mut names = Vec::new();
        let mut cur = id;
        let mut seen = HashSet::new();
        while let Some(fid) = cur {
            if !seen.insert(fid) {
                break;
            }
            let Some((name, parent, _)) = map.get(&fid) else { break };
            names.push(name.clone());
            cur = *parent;
        }
        names.reverse();
        if names.is_empty() {
            ("我的文件".into(), None)
        } else {
            let last = names.last().cloned();
            (names.join(" / "), last)
        }
    }

    pub fn folders_with_totals(&self) -> Result<Vec<Value>> {
        let mut raw = self.all_folders_raw()?;
        let mut children: HashMap<i64, Vec<i64>> = HashMap::new();
        for f in &raw {
            let Some(id) = f.get("id").and_then(|v| v.as_i64()) else { continue; };
            if let Some(Some(parent)) = f.get("parent_id").map(|v| v.as_i64()) {
                children.entry(parent).or_default().push(id);
            }
        }
        let raw_clone = raw.clone();
        let under = |start: i64, key: &str| -> i64 {
            let mut total = 0i64;
            let mut q = VecDeque::from([start]);
            let mut seen = HashSet::new();
            while let Some(id) = q.pop_front() {
                if !seen.insert(id) { continue; }
                if let Some(f) = raw_clone.iter().find(|f| f.get("id").and_then(|v| v.as_i64()) == Some(id)) {
                    total += f.get(key).and_then(|v| v.as_i64()).unwrap_or(0);
                }
                if let Some(kids) = children.get(&id) {
                    q.extend(kids.iter().copied());
                }
            }
            total
        };
        for f in &mut raw {
            let id = f.get("id").and_then(|v| v.as_i64()).unwrap_or(0);
            f.insert("total_notes".into(), json!(under(id, "note_count")));
            f.insert("total_folders".into(), json!(under(id, "folder_count")));
        }
        Ok(raw.into_iter().map(Value::Object).collect())
    }

    pub fn folder_descendants(&self, folder_id: i64) -> Result<HashSet<i64>> {
        let mut out = HashSet::from([folder_id]);
        let mut frontier = vec![folder_id];
        while let Some(cur) = frontier.pop() {
            let mut stmt = self.conn.prepare("SELECT id FROM groups WHERE parent_id=?")?;
            let children = stmt.query_map(params![cur], |r| r.get::<_, i64>(0))?.collect::<rusqlite::Result<Vec<_>>>()?;
            for c in children {
                if out.insert(c) {
                    frontier.push(c);
                }
            }
        }
        Ok(out)
    }

    pub fn folder_path(&self, folder_id: Option<i64>) -> Result<String> {
        let map = self.folder_map()?;
        Ok(self.folder_path_from_map(&map, folder_id).0)
    }

    pub fn list_notes_meta(&self) -> Result<Vec<Value>> {
        let map = self.folder_map()?;
        let records = self.edit_record_map()?;
        let mut stmt = self.conn.prepare(
            "SELECT id,group_id,title,content_text,created_at,updated_at FROM notes ORDER BY updated_at DESC,id DESC",
        )?;
        let rows = stmt
            .query_map([], |r| {
                Ok((
                    r.get::<_, i64>(0)?,
                    r.get::<_, Option<i64>>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, String>(3)?,
                    r.get::<_, String>(4)?,
                    r.get::<_, String>(5)?,
                ))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let mut out = Vec::new();
        for (id, group_id, title, content_text, created_at, updated_at) in rows {
            let flat = content_text.split_whitespace().collect::<Vec<_>>().join(" ");
            let snippet: String = flat.chars().take(180).collect();
            let len = flat.chars().count();
            let folder_path = self.folder_path_from_map(&map, group_id).0;
            let edit_records = records.get(&id).cloned().unwrap_or_default();
            out.push(json!({
                "id": id, "group_id": group_id, "title": title,
                "snippet": snippet, "text_len": len, "folder_path": folder_path,
                "created_at": created_at, "updated_at": updated_at,
                "edit_records": edit_records
            }));
        }
        Ok(out)
    }

    pub fn get_note(&self, id: i64) -> Result<Option<Value>> {
        let map = self.folder_map()?;
        let row = self
            .conn
            .query_row(
                "SELECT id,group_id,title,content_html,content_text,created_at,updated_at FROM notes WHERE id=?",
                params![id],
                |r| {
                    Ok((
                        r.get::<_, i64>(0)?,
                        r.get::<_, Option<i64>>(1)?,
                        r.get::<_, String>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, String>(4)?,
                        r.get::<_, String>(5)?,
                        r.get::<_, String>(6)?,
                    ))
                },
            )
            .optional()?;
        let Some((id, group_id, title, html, text, created, updated)) = row else {
            return Ok(None);
        };
        let (folder_path, group_name) = self.folder_path_from_map(&map, group_id);
        let edit_records = self.list_edit_records(id)?;
        Ok(Some(json!({
            "id": id, "group_id": group_id, "title": title,
            "content_html": html, "content_text": text,
            "created_at": created, "updated_at": updated,
            "folder_path": folder_path, "group_name": group_name,
            "edit_records": edit_records
        })))
    }

    pub fn create_note(&mut self, group_id: Option<i64>, title: &str, html: &str, text: &str) -> Result<i64> {
        if let Some(gid) = group_id {
            let exists: Option<i64> = self.conn.query_row("SELECT id FROM groups WHERE id=?", params![gid], |r| r.get(0)).optional()?;
            if exists.is_none() {
                bail!("目标文件夹不存在");
            }
        }
        let stamp = now_str();
        let title = if title.trim().is_empty() { "未命名笔记" } else { title.trim() };
        self.conn.execute(
            "INSERT INTO notes(group_id,title,content_html,content_text,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            params![group_id, title, html, text, stamp, stamp],
        )?;
        Ok(self.conn.last_insert_rowid())
    }

    pub fn save_note(&mut self, note_id: i64, title: &str, html: &str, text: &str) -> Result<String> {
        let stamp = now_str();
        let title = if title.trim().is_empty() { "未命名笔记" } else { title.trim() };
        let n = self.conn.execute(
            "UPDATE notes SET title=?,content_html=?,content_text=?,updated_at=? WHERE id=?",
            params![title, html, text, stamp, note_id],
        )?;
        if n == 0 {
            bail!("笔记不存在或已被删除");
        }
        Ok(stamp)
    }

    pub fn delete_note(&mut self, note_id: i64) -> Result<()> {
        let tx = self.conn.transaction()?;
        tx.execute("DELETE FROM edit_records WHERE note_id=?", params![note_id])?;
        tx.execute("DELETE FROM image_rows WHERE note_id=?", params![note_id])?;
        tx.execute("DELETE FROM text_sets WHERE note_id=?", params![note_id])?;
        tx.execute("DELETE FROM notes WHERE id=?", params![note_id])?;
        tx.commit()?;
        Ok(())
    }

    fn edit_record_map(&self) -> Result<HashMap<i64, Vec<Value>>> {
        let mut stmt = self.conn.prepare(
            "SELECT id,note_id,edited_at,description,created_at,updated_at FROM edit_records ORDER BY edited_at DESC, id DESC",
        )?;
        let rows = stmt.query_map([], |r| {
            Ok((
                r.get::<_, i64>(1)?,
                json!({
                    "id": r.get::<_, i64>(0)?, "note_id": r.get::<_, i64>(1)?,
                    "edited_at": r.get::<_, String>(2)?, "description": r.get::<_, String>(3)?,
                    "created_at": r.get::<_, String>(4)?, "updated_at": r.get::<_, String>(5)?
                }),
            ))
        })?;
        let mut map: HashMap<i64, Vec<Value>> = HashMap::new();
        for row in rows {
            let (note_id, value) = row?;
            map.entry(note_id).or_default().push(value);
        }
        Ok(map)
    }

    pub fn list_edit_records(&self, note_id: i64) -> Result<Vec<Value>> {
        let mut stmt = self.conn.prepare(
            "SELECT id,note_id,edited_at,description,created_at,updated_at FROM edit_records WHERE note_id=? ORDER BY edited_at DESC, id DESC",
        )?;
        let rows = stmt.query_map(params![note_id], |r| {
            Ok(json!({
                "id": r.get::<_, i64>(0)?, "note_id": r.get::<_, i64>(1)?,
                "edited_at": r.get::<_, String>(2)?, "description": r.get::<_, String>(3)?,
                "created_at": r.get::<_, String>(4)?, "updated_at": r.get::<_, String>(5)?
            }))
        })?;
        let mut out = Vec::new();
        for row in rows { out.push(row?); }
        Ok(out)
    }

    fn normalize_edit_record_fields(edited_at: &str, description: &str) -> Result<(String, String)> {
        let date = edited_at.trim().get(0..10).unwrap_or("").trim();
        if chrono::NaiveDate::parse_from_str(date, "%Y-%m-%d").is_err() {
            bail!("编辑时间格式不正确，请选择有效的日期");
        }
        let desc: String = description.trim().chars().take(2000).collect();
        Ok((date.to_string(), desc))
    }

    fn edit_record_by_id(&self, id: i64) -> Result<Value> {
        let row = self.conn.query_row(
            "SELECT id,note_id,edited_at,description,created_at,updated_at FROM edit_records WHERE id=?",
            params![id],
            |r| Ok(json!({
                "id": r.get::<_, i64>(0)?, "note_id": r.get::<_, i64>(1)?,
                "edited_at": r.get::<_, String>(2)?, "description": r.get::<_, String>(3)?,
                "created_at": r.get::<_, String>(4)?, "updated_at": r.get::<_, String>(5)?
            })),
        ).optional()?;
        row.ok_or_else(|| anyhow!("编辑时间记录不存在或已被删除"))
    }

    /// Create one of possibly many recorded edit times for a note. `edited_at`
    /// is a calendar date (`YYYY-MM-DD`) supplied by the UI (the first record
    /// defaults to the date already displayed on the card, not to today).
    pub fn create_edit_record(&mut self, note_id: i64, edited_at: &str, description: &str) -> Result<Value> {
        let exists: Option<i64> = self.conn.query_row("SELECT id FROM notes WHERE id=?", params![note_id], |r| r.get(0)).optional()?;
        if exists.is_none() { bail!("笔记不存在或已被删除"); }
        let (date, desc) = Self::normalize_edit_record_fields(edited_at, description)?;
        let stamp = now_str();
        self.conn.execute(
            "INSERT INTO edit_records(note_id,edited_at,description,created_at,updated_at) VALUES(?,?,?,?,?)",
            params![note_id, date, desc, stamp, stamp],
        )?;
        self.edit_record_by_id(self.conn.last_insert_rowid())
    }

    pub fn update_edit_record(&mut self, id: i64, edited_at: &str, description: &str) -> Result<Value> {
        let existing = self.edit_record_by_id(id)?;
        let note_id = existing.get("note_id").and_then(|v| v.as_i64()).unwrap_or(0);
        let exists: Option<i64> = self.conn.query_row("SELECT id FROM notes WHERE id=?", params![note_id], |r| r.get(0)).optional()?;
        if exists.is_none() { bail!("笔记不存在或已被删除"); }
        let (date, desc) = Self::normalize_edit_record_fields(edited_at, description)?;
        self.conn.execute(
            "UPDATE edit_records SET edited_at=?,description=?,updated_at=? WHERE id=?",
            params![date, desc, now_str(), id],
        )?;
        self.edit_record_by_id(id)
    }

    pub fn delete_edit_record(&mut self, id: i64) -> Result<()> {
        self.conn.execute("DELETE FROM edit_records WHERE id=?", params![id])?;
        Ok(())
    }

    pub fn move_note(&mut self, note_id: i64, group_id: Option<i64>) -> Result<()> {
        if let Some(gid) = group_id {
            let exists: Option<i64> = self.conn.query_row("SELECT id FROM groups WHERE id=?", params![gid], |r| r.get(0)).optional()?;
            if exists.is_none() {
                bail!("目标文件夹不存在");
            }
        }
        let n = self.conn.execute("UPDATE notes SET group_id=?,updated_at=? WHERE id=?", params![group_id, now_str(), note_id])?;
        if n == 0 { bail!("笔记不存在或已被删除"); }
        Ok(())
    }

    pub fn find_sibling(&self, name: &str, parent_id: Option<i64>, exclude: Option<i64>) -> Result<Option<i64>> {
        let mut sql = String::from("SELECT id FROM groups WHERE name=? COLLATE NOCASE AND COALESCE(parent_id,0)=COALESCE(?,0)");
        if exclude.is_some() {
            sql.push_str(" AND id<>?");
        }
        let mut stmt = self.conn.prepare(&sql)?;
        let mut vals: Vec<i64> = vec![parent_id.unwrap_or(0)];
        if let Some(ex) = exclude { vals.push(ex); }
        let name = name.to_string();
        let mut params_vec: Vec<&dyn rusqlite::ToSql> = Vec::new();
        params_vec.push(&name);
        for v in &vals { params_vec.push(v); }
        let id: Option<i64> = stmt.query_row(params_vec.as_slice(), |r| r.get(0)).optional()?;
        Ok(id)
    }

    fn next_order(&self, parent_id: Option<i64>) -> Result<i64> {
        let v: i64 = match parent_id {
            Some(p) => self.conn.query_row("SELECT COALESCE(MAX(sort_order),0)+1 FROM groups WHERE parent_id=?", params![p], |r| r.get(0))?,
            None => self.conn.query_row("SELECT COALESCE(MAX(sort_order),0)+1 FROM groups WHERE parent_id IS NULL", [], |r| r.get(0))?,
        };
        Ok(v)
    }

    pub fn create_folder(&mut self, name: &str, parent_id: Option<i64>) -> Result<i64> {
        let name = name.trim();
        if name.is_empty() { bail!("文件夹名称不能为空"); }
        if let Some(pid) = parent_id {
            let exists: Option<i64> = self.conn.query_row("SELECT id FROM groups WHERE id=?", params![pid], |r| r.get(0)).optional()?;
            if exists.is_none() { bail!("上一级文件夹不存在"); }
        }
        if self.find_sibling(name, parent_id, None)?.is_some() {
            bail!("这个位置已经有“{name}”文件夹");
        }
        let order = self.next_order(parent_id)?;
        self.conn.execute(
            "INSERT INTO groups(name,parent_id,sort_order,created_at) VALUES(?,?,?,?)",
            params![name, parent_id, order, now_str()],
        )?;
        Ok(self.conn.last_insert_rowid())
    }

    pub fn rename_folder(&mut self, folder_id: i64, name: &str) -> Result<()> {
        let name = name.trim();
        if name.is_empty() { bail!("文件夹名称不能为空"); }
        let parent: Option<Option<i64>> = self.conn.query_row("SELECT parent_id FROM groups WHERE id=?", params![folder_id], |r| r.get(0)).optional()?;
        let Some(parent_id) = parent else { bail!("文件夹不存在"); };
        if self.find_sibling(name, parent_id, Some(folder_id))?.is_some() {
            bail!("这个位置已经有“{name}”文件夹");
        }
        self.conn.execute("UPDATE groups SET name=? WHERE id=?", params![name, folder_id])?;
        Ok(())
    }

    pub fn can_move_folder(&self, folder_id: i64, parent_id: Option<i64>) -> Result<bool> {
        if Some(folder_id) == parent_id { return Ok(false); }
        if let Some(pid) = parent_id {
            let exists: Option<i64> = self.conn.query_row("SELECT id FROM groups WHERE id=?", params![pid], |r| r.get(0)).optional()?;
            if exists.is_none() { return Ok(false); }
            if self.folder_descendants(folder_id)?.contains(&pid) { return Ok(false); }
        }
        Ok(true)
    }

    pub fn move_folder(&mut self, folder_id: i64, parent_id: Option<i64>) -> Result<()> {
        let row: Option<(String, Option<i64>)> = self.conn.query_row("SELECT name,parent_id FROM groups WHERE id=?", params![folder_id], |r| Ok((r.get(0)?, r.get(1)?))).optional()?;
        let Some((name, _)) = row else { bail!("文件夹不存在"); };
        if !self.can_move_folder(folder_id, parent_id)? {
            bail!("不能把文件夹移动到它自己或它的子文件夹里");
        }
        if self.find_sibling(&name, parent_id, Some(folder_id))?.is_some() {
            bail!("目标位置已经有“{name}”文件夹");
        }
        let order = self.next_order(parent_id)?;
        self.conn.execute("UPDATE groups SET parent_id=?,sort_order=? WHERE id=?", params![parent_id, order, folder_id])?;
        Ok(())
    }

    /// Deleting a folder never deletes content: notes and subfolders move up one level.
    pub fn delete_folder(&mut self, folder_id: i64) -> Result<()> {
        let row: Option<Option<i64>> = self.conn.query_row("SELECT parent_id FROM groups WHERE id=?", params![folder_id], |r| r.get(0)).optional()?;
        let Some(parent_id) = row else { return Ok(()); };
        let tx = self.conn.transaction()?;
        let children: Vec<(i64, String, i64)> = {
            let mut stmt = tx.prepare("SELECT id,name,sort_order FROM groups WHERE parent_id=? ORDER BY sort_order,id")?;
            let mapped = stmt.query_map(params![folder_id], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)))?;
            mapped.collect::<rusqlite::Result<Vec<_>>>()?
        };
        for (cid, cname, _corder) in children {
            let mut unique = cname.clone();
            let mut index = 2;
            loop {
                let duplicate: Option<i64> = match parent_id {
                    Some(pid) => tx.query_row("SELECT id FROM groups WHERE name=? COLLATE NOCASE AND parent_id=? AND id<>?", params![unique, pid, cid], |r| r.get(0)).optional()?,
                    None => tx.query_row("SELECT id FROM groups WHERE name=? COLLATE NOCASE AND parent_id IS NULL AND id<>?", params![unique, cid], |r| r.get(0)).optional()?,
                };
                if duplicate.is_none() { break; }
                unique = format!("{cname} ({index})");
                index += 1;
            }
            let order: i64 = match parent_id {
                Some(pid) => tx.query_row("SELECT COALESCE(MAX(sort_order),0)+1 FROM groups WHERE parent_id=?", params![pid], |r| r.get(0))?,
                None => tx.query_row("SELECT COALESCE(MAX(sort_order),0)+1 FROM groups WHERE parent_id IS NULL", [], |r| r.get(0))?,
            };
            tx.execute("UPDATE groups SET parent_id=?,name=?,sort_order=? WHERE id=?", params![parent_id, unique, order, cid])?;
        }
        tx.execute("UPDATE notes SET group_id=? WHERE group_id=?", params![parent_id, folder_id])?;
        tx.execute("DELETE FROM groups WHERE id=?", params![folder_id])?;
        tx.commit()?;
        Ok(())
    }

    fn make_snippet(text: &str, query: &str) -> String {
        let flat = text.split_whitespace().collect::<Vec<_>>().join(" ");
        let chars: Vec<char> = flat.chars().collect();
        let qchars: Vec<char> = query.chars().collect();
        if qchars.is_empty() { return flat.chars().take(160).collect(); }
        let lower: Vec<char> = flat.to_lowercase().chars().collect();
        let qlower: Vec<char> = query.to_lowercase().chars().collect();
        let hit = lower.windows(qlower.len()).position(|w| w == qlower.as_slice());
        if let Some(pos) = hit {
            let start = pos.saturating_sub(36);
            let end = (pos + qlower.len() + 64).min(chars.len());
            let mut s = String::new();
            if start > 0 { s.push('…'); }
            if start < chars.len() { s.extend(chars[start..end.min(chars.len())].iter()); }
            if end < chars.len() { s.push('…'); }
            s
        } else {
            let mut s: String = chars.iter().take(150).collect();
            if chars.len() > 150 { s.push('…'); }
            s
        }
    }

    /// Global search over title, body and text-set content, Unicode-aware.
    pub fn search(&self, query: &str, folder_id: Option<i64>, recursive: bool) -> Result<Vec<Value>> {
        let q = query.trim();
        if q.is_empty() { return Ok(Vec::new()); }
        let qlower = q.to_lowercase();
        let allowed: Option<HashSet<i64>> = match folder_id {
            Some(fid) if recursive => Some(self.folder_descendants(fid)?),
            Some(fid) => Some(HashSet::from([fid])),
            None => None,
        };
        let map = self.folder_map()?;
        let records = self.edit_record_map()?;
        let mut set_hits: HashMap<i64, bool> = HashMap::new();
        {
            let mut stmt = self.conn.prepare("SELECT note_id,title,html FROM text_sets")?;
            let rows = stmt.query_map([], |r| Ok((r.get::<_, Option<i64>>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?)))?;
            for row in rows {
                let (nid, title, html) = row?;
                if let Some(nid) = nid {
                    if title.to_lowercase().contains(&qlower) || strip_html(&html).to_lowercase().contains(&qlower) {
                        set_hits.insert(nid, true);
                    }
                }
            }
        }
        let mut stmt = self.conn.prepare(
            "SELECT id,group_id,title,content_text,updated_at FROM notes ORDER BY updated_at DESC,id DESC",
        )?;
        let notes = stmt
            .query_map([], |r| {
                Ok((r.get::<_, i64>(0)?, r.get::<_, Option<i64>>(1)?, r.get::<_, String>(2)?, r.get::<_, String>(3)?, r.get::<_, String>(4)?))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let mut results = Vec::new();
        for (id, group_id, title, text, updated_at) in notes {
            if let Some(allow) = &allowed {
                if !allow.contains(&group_id.unwrap_or(i64::MIN)) { continue; }
            }
            let title_hit = title.to_lowercase().contains(&qlower);
            let text_lower = text.to_lowercase();
            let text_hit = text_lower.contains(&qlower);
            let set_hit = set_hits.contains_key(&id);
            if !(title_hit || text_hit || set_hit) { continue; }
            let snippet = if text_hit { Self::make_snippet(&text, q) } else if title_hit { text.chars().take(150).collect() } else { "命中文字集内容".into() };
            let (folder_path, _) = self.folder_path_from_map(&map, group_id);
            results.push(json!({
                "id": id, "group_id": group_id, "title": title,
                "snippet": snippet, "updated_at": updated_at,
                "title_hit": title_hit, "text_hit": text_hit, "set_hit": set_hit,
                "folder_path": folder_path,
                "edit_records": records.get(&id).cloned().unwrap_or_default()
            }));
        }
        results.sort_by_key(|v| !v.get("title_hit").and_then(|x| x.as_bool()).unwrap_or(false));
        Ok(results)
    }

    pub fn get_image(&self, id: &str) -> Result<Option<(String, Vec<u8>)>> {
        let row = self.conn.query_row("SELECT mime,data FROM images WHERE id=?", params![id], |r| {
            let mime: String = r.get(0)?;
            let blob = match r.get_ref(1)? {
                ValueRef::Blob(b) => b.to_vec(),
                _ => Vec::new(),
            };
            Ok((mime, blob))
        }).optional()?;
        Ok(row)
    }

    pub fn add_image(&mut self, data: Vec<u8>) -> Result<(String, String)> {
        if data.is_empty() { bail!("图片内容为空"); }
        if data.len() > 32 * 1024 * 1024 { bail!("单张图片不能超过 32 MB"); }
        let mime = sniff_image_mime(&data).ok_or_else(|| anyhow!("仅支持 PNG、JPEG、GIF、WebP、BMP 图片"))?;
        let id = new_id();
        self.conn.execute(
            "INSERT INTO images(id,mime,data,created_at) VALUES(?,?,?,?)",
            params![id, mime, data, now_str()],
        )?;
        Ok((id, mime.to_string()))
    }

    pub fn add_image_base64(&mut self, raw_base64: &str) -> Result<(String, String)> {
        let b64 = raw_base64.split(',').last().unwrap_or(raw_base64);
        let data = base64::engine::general_purpose::STANDARD.decode(b64).map_err(|_| anyhow!("图片数据不是有效的 Base64"))?;
        self.add_image(data)
    }

    pub fn get_image_row(&self, id: &str) -> Result<Option<Value>> {
        let row: Option<(String, Option<i64>, String)> = self.conn.query_row(
            "SELECT id,note_id,data FROM image_rows WHERE id=?",
            params![id],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
        ).optional()?;
        let Some((id, note_id, data)) = row else { return Ok(None); };
        let mut v: Value = serde_json::from_str(&data).unwrap_or_else(|_| json!({}));
        if let Value::Object(m) = &mut v {
            m.insert("id".into(), json!(id));
            m.insert("note_id".into(), json!(note_id));
            if !m.get("items").map(|x| x.is_array()).unwrap_or(false) {
                m.insert("items".into(), json!([]));
            }
            m.entry("width").or_insert(json!(820));
            m.entry("height").or_insert(json!(240));
            m.entry("background").or_insert(json!("#FFFDF7"));
        }
        Ok(Some(v))
    }

    pub fn create_image_row(&mut self, note_id: i64, width: f64, height: f64, background: &str) -> Result<String> {
        let exists: Option<i64> = self.conn.query_row("SELECT id FROM notes WHERE id=?", params![note_id], |r| r.get(0)).optional()?;
        if exists.is_none() { bail!("笔记不存在"); }
        let id = new_id();
        let bg = if background.trim().is_empty() { "#FFFDF7" } else { background.trim() };
        let data = json!({"version":3,"width":width,"height":height,"background":bg,"items":[]});
        self.conn.execute(
            "INSERT INTO image_rows(id,note_id,data,updated_at) VALUES(?,?,?,?)",
            params![id, note_id, serde_json::to_string(&data)?, now_str()],
        )?;
        Ok(id)
    }

    pub fn save_image_row(&mut self, row_id: &str, mut data: Value, note_id: Option<i64>) -> Result<()> {
        if !data.is_object() { bail!("图片行数据格式不正确"); }
        if let Value::Object(m) = &mut data {
            m.remove("id");
            m.remove("note_id");
            m.entry("items").or_insert(json!([]));
            m.entry("version").or_insert(json!(3));
        }
        let text = serde_json::to_string(&data)?;
        let n = if let Some(nid) = note_id {
            self.conn.execute("UPDATE image_rows SET data=?,note_id=?,updated_at=? WHERE id=?", params![text, nid, now_str(), row_id])?
        } else {
            self.conn.execute("UPDATE image_rows SET data=?,updated_at=? WHERE id=?", params![text, now_str(), row_id])?
        };
        if n == 0 { bail!("图片行不存在"); }
        Ok(())
    }

    pub fn delete_image_row(&mut self, row_id: &str) -> Result<()> {
        self.conn.execute("DELETE FROM image_rows WHERE id=?", params![row_id])?;
        Ok(())
    }

    pub fn get_text_set(&self, id: &str) -> Result<Option<Value>> {
        let row: Option<(String, Option<i64>, String, String)> = self.conn.query_row(
            "SELECT id,note_id,title,html FROM text_sets WHERE id=?",
            params![id],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
        ).optional()?;
        Ok(row.map(|(id, note_id, title, html)| {
            let plain = strip_html(&html);
            json!({"id": id, "note_id": note_id, "title": title, "html": html, "plain": plain})
        }))
    }

    /// Create (id=None) or update a text set. Returns its id.
    pub fn save_text_set(&mut self, id: Option<&str>, note_id: Option<i64>, title: &str, html: &str) -> Result<String> {
        let title = title.trim();
        let stamp = now_str();
        if let Some(id) = id.filter(|s| !s.is_empty()) {
            let n = self.conn.execute(
                "UPDATE text_sets SET title=?,html=?,note_id=COALESCE(?,note_id),updated_at=? WHERE id=?",
                params![title, html, note_id, stamp, id],
            )?;
            if n == 0 { bail!("文字集不存在或已被删除"); }
            Ok(id.to_string())
        } else {
            let id = new_id();
            self.conn.execute(
                "INSERT INTO text_sets(id,note_id,title,html,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                params![id, note_id, title, html, stamp, stamp],
            )?;
            Ok(id)
        }
    }

    pub fn delete_text_set(&mut self, id: &str) -> Result<()> {
        self.conn.execute("DELETE FROM text_sets WHERE id=?", params![id])?;
        Ok(())
    }

    pub fn export_data(&self) -> Result<Value> {
        let groups = self.all_folders_raw()?;
        let mut notes = Vec::new();
        {
            let mut stmt = self.conn.prepare("SELECT id,group_id,title,content_html,content_text,created_at,updated_at FROM notes ORDER BY id")?;
            let rows = stmt.query_map([], |r| {
                Ok(json!({
                    "id": r.get::<_, i64>(0)?, "group_id": r.get::<_, Option<i64>>(1)?,
                    "title": r.get::<_, String>(2)?, "content_html": r.get::<_, String>(3)?,
                    "content_text": r.get::<_, String>(4)?, "created_at": r.get::<_, String>(5)?,
                    "updated_at": r.get::<_, String>(6)?
                }))
            })?;
            for r in rows { notes.push(r?); }
        }
        let mut images = Map::new();
        {
            let mut stmt = self.conn.prepare("SELECT id,mime,data FROM images")?;
            let rows = stmt.query_map([], |r| {
                let id: String = r.get(0)?;
                let mime: String = r.get(1)?;
                let blob = match r.get_ref(2)? { ValueRef::Blob(b) => b.to_vec(), _ => Vec::new() };
                Ok((id, mime, blob))
            })?;
            for r in rows {
                let (id, mime, blob) = r?;
                images.insert(id, json!({"mime": mime, "data_base64": base64::engine::general_purpose::STANDARD.encode(blob)}));
            }
        }
        let mut image_rows = Map::new();
        {
            let mut stmt = self.conn.prepare("SELECT id,note_id,data FROM image_rows")?;
            let rows = stmt.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, Option<i64>>(1)?, r.get::<_, String>(2)?)))?;
            for r in rows {
                let (id, note_id, data) = r?;
                let payload: Value = serde_json::from_str(&data).unwrap_or_else(|_| json!({}));
                image_rows.insert(id, json!({"note_id": note_id, "data": payload}));
            }
        }
        let mut text_sets = Map::new();
        {
            let mut stmt = self.conn.prepare("SELECT id,note_id,title,html FROM text_sets")?;
            let rows = stmt.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, Option<i64>>(1)?, r.get::<_, String>(2)?, r.get::<_, String>(3)?)))?;
            for r in rows {
                let (id, note_id, title, html) = r?;
                text_sets.insert(id, json!({"note_id": note_id, "title": title, "html": html}));
            }
        }
        let mut edit_records: Vec<Value> = Vec::new();
        {
            let mut stmt = self.conn.prepare("SELECT id,note_id,edited_at,description,created_at,updated_at FROM edit_records ORDER BY id")?;
            let rows = stmt.query_map([], |r| Ok((
                r.get::<_, i64>(0)?, r.get::<_, i64>(1)?, r.get::<_, String>(2)?, r.get::<_, String>(3)?,
                r.get::<_, String>(4)?, r.get::<_, String>(5)?,
            )))?;
            for r in rows {
                let (id, note_id, edited_at, description, created_at, updated_at) = r?;
                edit_records.push(json!({
                    "id": id, "note_id": note_id, "edited_at": edited_at, "description": description,
                    "created_at": created_at, "updated_at": updated_at
                }));
            }
        }
        Ok(json!({
            "app": "LifeNotes", "schema_version": SCHEMA_VERSION, "exported_at": now_str(),
            "groups": groups, "notes": notes, "images": images,
            "image_rows": image_rows, "text_sets": text_sets, "edit_records": edit_records
        }))
    }

    /// Import a v2.x/LifeNotes JSON export in merge mode. Existing notes are kept.
    pub fn import_data(&mut self, payload: &Value, mode: &str) -> Result<Value> {
        let notes = payload.get("notes").and_then(|v| v.as_array()).ok_or_else(|| anyhow!("文件格式不正确：缺少 notes 字段"))?;
        let tx = self.conn.transaction()?;
        if mode == "replace" {
            tx.execute("DELETE FROM edit_records", [])?;
            tx.execute("DELETE FROM text_sets", [])?;
            tx.execute("DELETE FROM image_rows", [])?;
            tx.execute("DELETE FROM notes", [])?;
            tx.execute("DELETE FROM images", [])?;
            tx.execute("DELETE FROM groups", [])?;
        }
        let mut created_groups = 0;
        let mut old_to_new: HashMap<i64, i64> = HashMap::new();
        let mut pending: Vec<Map<String, Value>> = payload.get("groups").and_then(|v| v.as_array()).map(|arr| arr.iter().filter_map(|g| g.as_object().cloned()).collect()).unwrap_or_default();
        pending.retain(|g| g.get("name").and_then(|v| v.as_str()).map(|s| !s.trim().is_empty()).unwrap_or(false));
        let old_ids: HashSet<i64> = pending.iter().filter_map(|g| g.get("id").and_then(|v| v.as_i64())).collect();
        let mut iterations = 0;
        while !pending.is_empty() && iterations < 10000 {
            iterations += 1;
            let mut remaining = Vec::new();
            let mut progressed = false;
            for g in pending {
                let old_parent = g.get("parent_id").and_then(|v| v.as_i64());
                if let Some(op) = old_parent {
                    if old_ids.contains(&op) {
                        // wait until parent mapped
                        let known = old_to_new.contains_key(&op);
                        let parent_gone = !old_ids.contains(&op);
                        if !known && !parent_gone {
                            remaining.push(g);
                            continue;
                        }
                    }
                }
                let new_parent: Option<i64> = old_parent.and_then(|op| old_to_new.get(&op).copied());
                let name = g.get("name").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
                let existing: Option<i64> = match new_parent {
                    Some(pid) => tx.query_row("SELECT id FROM groups WHERE name=? COLLATE NOCASE AND parent_id=?", params![name, pid], |r| r.get(0)).optional()?,
                    None => tx.query_row("SELECT id FROM groups WHERE name=? COLLATE NOCASE AND parent_id IS NULL", params![name], |r| r.get(0)).optional()?,
                };
                let new_id = if let Some(id) = existing { id } else {
                    let order: i64 = match new_parent {
                        Some(pid) => tx.query_row("SELECT COALESCE(MAX(sort_order),0)+1 FROM groups WHERE parent_id=?", params![pid], |r| r.get(0))?,
                        None => tx.query_row("SELECT COALESCE(MAX(sort_order),0)+1 FROM groups WHERE parent_id IS NULL", [], |r| r.get(0))?,
                    };
                    let created = g.get("created_at").and_then(|v| v.as_str()).unwrap_or("").to_string();
                    let stamp = if created.is_empty() { now_str() } else { created };
                    tx.execute("INSERT INTO groups(name,parent_id,sort_order,created_at) VALUES(?,?,?,?)", params![name, new_parent, order, stamp])?;
                    created_groups += 1;
                    tx.last_insert_rowid()
                };
                if let Some(old) = g.get("id").and_then(|v| v.as_i64()) { old_to_new.insert(old, new_id); }
                progressed = true;
            }
            if !progressed {
                for g in remaining {
                    let name = g.get("name").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
                    let existing: Option<i64> = tx.query_row("SELECT id FROM groups WHERE name=? COLLATE NOCASE AND parent_id IS NULL", params![name], |r| r.get(0)).optional()?;
                    let new_id = if let Some(id) = existing { id } else {
                        let order: i64 = tx.query_row("SELECT COALESCE(MAX(sort_order),0)+1 FROM groups WHERE parent_id IS NULL", [], |r| r.get(0))?;
                        tx.execute("INSERT INTO groups(name,parent_id,sort_order,created_at) VALUES(?,NULL,?,?)", params![name, order, now_str()])?;
                        created_groups += 1;
                        tx.last_insert_rowid()
                    };
                    if let Some(old) = g.get("id").and_then(|v| v.as_i64()) { old_to_new.insert(old, new_id); }
                }
                break;
            }
            pending = remaining;
        }

        if let Some(images) = payload.get("images").and_then(|v| v.as_object()) {
            for (id, img) in images {
                let Some(b64) = img.get("data_base64").and_then(|v| v.as_str()) else { continue; };
                let Ok(bytes) = base64::engine::general_purpose::STANDARD.decode(b64) else { continue; };
                if bytes.len() > 32 * 1024 * 1024 { continue; }
                let mime = img.get("mime").and_then(|v| v.as_str()).unwrap_or("image/png");
                tx.execute("INSERT OR REPLACE INTO images(id,mime,data,created_at) VALUES(?,?,?,?)", params![id, mime, bytes, now_str()])?;
            }
        }

        let mut created_notes = 0;
        let mut old_note_ids: Vec<(i64, i64)> = Vec::new();
        let mut created_note_map: HashMap<i64, i64> = HashMap::new();
        for note in notes {
            let old_gid = note.get("group_id").and_then(|v| v.as_i64());
            let mut gid: Option<i64> = old_gid.and_then(|g| old_to_new.get(&g).copied());
            if gid.is_none() {
                if let Some(gname) = note.get("group_name").and_then(|v| v.as_str()) {
                    if !gname.is_empty() {
                        gid = tx.query_row("SELECT id FROM groups WHERE name=? COLLATE NOCASE ORDER BY id LIMIT 1", params![gname], |r| r.get(0)).optional()?;
                    }
                }
            }
            let title = note.get("title").and_then(|v| v.as_str()).unwrap_or("未命名笔记");
            let html = note.get("content_html").and_then(|v| v.as_str()).unwrap_or("");
            let text = note.get("content_text").and_then(|v| v.as_str()).unwrap_or("");
            let mut existing_note: Option<i64> = None;
            if mode != "replace" {
                existing_note = tx.query_row("SELECT id FROM notes WHERE title=? AND content_text=?", params![title, text], |r| r.get(0)).optional()?;
            }
            let new_nid = if let Some(id) = existing_note {
                id
            } else {
                tx.execute(
                    "INSERT INTO notes(group_id,title,content_html,content_text,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                    params![gid, title, html, text, note.get("created_at").and_then(|v| v.as_str()).unwrap_or("").to_string().is_empty().then(now_str).unwrap_or_else(|| note.get("created_at").unwrap().as_str().unwrap().to_string()), note.get("updated_at").and_then(|v| v.as_str()).unwrap_or("").to_string().is_empty().then(now_str).unwrap_or_else(|| note.get("updated_at").unwrap().as_str().unwrap().to_string())],
                )?;
                created_notes += 1;
                tx.last_insert_rowid()
            };
            if let Some(old) = note.get("id").and_then(|v| v.as_i64()) {
                old_note_ids.push((old, new_nid));
                if existing_note.is_none() { created_note_map.insert(old, new_nid); }
            }
        }
        let note_map: HashMap<i64, i64> = old_note_ids.into_iter().collect();
        if let Some(rows) = payload.get("image_rows").and_then(|v| v.as_object()) {
            for (id, row) in rows {
                let old_nid = row.get("note_id").and_then(|v| v.as_i64());
                let new_nid = old_nid.and_then(|n| note_map.get(&n).copied()).or(old_nid);
                let data = row.get("data").cloned().unwrap_or_else(|| json!({}));
                tx.execute("INSERT OR REPLACE INTO image_rows(id,note_id,data,updated_at) VALUES(?,?,?,?)", params![id, new_nid, serde_json::to_string(&data)?, now_str()])?;
            }
        }
        if let Some(sets) = payload.get("text_sets").and_then(|v| v.as_object()) {
            for (id, entry) in sets {
                let old_nid = entry.get("note_id").and_then(|v| v.as_i64());
                let new_nid = old_nid.and_then(|n| note_map.get(&n).copied()).or(old_nid);
                let stamp = now_str();
                tx.execute(
                    "INSERT OR REPLACE INTO text_sets(id,note_id,title,html,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                    params![id, new_nid, entry.get("title").and_then(|v| v.as_str()).unwrap_or(""), entry.get("html").and_then(|v| v.as_str()).unwrap_or(""), stamp, stamp],
                )?;
            }
        }
        // Supports the v3.1.1 array of records as well as the single-record-per-note
        // object format exported by earlier v3.1.0 builds.
        let mut incoming_records: Vec<(i64, String, String)> = Vec::new();
        if let Some(arr) = payload.get("edit_records").and_then(|v| v.as_array()) {
            for rec in arr {
                let Some(old_nid) = rec.get("note_id").and_then(|v| v.as_i64()) else { continue; };
                incoming_records.push((
                    old_nid,
                    rec.get("edited_at").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                    rec.get("description").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                ));
            }
        } else if let Some(records) = payload.get("edit_records").and_then(|v| v.as_object()) {
            for (key, rec) in records {
                let Some(old_nid) = rec.get("note_id").and_then(|v| v.as_i64()).or_else(|| key.parse::<i64>().ok()) else { continue; };
                incoming_records.push((
                    old_nid,
                    rec.get("edited_at").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                    rec.get("description").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                ));
            }
        }
        for (old_nid, edited_at, description) in incoming_records {
            let Some(new_nid) = created_note_map.get(&old_nid).copied() else { continue; };
            let date = edited_at.chars().take(10).collect::<String>();
            if chrono::NaiveDate::parse_from_str(&date, "%Y-%m-%d").is_err() { continue; }
            let desc: String = description.trim().chars().take(2000).collect();
            let stamp = now_str();
            tx.execute(
                "INSERT INTO edit_records(note_id,edited_at,description,created_at,updated_at) VALUES(?,?,?,?,?)",
                params![new_nid, date, desc, stamp, stamp],
            )?;
        }
        tx.commit()?;
        Ok(json!({"notes": created_notes, "groups": created_groups, "folders": created_groups, "mode": mode}))
    }

    fn referenced(&self, prefix: &str) -> Result<HashSet<String>> {
        let mut ids = HashSet::new();
        let mut stmt = self.conn.prepare("SELECT content_html FROM notes")?;
        let rows = stmt.query_map([], |r| r.get::<_, String>(0))?;
        for row in rows { extract_ids(&row?, prefix, &mut ids); }
        Ok(ids)
    }

    pub fn cleanup_unused(&mut self) -> Result<Value> {
        let removed_records = self.conn.execute("DELETE FROM edit_records WHERE note_id NOT IN (SELECT id FROM notes)", [])? as i64;
        let image_refs = self.referenced("lnimg://")?;
        let row_refs = self.referenced("lnrow://")?;
        let set_refs = self.referenced("lnset://")?;
        let mut removed_images = 0;
        let mut removed_rows = 0;
        let mut removed_sets = 0;
        {
            let mut stmt = self.conn.prepare("SELECT id,data FROM image_rows")?;
            let rows = stmt.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?.collect::<rusqlite::Result<Vec<_>>>()?;
            let mut referenced_images = image_refs;
            for (_, data) in rows {
                if let Ok(v) = serde_json::from_str::<Value>(&data) {
                    if let Some(items) = v.get("items").and_then(|i| i.as_array()) {
                        for it in items {
                            if it.get("type").and_then(|t| t.as_str()) == Some("image") {
                                if let Some(id) = it.get("id").and_then(|i| i.as_str()) { referenced_images.insert(id.to_string()); }
                            }
                        }
                    }
                }
            }
            let live: Vec<String> = {
                let mut stmt = self.conn.prepare("SELECT id FROM images")?;
                stmt.query_map([], |r| r.get::<_, String>(0))?.collect::<rusqlite::Result<Vec<_>>>()?
            };
            for id in live {
                if !referenced_images.contains(&id) {
                    removed_images += self.conn.execute("DELETE FROM images WHERE id=?", params![id])? as i64;
                }
            }
            let live_rows: Vec<String> = {
                let mut stmt = self.conn.prepare("SELECT id FROM image_rows")?;
                stmt.query_map([], |r| r.get::<_, String>(0))?.collect::<rusqlite::Result<Vec<_>>>()?
            };
            for id in live_rows {
                if !row_refs.contains(&id) { removed_rows += self.conn.execute("DELETE FROM image_rows WHERE id=?", params![id])? as i64; }
            }
            let live_sets: Vec<String> = {
                let mut stmt = self.conn.prepare("SELECT id FROM text_sets")?;
                stmt.query_map([], |r| r.get::<_, String>(0))?.collect::<rusqlite::Result<Vec<_>>>()?
            };
            for id in live_sets {
                if !set_refs.contains(&id) { removed_sets += self.conn.execute("DELETE FROM text_sets WHERE id=?", params![id])? as i64; }
            }
        }
        Ok(json!({"images": removed_images, "rows": removed_rows, "sets": removed_sets, "records": removed_records}))
    }
}

fn extract_ids(haystack: &str, prefix: &str, out: &mut HashSet<String>) {
    let mut rest = haystack;
    while let Some(pos) = rest.find(prefix) {
        rest = &rest[pos + prefix.len()..];
        let end = rest.find(|c: char| !(c.is_ascii_alphanumeric() || c == '_' || c == '-')).unwrap_or(rest.len());
        if end > 0 { out.insert(rest[..end].to_string()); }
        rest = &rest[end..];
    }
}

pub fn sniff_image_mime(data: &[u8]) -> Option<&'static str> {
    if data.starts_with(&[0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]) { return Some("image/png"); }
    if data.starts_with(&[0xFF, 0xD8, 0xFF]) { return Some("image/jpeg"); }
    if data.starts_with(b"GIF87a") || data.starts_with(b"GIF89a") { return Some("image/gif"); }
    if data.len() > 12 && &data[0..4] == b"RIFF" && &data[8..12] == b"WEBP" { return Some("image/webp"); }
    if data.starts_with(b"BM") { return Some("image/bmp"); }
    None
}
