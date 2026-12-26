//! Lets Jarvis drive the SkyDive engine: one JSON message per line on stdin and stdout.
//! One process runs one task. If Jarvis goes away, stdin closes and the task stops.

use async_trait::async_trait;
use serde::Deserialize;
use serde_json::{Value, json};
use skydive_core::{
    action::{Action, Proposal, Target},
    agent::{Agent, Instructions, Limits},
    broker::Rules,
    ports::*,
    prompt::{SAFETY, describe},
    stop::{StopReason, StopToken},
};
use skydive_local::Local;
use skydive_windows::WinDesktop;
use std::{
    collections::HashMap,
    io::{BufRead, Write},
    sync::{
        Arc, Mutex,
        atomic::{AtomicU64, Ordering},
    },
};
use tokio::sync::oneshot;

/// Coordinates for models that point at a 1000 by 1000 grid, whatever the size of the picture.
const GRID: i32 = 1000;

fn send(message: &Value) {
    let mut out = std::io::stdout().lock();
    if writeln!(out, "{message}").and_then(|_| out.flush()).is_err() {
        std::process::exit(1); // Nobody is watching any more, so nothing may keep running.
    }
}

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum Command {
    Start {
        goal: String,
        /// Use the free model on this computer instead of asking Jarvis.
        local: bool,
        /// Whether Jarvis's model points at the grid instead of at pixels.
        #[serde(default)]
        grid: bool,
        #[serde(default)]
        rules: Option<Value>,
        #[serde(default)]
        history: Vec<String>,
    },
    Correct { text: String },
    Reply { id: u64, value: Value },
    Stop,
}

/// Questions sent to Jarvis that are still waiting for a reply.
#[derive(Default)]
struct Link {
    next: AtomicU64,
    open: Mutex<HashMap<u64, oneshot::Sender<Value>>>,
}

impl Link {
    async fn ask(&self, mut message: Value) -> Option<Value> {
        let id = self.next.fetch_add(1, Ordering::Relaxed) + 1;
        let (tx, rx) = oneshot::channel();
        self.open.lock().unwrap().insert(id, tx);
        message["id"] = id.into();
        send(&message);
        rx.await.ok()
    }
    fn reply(&self, id: u64, value: Value) {
        if let Some(tx) = self.open.lock().unwrap().remove(&id) {
            let _ = tx.send(value);
        }
    }
}

struct Jarvis {
    link: Arc<Link>,
    grid: bool,
}

impl Events for Jarvis {
    fn emit(&self, event: AgentEvent) {
        send(&json!(event));
    }
}

#[async_trait]
impl Human for Jarvis {
    async fn approve(&self, request: ApprovalRequest) -> bool {
        let mut message = json!(request);
        message["type"] = "approval".into();
        self.link.ask(message).await == Some(Value::Bool(true))
    }
    async fn answer(&self, question: String) -> Option<String> {
        self.link.ask(json!({"type": "question", "question": question})).await?.as_str().map(str::to_owned)
    }
}

#[derive(Deserialize)]
struct Decision {
    action: Action,
    #[serde(default)]
    expected: String,
    #[serde(default)]
    sensitive: bool,
    #[serde(default)]
    input_tokens: u64,
    #[serde(default)]
    output_tokens: u64,
}

fn to_pixels(target: &mut Target, size: (u32, u32)) {
    let scale = |v: i32, side: u32| (v.clamp(0, GRID) * side as i32 / GRID).min(side as i32 - 1);
    target.x = target.x.map(|x| scale(x, size.0));
    target.y = target.y.map(|y| scale(y, size.1));
}

fn decide(value: Value, grid: Option<(u32, u32)>) -> Result<Decision, ModelError> {
    if let Some(error) = value["error"].as_str() {
        return Err(if value["fatal"] == true { ModelError::Fatal(error.into()) } else { ModelError::BadReply(error.into()) });
    }
    let mut d: Decision = serde_json::from_value(value).map_err(|e| ModelError::BadReply(format!("it was not a valid action: {e}")))?;
    if let Some(size) = grid {
        match &mut d.action {
            Action::Click { target, .. } | Action::Scroll { target, .. } => to_pixels(target, size),
            Action::Drag { from, to } => {
                to_pixels(from, size);
                to_pixels(to, size);
            }
            _ => {}
        }
    }
    Ok(d)
}

#[async_trait]
impl Model for Jarvis {
    async fn next(&self, r: ModelRequest<'_>) -> Result<ModelReply, ModelError> {
        let obs = r.observation;
        let ask = json!({"type": "decide", "prompt": describe(&r, self.grid.then_some(GRID)), "picture": base64(&obs.jpeg), "system": SAFETY});
        let value = self.link.ask(ask).await.ok_or(ModelError::Fatal("Jarvis closed".into()))?;
        let d = decide(value, self.grid.then_some((obs.transform.image_w, obs.transform.image_h)))?;
        Ok(ModelReply {
            proposal: Proposal {
                action: d.action,
                expected_result: d.expected,
                sensitive: d.sensitive,
                frame_id: obs.frame_id,
                revision: r.revision,
            },
            usage: Usage { input_tokens: d.input_tokens, output_tokens: d.output_tokens },
        })
    }
}

fn base64(bytes: &[u8]) -> String {
    const SET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for c in bytes.chunks(3) {
        let n = (c[0] as u32) << 16 | (*c.get(1).unwrap_or(&0) as u32) << 8 | *c.get(2).unwrap_or(&0) as u32;
        for i in 0..4 {
            out.push(if i <= c.len() { SET[(n >> (18 - 6 * i) & 63) as usize] as char } else { '=' });
        }
    }
    out
}

fn fail(error: String) -> ! {
    send(&json!(AgentEvent::Finished { outcome: Outcome::Failed { error } }));
    std::process::exit(1)
}

#[link(name = "user32")]
unsafe extern "system" {
    fn SetProcessDpiAwarenessContext(context: isize) -> i32;
}

/// Without this, Windows cuts screenshots short on a display scaled above 100%, and they no longer match the
/// positions of the controls.
fn use_real_pixels() {
    const PER_MONITOR_AWARE_V2: isize = -4;
    unsafe { SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2) };
}

#[tokio::main]
async fn main() {
    use_real_pixels(); // Before anything asks about windows or the screen.
    let mut lines = std::io::stdin().lock().lines();
    let first = lines.next().and_then(Result::ok).unwrap_or_default();
    drop(lines);
    let (goal, local, grid, rules, mut history) = match serde_json::from_str(&first) {
        Ok(Command::Start { goal, local, grid, rules, history }) => (goal, local, grid, rules, history),
        _ => fail("The first message must start a task".into()),
    };
    let desktop = WinDesktop::new();
    if !desktop.takeover_ready() {
        fail("SkyDive cannot watch for your mouse and keyboard, so it will not control the computer".into());
    }
    desktop.set_small_images(local || grid);

    let (link, stop, instructions) = (Arc::<Link>::default(), StopToken::default(), Arc::<Instructions>::default());
    let reader = (link.clone(), stop.clone(), instructions.clone());
    std::thread::spawn(move || {
        let (link, stop, instructions) = reader;
        for line in std::io::stdin().lock().lines().map_while(Result::ok) {
            match serde_json::from_str(&line) {
                Ok(Command::Correct { text }) => instructions.correct(text),
                Ok(Command::Reply { id, value }) => link.reply(id, value),
                Ok(Command::Stop) => {
                    stop.stop(StopReason::User);
                }
                Ok(Command::Start { .. }) | Err(_) => send(&json!({"type": "ignored"})),
            }
        }
        stop.stop(StopReason::Shutdown);
    });

    let jarvis = Arc::new(Jarvis { link, grid });
    let model: Arc<dyn Model> = if local {
        match Local::new() {
            Ok(m) => Arc::new(m),
            Err(e) => fail(e.to_string()),
        }
    } else {
        jarvis.clone()
    };
    let mut set = Rules::default();
    if let Some(autonomy) = rules.and_then(|r| serde_json::from_value(r["autonomy"].clone()).ok()) {
        set.autonomy = autonomy;
    }
    let agent = Agent { desktop, model, human: jarvis.clone(), events: jarvis, rules: set, limits: Limits::default() };
    let run = tokio::spawn(async move {
        agent.run(&goal, instructions, stop, &mut history).await;
        history
    });
    match run.await {
        Ok(history) => send(&json!({"type": "history", "history": history})),
        Err(e) => fail(format!("SkyDive hit a bug and stopped the task: {e}")),
    }
    std::process::exit(0); // The reader thread is still waiting on stdin.
}

#[cfg(test)]
mod tests {
    use super::*;
    use skydive_core::action::ClickKind;

    #[test]
    fn base64_matches_the_standard() {
        for (raw, want) in [("", ""), ("f", "Zg=="), ("fo", "Zm8="), ("foobar", "Zm9vYmFy")] {
            assert_eq!(base64(raw.as_bytes()), want);
        }
    }

    #[test]
    fn grid_positions_become_pixels() {
        let v = json!({"action": {"type": "click", "kind": "left", "target": {"element_id": null, "x": 1000, "y": 500, "label": "Send"}}});
        let d = decide(v.clone(), Some((1280, 720))).ok().unwrap();
        assert_eq!(d.action, Action::Click { target: Target::point(1279, 360, "Send"), kind: ClickKind::Left });
        assert_eq!(decide(v, None).ok().unwrap().action, Action::Click { target: Target::point(1000, 500, "Send"), kind: ClickKind::Left });
    }

    #[test]
    fn unknown_actions_and_errors_are_refused() {
        assert!(matches!(decide(json!({"action": {"type": "run_command", "text": "x"}}), None), Err(ModelError::BadReply(_))));
        assert!(matches!(decide(json!({"error": "no key", "fatal": true}), None), Err(ModelError::Fatal(_))));
    }
}
