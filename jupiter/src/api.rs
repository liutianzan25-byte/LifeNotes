//! JSON command layer used by the embedded WebView UI (custom protocol `/api/*`).

use crate::config::{APP_VERSION, AppConfig, AppPaths, save_config, validate_new_data_dir};
use crate::db::{Db, now_str, strip_html};
use anyhow::{Context, Result, anyhow, bail};
use base64::Engine;
use serde_json::{Value, json};
use std::fs;
use std::io::Write;
use std::path::{Component, Path, PathBuf};
use std::process::Command;
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};
use zip::write::FileOptions;

pub struct Backend {
    pub paths: AppPaths,
    pub db: Mutex<Db>,
    pub config: Mutex<AppConfig>,
    pub exit_action: AtomicU8,
    pub close_cancelled: AtomicBool,
}

fn extract_refs(html: &str, prefix: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut rest = html;
    while let Some(pos) = rest.find(prefix) {
        rest = &rest[pos + prefix.len()..];
        let end = rest.find(|c: char| !(c.is_ascii_alphanumeric() || c == '_' || c == '-')).unwrap_or(rest.len());
        if end > 0 {
            let id = rest[..end].to_string();
            if !out.contains(&id) { out.push(id); }
        }
        rest = &rest[end..];
    }
    out
}

impl Backend {
    pub fn new(paths: AppPaths, mut cfg: AppConfig) -> Result<Self> {
        let mut db = Db::open(&paths.db_path)?;
        let welcome_id = db.ensure_welcome()?;
        if let Some(wid) = welcome_id {
            if cfg.open_tabs.is_empty() && cfg.active_note_id.is_none() {
                cfg.open_tabs = vec![wid];
                cfg.active_note_id = Some(wid);
            }
        }
        cfg.clamp();
        let _ = save_config(&paths.config_path, &cfg);
        Ok(Self { paths, db: Mutex::new(db), config: Mutex::new(cfg), exit_action: AtomicU8::new(0), close_cancelled: AtomicBool::new(false) })
    }

    pub fn save_ui_state(&self) {
        if let Ok(cfg) = self.config.lock() {
            let _ = save_config(&self.paths.config_path, &cfg);
        }
    }

    pub fn update_window_geometry(&self, width: u32, height: u32, x: i32, y: i32) {
        if let Ok(mut cfg) = self.config.lock() {
            cfg.window_width = Some(width);
            cfg.window_height = Some(height);
            if x > -30000 && y > -30000 { cfg.window_x = Some(x); cfg.window_y = Some(y); }
            let _ = save_config(&self.paths.config_path, &cfg);
        }
    }

    fn bootstrap(&self) -> Result<Value> {
        let db = self.db.lock().map_err(|_| anyhow!("数据层正忙，请稍后重试"))?;
        let mut cfg = self.config.lock().map_err(|_| anyhow!("配置正忙"))?.clone();
        let notes = db.list_notes_meta()?;
        let note_ids: std::collections::HashSet<i64> = notes.iter().filter_map(|n| n.get("id").and_then(|v| v.as_i64())).collect();
        cfg.open_tabs.retain(|id| note_ids.contains(id));
        cfg.open_tabs.dedup();
        if let Some(a) = cfg.active_note_id {
            if !note_ids.contains(&a) { cfg.active_note_id = None; }
        }
        if let Ok(mut guard) = self.config.lock() { *guard = cfg.clone(); }
        let folders = db.folders_with_totals()?;
        let stats = db.stats()?;
        Ok(json!({
            "ok": true,
            "app_version": APP_VERSION,
            "engine": "Rust + WebView2",
            "data_dir": self.paths.data_dir.to_string_lossy(),
            "config_dir": self.paths.config_dir.to_string_lossy(),
            "config": cfg,
            "folders": folders,
            "notes": notes,
            "stats": stats,
        }))
    }

    fn get_note_bundle(&self, id: i64) -> Result<Value> {
        let db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
        let note = db.get_note(id)?.ok_or_else(|| anyhow!("笔记不存在或已被删除"))?;
        let html = note.get("content_html").and_then(|v| v.as_str()).unwrap_or("");
        let mut rows = Vec::new();
        for rid in extract_refs(html, "lnrow://") {
            if let Some(row) = db.get_image_row(&rid)? { rows.push(row); }
        }
        let mut sets = Vec::new();
        for sid in extract_refs(html, "lnset://") {
            if let Some(set) = db.get_text_set(&sid)? { sets.push(set); }
        }
        Ok(json!({"ok": true, "note": note, "rows": rows, "sets": sets}))
    }

    pub fn get_media(&self, id: &str) -> Option<(String, Vec<u8>)> {
        let db = self.db.lock().ok()?;
        db.get_image(id).ok().flatten()
    }

    fn default_backup_name(&self, prefix: &str, ext: &str) -> String {
        let stamp = chrono::Local::now().format("%Y%m%d-%H%M");
        format!("{prefix}-{stamp}.{ext}")
    }

    pub fn export_json_to(&self, path: &Path) -> Result<Value> {
        let db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
        let data = db.export_data()?;
        let s = serde_json::to_string_pretty(&data)?;
        fs::write(path, s).with_context(|| format!("写入 JSON 失败: {}", path.display()))?;
        Ok(json!({"ok": true, "path": path.to_string_lossy(), "notes": data.get("notes").and_then(|v| v.as_array()).map(|a| a.len()).unwrap_or(0)}))
    }

    pub fn backup_zip_to(&self, path: &Path) -> Result<Value> {
        let tmp = self.paths.data_dir.join(format!(".lifenotes-backup-{}.db", uuid::Uuid::new_v4().simple()));
        let result: Result<Value> = (|| {
            let data;
            {
                let db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                db.conn.execute("VACUUM INTO ?1", rusqlite::params![tmp.to_string_lossy()])?;
                data = db.export_data()?;
            }
            let file = fs::File::create(path).with_context(|| format!("无法创建备份文件: {}", path.display()))?;
            let mut zw = zip::ZipWriter::new(file);
            let opts = FileOptions::default().compression_method(zip::CompressionMethod::Deflated).unix_permissions(0o644);
            zw.start_file("lifenotes.db", opts)?;
            let mut snap = fs::File::open(&tmp)?;
            std::io::copy(&mut snap, &mut zw)?;
            zw.start_file("lifenotes_export.json", opts)?;
            zw.write_all(serde_json::to_string_pretty(&data)?.as_bytes())?;
            zw.start_file("README_迁移说明.txt", opts)?;
            zw.write_all("LifeNotes 数据备份\r\n==================\r\n1) lifenotes.db 是完整数据库（文件夹、文档、图片、图片行、文字集、编辑时间记录全在里面）。\r\n   关闭程序后，把 lifenotes.db 放进新的数据目录即可迁移。\r\n2) lifenotes_export.json 是可读 JSON 快照，可在“设置 → 数据与备份 → 导入 JSON”恢复。\r\n3) 本备份由 LifeNotes 3.1 · 木星书房生成。\r\n".as_bytes())?;
            zw.finish()?;
            Ok(json!({"ok": true, "path": path.to_string_lossy()}))
        })();
        let _ = fs::remove_file(&tmp);
        result
    }

    pub fn import_json_from(&self, path: &Path) -> Result<Value> {
        let raw = fs::read_to_string(path).with_context(|| format!("读取 JSON 失败: {}", path.display()))?;
        let payload: Value = serde_json::from_str(&raw).map_err(|_| anyhow!("文件格式不正确：不是有效的 JSON"))?;
        let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
        db.import_data(&payload, "merge")
    }

    fn choose_file_save(&self, default_name: &str, filter_name: &str, ext: &str) -> Option<PathBuf> {
        rfd::FileDialog::new()
            .set_title("LifeNotes · 选择保存位置")
            .set_directory(&self.paths.data_dir)
            .set_file_name(default_name)
            .add_filter(filter_name, &[ext])
            .save_file()
    }

    fn choose_dir(&self, title: &str) -> Option<PathBuf> {
        rfd::FileDialog::new().set_title(title).set_directory(&self.paths.data_dir).pick_folder()
    }

    pub fn dispatch(&self, cmd: &str, body: Value) -> Value {
        match self.dispatch_inner(cmd, &body) {
            Ok(v) => v,
            Err(e) => json!({"ok": false, "error": e.to_string()}),
        }
    }

    fn dispatch_inner(&self, cmd: &str, body: &Value) -> Result<Value> {
        let arg_i64 = |key: &str| -> Result<i64> { body.get(key).and_then(|v| v.as_i64()).ok_or_else(|| anyhow!("缺少参数 {key}")) };
        let opt_i64 = |key: &str| -> Option<i64> { body.get(key).and_then(|v| v.as_i64()) };
        let arg_str = |key: &str| -> Result<String> { body.get(key).and_then(|v| v.as_str()).map(|s| s.to_string()).ok_or_else(|| anyhow!("缺少参数 {key}")) };
        match cmd {
            "bootstrap" => self.bootstrap(),
            "get_note" => self.get_note_bundle(arg_i64("id")?),
            "save_note" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let updated = db.save_note(arg_i64("id")?, &arg_str("title")?, &arg_str("html")?, &arg_str("text")?)?;
                let meta = db.list_notes_meta()?.into_iter().find(|n| n.get("id").and_then(|v| v.as_i64()) == Some(arg_i64("id").unwrap_or(0)));
                Ok(json!({"ok": true, "updated_at": updated, "meta": meta}))
            }
            "create_note" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let title = body.get("title").and_then(|v| v.as_str()).unwrap_or("未命名笔记");
                let id = db.create_note(opt_i64("group_id"), title, "<p><br></p>", "")?;
                Ok(json!({"ok": true, "id": id}))
            }
            "delete_note" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let id = arg_i64("id")?;
                db.delete_note(id)?;
                if let Ok(mut cfg) = self.config.lock() {
                    cfg.open_tabs.retain(|t| *t != id);
                    if cfg.active_note_id == Some(id) { cfg.active_note_id = None; }
                    let _ = save_config(&self.paths.config_path, &cfg);
                }
                Ok(json!({"ok": true}))
            }
            "move_note" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                db.move_note(arg_i64("id")?, opt_i64("folder_id"))?;
                Ok(json!({"ok": true}))
            }
            "create_folder" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let id = db.create_folder(&arg_str("name")?, opt_i64("parent_id"))?;
                Ok(json!({"ok": true, "id": id}))
            }
            "rename_folder" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                db.rename_folder(arg_i64("id")?, &arg_str("name")?)?;
                Ok(json!({"ok": true}))
            }
            "move_folder" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                db.move_folder(arg_i64("id")?, opt_i64("parent_id"))?;
                Ok(json!({"ok": true}))
            }
            "delete_folder" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                db.delete_folder(arg_i64("id")?)?;
                Ok(json!({"ok": true}))
            }
            "search" => {
                let db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let results = db.search(body.get("query").and_then(|v| v.as_str()).unwrap_or(""), opt_i64("folder_id"), body.get("recursive").and_then(|v| v.as_bool()).unwrap_or(true))?;
                Ok(json!({"ok": true, "results": results}))
            }
            "add_image" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let data = arg_str("data_base64")?;
                let (id, mime) = db.add_image_base64(&data)?;
                Ok(json!({"ok": true, "id": id, "mime": mime}))
            }
            "create_image_row" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
            let width = body.get("width").and_then(|v| v.as_f64()).unwrap_or(960.0);
                let height = body.get("height").and_then(|v| v.as_f64()).unwrap_or(240.0);
                let bg = body.get("background").and_then(|v| v.as_str()).unwrap_or("#FFFDF7");
                let id = db.create_image_row(arg_i64("note_id")?, width, height, bg)?;
                let row = db.get_image_row(&id)?;
                Ok(json!({"ok": true, "id": id, "row": row}))
            }
            "save_image_row" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let row = body.get("data").cloned().ok_or_else(|| anyhow!("缺少图片行数据"))?;
                db.save_image_row(&arg_str("id")?, row, opt_i64("note_id"))?;
                Ok(json!({"ok": true}))
            }
            "delete_image_row" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                db.delete_image_row(&arg_str("id")?)?;
                Ok(json!({"ok": true}))
            }
            "save_text_set" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let id = body.get("id").and_then(|v| v.as_str());
                let new_id = db.save_text_set(id, opt_i64("note_id"), body.get("title").and_then(|v| v.as_str()).unwrap_or(""), body.get("html").and_then(|v| v.as_str()).unwrap_or(""))?;
                let entry = db.get_text_set(&new_id)?;
                Ok(json!({"ok": true, "id": new_id, "set": entry}))
            }
            "delete_text_set" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                db.delete_text_set(&arg_str("id")?)?;
                Ok(json!({"ok": true}))
            }
            "create_edit_record" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let record = db.create_edit_record(
                    arg_i64("note_id")?,
                    &arg_str("edited_at")?,
                    body.get("description").and_then(|v| v.as_str()).unwrap_or(""),
                )?;
                Ok(json!({"ok": true, "record": record}))
            }
            "update_edit_record" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let record = db.update_edit_record(
                    arg_i64("id")?,
                    &arg_str("edited_at")?,
                    body.get("description").and_then(|v| v.as_str()).unwrap_or(""),
                )?;
                Ok(json!({"ok": true, "record": record}))
            }
            "delete_edit_record" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                db.delete_edit_record(arg_i64("id")?)?;
                Ok(json!({"ok": true}))
            }
            "save_ui" => {
                let mut cfg = self.config.lock().map_err(|_| anyhow!("配置正忙"))?;
                if let Some(v) = body.get("zoom").and_then(|v| v.as_f64()) { cfg.zoom = v; }
                if let Some(v) = body.get("page_width").and_then(|v| v.as_u64()) { cfg.page_width = v as u32; }
                if let Some(v) = body.get("fit_width").and_then(|v| v.as_bool()) { cfg.fit_width = v; }
                if let Some(v) = body.get("restore_tabs").and_then(|v| v.as_bool()) { cfg.restore_tabs = v; }
                if let Some(v) = body.get("open_tabs") { if let Ok(ids) = serde_json::from_value::<Vec<i64>>(v.clone()) { cfg.open_tabs = ids; } }
                if let Some(v) = body.get("active_note_id") {
                    cfg.active_note_id = if v.is_null() { None } else { v.as_i64() };
                }
                cfg.clamp();
                save_config(&self.paths.config_path, &cfg)?;
                Ok(json!({"ok": true}))
            }
            "choose_export_save" => {
                let default_name = body.get("default_name").and_then(|v| v.as_str()).unwrap_or("LifeNotes-导出.txt");
                let ext = body.get("ext").and_then(|v| v.as_str()).unwrap_or("txt");
                let label = body.get("label").and_then(|v| v.as_str()).unwrap_or("导出文件");
                match self.choose_file_save(default_name, label, ext) {
                    Some(p) => Ok(json!({"ok": true, "path": p.to_string_lossy()})),
                    None => Ok(json!({"ok": true, "canceled": true})),
                }
            }
            "choose_folder" => {
                let title = body.get("title").and_then(|v| v.as_str()).unwrap_or("选择文件夹");
                match self.choose_dir(title) {
                    Some(p) => Ok(json!({"ok": true, "path": p.to_string_lossy()})),
                    None => Ok(json!({"ok": true, "canceled": true})),
                }
            }
            "write_export_bundle" => {
                let target = PathBuf::from(arg_str("target_path")?);
                let is_dir = body.get("target_is_dir").and_then(|v| v.as_bool()).unwrap_or(false);
                let base_dir = if is_dir { target.clone() } else { target.parent().map(|p| p.to_path_buf()).unwrap_or_else(|| PathBuf::from(".")) };
                fs::create_dir_all(&base_dir)?;
                let mut written = Vec::new();
                if let Some(files) = body.get("files").and_then(|v| v.as_array()) {
                    for file in files {
                        let rel = file.get("relative_path").and_then(|v| v.as_str()).ok_or_else(|| anyhow!("导出文件缺少相对路径"))?;
                        let rel_path = Path::new(rel);
                        if rel_path.is_absolute() || rel_path.components().any(|c| !matches!(c, Component::Normal(_))) {
                            bail!("不安全的导出路径: {rel}");
                        }
                        let dest = base_dir.join(rel_path);
                        if let Some(parent) = dest.parent() { fs::create_dir_all(parent)?; }
                        let b64 = file.get("data_base64").and_then(|v| v.as_str()).ok_or_else(|| anyhow!("导出文件缺少内容"))?;
                        let bytes = base64::engine::general_purpose::STANDARD.decode(b64).map_err(|_| anyhow!("导出文件内容不是有效 Base64"))?;
                        fs::write(&dest, bytes).with_context(|| format!("写入导出文件失败: {}", dest.display()))?;
                        written.push(dest.to_string_lossy().to_string());
                    }
                }
                Ok(json!({"ok": true, "files": written}))
            }
            "backup_zip" => {
                let name = self.default_backup_name("LifeNotes-数据备份", "zip");
                let Some(path) = self.choose_file_save(&name, "ZIP 备份", "zip") else { return Ok(json!({"ok": true, "canceled": true})); };
                let mut v = self.backup_zip_to(&path)?;
                if let Some(obj) = v.as_object_mut() { obj.insert("path".into(), json!(path.to_string_lossy())); }
                Ok(v)
            }
            "export_json" => {
                let name = self.default_backup_name("LifeNotes-全部数据", "json");
                let Some(path) = self.choose_file_save(&name, "JSON 数据", "json") else { return Ok(json!({"ok": true, "canceled": true})); };
                self.export_json_to(&path)
            }
            "import_json" => {
                let Some(path) = rfd::FileDialog::new().set_title("选择 LifeNotes JSON 数据").set_directory(&self.paths.data_dir).add_filter("JSON 数据", &["json"]).pick_file() else { return Ok(json!({"ok": true, "canceled": true})); };
                let mut v = self.import_json_from(&path)?;
                if let Some(obj) = v.as_object_mut() { obj.insert("ok".into(), json!(true)); obj.insert("path".into(), json!(path.to_string_lossy())); }
                Ok(v)
            }
            "cleanup_unused" => {
                let mut db = self.db.lock().map_err(|_| anyhow!("数据层正忙"))?;
                let mut v = db.cleanup_unused()?;
                v.as_object_mut().unwrap().insert("ok".into(), json!(true));
                Ok(v)
            }
            "choose_data_dir" => {
                let Some(mut path) = rfd::FileDialog::new().set_title("选择 LifeNotes 数据目录").set_directory(&self.paths.data_dir).pick_folder() else { return Ok(json!({"ok": true, "canceled": true})); };
                validate_new_data_dir(&path)?;
                path = path.canonicalize().unwrap_or(path);
                let mut cfg = self.config.lock().map_err(|_| anyhow!("配置正忙"))?;
                cfg.data_dir = Some(path.to_string_lossy().to_string());
                save_config(&self.paths.config_path, &cfg)?;
                Ok(json!({"ok": true, "path": path.to_string_lossy(), "restart_required": true}))
            }
            "open_data_dir" => {
                let _ = Command::new("explorer.exe").arg(&self.paths.data_dir).spawn();
                Ok(json!({"ok": true}))
            }
            "open_url" => {
                let url = arg_str("url")?;
                if !(url.starts_with("https://") || url.starts_with("http://")) { bail!("只允许打开 http/https 链接"); }
                let _ = Command::new("explorer.exe").arg(url).spawn();
                Ok(json!({"ok": true}))
            }
            "open_config_dir" => {
                let _ = Command::new("explorer.exe").arg(&self.paths.config_dir).spawn();
                Ok(json!({"ok": true}))
            }
            "request_close" => {
                self.exit_action.store(1, Ordering::SeqCst);
                Ok(json!({"ok": true}))
            }
            "cancel_close" => {
                self.close_cancelled.store(true, Ordering::SeqCst);
                Ok(json!({"ok": true}))
            }
            "request_restart" => {
                self.exit_action.store(2, Ordering::SeqCst);
                Ok(json!({"ok": true}))
            }
            _ => Err(anyhow!("未知命令: {cmd}")),
        }
    }
}

#[allow(dead_code)]
fn _keep_helpers_used() {
    let _ = strip_html("");
    let _ = now_str();
}
