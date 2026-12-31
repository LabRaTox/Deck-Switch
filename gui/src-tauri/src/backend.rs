//! Where the backend listens, taken from the configuration of the user.

use std::path::PathBuf;

use serde_json::Value;

const DEFAULT_HOST: &str = "127.0.0.1";
const DEFAULT_PORT: u64 = 8770;

fn config_file() -> Option<PathBuf> {
  let folder = match std::env::var_os("XDG_CONFIG_HOME") {
    Some(folder) if !folder.is_empty() => PathBuf::from(folder),
    _ => PathBuf::from(std::env::var_os("HOME")?).join(".config"),
  };
  Some(folder.join("deckswitch").join("config.json"))
}

/// Eine fehlende oder kaputte Datei ergibt die Voreinstellung, genau wie im
/// Backend.
fn url_from(config: &str) -> String {
  let config: Value = serde_json::from_str(config).unwrap_or_default();
  let app = &config["app"];
  let port = app["port"]
    .as_u64()
    .filter(|port| (1..=65535).contains(port))
    .unwrap_or(DEFAULT_PORT);
  let host = match app["host"].as_str().map(str::trim) {
    // Auf allen Adressen lauschen heißt: Von hier aus reicht die eigene.
    None | Some("" | "0.0.0.0" | "::") => DEFAULT_HOST.to_string(),
    Some(host) if host.contains(':') && !host.starts_with('[') => format!("[{host}]"),
    Some(host) => host.to_string(),
  };
  format!("http://{host}:{port}")
}

/// Gibt der Oberfläche die Adresse mit, bevor deren erstes Skript läuft.
pub fn plugin<R: tauri::Runtime>() -> tauri::plugin::TauriPlugin<R> {
  let config = config_file()
    .and_then(|file| std::fs::read_to_string(file).ok())
    .unwrap_or_default();
  tauri::plugin::Builder::new("backend-address")
    .js_init_script(format!(
      "window.DECKSWITCH_BACKEND = {};",
      Value::from(url_from(&config))
    ))
    .build()
}

#[cfg(test)]
mod tests {
  use super::url_from;

  #[test]
  fn reads_the_address() {
    let default = "http://127.0.0.1:8770";
    for (config, expected) in [
      ("", default),
      ("{ broken", default),
      ("{}", default),
      (r#"{"app": {"port": 0}}"#, default),
      (r#"{"app": {"port": 99999}}"#, default),
      (r#"{"app": {"port": 8791}, "port": 1}"#, "http://127.0.0.1:8791"),
      (r#"{"app": {"host": "0.0.0.0", "port": 9000}}"#, "http://127.0.0.1:9000"),
      (r#"{"app": {"host": "::1"}}"#, "http://[::1]:8770"),
      (r#"{"app": {"host": "192.0.2.7"}}"#, "http://192.0.2.7:8770"),
    ] {
      assert_eq!(url_from(config), expected, "{config}");
    }
  }
}
