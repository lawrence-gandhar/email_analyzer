use companion_core::message::{batches, body_size, parse, Folder, Message, MAX_BATCH_BYTES, MAX_TEXT};

const MAIL: &str = "Message-ID: <a@example.com>\r
From: =?utf-8?q?Ann_L=C3=BC?= <Ann@Example.com>\r
To: Me <Me@Company.com>, bob@x.com\r
Cc: c@x.com\r
Subject: =?utf-8?q?Qu=C3=B4te?=\r
Date: Thu, 10 Dec 2026 09:30:00 +0530\r
In-Reply-To: <p@example.com>\r
References: <r@example.com> <p@example.com>\r
Content-Type: multipart/mixed; boundary=outer\r
\r
--outer\r
Content-Type: multipart/alternative; boundary=inner\r
\r
--inner\r
Content-Type: text/plain; charset=utf-8\r
Content-Transfer-Encoding: quoted-printable\r
\r
Caf=C3=A9 price\r
--inner\r
Content-Type: text/html; charset=utf-8\r
\r
<p>Price</p>\r
--inner--\r
--outer\r
Content-Type: application/pdf\r
Content-Disposition: attachment; filename=\"quote.pdf\"\r
Content-Transfer-Encoding: base64\r
\r
c2VjcmV0\r
--outer--\r
";

fn simple(headers: &str, body: &str) -> Message {
    parse(format!("{headers}\n\n{body}\n").as_bytes(), Folder::Inbox).unwrap()
}

#[test]
fn parses_headers_and_both_bodies() {
    let mail = parse(MAIL.as_bytes(), Folder::Sent).unwrap();
    assert_eq!(mail.folder, Folder::Sent);
    assert_eq!(mail.message_id, "<a@example.com>");
    assert_eq!(mail.subject, "Quôte");
    assert_eq!(mail.sender, "Ann Lü <Ann@Example.com>");
    assert_eq!(mail.to, ["me@company.com", "bob@x.com"]);
    assert_eq!(mail.cc, ["c@x.com"]);
    assert_eq!(mail.date.as_deref(), Some("2026-12-10T09:30:00+05:30"));
    assert_eq!(mail.in_reply_to, "<p@example.com>");
    assert_eq!(mail.references, ["<r@example.com>", "<p@example.com>"]);
    assert_eq!(mail.text.as_deref().map(str::trim), Some("Café price"));
    assert_eq!(mail.html.as_deref().map(str::trim), Some("<p>Price</p>"));
}

#[test]
fn names_attachments_without_content() {
    let mail = parse(MAIL.as_bytes(), Folder::Inbox).unwrap();
    assert_eq!(mail.attachments, ["quote.pdf"]);
    assert!(!serde_json::to_string(&mail).unwrap().contains("secret"));
}

#[test]
fn a_plain_mail_has_no_made_up_html() {
    let mail = simple("Subject: x", "hello");
    assert_eq!(mail.html, None);
    assert_eq!(mail.text.as_deref().map(str::trim), Some("hello"));
}

#[test]
fn makes_an_id_when_missing() {
    let headers = "From: a@x.com\nSubject: x\nDate: Thu, 10 Dec 2026 09:30:00 +0000";
    let (one, two) = (simple(headers, "a"), simple(headers, "b"));
    assert_eq!(one.message_id, two.message_id);
    assert!(one.message_id.starts_with('<') && one.message_id.ends_with("@local>"));
    assert_eq!(one.message_id.len(), 64 + "<@local>".len());
    assert_ne!(one.message_id, simple("From: a@x.com\nSubject: y", "a").message_id);
}

#[test]
fn marks_automated_as_the_server_does() {
    for header in ["Auto-Submitted: auto-replied", "Precedence: bulk", "List-Id: <l.x.com>", "List-Unsubscribe: <mailto:u@x.com>"] {
        assert!(simple(header, "a").automated, "{header}");
    }
    assert!(!simple("Auto-Submitted: no", "a").automated);
    assert!(!simple("Subject: x", "a").automated);
}

#[test]
fn cuts_long_text() {
    let mail = simple("Subject: x", &"é".repeat(MAX_TEXT + 10));
    assert_eq!(mail.text.unwrap().chars().count(), MAX_TEXT);
}

fn with_text(text: &str) -> Message {
    let mut mail = simple("Subject: x", "a");
    mail.text = Some(text.to_string());
    mail
}

#[test]
fn batches_hold_ten() {
    let sizes: Vec<usize> = batches((0..25).map(|_| with_text("a")).collect()).iter().map(Vec::len).collect();
    assert_eq!(sizes, [10, 10, 5]);
}

#[test]
fn batches_stay_under_the_size_limit() {
    let big = "é".repeat(MAX_TEXT); // 2 MB each
    let got = batches((0..9).map(|_| with_text(&big)).collect());
    assert!(got.len() > 1);
    assert_eq!(got.iter().map(Vec::len).sum::<usize>(), 9);
    assert!(got.iter().all(|batch| body_size(batch) <= MAX_BATCH_BYTES));
}

#[test]
fn an_oversized_message_is_made_to_fit() {
    let mut mail = with_text("kept");
    mail.html = Some("\u{1}".repeat(2 * MAX_TEXT)); // six bytes each in JSON
    let got = batches(vec![mail]);
    assert_eq!(got[0][0].html, None);
    assert_eq!(got[0][0].text.as_deref(), Some("kept"));
    let mut worse = with_text(&"\u{1}".repeat(2 * MAX_TEXT));
    worse.html = None;
    assert!(body_size(&batches(vec![worse])[0]) <= MAX_BATCH_BYTES);
}
