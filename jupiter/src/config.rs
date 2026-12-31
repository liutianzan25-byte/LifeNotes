//! Data/config directory resolution and the small persistent UI state file.

use anyhow::{Context, Result, anyhow};
use serde::{Deserialize, Serialize};
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

pub const APP_NAME: &str = "LifeNotes";
pub const APP_VERSION: &str = "3.1.1";
pub const DB_FILENAME: &str = "lifenotes.db";
pub const DEFAULT_PAGE_WIDTH: u32 = 960;
pub const DEFAULT_ZOOM: f64 = 1.0;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct AppConfig {
    pub zoom: f64,
    pub page_width: u32,
    pub fit_width: bool,
    pub open_tabs: Vec<i64>,
    pub active_note_id: Option<i64>,
    pub restore_tabs: bool,
    pub data_dir: Option<String>,
    pub window_width: Option<u32>,
    pub window_height: Option<u32>,
    pub window_x: Option<i32>,
    pub window_y: Option<i32>,
    /// Layout revision. v3.1.0 widens a legacy narrow page once (to 960) to
    /// reduce the empty side margins after the left rail was removed.
    pub layout_revision: u32,
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            zoom: DEFAULT_ZOOM,
            page_width: DEFAULT_PAGE_WIDTH,
            fit_width: false,
            open_tabs: Vec::new(),
            active_note_id: None,
            restore_tabs: true,
            data_dir: None,
            window_width: None,
            window_height: None,
            window_x: None,
            window_y: None,
            layout_revision: 0,
        }
    }
}

impl AppConfig {
    pub fn clamp(&mut self) {
        if !self.zoom.is_finite() {
            self.zoom = DEFAULT_ZOOM;
        }
        self.zoom = self.zoom.clamp(0.6, 2.0);
        self.page_width = self.page_width.clamp(560, 1200);
    }
}

#[derive(Debug, Clone)]
pub struct AppPaths {
    pub exe_dir: PathBuf,
    pub config_dir: PathBuf,
    pub config_path: PathBuf,
    pub data_dir: PathBuf,
    pub db_path: PathBuf,
}

fn env_path(name: &str) -> Option<PathBuf> {
    env::var_os(name)
        .filter(|v| !v.is_empty())
        .map(|v| PathBuf::from(v))
}

fn ensure_dir(path: &Path) -> bool {
    if fs::create_dir_all(path).is_err() {
        return false;
    }
    let probe = path.join(".lifenotes_write_test");
    match fs::write(&probe, b"ok") {
        Ok(_) => {
            let _ = fs::remove_file(probe);
            true
        }
        Err(_) => false,
    }
}

fn exe_dir() -> PathBuf {
    env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|p| p.to_path_buf()))
        .unwrap_or_else(|| env::current_dir().unwrap_or_else(|_| PathBuf::from(".")))
}

fn resolve_config_dir(exe_dir: &Path, data_hint: Option<&Path>) -> PathBuf {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Some(p) = env_path("LIFENOTES_CONFIG_DIR") {
        candidates.push(p);
    }
    // Portable copies keep their UI state beside the executable, too.
    if exe_dir.join("portable.txt").exists() || exe_dir.join("LifeNotesData").is_dir() {
        candidates.push(exe_dir.join(".lifenotes_config"));
    }
    if let Some(appdata) = env_path("APPDATA") {
        candidates.push(appdata.join(APP_NAME));
    }
    if let Some(local) = env_path("LOCALAPPDATA") {
        candidates.push(local.join(APP_NAME));
    }
    if let Some(home) = env_path("USERPROFILE") {
        candidates.push(home.join(".lifenotes"));
    }
    candidates.push(exe_dir.join(".lifenotes_config"));
    if let Some(h) = data_hint {
        candidates.push(h.join(".lifenotes_config"));
    }
    for c in &candidates {
        if ensure_dir(c) {
            return c.clone();
        }
    }
    env_path("TEMP").unwrap_or_else(|| exe_dir.to_path_buf())
}

fn portable_data_dir(exe_dir: &Path) -> Option<PathBuf> {
    let marker = exe_dir.join("portable.txt");
    let candidate = exe_dir.join("LifeNotesData");
    if marker.exists() || candidate.is_dir() {
        Some(candidate)
    } else {
        None
    }
}

/// Choose the WebView2 user-data directory.
///
/// A normal installed copy lives under `Program Files`, where WebView2 cannot
/// create its default cache beside the executable. Installed builds therefore
/// use `%LOCALAPPDATA%\LifeNotes\WebView2`, which is also preserved across
/// upgrades. Portable copies keep the cache beside the executable.
pub fn resolve_webview_data_dir(
    exe_dir: &Path,
    config_dir: &Path,
    portable: bool,
    local_app_data: Option<&Path>,
    override_dir: Option<&Path>,
) -> PathBuf {
    if let Some(path) = override_dir {
        return path.to_path_buf();
    }
    if portable {
        return exe_dir.join("LifeNotes.exe.WebView2");
    }
    if let Some(local) = local_app_data {
        return local.join(APP_NAME).join("WebView2");
    }
    config_dir.join("WebView2")
}

pub fn webview_data_dir(paths: &AppPaths) -> PathBuf {
    let portable = paths.exe_dir.join("portable.txt").exists() || paths.exe_dir.join("LifeNotesData").is_dir();
    let local = env_path("LOCALAPPDATA");
    let override_dir = env_path("LIFENOTES_WEBVIEW_DIR");
    resolve_webview_data_dir(
        &paths.exe_dir,
        &paths.config_dir,
        portable,
        local.as_deref(),
        override_dir.as_deref(),
    )
}

fn load_config_raw(config_path: &Path) -> AppConfig {
    fs::read_to_string(config_path)
        .ok()
        .and_then(|s| serde_json::from_str::<AppConfig>(&s).ok())
        .unwrap_or_default()
}

fn default_data_dir(exe_dir: &Path) -> PathBuf {
    let user = env_path("USERPROFILE");
    if let Some(home) = &user {
        let documents = home.join("Documents");
        if documents.is_dir() {
            return documents.join(APP_NAME);
        }
        return home.join(APP_NAME);
    }
    exe_dir.join("LifeNotesData")
}

fn unquote_ini(value: &str) -> String {
    let t = value.trim();
    if t.len() >= 2 && t.starts_with('"') && t.ends_with('"') {
        let inner = &t[1..t.len() - 1];
        inner.replace("\\\"", "\"").replace("\\\\", "\\")
    } else {
        t.to_string()
    }
}

/// Migrate the handful of visual/session settings the old PySide app stored in
/// `settings.ini`. The external settings.ini is left untouched.
fn migrate_legacy_ini(cfg: &mut AppConfig, config_dir: &Path) {
    let ini = config_dir.join("settings.ini");
    let Ok(raw) = fs::read_to_string(&ini) else {
        return;
    };
    let mut map = std::collections::HashMap::new();
    for line in raw.lines() {
        if let Some((k, v)) = line.split_once('=') {
            map.insert(k.trim().to_string(), unquote_ini(v));
        }
    }
    if let Some(v) = map.get("page_width").and_then(|v| v.parse::<u32>().ok()) {
        cfg.page_width = v;
    }
    if let Some(v) = map.get("zoom").and_then(|v| v.parse::<f64>().ok()) {
        cfg.zoom = v;
    }
    if let Some(v) = map.get("fit_width") {
        cfg.fit_width = !matches!(v.to_ascii_lowercase().as_str(), "false" | "0" | "no" | "");
    }
    if let Some(v) = map.get("open_tabs") {
        if let Ok(ids) = serde_json::from_str::<Vec<i64>>(&v) {
            cfg.open_tabs = ids;
        }
    }
    if let Some(v) = map.get("active_note_id").and_then(|v| v.parse::<i64>().ok()) {
        cfg.active_note_id = if v > 0 { Some(v) } else { None };
    }
    if let Some(v) = map.get("restore_session") {
        cfg.restore_tabs = !matches!(v.to_ascii_lowercase().as_str(), "false" | "0" | "no");
    }
    cfg.clamp();
}

pub fn save_config(path: &Path, cfg: &AppConfig) -> Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).ok();
    }
    let json = serde_json::to_string_pretty(cfg)?;
    let tmp = path.with_extension("json.tmp");
    fs::write(&tmp, json).with_context(|| format!("写入配置失败: {}", tmp.display()))?;
    fs::rename(&tmp, path).with_context(|| format!("保存配置失败: {}", path.display()))?;
    Ok(())
}

/// Resolve all runtime paths. Priority for data dir is compatible with v2.x:
/// CLI > LIFENOTES_DATA_DIR > portable mode > config.json > Documents\LifeNotes.
pub fn resolve_paths(cli_data_dir: Option<&str>) -> Result<(AppPaths, AppConfig)> {
    let exe = exe_dir();
    let data_hint = cli_data_dir
        .map(PathBuf::from)
        .or_else(|| env_path("LIFENOTES_DATA_DIR"))
        .or_else(|| portable_data_dir(&exe));
    let config_dir = resolve_config_dir(&exe, data_hint.as_deref());
    let config_path = config_dir.join("jupiter.json");
    let fresh_config = !config_path.exists();
    let mut cfg = load_config_raw(&config_path);
    if fresh_config {
        migrate_legacy_ini(&mut cfg, &config_dir);
    }
    cfg.clamp();
    let mut layout_changed = false;
    if cfg.layout_revision < 1 {
        if cfg.page_width < DEFAULT_PAGE_WIDTH { cfg.page_width = DEFAULT_PAGE_WIDTH; }
        cfg.layout_revision = 1;
        layout_changed = true;
    }

    let data_dir = if let Some(p) = cli_data_dir.filter(|s| !s.trim().is_empty()) {
        PathBuf::from(p)
    } else if let Some(p) = env_path("LIFENOTES_DATA_DIR") {
        p
    } else if let Some(p) = portable_data_dir(&exe) {
        p
    } else if let Some(p) = cfg.data_dir.as_ref().filter(|s| !s.trim().is_empty()) {
        PathBuf::from(p)
    } else {
        default_data_dir(&exe)
    };
    let data_dir = normalize_path(data_dir);
    fs::create_dir_all(&data_dir)
        .with_context(|| format!("无法创建数据目录: {}", data_dir.display()))?;
    let db_path = data_dir.join(DB_FILENAME);

    // Persist migrated settings so later launches remain stable. data_dir is only
    // written when it was explicitly chosen (not for CLI/env/portable overrides).
    if fresh_config {
        let mut to_save = cfg.clone();
        if to_save.data_dir.is_none()
            && cli_data_dir.is_none()
            && env_path("LIFENOTES_DATA_DIR").is_none()
            && portable_data_dir(&exe).is_none()
        {
            to_save.data_dir = Some(data_dir.to_string_lossy().to_string());
        }
        let _ = save_config(&config_path, &to_save);
    } else if layout_changed {
        let _ = save_config(&config_path, &cfg);
    }

    let paths = AppPaths {
        exe_dir: exe,
        config_dir,
        config_path,
        data_dir,
        db_path,
    };
    Ok((paths, cfg))
}

fn normalize_path(p: PathBuf) -> PathBuf {
    let abs = if p.is_absolute() {
        p
    } else {
        env::current_dir().unwrap_or_else(|_| PathBuf::from(".")).join(p)
    };
    // Avoid \\?\ prefixes leaking into the UI; fs::canonicalize is intentionally
    // not used because the target may not exist yet on first launch.
    let mut out = PathBuf::new();
    for comp in abs.components() {
        use std::path::Component::*;
        match comp {
            CurDir => {}
            ParentDir => {
                out.pop();
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

pub fn validate_new_data_dir(path: &Path) -> Result<()> {
    if path.as_os_str().is_empty() {
        return Err(anyhow!("数据目录不能为空"));
    }
    fs::create_dir_all(path).with_context(|| format!("无法创建目录: {}", path.display()))?;
    Ok(())
}
