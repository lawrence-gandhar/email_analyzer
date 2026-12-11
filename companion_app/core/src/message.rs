//! One email as the server takes it (companion_app/docs/api.md), and the grouping into batches.

use mail_parser::{Address, HeaderValue, MessageParser, MimeHeaders, PartType};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

pub const BATCH_LIMIT: usize = 10;
pub const MAX_BATCH_BYTES: usize = 10 * 1024 * 1024;
pub const MAX_TEXT: usize = 1_000_000; // characters of text, and of HTML

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Folder {
    #[default]
    Inbox,
    Sent,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Message {
    pub folder: Folder,
    pub message_id: String,
    pub subject: String,
    pub sender: String,
    pub to: Vec<String>,
    pub cc: Vec<String>,
    pub date: Option<String>,
    pub in_reply_to: String,
    pub references: Vec<String>,
    pub attachments: Vec<String>, // file names only
    pub automated: bool,
    pub text: Option<String>,
    pub html: Option<String>,
}

fn cut(text: &str, characters: usize) -> String {
    text.chars().take(characters).collect()
}

fn addresses(list: Option<&Address>) -> Vec<String> {
    list.into_iter()
        .flat_map(|list| list.iter())
        .filter_map(|item| item.address.as_deref())
        .filter(|address| address.contains('@'))
        .map(str::to_lowercase)
        .collect()
}

fn ids(value: &HeaderValue) -> Vec<String> {
    let list = match value {
        HeaderValue::Text(one) => vec![one.as_ref()],
        HeaderValue::TextList(many) => many.iter().map(|one| one.as_ref()).collect(),
        _ => Vec::new(),
    };
    list.into_iter().map(|id| format!("<{id}>")).collect()
}

/// None when the bytes are not an email at all.
pub fn parse(raw: &[u8], folder: Folder) -> Option<Message> {
    let mail = MessageParser::default().parse(raw)?;
    let header = |name| mail.header_raw(name).unwrap_or_default().trim().to_lowercase();
    let sender = mail.from().and_then(|list| list.first()).map_or_else(String::new, |from| {
        let address = from.address.as_deref().unwrap_or_default();
        match from.name.as_deref() {
            Some(name) => format!("{name} <{address}>"),
            None => address.to_string(),
        }
    });
    let subject = mail.subject().unwrap_or_default().to_string();
    let date = mail.date().filter(|date| date.is_valid()).map(|date| date.to_rfc3339());
    let message_id = match mail.message_id() {
        Some(id) => format!("<{id}>"),
        None => {
            let made = format!("{}\n{sender}\n{subject}", date.as_deref().unwrap_or_default());
            format!("<{:x}@local>", Sha256::digest(made.as_bytes()))
        }
    };
    // Only the parts the email really has: the parser would otherwise make text from HTML and back.
    let text = mail.text_part(0).and_then(|part| match &part.body {
        PartType::Text(text) => Some(cut(text, MAX_TEXT)),
        _ => None,
    });
    let html = mail.html_part(0).and_then(|part| match &part.body {
        PartType::Html(html) => Some(cut(html, MAX_TEXT)),
        _ => None,
    });
    let submitted = header("Auto-Submitted");
    let automated = !header("List-Id").is_empty()
        || !header("List-Unsubscribe").is_empty()
        || !matches!(submitted.as_str(), "" | "no")
        || matches!(header("Precedence").as_str(), "bulk" | "list" | "junk");
    Some(Message {
        folder,
        message_id: cut(&message_id, 1000),
        subject,
        sender,
        to: addresses(mail.to()),
        cc: addresses(mail.cc()),
        date,
        in_reply_to: ids(mail.in_reply_to()).into_iter().next().unwrap_or_default(),
        references: ids(mail.references()),
        attachments: mail.attachments().filter_map(|part| part.attachment_name().map(str::to_string)).collect(),
        automated,
        text,
        html,
    })
}

#[derive(Serialize)]
struct Body<'a> {
    messages: &'a [Message],
}

/// The bytes the request for this batch takes.
pub fn body_size(batch: &[Message]) -> usize {
    serde_json::to_vec(&Body { messages: batch }).map_or(usize::MAX, |bytes| bytes.len())
}

/// A message too big for any batch is sent without its HTML, and then with less text.
fn shrink(message: &mut Message) -> usize {
    let one = |message: &Message| body_size(std::slice::from_ref(message));
    let mut size = one(message);
    if size > MAX_BATCH_BYTES {
        message.html = None;
        size = one(message);
    }
    while size > MAX_BATCH_BYTES {
        let Some(text) = message.text.take().filter(|text| !text.is_empty()) else { break };
        message.text = Some(cut(&text, text.chars().count() / 2));
        size = one(message);
    }
    size
}

pub fn batches(messages: Vec<Message>) -> Vec<Vec<Message>> {
    let mut all: Vec<Vec<Message>> = Vec::new();
    let mut used = 0;
    for mut message in messages {
        let size = shrink(&mut message); // counts one wrapper per message, so a batch's real body is smaller
        match all.last_mut() {
            Some(batch) if batch.len() < BATCH_LIMIT && used + size <= MAX_BATCH_BYTES => {
                batch.push(message);
                used += size;
            }
            _ => {
                all.push(vec![message]);
                used = size;
            }
        }
    }
    all
}
