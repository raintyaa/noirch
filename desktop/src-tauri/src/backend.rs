use std::env;
use std::ffi::OsString;
use std::fmt;
use std::io::{self, Read};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};

use serde::Serialize;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

const READY_TIMEOUT: Duration = Duration::from_secs(15);
const POLL_INTERVAL: Duration = Duration::from_millis(100);
const CONNECT_TIMEOUT: Duration = Duration::from_millis(200);

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BackendConnectionPayload {
    pub base_url: String,
    pub token: String,
}

impl fmt::Debug for BackendConnectionPayload {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("BackendConnectionPayload")
            .field("base_url", &self.base_url)
            .field("token", &"<redacted>")
            .finish()
    }
}

#[derive(Clone, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BackendStatusPayload {
    pub running: bool,
    pub base_url: Option<String>,
    pub workspace: Option<String>,
    pub last_error: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LauncherCommand {
    pub program: PathBuf,
    pub args_prefix: Vec<String>,
}

pub fn generate_ephemeral_token() -> Result<String, String> {
    let mut bytes = [0u8; 32];
    getrandom::getrandom(&mut bytes)
        .map_err(|err| format!("Failed to generate ephemeral server token: {err}"))?;
    let mut hex = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        use fmt::Write as _;
        let _ = write!(&mut hex, "{byte:02x}");
    }
    Ok(hex)
}

pub fn pick_free_loopback_port() -> Result<u16, String> {
    let listener = TcpListener::bind("127.0.0.1:0")
        .map_err(|err| format!("Failed to bind free loopback port: {err}"))?;
    let addr = listener
        .local_addr()
        .map_err(|err| format!("Failed to read bound loopback port: {err}"))?;
    Ok(addr.port())
}

pub fn strip_windows_verbatim_prefix(path: PathBuf) -> PathBuf {
    #[cfg(windows)]
    {
        if let Some(raw) = path.to_str() {
            if let Some(rest) = raw.strip_prefix(r"\\?\UNC\") {
                return PathBuf::from(format!(r"\\{rest}"));
            }
            if let Some(rest) = raw.strip_prefix(r"\\?\") {
                return PathBuf::from(rest);
            }
        }
    }
    path
}

fn has_workspace_yaml(dir: &Path) -> bool {
    dir.join("workspace.yaml").is_file()
}

pub fn discover_workspace(explicit: Option<&Path>, search_roots: &[PathBuf]) -> Option<PathBuf> {
    if let Some(path) = explicit {
        if has_workspace_yaml(path) {
            return Some(strip_windows_verbatim_prefix(
                path.canonicalize().unwrap_or_else(|_| path.to_path_buf()),
            ));
        }
        return None;
    }

    for root in search_roots {
        for ancestor in root.ancestors() {
            let demo = ancestor.join("examples").join("demo-workspace");
            if has_workspace_yaml(&demo) {
                return Some(strip_windows_verbatim_prefix(
                    demo.canonicalize().unwrap_or(demo),
                ));
            }
            if has_workspace_yaml(ancestor) {
                return Some(strip_windows_verbatim_prefix(
                    ancestor
                        .canonicalize()
                        .unwrap_or_else(|_| ancestor.to_path_buf()),
                ));
            }
        }
    }
    None
}

pub fn resolve_launcher(explicit_bin: Option<&str>, search_roots: &[PathBuf]) -> LauncherCommand {
    if let Some(raw) = explicit_bin {
        let trimmed = raw.trim();
        if !trimmed.is_empty() {
            return LauncherCommand {
                program: PathBuf::from(trimmed),
                args_prefix: Vec::new(),
            };
        }
    }

    let relative_candidates: &[&str] = if cfg!(windows) {
        &[".venv/Scripts/noirch.exe", ".venv/bin/noirch"]
    } else {
        &[".venv/bin/noirch", ".venv/Scripts/noirch.exe"]
    };

    for root in search_roots {
        for ancestor in root.ancestors() {
            for rel in relative_candidates {
                let candidate = ancestor.join(rel);
                if candidate.is_file() {
                    return LauncherCommand {
                        program: candidate,
                        args_prefix: Vec::new(),
                    };
                }
            }
        }
    }

    LauncherCommand {
        program: PathBuf::from("noirch"),
        args_prefix: Vec::new(),
    }
}

pub fn build_serve_args(workspace: Option<&Path>, port: u16) -> Vec<OsString> {
    let mut args = vec![OsString::from("serve")];
    if let Some(ws) = workspace {
        args.push(ws.as_os_str().to_os_string());
    }
    args.extend([
        OsString::from("--host"),
        OsString::from("127.0.0.1"),
        OsString::from("--port"),
        OsString::from(port.to_string()),
        OsString::from("--skip-model-check"),
    ]);
    args
}

fn drain_pipe<R: Read + Send + 'static>(pipe: Option<R>) {
    if let Some(mut reader) = pipe {
        thread::spawn(move || {
            let _ = io::copy(&mut reader, &mut io::sink());
        });
    }
}

fn parse_workspace_arg() -> Option<PathBuf> {
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        if arg == "--workspace" {
            return args.next().map(PathBuf::from);
        }
        if let Some(value) = arg.strip_prefix("--workspace=") {
            if !value.trim().is_empty() {
                return Some(PathBuf::from(value.trim()));
            }
        }
    }
    None
}

fn default_search_roots() -> Vec<PathBuf> {
    let mut roots = Vec::new();
    if let Ok(cwd) = env::current_dir() {
        roots.push(cwd);
    }
    if let Ok(exe) = env::current_exe() {
        if let Some(parent) = exe.parent() {
            roots.push(parent.to_path_buf());
        }
    }
    roots
}

fn read_child_stderr(child: &mut Child) -> String {
    let mut buffer = String::new();
    if let Some(mut stderr) = child.stderr.take() {
        let _ = stderr.read_to_string(&mut buffer);
    }
    buffer.trim().to_string()
}

pub struct BackendManager {
    child: Option<Child>,
    connection: Option<BackendConnectionPayload>,
    workspace: Option<PathBuf>,
    last_error: Option<String>,
}

impl fmt::Debug for BackendManager {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("BackendManager")
            .field("running", &self.child.is_some())
            .field("connection", &self.connection)
            .field("workspace", &self.workspace)
            .field("last_error", &self.last_error)
            .finish()
    }
}

impl BackendManager {
    pub fn start_default() -> Self {
        let roots = default_search_roots();
        let explicit_workspace = env::var("NOIRCH_WORKSPACE")
            .ok()
            .filter(|val| !val.trim().is_empty())
            .map(PathBuf::from)
            .or_else(parse_workspace_arg);

        let workspace: Option<PathBuf> = match explicit_workspace.as_deref() {
            Some(path) => match discover_workspace(Some(path), &[]) {
                Some(ws) => Some(ws),
                None => {
                    return Self {
                        child: None,
                        connection: None,
                        workspace: None,
                        last_error: Some(
                            "No workspace.yaml found at explicit workspace path. Check NOIRCH_WORKSPACE or --workspace <path>."
                                .to_string(),
                        ),
                    };
                }
            },
            None => None,
        };

        let explicit_bin = env::var("NOIRCH_BIN").ok();
        let launcher = resolve_launcher(explicit_bin.as_deref(), &roots);

        let token = match generate_ephemeral_token() {
            Ok(tok) => tok,
            Err(err) => {
                return Self {
                    child: None,
                    connection: None,
                    workspace,
                    last_error: Some(err),
                };
            }
        };

        let port = match pick_free_loopback_port() {
            Ok(p) => p,
            Err(err) => {
                return Self {
                    child: None,
                    connection: None,
                    workspace,
                    last_error: Some(err),
                };
            }
        };

        let mut command = Command::new(&launcher.program);
        command
            .args(&launcher.args_prefix)
            .args(build_serve_args(workspace.as_deref(), port))
            .env("NOIRCH_SERVER_TOKEN", &token)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        #[cfg(windows)]
        command.creation_flags(CREATE_NO_WINDOW);

        let mut child = match command.spawn() {
            Ok(proc) => proc,
            Err(err) => {
                return Self {
                    child: None,
                    connection: None,
                    workspace,
                    last_error: Some(format!(
                        "Failed to start '{}' serve sidecar: {err}",
                        launcher.program.display()
                    )),
                };
            }
        };

        let addr: SocketAddr = ([127, 0, 0, 1], port).into();
        let deadline = Instant::now() + READY_TIMEOUT;
        let mut ready = false;

        while Instant::now() < deadline {
            match child.try_wait() {
                Ok(Some(exit_status)) => {
                    let stderr = read_child_stderr(&mut child);
                    let detail = if stderr.is_empty() {
                        format!("noirch serve exited early with status {exit_status}.")
                    } else {
                        format!("noirch serve exited early ({exit_status}): {stderr}")
                    };
                    return Self {
                        child: None,
                        connection: None,
                        workspace,
                        last_error: Some(detail),
                    };
                }
                Ok(None) => {
                    if TcpStream::connect_timeout(&addr, CONNECT_TIMEOUT).is_ok() {
                        ready = true;
                        break;
                    }
                }
                Err(err) => {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Self {
                        child: None,
                        connection: None,
                        workspace,
                        last_error: Some(format!("Failed monitoring noirch serve process: {err}")),
                    };
                }
            }
            thread::sleep(POLL_INTERVAL);
        }

        if !ready {
            let _ = child.kill();
            let _ = child.wait();
            let stderr = read_child_stderr(&mut child);
            let detail = if stderr.is_empty() {
                format!("Timed out waiting for noirch serve on 127.0.0.1:{port}.")
            } else {
                format!("Timed out waiting for noirch serve on 127.0.0.1:{port}: {stderr}")
            };
            return Self {
                child: None,
                connection: None,
                workspace,
                last_error: Some(detail),
            };
        }

        // Drain piped stdout/stderr after readiness so Windows pipe buffers never block Uvicorn.
        drain_pipe(child.stdout.take());
        drain_pipe(child.stderr.take());

        Self {
            child: Some(child),
            connection: Some(BackendConnectionPayload {
                base_url: format!("http://127.0.0.1:{port}"),
                token,
            }),
            workspace,
            last_error: None,
        }
    }

    fn refresh_child_state(&mut self) {
        let mut exited_error: Option<String> = None;
        if let Some(child) = self.child.as_mut() {
            match child.try_wait() {
                Ok(Some(status)) => {
                    let stderr = read_child_stderr(child);
                    exited_error = Some(if stderr.is_empty() {
                        format!("noirch serve stopped unexpectedly with status {status}.")
                    } else {
                        format!("noirch serve stopped unexpectedly ({status}): {stderr}")
                    });
                }
                Ok(None) => {}
                Err(err) => {
                    exited_error = Some(format!("Failed checking noirch serve status: {err}"));
                }
            }
        }
        if let Some(message) = exited_error {
            self.child = None;
            self.connection = None;
            self.last_error = Some(message);
        }
    }

    pub fn connection(&mut self) -> Option<BackendConnectionPayload> {
        self.refresh_child_state();
        self.connection.clone()
    }

    pub fn last_error(&self) -> Option<&str> {
        self.last_error.as_deref()
    }

    pub fn status(&mut self) -> BackendStatusPayload {
        self.refresh_child_state();
        BackendStatusPayload {
            running: self.child.is_some(),
            base_url: self.connection.as_ref().map(|c| c.base_url.clone()),
            workspace: self.workspace.as_ref().map(|p| p.display().to_string()),
            last_error: self.last_error.clone(),
        }
    }

    pub fn shutdown(&mut self) {
        if let Some(mut child) = self.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
        self.connection = None;
    }
}

impl Drop for BackendManager {
    fn drop(&mut self) {
        self.shutdown();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn make_temp_dir(label: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = env::temp_dir().join(format!("noirch-tauri-test-{label}-{nanos}"));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn ephemeral_token_is_64_lowercase_hex_and_unique() {
        let tok_a = generate_ephemeral_token().unwrap();
        let tok_b = generate_ephemeral_token().unwrap();

        assert_eq!(tok_a.len(), 64);
        assert!(tok_a.bytes().all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase()));
        assert_ne!(tok_a, tok_b);
    }

    #[test]
    fn connection_payload_redacts_debug_and_serializes_camelcase() {
        let secret = "super-secret-ephemeral-token-value";
        let payload = BackendConnectionPayload {
            base_url: "http://127.0.0.1:8765".to_string(),
            token: secret.to_string(),
        };

        let dbg = format!("{payload:?}");
        assert!(dbg.contains("<redacted>"));
        assert!(!dbg.contains(secret));

        let json = serde_json::to_value(&payload).unwrap();
        assert_eq!(json["baseUrl"], "http://127.0.0.1:8765");
        assert_eq!(json["token"], secret);
        assert!(json.get("base_url").is_none());
    }

    #[test]
    fn pick_free_loopback_port_returns_nonzero() {
        let port = pick_free_loopback_port().unwrap();
        assert!(port > 0);
    }

    #[test]
    fn discover_workspace_handles_explicit_nested_and_missing() {
        let root = make_temp_dir("discover");
        let explicit_ws = root.join("custom-ws");
        fs::create_dir_all(&explicit_ws).unwrap();
        fs::write(explicit_ws.join("workspace.yaml"), "name: custom\n").unwrap();

        let found_explicit = discover_workspace(Some(&explicit_ws), &[]).unwrap();
        assert_eq!(
            found_explicit,
            strip_windows_verbatim_prefix(
                explicit_ws
                    .canonicalize()
                    .unwrap_or_else(|_| explicit_ws.clone())
            )
        );

        let demo_ws = root.join("repo").join("examples").join("demo-workspace");
        let nested_child = root.join("repo").join("desktop").join("src-tauri");
        fs::create_dir_all(&demo_ws).unwrap();
        fs::create_dir_all(&nested_child).unwrap();
        fs::write(demo_ws.join("workspace.yaml"), "name: demo\n").unwrap();

        let found_demo = discover_workspace(None, &[nested_child]).unwrap();
        assert_eq!(
            found_demo,
            strip_windows_verbatim_prefix(demo_ws.canonicalize().unwrap_or(demo_ws))
        );

        let empty_dir = root.join("empty");
        fs::create_dir_all(&empty_dir).unwrap();
        assert!(discover_workspace(None, &[empty_dir]).is_none());

        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn resolve_launcher_respects_override_venv_and_path_fallback() {
        let override_cmd = resolve_launcher(Some("C:\\custom\\noirch.exe"), &[]);
        assert_eq!(override_cmd.program, PathBuf::from("C:\\custom\\noirch.exe"));

        let root = make_temp_dir("launcher");
        let venv_bin = if cfg!(windows) {
            root.join(".venv").join("Scripts").join("noirch.exe")
        } else {
            root.join(".venv").join("bin").join("noirch")
        };
        let nested = root.join("desktop").join("sub");
        fs::create_dir_all(venv_bin.parent().unwrap()).unwrap();
        fs::create_dir_all(&nested).unwrap();
        fs::write(&venv_bin, b"stub").unwrap();

        let found_venv = resolve_launcher(None, &[nested]);
        assert_eq!(found_venv.program, venv_bin);

        let empty = make_temp_dir("launcher-empty");
        let fallback = resolve_launcher(None, std::slice::from_ref(&empty));
        assert_eq!(fallback.program, PathBuf::from("noirch"));

        let _ = fs::remove_dir_all(&root);
        let _ = fs::remove_dir_all(&empty);
    }

    #[test]
    fn strip_windows_verbatim_prefix_normalizes_paths() {
        let regular = PathBuf::from(r"D:\demo\my-workspace");
        assert_eq!(
            strip_windows_verbatim_prefix(regular.clone()),
            PathBuf::from(r"D:\demo\my-workspace")
        );

        #[cfg(windows)]
        {
            assert_eq!(
                strip_windows_verbatim_prefix(PathBuf::from(r"\\?\D:\demo\my-workspace")),
                PathBuf::from(r"D:\demo\my-workspace")
            );
            assert_eq!(
                strip_windows_verbatim_prefix(PathBuf::from(r"\\?\UNC\server\share\repo")),
                PathBuf::from(r"\\server\share\repo")
            );
        }
    }

    #[test]
    fn build_serve_args_passes_workspace_positionally() {
        let ws = Path::new(r"D:\demo\my-workspace");
        let args = build_serve_args(Some(ws), 9123);

        assert_eq!(args[0], OsString::from("serve"));
        assert_eq!(args[1], ws.as_os_str());
        assert!(!args.iter().any(|arg| arg == "--workspace"));
        assert_eq!(
            args[2..],
            [
                OsString::from("--host"),
                OsString::from("127.0.0.1"),
                OsString::from("--port"),
                OsString::from("9123"),
                OsString::from("--skip-model-check"),
            ]
        );
    }

    #[test]
    fn build_serve_args_defaults_to_no_project_scratchpad_when_omitted() {
        let args = build_serve_args(None, 9123);

        assert_eq!(
            args,
            [
                OsString::from("serve"),
                OsString::from("--host"),
                OsString::from("127.0.0.1"),
                OsString::from("--port"),
                OsString::from("9123"),
                OsString::from("--skip-model-check"),
            ]
        );
    }
}
