//! Thunderbird's mail files (mbox), read as a stream and never written.

use std::collections::VecDeque;
use std::fs::File;
use std::io::{self, BufRead, BufReader, Read, Seek, SeekFrom, Take};
use std::path::Path;
use std::time::{Duration, SystemTime};

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

/// Bytes before a position that are checked, to notice that Thunderbird rewrote the file.
const TAIL: u64 = 4096;
/// The last message is taken only once the file has been left alone this long.
const SETTLED: Duration = Duration::from_secs(60);
const DELETED: u32 = 0x0008; // deleted, but not yet compacted away

/// Where reading stopped. The default is the start of the file.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Position {
    pub offset: u64,
    pub size: u64,
    pub tail: [u8; 32],
}

pub struct Reader {
    lines: BufReader<Take<File>>,
    check: File,
    ahead: VecDeque<Vec<u8>>, // lines read and not yet used
    offset: u64,        // of the first unused byte
    size: u64,
    settled: bool,
}

fn tail_before(file: &mut File, offset: u64) -> io::Result<[u8; 32]> {
    let start = offset.saturating_sub(TAIL);
    let mut bytes = vec![0; (offset - start) as usize];
    file.seek(SeekFrom::Start(start))?;
    file.read_exact(&mut bytes)?;
    Ok(Sha256::digest(&bytes).into())
}

/// The whole messages after `from`, or from the start when the file was compacted since.
pub fn open(path: &Path, from: &Position, now: SystemTime) -> io::Result<Reader> {
    let mut check = File::open(path)?;
    let metadata = check.metadata()?;
    let size = metadata.len();
    let unchanged = from.offset > 0 && size >= from.size && tail_before(&mut check, from.offset)? == from.tail;
    let offset = if unchanged { from.offset } else { 0 };
    let mut file = File::open(path)?;
    file.seek(SeekFrom::Start(offset))?;
    let settled = now.duration_since(metadata.modified()?).is_ok_and(|age| age >= SETTLED);
    Ok(Reader { lines: BufReader::new(file.take(size - offset)), check, ahead: VecDeque::new(), offset, size, settled })
}

fn is_header(line: &[u8]) -> bool {
    let name = line.iter().take_while(|&&b| b.is_ascii_graphic() && b != b':').count();
    name > 0 && line.get(name) == Some(&b':')
}

fn is_deleted(message: &[u8]) -> bool {
    message
        .split(|&b| b == b'\n')
        .take_while(|line| !line.is_empty() && *line != b"\r")
        .find_map(|line| line.strip_prefix(b"X-Mozilla-Status:"))
        .and_then(|value| u32::from_str_radix(std::str::from_utf8(value).ok()?.trim(), 16).ok())
        .is_some_and(|status| status & DELETED != 0)
}

impl Reader {
    fn line(&mut self) -> io::Result<Vec<u8>> {
        if let Some(line) = self.ahead.pop_front() {
            return Ok(line);
        }
        let mut line = Vec::new();
        self.lines.read_until(b'\n', &mut line)?;
        Ok(line)
    }

    /// The next message and the offset just past it. None at the end, or at a message still being written.
    fn message(&mut self) -> io::Result<Option<(Vec<u8>, u64)>> {
        let mut message = Vec::new();
        let mut started = false;
        loop {
            let line = self.line()?;
            if line.is_empty() {
                let whole = started && message.ends_with(b"\n") && self.settled;
                return Ok(whole.then_some((message, self.offset)));
            }
            if line.starts_with(b"From ") {
                let following = self.line()?;
                let boundary = is_header(&following);
                self.ahead.push_front(following);
                if boundary {
                    if started {
                        self.ahead.push_front(line); // it starts the next message
                        return Ok(Some((message, self.offset)));
                    }
                    started = true;
                    self.offset += line.len() as u64;
                    continue;
                }
            }
            self.offset += line.len() as u64;
            if started {
                message.extend_from_slice(&line);
            }
        }
    }
}

impl Iterator for Reader {
    type Item = io::Result<(Vec<u8>, Position)>;

    fn next(&mut self) -> Option<Self::Item> {
        loop {
            let (message, offset) = match self.message() {
                Ok(Some(found)) => found,
                Ok(None) => return None,
                Err(error) => return Some(Err(error)),
            };
            if is_deleted(&message) {
                continue;
            }
            return Some(tail_before(&mut self.check, offset)
                .map(|tail| (message, Position { offset, size: self.size, tail })));
        }
    }
}
