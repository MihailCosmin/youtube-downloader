//! Ad blocking for the Browse tab with adblock-rust, the engine inside Brave.
//!
//! - Network: on Windows every request of the Browse webview is checked (`check`, hooked in
//!   `netfilter_win.rs`); WebKitGTK cannot hand requests to the app, so on Linux the network rules
//!   are converted to WebKit content rules (`content_rules`, loaded in `netfilter_linux.rs`).
//! - Cosmetic filters and scriptlets: YouTube's video ads are not blockable by URL, so uBO's
//!   scriptlets (json-prune, set-constant, ...) run in every frame before the page's scripts
//!   (`init_scripts`); other sites get their hiding rules when a page has loaded (`page_script`).
//!   `adblock/cosmetic.js`, first in every frame, applies them: CSS, procedural filters
//!   (:has-text, :upward, :xpath, :matches-css, :remove(), :remove-attr() ...), and generic
//!   hiding: the top frame sends its class names and ids (`class_id_message`, through
//!   `netfilter_win.rs` / `netfilter_linux.rs`) and gets the matching generic rules back.
//!
//! The filter lists are downloaded at start when older than a day and then once a day; the
//! compiled engine is kept in `<app data>/adblock/engine.dat` so that a start needs no network.

use std::collections::{BTreeMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, RwLock};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use adblock::content_blocking::{CbRule, CbType};
use adblock::cosmetic_filter_cache::{ProceduralOrActionFilter, UrlSpecificResources};
use adblock::lists::{FilterSet, ParseOptions, RuleTypes};
use adblock::request::Request;
use adblock::resources::{PermissionMask, Resource};
use adblock::Engine;
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, EventTarget, Manager, State};

const UASSETS: &str = "https://ublockorigin.github.io/uAssets/filters/";
const BRAVE_LISTS: &str = "https://raw.githubusercontent.com/brave/adblock-lists/master/brave-lists/";
/// Brave's own scriptlets (brave-youtube-*.js and others named by its lists).
const BRAVE_RESOURCES: &str = "https://raw.githubusercontent.com/brave/adblock-resources/master/dist/resources.json";
/// uBO's scriptlets, made by scripts/adblock-resources.mjs; the app also ships this file.
const UBO_RESOURCES: &str =
    "https://raw.githubusercontent.com/MihailCosmin/youtube-downloader/main/src-tauri/adblock/ubo-resources.json";
const BUNDLED_UBO: &str = include_str!("../adblock/ubo-resources.json");
/// Lists older than this are downloaded again.
const MAX_AGE: Duration = Duration::from_secs(24 * 3600);
/// Bit 0 lets a list use uBO's `trusted-*` scriptlets; the app trusts all of its lists, as Brave does.
const TRUSTED: PermissionMask = PermissionMask::from_bits(1);

/// Raised when the same lists compile into a different engine: 2 = procedural filters parsed
/// (adblock's css-validation), so an engine saved before is compiled again at start.
const ENGINE_FORMAT: u32 = 2;

/// WebKit refuses a content rule list with more rules than this.
const MAX_CONTENT_RULES: usize = 150_000;
/// The WebKit content rules of the lists (Linux), in the adblock folder.
const CONTENT_RULES: &str = "content-rules.json";

/// Hosts whose scriptlets are part of the webview's start script, so that they run before
/// the page's own scripts (the Browse tab is for YouTube).
pub const START_HOSTS: &[&str] = &[
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "www.youtube-nocookie.com",
];

/// The filter lists: Brave's default set without its Android and experimental lists.
pub fn lists() -> Vec<(String, String)> {
    let mut v: Vec<(String, String)> = vec![("ublock-filters".into(), format!("{UASSETS}filters.txt"))];
    // uBO keeps one list per year; the current one may not exist yet in January
    for year in 2020..=current_year() {
        v.push((format!("ublock-{year}"), format!("{UASSETS}filters-{year}.txt")));
    }
    for (name, file) in [
        ("ublock-general", "filters-general.txt"),
        ("ublock-unbreak", "unbreak.txt"),
        ("ublock-quick-fixes", "quick-fixes.txt"),
        ("ublock-privacy", "privacy.txt"),
    ] {
        v.push((name.into(), format!("{UASSETS}{file}")));
    }
    v.push(("easylist".into(), "https://easylist.to/easylist/easylist.txt".into()));
    v.push(("easyprivacy".into(), "https://easylist.to/easylist/easyprivacy.txt".into()));
    // the brave-lists/ copy of brave-unbreak.txt is only a header
    v.push(("brave-unbreak".into(), "https://raw.githubusercontent.com/brave/adblock-lists/master/brave-unbreak.txt".into()));
    v.push(("brave-specific".into(), format!("{BRAVE_LISTS}brave-specific.txt")));
    v
}

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

fn current_year() -> i64 {
    // days to civil year (Howard Hinnant's algorithm, year part only)
    let days = (now() / 86_400) as i64 + 719_468;
    let era = days.div_euclid(146_097);
    let doe = days - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    era * 400 + yoe + if mp >= 10 { 1 } else { 0 }
}

// ---------------------------------------------------------------- list preprocessing

/// What the `!#if` directives of uBO's lists test, for a Chromium webview (as Brave sets them).
fn env_token(token: &str) -> bool {
    matches!(token, "ext_ublock" | "env_chromium" | "cap_user_stylesheet" | "adguard_ext_chromium" | "adguard_ext_opera")
}

/// Evaluate an `!#if` expression: tokens, `!`, `&&`, `||` and parentheses.
fn eval_condition(expr: &str) -> bool {
    struct P<'a> {
        s: &'a [u8],
        i: usize,
    }
    impl P<'_> {
        fn ws(&mut self) {
            while self.i < self.s.len() && self.s[self.i].is_ascii_whitespace() {
                self.i += 1;
            }
        }
        fn eat(&mut self, t: &str) -> bool {
            self.ws();
            if self.s[self.i..].starts_with(t.as_bytes()) {
                self.i += t.len();
                true
            } else {
                false
            }
        }
        fn or(&mut self) -> bool {
            let mut v = self.and();
            while self.eat("||") {
                v |= self.and();
            }
            v
        }
        fn and(&mut self) -> bool {
            let mut v = self.unary();
            while self.eat("&&") {
                v &= self.unary();
            }
            v
        }
        fn unary(&mut self) -> bool {
            if self.eat("!") {
                return !self.unary();
            }
            if self.eat("(") {
                let v = self.or();
                self.eat(")");
                return v;
            }
            self.ws();
            let start = self.i;
            while self.i < self.s.len() && (self.s[self.i].is_ascii_alphanumeric() || self.s[self.i] == b'_') {
                self.i += 1;
            }
            let token = std::str::from_utf8(&self.s[start..self.i]).unwrap_or("");
            if token.is_empty() && self.i < self.s.len() {
                self.i += 1; // skip what is not understood
            }
            env_token(token)
        }
    }
    P { s: expr.as_bytes(), i: 0 }.or()
}

/// Apply the `!#if` / `!#else` / `!#endif` directives of uBO's lists, which adblock-rust
/// does not read (it would load rules meant for Firefox or Safari too).
pub fn preprocess(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut stack: Vec<bool> = Vec::new();
    for line in text.lines() {
        let t = line.trim_end();
        if let Some(expr) = t.strip_prefix("!#if ") {
            stack.push(eval_condition(expr));
        } else if t == "!#else" {
            if let Some(top) = stack.last_mut() {
                *top = !*top;
            }
        } else if t == "!#endif" {
            stack.pop();
        } else if stack.iter().all(|c| *c) {
            out.push_str(line);
            out.push('\n');
        }
    }
    out
}

fn count_rules(text: &str) -> usize {
    text.lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('!') && !l.starts_with('['))
        .count()
}

// ---------------------------------------------------------------- engine

/// Compile lists (name, text) into an engine with these scriptlet resources.
pub fn build_engine(lists: &[(String, String)], resources: Vec<Resource>) -> (Engine, usize) {
    let mut set = FilterSet::new(false);
    let opts = ParseOptions { permissions: TRUSTED, ..ParseOptions::default() };
    let mut rules = 0;
    for (_, text) in lists {
        let text = preprocess(text);
        rules += count_rules(&text);
        set.add_filter_list(text, opts);
    }
    let mut engine = Engine::new_with_filter_set(set);
    engine.use_resources(resources);
    (engine, rules)
}

/// The network rules of the lists as WebKit content rules (JSON), and how many there are.
///
/// adblock-rust's converter, as Brave uses it for WebKit on iOS. Rules WebKit cannot express
/// are left out: `$redirect` (blocking them instead would break players that need the stub),
/// `$csp`, `$removeparam`, full regular expressions. Cosmetic rules and scriptlets are not
/// converted: they run as scripts on every OS (`init_scripts`, `page_script`).
pub fn content_rules(lists: &[(String, String)]) -> Result<(Vec<u8>, usize), String> {
    // the converter needs the rules' text: a debug set
    let mut set = FilterSet::new(true);
    let opts = ParseOptions { rule_types: RuleTypes::NetworkOnly, permissions: TRUSTED, ..ParseOptions::default() };
    for (_, text) in lists {
        set.add_filter_list(preprocess(text), opts);
    }
    // a rule the converter does not expect must not take the app down
    let rules = std::panic::catch_unwind(std::panic::AssertUnwindSafe(move || set.into_content_blocking()))
        .map_err(|_| "the content rule converter failed".to_string())?
        .map_err(|_| "the content rule converter needs a debug filter set".to_string())?
        .0;
    let rules = cap_rules(rules, MAX_CONTENT_RULES);
    let json = serde_json::to_vec(&rules).map_err(|e| e.to_string())?;
    Ok((json, rules.len()))
}

/// At most `max` rules. The exceptions (`ignore-previous-rules`) come last and only undo the
/// rules before them in the same list: they all stay, and the blocking rules are cut.
fn cap_rules(rules: Vec<CbRule>, max: usize) -> Vec<CbRule> {
    if rules.len() <= max {
        return rules;
    }
    let (blocks, exceptions): (Vec<_>, Vec<_>) =
        rules.into_iter().partition(|r| r.action.typ != CbType::IgnorePreviousRules);
    let keep = max.saturating_sub(exceptions.len());
    eprintln!("ad blocking: {} content rules left out (WebKit takes {max})", blocks.len() - keep.min(blocks.len()));
    blocks.into_iter().take(keep).chain(exceptions).collect()
}

/// What `netfilter_linux.rs` loads: the content rules and the WebKit store they compile into.
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
pub struct ContentFilter {
    /// WebKit's name for the compiled rules: changes with every list update
    pub id: String,
    pub json: PathBuf,
    pub store: PathBuf,
}

#[derive(Deserialize)]
struct UboFile {
    #[serde(default)]
    source: String,
    resources: Vec<Resource>,
}

/// uBO's resources from the text of ubo-resources.json, and the uBO version they come from.
pub fn parse_ubo(text: &str) -> Option<(String, Vec<Resource>)> {
    let f: UboFile = serde_json::from_str(text).ok()?;
    (!f.resources.is_empty()).then_some((f.source, f.resources))
}

pub fn bundled_ubo() -> (String, Vec<Resource>) {
    parse_ubo(BUNDLED_UBO).expect("bundled ubo-resources.json is valid")
}

#[derive(Debug, PartialEq)]
#[cfg_attr(not(windows), allow(dead_code))] // Linux blocks with WebKit content rules
pub enum Verdict {
    Allow,
    Block,
    /// Answer with this data: URL instead (`$redirect=noopjs` and the like).
    Redirect(String),
}

/// The decision for one request: `kind` is adblock's request type (script, xhr, image, ...).
#[cfg_attr(not(windows), allow(dead_code))] // Linux blocks with WebKit content rules
pub fn check(engine: &Engine, url: &str, source: &str, kind: &str, method: &str) -> Verdict {
    let Ok(request) = Request::new(url, source, kind, method) else { return Verdict::Allow };
    let result = engine.check_network_request(&request);
    if !result.should_block() {
        return Verdict::Allow;
    }
    match result.redirect {
        Some(r) => Verdict::Redirect(r),
        None => Verdict::Block,
    }
}

/// What a page's cosmetic resources ask for: hiding CSS (one rule per line), scriptlets, and the
/// procedural filters (a JSON array for `cosmetic.js`).
#[derive(Clone, Default, PartialEq, Eq, PartialOrd, Ord)]
struct Cosmetic {
    css: String,
    js: String,
    procedural: String,
}

impl Cosmetic {
    fn is_empty(&self) -> bool {
        self.css.is_empty() && self.js.trim().is_empty() && self.procedural.is_empty()
    }
}

fn cosmetic(res: &UrlSpecificResources) -> Cosmetic {
    let mut rules: Vec<String> = res.hide_selectors.iter().map(|s| format!("{s}{{display:none!important}}")).collect();
    let mut procedural: Vec<String> = Vec::new();
    for action in &res.procedural_actions {
        let Ok(filter) = serde_json::from_str::<ProceduralOrActionFilter>(action) else { continue };
        match filter.as_css() {
            Some((selector, style)) => rules.push(format!("{selector}{{{style}}}")),
            // :has-text, :upward, :remove() ... run in the page (cosmetic.js)
            None => procedural.push(action.clone()),
        }
    }
    rules.sort();
    procedural.sort();
    Cosmetic {
        // one rule per selector: an invalid selector in a list would drop the whole list
        css: rules.join("\n"),
        js: res.injected_script.clone(),
        procedural: if procedural.is_empty() { String::new() } else { format!("[{}]", procedural.join(",")) },
    }
}

/// The cosmetic filter engine of every frame (`init_scripts` puts it first).
const COSMETIC_JS: &str = include_str!("../adblock/cosmetic.js");

/// JS that runs the scriptlets at once and hands the CSS and procedural filters to `cosmetic.js`.
fn apply_js(c: &Cosmetic) -> String {
    let mut s = String::new();
    if !c.js.trim().is_empty() {
        s.push_str("try{(function(){\n");
        s.push_str(&c.js);
        s.push_str("\n})();}catch(e){}\n");
    }
    if !c.css.is_empty() || !c.procedural.is_empty() {
        s.push_str("(function(){var C=window.__ytdCosmetic;if(!C)return;\n");
        if !c.css.is_empty() {
            s.push_str(&format!("C.css({});\n", serde_json::to_string(&c.css).unwrap_or_default()));
        }
        if !c.procedural.is_empty() {
            s.push_str(&format!("C.procedural({});\n", c.procedural));
        }
        s.push_str("})();\n");
    }
    s
}

/// The start scripts: the cosmetic engine, then one script per distinct set of rules of
/// `START_HOSTS`, each guarded by its hosts (one broken scriptlet must not stop the others).
pub fn init_scripts(engine: &Engine) -> Vec<String> {
    let mut groups: BTreeMap<Cosmetic, Vec<&str>> = BTreeMap::new();
    for host in START_HOSTS {
        let c = cosmetic(&engine.url_cosmetic_resources(&format!("https://{host}/")));
        if !c.is_empty() {
            groups.entry(c).or_default().push(host);
        }
    }
    let hosts = groups.into_iter().map(|(c, hosts)| {
        let test = hosts.iter().map(|h| format!("h==={}", serde_json::to_string(h).unwrap())).collect::<Vec<_>>();
        format!("(function(){{var h=location.hostname;if(!({}))return;\n{}}})();", test.join("||"), apply_js(&c))
    });
    std::iter::once(COSMETIC_JS.to_string()).chain(hosts).collect()
}

/// JS for a page that has loaded, on a host that is not in the start script (late, but its
/// hiding rules still work), or None.
pub fn page_script(engine: &Engine, url: &str) -> Option<String> {
    let host = tauri::Url::parse(url).ok()?.host_str()?.to_string();
    if START_HOSTS.contains(&host.as_str()) {
        return None;
    }
    let s = apply_js(&cosmetic(&engine.url_cosmetic_resources(url)));
    (!s.is_empty()).then(|| format!("if(!window.__ytdPageRules){{window.__ytdPageRules=1;\n{s}}}"))
}

/// Class names and ids at most this long are looked up; at most this many per message.
const MAX_NAME: usize = 256;
const MAX_NAMES: usize = 2000;

/// What `cosmetic.js` sends: the new class names and ids of the top frame.
#[derive(Deserialize)]
struct ClassIdMessage {
    ytd: String,
    #[serde(default)]
    url: String,
    #[serde(default)]
    classes: Vec<String>,
    #[serde(default)]
    ids: Vec<String>,
}

/// The message as (page URL, classes, ids), or None when it is not one of `cosmetic.js`.
/// It comes as a JSON string holding the object (an object is accepted too).
fn parse_message(json: &str) -> Option<ClassIdMessage> {
    let value: serde_json::Value = serde_json::from_str(json).ok()?;
    let value = match value {
        serde_json::Value::String(s) => serde_json::from_str(&s).ok()?,
        v => v,
    };
    let mut m: ClassIdMessage = serde_json::from_value(value).ok()?;
    if m.ytd != "cosmetic" {
        return None;
    }
    let keep = |v: &mut Vec<String>| {
        v.retain(|s| !s.is_empty() && s.len() <= MAX_NAME);
        v.truncate(MAX_NAMES);
    };
    keep(&mut m.classes);
    keep(&mut m.ids);
    Some(m)
}

/// The JS answer to the class names and ids of a page: the generic hiding rules they match
/// (adblock-rust's `hidden_class_id_selectors`), or switching the lookups off when the page has
/// a `$generichide` exception. None: nothing to do.
fn class_id_answer(engine: &Engine, exceptions: &PageExceptions, classes: &[String], ids: &[String]) -> Option<String> {
    if exceptions.generichide {
        return Some("window.__ytdCosmetic&&__ytdCosmetic.generic(false);".into());
    }
    let mut selectors = engine.hidden_class_id_selectors(classes, ids, &exceptions.exceptions);
    if selectors.is_empty() {
        return None;
    }
    selectors.sort();
    selectors.dedup();
    let list = serde_json::to_string(&selectors).ok()?;
    Some(format!("window.__ytdCosmetic&&__ytdCosmetic.hide({list});"))
}

/// The page's unhide exceptions for generic rules and its `$generichide` state.
#[derive(Default)]
struct PageExceptions {
    url: String,
    exceptions: HashSet<String>,
    generichide: bool,
}

// ---------------------------------------------------------------- app state

#[derive(Clone, Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Status {
    /// unix seconds of the last download of the lists, 0 = never
    pub updated: u64,
    /// filter rules in the engine
    pub rules: usize,
    pub lists: usize,
    /// lists that could not be downloaded the last time (their older copy is used)
    pub failed: Vec<String>,
    /// where uBO's scriptlets come from ("uBlock Origin 1.77.4")
    pub resources: String,
    /// WebKit content rules made from the network rules (Linux), 0 elsewhere
    #[serde(default)]
    pub content_rules: usize,
    /// ENGINE_FORMAT of the ytd that compiled the engine
    #[serde(default)]
    pub format: u32,
    #[serde(skip_deserializing)]
    pub ready: bool,
    #[serde(skip_deserializing)]
    pub updating: bool,
    #[serde(skip_deserializing)]
    pub error: String,
}

pub struct Adblock {
    dir: PathBuf,
    engine: RwLock<Option<Engine>>,
    enabled: AtomicBool,
    busy: AtomicBool,
    status: Mutex<Status>,
    /// the exceptions of the last page that sent its class names and ids
    page: Mutex<PageExceptions>,
}

impl Adblock {
    pub fn new(dir: PathBuf) -> Self {
        Self {
            dir,
            engine: RwLock::new(None),
            enabled: AtomicBool::new(true),
            busy: AtomicBool::new(false),
            status: Mutex::new(Status::default()),
            page: Mutex::new(PageExceptions::default()),
        }
    }

    pub fn enabled(&self) -> bool {
        self.enabled.load(Ordering::Relaxed)
    }

    pub fn status(&self) -> Status {
        self.status.lock().unwrap().clone()
    }

    #[cfg_attr(not(windows), allow(dead_code))] // Linux blocks with WebKit content rules
    pub fn check(&self, url: &str, source: &str, kind: &str, method: &str) -> Verdict {
        if !self.enabled() {
            return Verdict::Allow;
        }
        match self.engine.read().unwrap().as_ref() {
            Some(e) => check(e, url, source, kind, method),
            None => Verdict::Allow,
        }
    }

    pub fn init_scripts(&self) -> Vec<String> {
        if !self.enabled() {
            return Vec::new();
        }
        self.engine.read().unwrap().as_ref().map(init_scripts).unwrap_or_default()
    }

    pub fn page_script(&self, url: &str) -> Option<String> {
        if !self.enabled() {
            return None;
        }
        self.engine.read().unwrap().as_ref().and_then(|e| page_script(e, url))
    }

    /// The answer to a message of `cosmetic.js` (JSON text): JS for the page that sent it, or
    /// None. `source` is the page's URL as the webview reports it, when it does (Windows).
    pub fn class_id_message(&self, json: &str, source: Option<&str>) -> Option<String> {
        if !self.enabled() {
            return None;
        }
        let m = parse_message(json)?;
        let url = source.filter(|s| !s.is_empty()).unwrap_or(&m.url);
        if !url.starts_with("http") {
            return None;
        }
        let guard = self.engine.read().unwrap();
        let engine = guard.as_ref()?;
        let mut page = self.page.lock().unwrap();
        if page.url != url {
            // the exceptions depend on the host; $generichide on the whole URL
            let res = engine.url_cosmetic_resources(url);
            *page = PageExceptions { url: url.to_string(), exceptions: res.exceptions, generichide: res.generichide };
        }
        class_id_answer(engine, &page, &m.classes, &m.ids)
    }

    fn set_engine(&self, engine: Engine) {
        *self.engine.write().unwrap() = Some(engine);
        *self.page.lock().unwrap() = PageExceptions::default();
    }

    /// The WebKit content rules to add to a new webview (Linux), or None when blocking is off
    /// or there are none yet.
    #[cfg_attr(not(target_os = "linux"), allow(dead_code))]
    pub fn content_filter(&self) -> Option<ContentFilter> {
        if !self.enabled() {
            return None;
        }
        let s = self.status.lock().unwrap();
        let json = self.path(CONTENT_RULES);
        (s.ready && s.content_rules > 0 && json.exists()).then(|| ContentFilter {
            id: format!("ytd-{}", s.updated),
            json,
            store: self.path("webkit"),
        })
    }

    fn path(&self, name: &str) -> PathBuf {
        self.dir.join(name)
    }

    /// Load the engine compiled the last time. False when there is none (or it is unreadable).
    fn load(&self) -> bool {
        let (Ok(data), Ok(res)) = (std::fs::read(self.path("engine.dat")), std::fs::read_to_string(self.path("resources.json")))
        else {
            return false;
        };
        let Ok(resources) = serde_json::from_str::<Vec<Resource>>(&res) else { return false };
        let mut engine = Engine::default();
        if engine.deserialize(&data).is_err() {
            return false; // written by another adblock-rust version: compile again
        }
        engine.use_resources(resources);
        let meta = std::fs::read_to_string(self.path("meta.json")).ok();
        let mut status: Status = meta.and_then(|m| serde_json::from_str(&m).ok()).unwrap_or_default();
        if status.format != ENGINE_FORMAT {
            return false; // compiled by an older ytd: compile again
        }
        status.ready = true;
        self.set_engine(engine);
        *self.status.lock().unwrap() = status;
        true
    }

    fn stale(&self) -> bool {
        let s = self.status.lock().unwrap();
        !s.ready || now().saturating_sub(s.updated) > MAX_AGE.as_secs()
    }
}

fn read_cache(path: &Path) -> Option<String> {
    std::fs::read_to_string(path).ok().filter(|t| !t.is_empty())
}

fn write_atomic(path: &Path, data: &[u8]) -> Result<(), String> {
    let tmp = path.with_extension("tmp");
    std::fs::write(&tmp, data).map_err(|e| e.to_string())?;
    std::fs::rename(&tmp, path).map_err(|e| e.to_string())
}

/// reqwest without a TLS provider of its own: ring, as the updater plugin uses.
#[allow(deprecated)]
fn install_tls() {
    let _ = rustls::crypto::ring::default_provider().install_default();
}

async fn fetch(client: &reqwest::Client, url: &str) -> Result<String, String> {
    let r = client.get(url).send().await.map_err(|e| e.to_string())?;
    if !r.status().is_success() {
        return Err(format!("{url}: {}", r.status()));
    }
    r.text().await.map_err(|e| e.to_string())
}

/// A downloaded filter list, not an error page.
fn looks_like_list(text: &str) -> bool {
    let head = text.trim_start();
    !head.is_empty() && !head.starts_with('<')
}

fn emit_status(app: &AppHandle, status: &Status) {
    let _ = app.emit_to(EventTarget::webview("main"), "adblock-status", status);
}

fn set_status(app: &AppHandle, ab: &Adblock, f: impl FnOnce(&mut Status)) {
    let s = {
        let mut s = ab.status.lock().unwrap();
        f(&mut s);
        s.clone()
    };
    emit_status(app, &s);
}

/// Download the lists and resources, compile, save, and use the new engine.
async fn update(app: &AppHandle, ab: &Arc<Adblock>) -> Result<(), String> {
    install_tls();
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(120))
        .user_agent(concat!("youtube-downloader/", env!("CARGO_PKG_VERSION")))
        .build()
        .map_err(|e| e.to_string())?;
    let lists_dir = ab.path("lists");
    std::fs::create_dir_all(&lists_dir).map_err(|e| e.to_string())?;

    let mut texts = Vec::new();
    let mut failed = Vec::new();
    for (name, url) in lists() {
        let cache = lists_dir.join(format!("{name}.txt"));
        match fetch(&client, &url).await {
            Ok(t) if looks_like_list(&t) => {
                let _ = write_atomic(&cache, t.as_bytes());
                texts.push((name, t));
            }
            _ => {
                // this year's list may not exist yet: not worth a message
                if !(name.starts_with("ublock-20") && !cache.exists()) {
                    failed.push(name.clone());
                }
                if let Some(t) = read_cache(&cache) {
                    texts.push((name, t));
                }
            }
        }
    }
    if texts.is_empty() {
        return Err("no filter list could be downloaded".into());
    }

    let ubo_cache = ab.path("ubo-resources.json");
    let (source, mut resources) = match fetch(&client, UBO_RESOURCES).await.ok().and_then(|t| parse_ubo(&t).map(|r| (t, r))) {
        Some((text, parsed)) => {
            let _ = write_atomic(&ubo_cache, text.as_bytes());
            parsed
        }
        None => read_cache(&ubo_cache).and_then(|t| parse_ubo(&t)).unwrap_or_else(bundled_ubo),
    };
    let brave_cache = ab.path("brave-resources.json");
    let brave = match fetch(&client, BRAVE_RESOURCES).await {
        Ok(t) if serde_json::from_str::<Vec<Resource>>(&t).is_ok() => {
            let _ = write_atomic(&brave_cache, t.as_bytes());
            t
        }
        _ => read_cache(&brave_cache).unwrap_or_else(|| "[]".into()),
    };
    resources.extend(serde_json::from_str::<Vec<Resource>>(&brave).unwrap_or_default());

    let count = texts.len();
    let resources_json = serde_json::to_vec(&resources).map_err(|e| e.to_string())?;
    let (engine, rules, content) = tauri::async_runtime::spawn_blocking(move || {
        // WebKitGTK only blocks through content rules
        let content = cfg!(target_os = "linux").then(|| content_rules(&texts));
        let (engine, rules) = build_engine(&texts, resources);
        (engine, rules, content)
    })
    .await
    .map_err(|e| e.to_string())?;
    write_atomic(&ab.path("engine.dat"), &engine.serialize())?;
    write_atomic(&ab.path("resources.json"), &resources_json)?;
    let mut content_count = 0;
    match content {
        Some(Ok((json, n))) => {
            write_atomic(&ab.path(CONTENT_RULES), &json)?;
            content_count = n;
        }
        Some(Err(e)) => eprintln!("ad blocking: {e}"),
        None => {}
    }
    let status = Status {
        updated: now(),
        rules,
        lists: count,
        failed,
        resources: source,
        content_rules: content_count,
        format: ENGINE_FORMAT,
        ready: true,
        ..Status::default()
    };
    write_atomic(&ab.path("meta.json"), &serde_json::to_vec(&status).unwrap_or_default())?;
    ab.set_engine(engine);
    *ab.status.lock().unwrap() = status;
    crate::browse::rules_changed(app);
    Ok(())
}

/// Run one update unless one runs already; the result goes to the status and its event.
async fn run_update(app: &AppHandle, ab: &Arc<Adblock>) {
    if ab.busy.swap(true, Ordering::SeqCst) {
        return;
    }
    set_status(app, ab, |s| {
        s.updating = true;
        s.error.clear();
    });
    let result = update(app, ab).await;
    ab.busy.store(false, Ordering::SeqCst);
    set_status(app, ab, |s| {
        s.updating = false;
        if let Err(e) = result {
            s.error = e;
        }
    });
}

/// Load the saved engine, then keep the lists at most a day old.
pub fn start(app: &AppHandle) -> Result<(), String> {
    let dir = app.path().app_data_dir().map_err(|e| e.to_string())?.join("adblock");
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let ab = Arc::new(Adblock::new(dir));
    app.manage(ab.clone());
    let app = app.clone();
    std::thread::spawn(move || {
        // an engine saved before the Linux content rules existed: make them now
        let mut force = false;
        if ab.load() {
            force = cfg!(target_os = "linux") && !ab.path(CONTENT_RULES).exists();
            crate::browse::rules_changed(&app);
            emit_status(&app, &ab.status());
        }
        loop {
            if std::mem::take(&mut force) || ab.stale() {
                tauri::async_runtime::block_on(run_update(&app, &ab));
            }
            std::thread::sleep(Duration::from_secs(3600));
        }
    });
    Ok(())
}

#[tauri::command]
pub fn adblock_status(ab: State<'_, Arc<Adblock>>) -> Status {
    ab.status()
}

#[tauri::command]
pub async fn adblock_update(app: AppHandle, ab: State<'_, Arc<Adblock>>) -> Result<Status, String> {
    let ab = ab.inner().clone();
    run_update(&app, &ab).await;
    let s = ab.status();
    if s.error.is_empty() {
        Ok(s)
    } else {
        Err(s.error)
    }
}

#[tauri::command]
pub fn adblock_set_enabled(app: AppHandle, ab: State<'_, Arc<Adblock>>, on: bool) {
    if ab.enabled.swap(on, Ordering::SeqCst) != on {
        crate::browse::rules_changed(&app);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn engine(list: &str) -> Engine {
        build_engine(&[("test".into(), list.into())], bundled_ubo().1).0
    }

    #[test]
    fn preprocess_keeps_chromium_rules_only() {
        let text = "a\n!#if env_firefox\nfirefox\n!#else\nnot-firefox\n!#endif\n!#if env_chromium && !env_mobile\nchromium\n!#if (env_safari || ext_ublock)\nnested\n!#endif\n!#endif\nz\n";
        assert_eq!(preprocess(text), "a\nnot-firefox\nchromium\nnested\nz\n");
        assert!(!eval_condition("false"));
        assert!(eval_condition("!false && (env_chromium || env_safari)"));
    }

    #[test]
    fn blocks_a_known_ad_request() {
        let e = engine("||doubleclick.net^\n||youtube.com/pagead/\n@@||youtube.com/pagead/allowed$xhr\n");
        let page = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";
        assert_eq!(check(&e, "https://googleads.g.doubleclick.net/pagead/id", page, "xhr", "GET"), Verdict::Block);
        assert_eq!(check(&e, "https://www.youtube.com/pagead/viewthroughconversion/1/", page, "image", "GET"), Verdict::Block);
        assert_eq!(check(&e, "https://www.youtube.com/pagead/allowed", page, "xhr", "GET"), Verdict::Allow);
        assert_eq!(check(&e, "https://www.youtube.com/youtubei/v1/player", page, "xhr", "POST"), Verdict::Allow);
        assert_eq!(check(&e, "https://rr1---sn-x.googlevideo.com/videoplayback?id=1", page, "media", "GET"), Verdict::Allow);
    }

    #[test]
    fn a_page_the_user_opens_is_not_a_third_party_frame() {
        // uBO's LAN rules and a third-party rule; Windows checks the main frame as a document
        // with itself as source (netfilter_win.rs MainFrame), iframes as subdocuments of the page
        let e = engine("||127.0.0.1^$3p\n||192.168.*^$3p\n||example.org^$third-party\n");
        let yt = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";
        for url in ["http://127.0.0.1:8080/", "http://192.168.1.10/", "https://example.org/a"] {
            assert_eq!(check(&e, url, url, "document", "GET"), Verdict::Allow, "{url} opened");
            assert_eq!(check(&e, url, yt, "subdocument", "GET"), Verdict::Block, "{url} as an iframe of YouTube");
        }
    }

    #[test]
    fn redirects_to_a_resource() {
        let e = engine("||imasdk.googleapis.com/js/sdkloader/ima3.js$script,redirect=google-ima.js\n");
        let v = check(&e, "https://imasdk.googleapis.com/js/sdkloader/ima3.js", "https://example.com/", "script", "GET");
        assert!(matches!(v, Verdict::Redirect(ref r) if r.starts_with("data:application/javascript;base64,")), "{v:?}");
    }

    #[test]
    fn injects_scriptlets_on_youtube_before_page_scripts() {
        let e = engine(
            "youtube.com##+js(json-prune, playerResponse.adPlacements playerResponse.playerAds adPlacements)\n\
             youtube.com##+js(trusted-replace-fetch-response, /\"adPlacements.*?\"\\}\\}\\}\\],/, , player?)\n\
             www.youtube.com##ytd-ad-slot-renderer\n\
             example.com##.banner\n",
        );
        let scripts = init_scripts(&e);
        assert_eq!(scripts[0], COSMETIC_JS, "the cosmetic engine comes first");
        let hosts = &scripts[1..];
        assert!(!hosts.is_empty() && hosts.len() < START_HOSTS.len(), "hosts with the same rules share a script");
        assert!(!hosts.iter().any(|s| s.contains("youtube-nocookie")), "no rules there");
        let s = hosts.iter().find(|s| s.contains("h===\"www.youtube.com\"")).expect("www.youtube.com");
        assert!(s.contains("function jsonPrune"), "uBO's json-prune with its dependencies");
        assert!(s.contains("playerResponse.adPlacements"));
        assert!(s.contains("function trustedReplaceFetchResponse"), "trusted scriptlets are allowed");
        assert!(s.contains("ytd-ad-slot-renderer{display:none!important}"));
        assert!(!s.contains(".banner"));
        // example.com gets its rules after loading; YouTube is not done twice
        assert!(page_script(&e, "https://example.com/a").unwrap().contains(".banner{display:none!important}"));
        assert!(page_script(&e, "https://www.youtube.com/watch?v=1").is_none());
    }

    #[test]
    fn procedural_filters_go_to_the_page() {
        let e = engine(
            "youtube.com##ytd-rich-item-renderer:has-text(/Sponsored|Gesponsert/)\n\
             youtube.com##.badge:upward(ytd-rich-item-renderer)\n\
             youtube.com##.promo:remove()\n\
             youtube.com##.x:style(opacity: 0 !important)\n\
             example.com##div:has-text(Advertisement) > span\n\
             example.com##a[onclick]:remove-attr(onclick)\n\
             example.com##.plain\n",
        );
        let s = init_scripts(&e).join("\n");
        let call = s.lines().find(|l| l.starts_with("C.procedural(")).expect("procedural filters");
        let json = call.trim_start_matches("C.procedural(").trim_end_matches(");");
        let filters: Vec<serde_json::Value> = serde_json::from_str(json).unwrap();
        assert_eq!(filters.len(), 3, "{filters:?}");
        let has_text = filters.iter().find(|f| f["selector"][1]["type"] == "has-text").unwrap();
        assert_eq!(has_text["selector"][0]["arg"], "ytd-rich-item-renderer");
        assert_eq!(has_text["selector"][1]["arg"], "/Sponsored|Gesponsert/");
        assert!(filters.iter().any(|f| f["selector"][1]["type"] == "upward"));
        assert!(filters.iter().any(|f| f["action"]["type"] == "remove"));
        // a plain :style() stays CSS
        assert!(s.contains(".x{opacity: 0 !important}"));
        let page = page_script(&e, "https://example.com/").unwrap();
        assert!(page.contains("window.__ytdPageRules"), "not the engine's own name");
        assert!(page.contains("\"type\":\"has-text\"") && page.contains("\"type\":\"remove-attr\""));
        assert!(page.contains(".plain{display:none!important}"));
    }

    #[test]
    fn generic_class_and_id_rules_answer_the_page() {
        let ab = Adblock::new(PathBuf::new());
        ab.set_engine(engine(
            "##.ad-banner\n##.sidebar-ads\n###top-ad\n##.wrap > .ad-banner\n\
             example.com#@#.sidebar-ads\n\
             @@||nogeneric.example^$generichide\n",
        ));
        let msg = |url: &str| {
            serde_json::json!({"ytd": "cosmetic", "url": url, "classes": ["ad-banner", "sidebar-ads", "content", "wrap"], "ids": ["top-ad", "main"]})
                .to_string()
        };
        let js = ab.class_id_message(&msg("https://news.example/a"), None).unwrap();
        assert!(js.starts_with("window.__ytdCosmetic&&__ytdCosmetic.hide(["), "{js}");
        for sel in [".ad-banner", ".sidebar-ads", "#top-ad", ".wrap > .ad-banner"] {
            assert!(js.contains(&format!("\"{sel}\"")), "{sel} in {js}");
        }
        assert!(!js.contains("content") && !js.contains("main"));
        // the page's unhide exception
        let js = ab.class_id_message(&msg("https://example.com/"), None).unwrap();
        assert!(js.contains("\".ad-banner\"") && !js.contains("sidebar-ads"), "{js}");
        // $generichide: the page stops asking
        let js = ab.class_id_message(&msg("https://nogeneric.example/"), None).unwrap();
        assert!(js.contains("generic(false)"), "{js}");
        // the page posts the object as a JSON string; the webview's own URL wins over the page's
        let linux = serde_json::to_string(&msg("https://example.com/")).unwrap();
        assert!(!ab.class_id_message(&linux, None).unwrap().contains("sidebar-ads"));
        let windows = ab.class_id_message(&msg("https://example.com/"), Some("https://news.example/")).unwrap();
        assert!(windows.contains("sidebar-ads"));
        // not ours, not http, or nothing that matches
        assert!(ab.class_id_message("\"{\\\"cmd\\\":\\\"x\\\"}\"", None).is_none());
        assert!(ab.class_id_message("{\"ytd\":\"other\",\"classes\":[\"ad-banner\"]}", None).is_none());
        assert!(ab.class_id_message(&msg("file:///c:/x"), None).is_none());
        let none = serde_json::json!({"ytd": "cosmetic", "url": "https://a.example/", "classes": ["content"], "ids": []});
        assert!(ab.class_id_message(&none.to_string(), None).is_none());
        // switched off
        ab.enabled.store(false, Ordering::SeqCst);
        assert!(ab.class_id_message(&msg("https://news.example/a"), None).is_none());
    }

    #[test]
    fn engine_survives_serialization() {
        let e = engine("||doubleclick.net^\n");
        let mut back = Engine::default();
        back.deserialize(&e.serialize()).unwrap();
        assert_eq!(check(&back, "https://ad.doubleclick.net/x", "https://www.youtube.com/", "script", "GET"), Verdict::Block);
    }

    #[test]
    fn converts_network_rules_to_webkit_content_rules() {
        let list = "||doubleclick.net^\n\
                    ||youtube.com/pagead/$xhr,image\n\
                    @@||youtube.com/pagead/allowed$xhr\n\
                    ||imasdk.googleapis.com/js/sdkloader/ima3.js$script,redirect=google-ima.js\n\
                    !#if env_safari\n||safari-only.example^\n!#endif\n\
                    youtube.com##ytd-ad-slot-renderer\n\
                    youtube.com##+js(json-prune, adPlacements)\n";
        let (json, n) = content_rules(&[("test".into(), list.into())]).unwrap();
        let rules: Vec<serde_json::Value> = serde_json::from_slice(&json).unwrap();
        assert_eq!(rules.len(), n);
        let filters: Vec<(&str, &str)> = rules
            .iter()
            .map(|r| (r["action"]["type"].as_str().unwrap(), r["trigger"]["url-filter"].as_str().unwrap()))
            .collect();
        let pos = |kind: &str, part: &str| filters.iter().position(|(k, f)| *k == kind && f.contains(part));
        let block = pos("block", "doubleclick").expect("doubleclick blocked");
        let pagead = pos("block", "pagead").expect("pagead blocked");
        let allowed = pos("ignore-previous-rules", "allowed").expect("exception kept");
        assert!(allowed > block && allowed > pagead, "exceptions come after the rules they undo");
        let types = rules[pagead]["trigger"]["resource-type"].as_array().unwrap();
        assert!(types.iter().any(|t| t == "raw") && types.iter().any(|t| t == "image"), "{types:?}");
        assert!(pos("block", "imasdk").is_none(), "redirect rules are left out");
        assert!(pos("block", "safari-only").is_none(), "the lists are preprocessed");
        assert!(!filters.iter().any(|(k, _)| *k == "css-display-none"), "cosmetic rules stay scripts");
        // the top-level page itself is never blocked
        let last = rules.last().unwrap();
        assert_eq!(last["action"]["type"], "ignore-previous-rules");
        assert_eq!(last["trigger"]["resource-type"][0], "document");
    }

    #[test]
    fn capped_content_rules_keep_the_exceptions() {
        let list = "||a.example^\n||b.example^\n||c.example^\n@@||c.example/ok^\n";
        let mut set = FilterSet::new(true);
        set.add_filter_list(list.into(), ParseOptions::default());
        let rules = set.into_content_blocking().unwrap().0;
        let all = rules.len();
        let capped = cap_rules(rules, all - 1);
        assert_eq!(capped.len(), all - 1);
        let exceptions = capped.iter().filter(|r| r.action.typ == CbType::IgnorePreviousRules).count();
        assert_eq!(exceptions, 2, "the @@ rule and the top-level document rule");
        assert_eq!(capped.last().unwrap().action.typ, CbType::IgnorePreviousRules);
    }

    #[test]
    fn year_is_plausible() {        assert!((2026..2100).contains(&current_year()));
    }

    /// Downloads the real lists: `cargo test -p youtube-downloader adblock -- --ignored`.
    #[test]
    #[ignore]
    fn real_lists_block_youtube_ads() {
        let rt = tauri::async_runtime::block_on(async {
            install_tls();
            let client = reqwest::Client::new();
            let mut texts = Vec::new();
            for (name, url) in lists() {
                if let Ok(t) = fetch(&client, &url).await {
                    if looks_like_list(&t) {
                        texts.push((name, t));
                    }
                }
            }
            texts
        });
        assert!(rt.len() >= 10, "lists downloaded: {}", rt.len());
        let started = std::time::Instant::now();
        let (e, rules) = build_engine(&rt, bundled_ubo().1);
        eprintln!("{rules} rules, compiled in {:?}", started.elapsed());
        let page = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";
        // uBO answers this one with an empty text ($redirect=nooptext)
        assert_ne!(check(&e, "https://googleads.g.doubleclick.net/pagead/id", page, "xhr", "GET"), Verdict::Allow);
        let s = init_scripts(&e).join("\n");
        assert!(s.contains("function jsonPrune") || s.contains("function jsonEdit"), "YouTube scriptlets");
        eprintln!("start script: {} KB", s.len() / 1024);
        // procedural filters reach the page; generic class/id rules answer common ad classes
        let yt = cosmetic(&e.url_cosmetic_resources("https://www.youtube.com/"));
        let n = serde_json::from_str::<Vec<serde_json::Value>>(&yt.procedural).map(|v| v.len()).unwrap_or(0);
        eprintln!("www.youtube.com: {n} procedural filters, {} CSS rules", yt.css.lines().count());
        assert!(n > 0, "YouTube has procedural filters in uBO's lists");
        let res = e.url_cosmetic_resources("https://news.example/");
        let generic = e.hidden_class_id_selectors(["ad-banner", "adsbygoogle", "content"], ["ad_unit", "main"], &res.exceptions);
        eprintln!("generic: {generic:?}");
        assert!(generic.iter().any(|g| g == "#ad_unit"), "EasyList hides #ad_unit: {generic:?}");
        // Linux: the same lists as WebKit content rules; YTD_CONTENT_RULES=<file> keeps them
        let started = std::time::Instant::now();
        let (json, n) = content_rules(&rt).unwrap();
        eprintln!("{n} content rules ({} KB) converted in {:?}", json.len() / 1024, started.elapsed());
        assert!(n > 10_000 && n <= MAX_CONTENT_RULES, "{n} content rules");
        let text = String::from_utf8(json).unwrap();
        assert!(text.contains("doubleclick"), "doubleclick is blocked");
        if let Ok(path) = std::env::var("YTD_CONTENT_RULES") {
            std::fs::write(path, text).unwrap();
        }
    }
}
