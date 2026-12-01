use crate::runner::default_runner_paths;
use serde::Serialize;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

#[derive(Debug, Serialize)]
pub struct DetectedApp {
    pub id: String,
    pub name: String,
    pub exe_path: String,
    pub desktop_installed: bool,
}

const OFFICE_APPS: &[(&str, &str, &str)] = &[
    ("word", "Microsoft Word", "WINWORD.EXE"),
    ("excel", "Microsoft Excel", "EXCEL.EXE"),
    ("powerpoint", "Microsoft PowerPoint", "POWERPNT.EXE"),
    ("outlook", "Microsoft Outlook", "OUTLOOK.EXE"),
    ("onenote", "Microsoft OneNote", "ONENOTE.EXE"),
];

fn find_office_root(prefix: &Path) -> Vec<PathBuf> {
    let candidates = [
        prefix.join("pfx/drive_c/Program Files/Microsoft Office/root/Office16"),
        prefix.join("drive_c/Program Files/Microsoft Office/root/Office16"),
    ];
    candidates.into_iter().filter(|p| p.exists()).collect()
}

/// Environment for starting an Office app from the launchers and the GUI.
///
/// * `PROTON_VERB=runinprefix` starts the app directly. With `run`, Proton's umu.exe forwards
///   every later launch to the session's first umu.exe and waits for an acknowledgement; when
///   that first instance is gone or busy, new launches hang, and apps started this way keep a
///   wine_threadpool thread spinning at 100% CPU.
/// * `runinprefix` skips Proton's prefix setup, which is where the DXVK overrides are added.
///   Without them Office falls back to wined3d and the ribbon, title bar and icons stay blank,
///   so they are passed explicitly (same set Proton uses for `run`).
/// * `GAMEID=umu-office363_<app>` gives every app its own X11 window class
///   (`steam_app_office363_<app>`, used as `StartupWMClass`). Without it all Office windows are
///   `steam_app_default`, which tiling compositors' default rules treat as a game (Hyprland
///   configs such as caelestia: idle inhibit, tearing, forced fullscreen). The suffix must not
///   contain `-`: umu turns `umu-office363-word` into app id 0.
const DXVK_OVERRIDES: &str = "d3d11=n;d3d10core=n;d3d9=n;dxgi=n;d3d12=n;d3d12core=n;lsteamclient=d";

fn app_env(prefix_path: &str, app_id: &str) -> Vec<(String, String)> {
    let runner = default_runner_paths();
    vec![
        ("PROTONPATH".into(), runner.proton_dir.to_string_lossy().into_owned()),
        ("WINEPREFIX".into(), prefix_path.to_string()),
        ("PROTON_VERB".into(), "runinprefix".into()),
        ("WINEDLLOVERRIDES".into(), DXVK_OVERRIDES.into()),
        ("PROTON_USE_XALIA".into(), "0".into()),
        ("DXVK_CONFIG".into(), "dxgi.syncInterval = 0".into()),
        ("GAMEID".into(), format!("umu-office363_{}", app_id)),
    ]
}

fn desktop_dir() -> PathBuf {
    dirs::data_local_dir()
        .unwrap_or_else(|| dirs::home_dir().unwrap_or_default().join(".local/share"))
        .join("applications")
}

#[tauri::command]
pub fn scan_installed_apps(prefix_path: String) -> Vec<DetectedApp> {
    let prefix = PathBuf::from(&prefix_path);
    let roots = find_office_root(&prefix);
    let apps_dir = desktop_dir();

    OFFICE_APPS
        .iter()
        .filter_map(|(id, name, exe)| {
            for root in &roots {
                let exe_path = root.join(exe);
                if exe_path.exists() {
                    let desktop_file = apps_dir.join(format!("office363-{}.desktop", id));
                    return Some(DetectedApp {
                        id: id.to_string(),
                        name: name.to_string(),
                        exe_path: exe_path.to_string_lossy().to_string(),
                        desktop_installed: desktop_file.exists(),
                    });
                }
            }
            None
        })
        .collect()
}

fn render_desktop_entry(app: &DetectedApp, prefix_path: &str, umu_run: &Path) -> String {
    let extra_arg = if app.id == "word" { " /q" } else { "" };
    let env: String = app_env(prefix_path, &app.id)
        .iter()
        .map(|(k, v)| format!("{}=\"{}\" ", k, v))
        .collect();
    format!(
        "[Desktop Entry]\nType=Application\nName={}\nExec=env {}\"{}\" \"{}\"{}\nIcon=application-x-ms-dos-executable\nStartupWMClass=steam_app_office363_{}\nCategories=Office;\nTerminal=false\n",
        app.name,
        env,
        umu_run.display(),
        app.exe_path,
        extra_arg,
        app.id
    )
}

fn normalize_prefix_path(path: &str) -> PathBuf {
    let p = Path::new(path);
    fs::canonicalize(p).unwrap_or_else(|_| {
        let trimmed = path.trim_end_matches('/');
        PathBuf::from(if trimmed.is_empty() { path } else { trimmed })
    })
}

fn launcher_matches_prefix(desktop_content: &str, target_prefix: &str) -> bool {
    let expected = normalize_prefix_path(target_prefix);
    let Some(exec_line) = desktop_content.lines().find(|l| l.starts_with("Exec=")) else {
        return false;
    };
    let Some(rest) = exec_line.split("WINEPREFIX=").nth(1) else {
        return false;
    };
    let existing = if let Some(quoted) = rest.strip_prefix('"') {
        match quoted.split_once('"') {
            Some((val, _)) => val,
            None => return false,
        }
    } else {
        rest.split_whitespace().next().unwrap_or("")
    };
    !existing.is_empty() && normalize_prefix_path(existing) == expected
}

#[tauri::command]
pub fn create_desktop_entries(prefix_path: String) -> Result<usize, String> {
    let apps = scan_installed_apps(prefix_path.clone());
    let apps_dir = desktop_dir();
    let runner = default_runner_paths();
    fs::create_dir_all(&apps_dir).map_err(|e| format!("Directory error: {}", e))?;

    let mut count = 0;
    for app in apps {
        let content = render_desktop_entry(&app, &prefix_path, &runner.umu_run);
        let file_path = apps_dir.join(format!("office363-{}.desktop", app.id));
        fs::write(&file_path, content).map_err(|e| format!("Write error: {}", e))?;
        count += 1;
    }

    Ok(count)
}

/// Update only existing Office363 launchers that already target `prefix_path`.
/// Avoids repointing the user's menu entries when repairing a secondary or test prefix.
pub fn update_matching_desktop_entries(prefix_path: String) -> Result<(usize, usize), String> {
    let apps = scan_installed_apps(prefix_path.clone());
    let apps_dir = desktop_dir();
    let runner = default_runner_paths();

    let mut updated = 0;
    let mut skipped = 0;
    for app in apps {
        let file_path = apps_dir.join(format!("office363-{}.desktop", app.id));
        let Ok(existing) = fs::read_to_string(&file_path) else {
            continue;
        };
        if !launcher_matches_prefix(&existing, &prefix_path) {
            skipped += 1;
            continue;
        }
        let content = render_desktop_entry(&app, &prefix_path, &runner.umu_run);
        fs::write(&file_path, content).map_err(|e| format!("Write error: {}", e))?;
        updated += 1;
    }

    Ok((updated, skipped))
}

#[tauri::command]
pub fn launch_wine_tool(prefix_path: String, tool: String) -> Result<(), String> {
    let runner = default_runner_paths();

    if tool == "kill" {
        let pfx = PathBuf::from(&prefix_path).join("pfx");
        let mut cmd = Command::new(runner.proton_dir.join("files/bin/wineserver"));
        crate::runner::sanitize_child_env_std(&mut cmd);
        cmd.arg("-k")
            .env("WINEPREFIX", pfx)
            .spawn()
            .map_err(|e| format!("wineserver error: {}", e))?;
        return Ok(());
    }

    let mut cmd = Command::new(&runner.umu_run);
    crate::runner::sanitize_child_env_std(&mut cmd);
    let app_id = OFFICE_APPS
        .iter()
        .find(|(_, _, exe)| tool.to_uppercase().ends_with(exe))
        .map(|(id, _, _)| *id)
        .unwrap_or("tool");
    cmd.envs(app_env(&prefix_path, app_id));

    if tool == "winecfg" {
        cmd.arg("winecfg");
    } else {
        cmd.arg(&tool);
        if tool.to_uppercase().ends_with("WINWORD.EXE") {
            cmd.arg("/q");
        }
    }

    cmd.spawn().map_err(|e| format!("Launch error: {}", e))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::launcher_matches_prefix;

    #[test]
    fn launcher_prefix_matching_protects_other_prefixes_and_custom_launchers() {
        let entry = "[Desktop Entry]\nType=Application\nExec=env PROTONPATH=\"/p\" WINEPREFIX=\"/home/user/.local/share/office363/proton_prefix\" PROTON_VERB=\"runinprefix\" \"/u\" \"/e\"\n";
        assert!(launcher_matches_prefix(
            entry,
            "/home/user/.local/share/office363/proton_prefix"
        ));
        assert!(launcher_matches_prefix(
            entry,
            "/home/user/.local/share/office363/proton_prefix/"
        ));
        assert!(!launcher_matches_prefix(
            entry,
            "/home/user/.local/share/office363/proton_prefix_copy"
        ));
        assert!(!launcher_matches_prefix(entry, "/tmp/test-prefix"));

        let custom = "[Desktop Entry]\nType=Application\nExec=/usr/local/bin/my-office-wrapper word\n";
        assert!(!launcher_matches_prefix(
            custom,
            "/home/user/.local/share/office363/proton_prefix"
        ));
    }
}
