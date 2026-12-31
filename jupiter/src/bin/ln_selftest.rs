//! Headless regression suite for the Rust storage/API layer.
//! Usage: ln-selftest.exe [--data-dir <scratch-dir>]
//! It never touches the user's real LifeNotes database.

use base64::Engine;
use lifenotes_core::api::Backend;
use lifenotes_core::config::{AppConfig, AppPaths, resolve_webview_data_dir, save_config};
use serde_json::{Value, json};
use std::fs;
use std::path::{Path, PathBuf};

struct Checker { passed: usize, failed: usize }
impl Checker {
    fn check(&mut self, ok: bool, label: &str) {
        if ok { self.passed += 1; println!("[PASS] {label}"); }
        else { self.failed += 1; println!("[FAIL] {label}"); }
    }
    fn ok(&mut self, r: &Value, label: &str) -> Value {
        let good = r.get("ok").and_then(|v| v.as_bool()).unwrap_or(false);
        self.check(good, label);
        if !good { println!("       response: {r}"); }
        r.clone()
    }
}

fn make_backend(root: &Path) -> Backend {
    let data = root.join("data");
    let config = root.join("config");
    fs::create_dir_all(&data).unwrap();
    fs::create_dir_all(&config).unwrap();
    let paths = AppPaths { exe_dir: root.to_path_buf(), config_dir: config.clone(), config_path: config.join("jupiter.json"), data_dir: data.clone(), db_path: data.join("lifenotes.db") };
    Backend::new(paths, AppConfig::default()).expect("backend")
}

fn main() {
    let mut scratch_arg: Option<PathBuf> = None;
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut i = 0;
    while i < args.len() {
        if args[i] == "--data-dir" && i + 1 < args.len() { scratch_arg = Some(PathBuf::from(&args[i + 1])); i += 2; } else { i += 1; }
    }
    let root = scratch_arg.unwrap_or_else(|| std::env::temp_dir().join(format!("lifenotes-selftest-{}", uuid::Uuid::new_v4().simple())));
    let _ = fs::remove_dir_all(&root);
    fs::create_dir_all(&root).unwrap();
    let mut c = Checker { passed: 0, failed: 0 };
    // Installed builds must never try to create the WebView2 cache under
    // Program Files; portable builds keep it next to the executable.
    let installed_cache = resolve_webview_data_dir(
        Path::new(r"C:\Program Files\LifeNotes"),
        Path::new(r"C:\Users\Alice\AppData\Roaming\LifeNotes"),
        false,
        Some(Path::new(r"C:\Users\Alice\AppData\Local")),
        None,
    );
    c.check(
        installed_cache == Path::new(r"C:\Users\Alice\AppData\Local").join("LifeNotes").join("WebView2"),
        "installed WebView2 cache lives under LocalAppData",
    );
    let portable_cache = resolve_webview_data_dir(
        Path::new(r"D:\Portable\LifeNotes"),
        Path::new(r"D:\Portable\LifeNotes\.lifenotes_config"),
        true,
        Some(Path::new(r"C:\Users\Alice\AppData\Local")),
        None,
    );
    c.check(
        portable_cache == Path::new(r"D:\Portable\LifeNotes").join("LifeNotes.exe.WebView2"),
        "portable WebView2 cache stays beside executable",
    );
    let override_cache = resolve_webview_data_dir(
        Path::new(r"C:\Program Files\LifeNotes"),
        Path::new(r"C:\Users\Alice\AppData\Roaming\LifeNotes"),
        false,
        Some(Path::new(r"C:\Users\Alice\AppData\Local")),
        Some(Path::new(r"E:\isolated\webview")),
    );
    c.check(override_cache == Path::new(r"E:\isolated\webview"), "WebView2 cache override is honoured");
    let b = make_backend(&root);
    let boot = c.ok(&b.dispatch("bootstrap", json!({})), "bootstrap fresh database");
    c.check(boot["stats"]["notes"].as_i64().unwrap_or(0) == 1, "welcome note seeded");
    c.check(boot["folders"].as_array().map(|a| a.len()).unwrap_or(0) == 1, "default folder seeded");
    let welcome_id = boot["config"]["active_note_id"].as_i64().unwrap_or(0);
    let bundle = c.ok(&b.dispatch("get_note", json!({"id": welcome_id})), "read welcome note bundle");
    c.check(bundle["note"]["content_html"].as_str().unwrap_or("").contains("木星"), "welcome note stores warm HTML");

    let fa = c.ok(&b.dispatch("create_folder", json!({"name":"读书笔记"})), "create root folder");
    let fa_id = fa["id"].as_i64().unwrap_or(0);
    let fb = c.ok(&b.dispatch("create_folder", json!({"name":"小说","parent_id":fa_id})), "create nested folder");
    let fb_id = fb["id"].as_i64().unwrap_or(0);
    let dup = b.dispatch("create_folder", json!({"name":"小说","parent_id":fa_id}));
    c.check(dup["ok"] == false && dup["error"].as_str().unwrap_or("").contains("已经有"), "reject duplicate sibling");
    let fc = c.ok(&b.dispatch("create_folder", json!({"name":"小说"})), "same name allowed under another parent");
    let fc_id = fc["id"].as_i64().unwrap_or(0);
    let cycle = b.dispatch("move_folder", json!({"id":fa_id,"parent_id":fb_id}));
    c.check(cycle["ok"] == false, "reject moving folder into descendant");
    c.ok(&b.dispatch("rename_folder", json!({"id":fc_id,"name":"小说收藏"})), "rename folder");
    c.ok(&b.dispatch("move_folder", json!({"id":fc_id,"parent_id":fa_id})), "move folder across tree");

    let nn = c.ok(&b.dispatch("create_note", json!({"group_id":fb_id,"title":"星空下的散步"})), "create note in nested folder");
    let nid = nn["id"].as_i64().unwrap_or(0);
    let body = "<p>今晚的<b>木星</b>很亮。</p><table><tbody><tr><td><p>条纹</p></td><td><p>大红斑</p></td></tr></tbody></table>";
    c.ok(&b.dispatch("save_note", json!({"id":nid,"title":"星空下的散步","html":body,"text":"今晚的木星很亮。 条纹 大红斑"})), "save rich note");
    c.ok(&b.dispatch("move_note", json!({"id":nid,"folder_id":fa_id})), "move note");
    let boot2 = c.ok(&b.dispatch("bootstrap", json!({})), "bootstrap after mutations");
    let meta = boot2["notes"].as_array().unwrap().iter().find(|n| n["id"] == nid).cloned().unwrap_or(Value::Null);
    c.check(meta["folder_path"].as_str().unwrap_or("") == "读书笔记", "note folder path updates");

    // A real 1x1 transparent PNG.
    let png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgQIAH5cJ7wAAAABJRU5ErkJggg==";
    let img = c.ok(&b.dispatch("add_image", json!({"data_base64": png_b64})), "store PNG image");
    let img_id = img["id"].as_str().unwrap_or("").to_string();
    c.check(img["mime"].as_str() == Some("image/png"), "sniff PNG mime");
    let bad_img = b.dispatch("add_image", json!({"data_base64": base64::engine::general_purpose::STANDARD.encode(b"not an image")}));
    c.check(bad_img["ok"] == false, "reject non-image uploads");
    let row = c.ok(&b.dispatch("create_image_row", json!({"note_id":nid,"width":820,"height":240})), "create image row");
    let row_id = row["id"].as_str().unwrap_or("").to_string();
    let row_data = json!({"version":3,"width":820,"height":240,"background":"#FFFDF7","items":[{"type":"image","id":img_id,"x":12,"y":10,"w":180,"h":120,"angle":0,"caption":{"text":"木星贴纸","align":"left"}}]});
    c.ok(&b.dispatch("save_image_row", json!({"id":row_id,"note_id":nid,"data":row_data})), "save image row with caption");
    let row_back = b.dispatch("get_note", json!({"id":nid}));
    c.check(row_back["rows"].as_array().map(|a| a.len()).unwrap_or(0) == 0, "rows are loaded only when referenced");
    let html_with_assets = format!("{body}<p><img src=\"lnrow://{row_id}\" width=\"820\" height=\"240\" /></p>");
    c.ok(&b.dispatch("save_note", json!({"id":nid,"title":"星空下的散步","html":html_with_assets,"text":"今晚的木星很亮。 条纹 大红斑"})), "embed image row placeholder");
    let row_back = c.ok(&b.dispatch("get_note", json!({"id":nid})), "reload note with image row");
    c.check(row_back["rows"][0]["items"][0]["caption"]["text"] == "木星贴纸", "caption persisted");
    c.check(row_back["rows"][0]["height"].as_f64() == Some(240.0), "row height invariant preserved");
    let media = b.get_media(&img_id);
    c.check(media.as_ref().map(|(m, d)| m == "image/png" && d.len() > 20).unwrap_or(false), "media bytes are served from DB");

    let set = c.ok(&b.dispatch("save_text_set", json!({"note_id":nid,"title":"长资料","html":"<p>木星是太阳系最大的行星。<b>气态巨行星</b></p>"})), "create text set");
    let set_id = set["id"].as_str().unwrap_or("").to_string();
    let html_with_set = format!("{html_with_assets}<p><img src=\"lnset://{set_id}\" width=\"120\" height=\"90\" /></p>");
    c.ok(&b.dispatch("save_note", json!({"id":nid,"title":"星空下的散步","html":html_with_set,"text":"今晚的木星很亮。 条纹 大红斑"})), "embed text set placeholder");
    c.ok(&b.dispatch("save_text_set", json!({"id":set_id,"note_id":nid,"title":"长资料·改","html":"<p>已修改：气态巨行星。</p>"})), "update text set");
    let search = c.ok(&b.dispatch("search", json!({"query":"气态巨行星"})), "search finds text-set content");
    c.check(search["results"].as_array().map(|a| a.iter().any(|r| r["id"] == nid)).unwrap_or(false), "search result contains the note");
    let search2 = c.ok(&b.dispatch("search", json!({"query":"木星"})), "search title and body");
    c.check(search2["results"].as_array().map(|a| !a.is_empty()).unwrap_or(false), "search has hits");

    // Recorded edit times: several records may belong to one note. The date is
    // explicitly supplied by the caller (the UI's first record defaults to the
    // date already displayed on the card, not to today).
    let rec = c.ok(&b.dispatch("create_edit_record", json!({"note_id":nid,"edited_at":"2026-11-12","description":"完成初稿"})), "record edit time from displayed date");
    c.check(rec["record"]["edited_at"] == "2026-11-12" && rec["record"]["description"] == "完成初稿", "edit record stores supplied date and description");
    let rec1_id = rec["record"]["id"].as_i64().unwrap_or(0);
    let rec2 = c.ok(&b.dispatch("create_edit_record", json!({"note_id":nid,"edited_at":"2026-11-13","description":"补充了图片行"})), "record a second edit time on the same note");
    let rec2_id = rec2["record"]["id"].as_i64().unwrap_or(0);
    c.check(rec2_id > 0 && rec2_id != rec1_id, "multiple edit records receive separate ids");
    let boot_rec = c.ok(&b.dispatch("bootstrap", json!({})), "bootstrap after edit record");
    let meta_rec = boot_rec["notes"].as_array().unwrap().iter().find(|n| n["id"] == nid).cloned().unwrap_or(Value::Null);
    c.check(meta_rec["edit_records"].as_array().map(|a| a.len()).unwrap_or(0) == 2 && meta_rec["edit_records"][0]["edited_at"] == "2026-11-13", "note metadata exposes all records newest first");
    let bad_rec = b.dispatch("create_edit_record", json!({"note_id":nid,"edited_at":"2026-13-45","description":"无效"}));
    c.check(bad_rec["ok"] == false, "reject invalid edit date");
    let upd = c.ok(&b.dispatch("update_edit_record", json!({"id":rec1_id,"edited_at":"2026-11-14","description":"修改后的初稿说明"})), "modify one edit record date and description");
    c.check(upd["record"]["id"] == rec1_id && upd["record"]["edited_at"] == "2026-11-14" && upd["record"]["description"] == "修改后的初稿说明", "edit record update replaces both fields without touching the other record");

    c.ok(&b.dispatch("save_ui", json!({"zoom":1.25,"page_width":960,"open_tabs":[nid,welcome_id],"active_note_id":nid,"restore_tabs":true})), "persist UI settings");
    let saved_cfg: Value = serde_json::from_str(&fs::read_to_string(&b.paths.config_path).unwrap()).unwrap();
    c.check(saved_cfg["page_width"] == 960 && saved_cfg["zoom"] == 1.25, "settings file stores zoom and width");
    let bad_ui = c.ok(&b.dispatch("save_ui", json!({"zoom":99,"page_width":10})), "clamp unreasonable UI settings");
    let _ = bad_ui;
    let clamped: Value = serde_json::from_str(&fs::read_to_string(&b.paths.config_path).unwrap()).unwrap();
    c.check(clamped["zoom"] == 2.0 && clamped["page_width"] == 560, "UI values clamped to safe ranges");

    let export_path = root.join("export.json");
    let out = b.export_json_to(&export_path);
    c.check(out.is_ok() && export_path.exists(), "export full JSON");
    let payload: Value = serde_json::from_str(&fs::read_to_string(&export_path).unwrap()).unwrap();
    c.check(payload["images"][&img_id]["mime"] == "image/png", "JSON export includes base64 images");
    c.check(payload["notes"].as_array().map(|a| a.len()).unwrap_or(0) == 2, "JSON export includes both notes");
    let exported_records = payload["edit_records"].as_array().cloned().unwrap_or_default();
    c.check(exported_records.len() == 2 && exported_records.iter().any(|r| r["description"] == "修改后的初稿说明") && exported_records.iter().any(|r| r["description"] == "补充了图片行"), "JSON export includes multiple edit records");
    let res = b.import_json_from(&export_path).unwrap();
    c.check(res["notes"].as_i64() == Some(0), "merge import skips existing notes");
    let mut imp = payload.clone();
    imp["notes"].as_array_mut().unwrap().push(json!({"id":999,"group_id":fa_id,"title":"导入的笔记","content_html":"<p>来自 JSON</p>","content_text":"来自 JSON","created_at":"2026-01-01 10:00:00","updated_at":"2026-01-01 10:00:00"}));
    let imp_path = root.join("import-extra.json");
    fs::write(&imp_path, serde_json::to_string(&imp).unwrap()).unwrap();
    let imported = b.import_json_from(&imp_path).unwrap();
    c.check(imported["notes"].as_i64() == Some(1), "merge import adds new note");
    let b_ok = c.ok(&b.dispatch("bootstrap", json!({})), "bootstrap after import");
    c.check(b_ok["stats"]["notes"].as_i64() == Some(3), "imported note visible in list");

    let zip_path = root.join("backup.zip");
    let zip_res = b.backup_zip_to(&zip_path);
    if let Err(e) = &zip_res { println!("       backup error: {e:#}"); }
    c.check(zip_res.is_ok() && zip_path.exists(), "create ZIP backup");
    if let Ok(file) = fs::File::open(&zip_path) {
        if let Ok(mut za) = zip::ZipArchive::new(file) {
            c.check(za.by_name("lifenotes.db").is_ok(), "backup contains SQLite database");
            c.check(za.by_name("lifenotes_export.json").is_ok(), "backup contains JSON snapshot");
        } else { c.check(false, "backup ZIP is readable"); }
    }

    // Unreferenced data cleanup.
    let orphan = c.ok(&b.dispatch("add_image", json!({"data_base64":png_b64})), "add orphan image");
    let _ = orphan;
    c.ok(&b.dispatch("save_text_set", json!({"note_id":nid,"title":"孤立","html":"<p>无人引用</p>"})), "add orphan text set");
    let cleaned = c.ok(&b.dispatch("cleanup_unused", json!({})), "clean unused data");
    c.check(cleaned["images"].as_i64().unwrap_or(0) >= 1, "orphan images cleaned");
    c.check(cleaned["sets"].as_i64().unwrap_or(0) >= 1, "orphan text sets cleaned");

    // Deleting a folder promotes content; it must never delete notes.
    c.ok(&b.dispatch("create_folder", json!({"name":"临时夹","parent_id":fa_id})), "prepare folder to delete");
    let boot3 = c.ok(&b.dispatch("bootstrap", json!({})), "bootstrap before folder delete");
    let temp_id = boot3["folders"].as_array().unwrap().iter().find(|f| f["name"]=="临时夹").and_then(|f| f["id"].as_i64()).unwrap_or(0);
    c.ok(&b.dispatch("move_note", json!({"id":nid,"folder_id":temp_id})), "move note into folder to delete");
    c.ok(&b.dispatch("delete_folder", json!({"id":temp_id})), "delete folder safely");
    let note_after = b.dispatch("get_note", json!({"id":nid}));
    c.check(note_after["ok"] == true && note_after["note"]["group_id"] == fa_id, "note promoted to parent folder");
    c.ok(&b.dispatch("delete_edit_record", json!({"id":rec2_id})), "delete one of several edit records");
    let note_one_rec = c.ok(&b.dispatch("get_note", json!({"id":nid})), "read note after deleting one edit record");
    c.check(note_one_rec["note"]["edit_records"].as_array().map(|a| a.len()).unwrap_or(99) == 1, "only the selected edit record is removed");
    c.ok(&b.dispatch("delete_edit_record", json!({"id":rec1_id})), "delete last edit record of note");
    let note_no_rec = c.ok(&b.dispatch("get_note", json!({"id":nid})), "read note after deleting all edit records");
    c.check(note_no_rec["note"]["edit_records"].as_array().map(|a| a.is_empty()).unwrap_or(false), "deleted edit records are no longer shown");
    c.ok(&b.dispatch("delete_note", json!({"id":welcome_id})), "delete note");
    let gone = b.dispatch("get_note", json!({"id":welcome_id}));
    c.check(gone["ok"] == false, "deleted note is gone");

    let _ = save_config(&b.paths.config_path, &AppConfig::default());
    println!("\n木星书房后端自检：共 {} 项，失败 {} 项", c.passed + c.failed, c.failed);
    if c.failed == 0 {
        println!("SELFTEST_OK");
        let _ = fs::remove_dir_all(&root);
    } else {
        eprintln!("自检目录保留用于排查：{}", root.display());
        std::process::exit(1);
    }
}
