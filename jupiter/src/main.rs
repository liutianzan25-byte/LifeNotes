#![windows_subsystem = "windows"]

use lifenotes_core::api::Backend;
use lifenotes_core::config::{resolve_paths, webview_data_dir};
use serde_json::{Value, json};
use std::borrow::Cow;
use std::fs;
use std::process::Command;
use std::sync::Arc;
use std::sync::atomic::Ordering;
use std::time::{Duration, Instant};
use tao::dpi::LogicalSize;
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoop};
use tao::window::{Icon, WindowBuilder};
use wry::http::{Request, Response};
use wry::{NewWindowResponse, WebContext, WebViewBuilder, WebViewBuilderExtWindows};

const ICON_RGBA: &[u8] = include_bytes!("../assets/icon.rgba");
const ICON_SIZE: u32 = 256;

fn arg_value(args: &[String], name: &str) -> Option<String> {
    let mut i = 0;
    while i < args.len() {
        if args[i] == name && i + 1 < args.len() {
            return Some(args[i + 1].clone());
        }
        if let Some(v) = args[i].strip_prefix(&format!("{name}=")) {
            return Some(v.to_string());
        }
        i += 1;
    }
    None
}

fn respond(status: u16, mime: &str, body: Vec<u8>, cache: &str, extra: Option<(&str, &str)>) -> Response<Cow<'static, [u8]>> {
    let mut builder = Response::builder()
        .status(status)
        .header("Content-Type", mime)
        .header("Cache-Control", cache)
        .header("X-Content-Type-Options", "nosniff");
    if let Some((k, v)) = extra {
        builder = builder.header(k, v);
    }
    builder.body(Cow::Owned(body)).unwrap_or_else(|_| Response::new(Cow::Borrowed(&[][..])))
}

fn json_response(v: Value) -> Response<Cow<'static, [u8]>> {
    let body = serde_json::to_vec(&v).unwrap_or_else(|_| b"{\"ok\":false,\"error\":\"serialization failed\"}".to_vec());
    respond(200, "application/json; charset=utf-8", body, "no-store", None)
}

fn dev_ui_override(path: &str) -> Option<Response<Cow<'static, [u8]>>> {
    let dir = std::env::var_os("LIFENOTES_UI_DIR")?;
    let dir = std::path::PathBuf::from(dir);
    let rel = match path {
        "/" | "/index.html" => "index.html",
        "/favicon.ico" => "assets/app.ico",
        other => other.trim_start_matches('/'),
    };
    if rel.contains("..") { return None; }
    let bytes = fs::read(dir.join(rel)).ok()?;
    let mime = if rel.ends_with(".html") { "text/html; charset=utf-8" }
        else if rel.ends_with(".css") { "text/css; charset=utf-8" }
        else if rel.ends_with(".js") { "text/javascript; charset=utf-8" }
        else if rel.ends_with(".svg") { "image/svg+xml" }
        else if rel.ends_with(".png") { "image/png" }
        else if rel.ends_with(".ico") { "image/x-icon" }
        else { "application/octet-stream" };
    Some(respond(200, mime, bytes, "no-store", None))
}

fn serve(backend: &Arc<Backend>, req: Request<Vec<u8>>) -> Response<Cow<'static, [u8]>> {
    let path = req.uri().path().to_string();
    if let Some(id) = path.strip_prefix("/media/") {
        let id: String = id.chars().take_while(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-').collect();
        return match backend.get_media(&id) {
            Some((mime, data)) => respond(200, &mime, data, "public, max-age=31536000, immutable", None),
            None => respond(404, "text/plain; charset=utf-8", "找不到这张图片".as_bytes().to_vec(), "no-store", None),
        };
    }
    if let Some(cmd) = path.strip_prefix("/api/") {
        let cmd = cmd.trim_end_matches('/');
        let body: Value = if req.body().is_empty() { json!({}) } else { serde_json::from_slice(req.body()).unwrap_or_else(|_| json!({})) };
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| backend.dispatch(cmd, body)))
            .unwrap_or_else(|_| json!({"ok": false, "error": "内部错误：命令执行异常"}));
        return json_response(result);
    }
    if let Some(resp) = dev_ui_override(&path) { return resp; }
    match path.as_str() {
        "/" | "/index.html" => respond(
            200,
            "text/html; charset=utf-8",
            include_bytes!("../ui/index.html").to_vec(),
            "no-store",
            Some(("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'")),
        ),
        "/css/style.css" => respond(200, "text/css; charset=utf-8", include_bytes!("../ui/css/style.css").to_vec(), "no-cache", None),
        "/js/app.js" => respond(200, "text/javascript; charset=utf-8", include_bytes!("../ui/js/app.js").to_vec(), "no-cache", None),
        "/js/editor.js" => respond(200, "text/javascript; charset=utf-8", include_bytes!("../ui/js/editor.js").to_vec(), "no-cache", None),
        "/js/image-row.js" => respond(200, "text/javascript; charset=utf-8", include_bytes!("../ui/js/image-row.js").to_vec(), "no-cache", None),
        "/js/exporters.js" => respond(200, "text/javascript; charset=utf-8", include_bytes!("../ui/js/exporters.js").to_vec(), "no-cache", None),
        "/assets/logo.svg" => respond(200, "image/svg+xml", include_bytes!("../ui/assets/logo.svg").to_vec(), "public, max-age=3600", None),
        "/assets/app.ico" => respond(200, "image/x-icon", include_bytes!("../assets/app.ico").to_vec(), "public, max-age=3600", None),
        "/assets/icon.png" => respond(200, "image/png", include_bytes!("../assets/icon.png").to_vec(), "public, max-age=3600", None),
        "/favicon.ico" => respond(200, "image/x-icon", include_bytes!("../assets/app.ico").to_vec(), "public, max-age=3600", None),
        _ => respond(404, "text/plain; charset=utf-8", "Not found".as_bytes().to_vec(), "no-store", None),
    }
}

fn panel_rgba() -> (u8, u8, u8, u8) { (245, 236, 221, 255) }

fn persist_geometry(window: &tao::window::Window, backend: &Backend) {
    let size = window.inner_size();
    if size.width > 0 && size.height > 0 {
        let (x, y) = window.outer_position().map(|p| (p.x, p.y)).unwrap_or((0, 0));
        backend.update_window_geometry(size.width, size.height, x, y);
    }
}

fn fail(message: &str) -> ! {
    let _ = rfd::MessageDialog::new().set_title("LifeNotes 无法启动").set_description(message).set_level(rfd::MessageLevel::Error).show();
    std::process::exit(1);
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.iter().any(|a| a == "--version" || a == "-V") {
        return;
    }
    let cli_data_dir = arg_value(&args, "--data-dir");
    let (paths, cfg) = match resolve_paths(cli_data_dir.as_deref()) {
        Ok(v) => v,
        Err(e) => fail(&format!("无法初始化数据目录：{e:#}")),
    };
    let error_log = paths.config_dir.join("lifenotes-error.log");
    let backend = match Backend::new(paths.clone(), cfg.clone()) {
        Ok(b) => Arc::new(b),
        Err(e) => {
            let _ = fs::write(&error_log, format!("启动失败: {e:#}\n"));
            fail(&format!("无法打开笔记数据库：\n{}\n\n{e:#}", paths.db_path.display()));
        }
    };
    let event_loop = EventLoop::new();
    let monitor = event_loop.primary_monitor();
    let (avail_w, avail_h) = monitor.as_ref().map(|m| {
        let sf = m.scale_factor();
        (m.size().width as f64 / sf, m.size().height as f64 / sf)
    }).unwrap_or((1920.0, 1080.0));
    // A little under half of the current monitor's logical width (≈883 px on a
    // 1920 px display), while keeping the editor and library usable.
    let min_w = (avail_w * 0.46).clamp(820.0, 1000.0);
    let default_w = 1420.0_f64.min((avail_w - 80.0).max(min_w));
    let default_h = 900.0_f64.min((avail_h - 100.0).max(680.0));
    let mut builder = WindowBuilder::new()
        .with_title("LifeNotes · 生活笔记")
        .with_min_inner_size(LogicalSize::new(min_w, 680.0));
    if let Some(m) = &monitor {
        let sf = m.scale_factor();
        let saved_w = cfg.window_width.unwrap_or((default_w * sf) as u32) as f64 / sf;
        let saved_h = cfg.window_height.unwrap_or((default_h * sf) as u32) as f64 / sf;
        builder = builder.with_inner_size(LogicalSize::new(saved_w.clamp(min_w, avail_w - 20.0), saved_h.clamp(680.0, avail_h - 20.0)));
    } else {
        builder = builder.with_inner_size(LogicalSize::new(default_w, default_h));
    }
    if let Ok(icon) = Icon::from_rgba(ICON_RGBA.to_vec(), ICON_SIZE, ICON_SIZE) {
        builder = builder.with_window_icon(Some(icon));
    }
    let window = match builder.build(&event_loop) {
        Ok(w) => w,
        Err(e) => fail(&format!("无法创建应用窗口：{e}")),
    };
    if let (Some(x), Some(y)) = (cfg.window_x, cfg.window_y) {
        if x > -20000 && y > -20000 {
            let _ = window.set_outer_position(tao::dpi::PhysicalPosition::new(x, y));
        }
    }

    let protocol_backend = backend.clone();
    let devtools = std::env::var("LIFENOTES_DEVTOOLS").map(|v| v == "1").unwrap_or(false);
    let init = "window.__LN_DESKTOP__ = true; window.__LN_APP_VERSION__ = '3.1.1';";
    // Keep the WebView2 profile out of Program Files. This context must stay
    // alive for the whole event loop, so it lives in `main` beside the window.
    let webview_profile = webview_data_dir(&paths);
    if let Err(e) = fs::create_dir_all(&webview_profile) {
        fail(&format!(
            "无法创建 WebView2 数据目录：\n{}\n\n{e}",
            webview_profile.display()
        ));
    }
    let mut web_context = WebContext::new(Some(webview_profile));
    let webview_builder = WebViewBuilder::new_with_web_context(&mut web_context)
        .with_url("lifenotes://app/index.html")
        .with_background_color(panel_rgba())
        .with_hotkeys_zoom(false)
        // The embedded, local-only UI needs clipboard access for the custom
        // copy / plain-text paste menu. Other permissions stay denied.
        .with_clipboard(true)
        .with_https_scheme(true)
        .with_permission_handler(|kind| match kind {
            wry::PermissionKind::ClipboardRead => wry::PermissionResponse::Allow,
            _ => wry::PermissionResponse::Deny,
        })
        .with_devtools(devtools)
        .with_initialization_script(init)
        .with_custom_protocol("lifenotes".into(), move |_id, req| serve(&protocol_backend, req))
        .with_navigation_handler(|url| {
            let internal = url.starts_with("lifenotes://app/") || url.starts_with("http://lifenotes.app/") || url.starts_with("https://lifenotes.app/") || url == "about:blank";
            if internal { return true; }
            if url.starts_with("http://") || url.starts_with("https://") {
                let _ = Command::new("explorer.exe").arg(url).spawn();
            }
            false
        })
        .with_new_window_req_handler(|url, _features| {
            if url.starts_with("http://") || url.starts_with("https://") {
                let _ = Command::new("explorer.exe").arg(url).spawn();
            }
            NewWindowResponse::Deny
        });
    let webview = match webview_builder.build(&window) {
        Ok(w) => w,
        Err(e) => fail(&format!("WebView2 初始化失败。\n请确认系统已安装 Microsoft Edge WebView2 Runtime。\n\n{e}")),
    };

    let mut close_requested_at: Option<Instant> = None;
    let backend_loop = backend.clone();
    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::WaitUntil(Instant::now() + Duration::from_millis(100));
        match event {
            Event::WindowEvent { event: WindowEvent::CloseRequested, .. } => {
                if close_requested_at.is_some() {
                    // A second click is an explicit "close now" even if the page is stuck.
                    persist_geometry(&window, &backend_loop);
                    *control_flow = ControlFlow::Exit;
                    return;
                }
                close_requested_at = Some(Instant::now());
                backend_loop.close_cancelled.store(false, Ordering::SeqCst);
                let _ = webview.evaluate_script("window.__lnDesktopClose ? window.__lnDesktopClose() : fetch('/api/request_close',{method:'POST',body:'{}'});");
            }
            Event::LoopDestroyed => {
                persist_geometry(&window, &backend_loop);
            }
            _ => {}
        }
        if let Some(t) = close_requested_at {
            if backend_loop.close_cancelled.swap(false, Ordering::SeqCst) {
                close_requested_at = None;
            } else if t.elapsed() > Duration::from_millis(1_800_000) {
                // Give the "save new note?" prompt time to be answered. A
                // second click on the native close button still closes at once.
                persist_geometry(&window, &backend_loop);
                *control_flow = ControlFlow::Exit;
                return;
            }
        }
        let action = backend_loop.exit_action.load(Ordering::SeqCst);
        if action == 1 {
            persist_geometry(&window, &backend_loop);
            *control_flow = ControlFlow::Exit;
        } else if action == 2 {
            persist_geometry(&window, &backend_loop);
            let new_dir = backend_loop.config.lock().ok().and_then(|c| c.data_dir.clone());
            if let Ok(exe) = std::env::current_exe() {
                let mut cmd = Command::new(exe);
                if let Some(dir) = new_dir {
                    if !dir.trim().is_empty() { cmd.arg("--data-dir").arg(dir); }
                }
                let _ = cmd.spawn();
            }
            *control_flow = ControlFlow::Exit;
        }
    });
}
