//! Bounded streaming CSV/TSV transform. Python owns the file handles and
//! validates UTF-8 before passing complete code points to each call.
use std::io::Write;
use std::{panic::catch_unwind, slice};

const MAX: usize = 1 << 20;
const DONE: usize = 0;
const BLOCK: usize = 1;
const SPLIT: usize = 2;
const LIMIT: usize = 3;
const QUOTING: usize = 4;
const INTERNAL: usize = 5;

#[derive(PartialEq, Default)]
enum Mode {
    #[default]
    Start,
    Plain,
    Quoted,
    AfterQuote,
}

#[derive(Default)]
struct Parser {
    mode: Mode,
    skip_lf: bool,
    separators: usize,
    fields: Vec<(usize, usize)>,
    start: usize,
    data: Vec<u8>,
    output: Vec<u8>,
    rejects: Vec<u8>,
    ordered: Vec<u8>,
    rows: usize,
    has_rejects: bool,
}

#[repr(C)]
#[derive(Default)]
pub struct Report {
    consumed: usize,
    kept: usize,
    skipped: usize,
    rejected: usize,
    output: usize,
    length: usize,
    rejects: usize,
    reject_len: usize,
    ordered: usize,
    leading: usize,
}

// x86-64 guarantees SSE2. Only load complete 16-byte blocks from the slice.
#[cfg(target_arch = "x86_64")]
fn prefix(data: &[u8], sep: u8, quoted: bool) -> usize {
    use std::arch::x86_64::*;
    let mut i = 0;
    unsafe {
        let quote = _mm_set1_epi8(34);
        let delim = _mm_set1_epi8(sep as i8);
        let cr = _mm_set1_epi8(13);
        let lf = _mm_set1_epi8(10);
        while i + 16 <= data.len() {
            let x = _mm_loadu_si128(data.as_ptr().add(i).cast());
            let mut m = _mm_or_si128(_mm_cmpeq_epi8(x, quote), _mm_cmpeq_epi8(x, delim));
            if !quoted {
                m = _mm_or_si128(
                    m,
                    _mm_or_si128(_mm_cmpeq_epi8(x, cr), _mm_cmpeq_epi8(x, lf)),
                );
            }
            let mask = _mm_movemask_epi8(m);
            if mask != 0 {
                return i + mask.trailing_zeros() as usize;
            }
            i += 16;
        }
    }
    i + scalar(&data[i..], sep, quoted)
}

fn scalar(data: &[u8], sep: u8, quoted: bool) -> usize {
    data.iter()
        .position(|&b| b == sep || b == 34 || (!quoted && (b == 10 || b == 13)))
        .unwrap_or(data.len())
}

#[cfg(not(target_arch = "x86_64"))]
use scalar as prefix;

impl Parser {
    fn end_field(&mut self) {
        self.fields.push((self.start, self.data.len()));
        self.start = self.data.len();
        self.mode = Mode::Start;
    }

    fn reset(&mut self) {
        self.fields.clear();
        self.data.clear();
        self.start = 0;
        self.separators = 0;
        self.mode = Mode::Start;
    }

    fn process(
        &mut self,
        input: &[u8],
        term: &[u8],
        cols: &[usize],
        cfg: &[usize; 5],
        r: &mut Report,
    ) -> usize {
        let [sep, width, filter, capacity, eof] = *cfg;
        let sep = sep as u8;
        self.output.clear();
        self.rejects.clear();
        self.ordered.clear();
        let mut copied = 0;
        loop {
            let i = r.consumed;
            let end = i == input.len();
            if end {
                if eof == 0 {
                    return DONE;
                }
                if self.mode == Mode::Quoted {
                    return QUOTING;
                }
                if self.mode == Mode::Start && self.fields.is_empty() {
                    return DONE;
                }
            } else {
                let b = input[i];
                r.consumed += 1;
                if std::mem::take(&mut self.skip_lf) && b == 10 {
                    continue;
                }
                if b == sep {
                    self.separators += 1;
                    if self.separators > 4096 {
                        return LIMIT;
                    }
                }
                if b == 34 && self.mode != Mode::Plain {
                    self.mode = match self.mode {
                        Mode::Start => Mode::Quoted,
                        Mode::AfterQuote => {
                            if self.data.len() >= 4 * MAX {
                                return LIMIT;
                            }
                            self.data.push(34);
                            Mode::Quoted
                        }
                        _ => Mode::AfterQuote,
                    };
                    continue;
                }
                if b == sep && self.mode != Mode::Quoted {
                    self.end_field();
                    continue;
                }
                if self.mode == Mode::Quoted || (b != 10 && b != 13) {
                    if self.mode == Mode::AfterQuote {
                        return QUOTING;
                    }
                    if self.mode == Mode::Start {
                        self.mode = Mode::Plain;
                    }
                    let n = prefix(&input[i + 1..], sep, self.mode == Mode::Quoted);
                    r.consumed += n;
                    self.data.extend_from_slice(&input[i..r.consumed]);
                    if self.data.len() > MAX * 4 {
                        return LIMIT;
                    }
                    continue;
                }
                self.skip_lf = b == 13;
            }
            if self.mode != Mode::Start || !self.fields.is_empty() {
                self.end_field();
            }
            let count = self.fields.len();
            let overhead = count.saturating_sub(1) + usize::from(!end);
            let len = if self.data.len() + overhead >= MAX {
                self.data.iter().filter(|&&b| b & 0xc0 != 0x80).count() + overhead
            } else {
                self.data.len() + overhead
            };
            if len > MAX {
                return LIMIT;
            }
            self.rows += 1;
            if count != width {
                // Keep one stream for each file and preserve original record
                // order for the aggregate SHA-256 across both destinations.
                let before = self.rejects.len();
                let d = sep as char;
                if !self.has_rejects {
                    write!(self.rejects, "Record{d}Expected fields{d}Found fields\r\n").unwrap();
                    self.has_rejects = true;
                }
                write!(self.rejects, "{}{d}{width}{d}{count}\r\n", self.rows + 1).unwrap();
                self.ordered.extend_from_slice(&self.output[copied..]);
                copied = self.output.len();
                self.ordered.extend_from_slice(&self.rejects[before..]);
                if r.kept == 0 {
                    r.leading = self.rejects.len();
                }
                self.reset();
                r.rejected += 1;
                if r.rejected == 1024 {
                    return BLOCK;
                }
                continue;
            }
            if !term.is_empty() {
                let (a, b) = self.fields[filter];
                if !std::str::from_utf8(&self.data[a..b])
                    .unwrap()
                    .contains(std::str::from_utf8(term).unwrap())
                {
                    r.skipped += 1;
                    self.reset();
                    continue;
                }
            }
            // SPLIT includes the last accepted record. Python starts the next
            // file only when another kept row actually arrives.
            for (j, &col) in cols.iter().enumerate() {
                if j > 0 {
                    self.output.push(sep);
                }
                let (a, b) = self.fields[col];
                let value = &self.data[a..b];
                if (cols.len() == 1 && value.is_empty()) || prefix(value, sep, false) < value.len()
                {
                    self.output.push(34);
                    for &v in value {
                        if v == 34 {
                            self.output.push(34);
                        }
                        self.output.push(v);
                    }
                    self.output.push(34);
                } else {
                    self.output.extend_from_slice(value);
                }
            }
            if end && len == MAX {
                let projected = cols
                    .iter()
                    .map(|&c| {
                        let (a, b) = self.fields[c];
                        self.data[a..b]
                            .iter()
                            .filter(|&&v| v & 0xc0 != 0x80)
                            .count()
                    })
                    .sum::<usize>()
                    + cols.len()
                    - 1;
                if projected != MAX {
                    self.output.extend_from_slice(b"\r\n");
                }
            } else {
                self.output.extend_from_slice(b"\r\n");
            }
            r.kept += 1;
            self.reset();
            if r.kept == capacity {
                return SPLIT;
            }
        }
    }
}

#[no_mangle]
pub extern "C" fn fw_create() -> *mut std::ffi::c_void {
    Box::into_raw(Box::<Parser>::default()).cast()
}

// The caller owns one exclusive parser per scan. Returned output is borrowed
// until the next step or destroy. All input buffers live through this call.
#[no_mangle]
pub unsafe extern "C" fn fw_step_v2(
    handle: *mut std::ffi::c_void,
    input: *const u8,
    size: usize,
    term: *const u8,
    nterm: usize,
    cols: *const usize,
    ncols: usize,
    config: *const usize,
    report: *mut Report,
) -> usize {
    catch_unwind(|| {
        let parser = &mut *handle.cast::<Parser>();
        let mut r = Report::default();
        let result = parser.process(
            slice::from_raw_parts(input, size),
            slice::from_raw_parts(term, nterm),
            slice::from_raw_parts(cols, ncols),
            &*config.cast::<[usize; 5]>(),
            &mut r,
        );
        if r.rejected != 0 {
            let copied = parser.ordered.len() - parser.rejects.len();
            parser.ordered.extend_from_slice(&parser.output[copied..]);
            r.rejects = parser.rejects.as_ptr() as usize;
            r.reject_len = parser.rejects.len();
            r.ordered = parser.ordered.as_ptr() as usize;
        }
        r.output = parser.output.as_ptr() as usize;
        r.length = parser.output.len();
        *report = r;
        result
    })
    .unwrap_or(INTERNAL)
}

#[no_mangle]
pub unsafe extern "C" fn fw_destroy(handle: *mut std::ffi::c_void) {
    drop(Box::from_raw(handle.cast::<Parser>()));
}
