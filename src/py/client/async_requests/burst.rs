use super::active::{CompletionObserver, RequestCompletion};
use crate::py::client::process::{current_process_id, ProcessId};
use crate::py::client::transport::DecodeSchedule;
use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::{PyWeakrefMethods, PyWeakrefReference};
use std::cell::Cell;

// Buffered requests from different clients can return to the same loop even
// when they use separate Tokio runtimes. Keep only the last submission.
thread_local! {
    static LAST: Cell<Option<Submission>> = const { Cell::new(None) };
}

struct Submission {
    process: ProcessId,
    loop_ref: Py<PyWeakrefReference>,
    completion: CompletionObserver,
    overlapped: bool,
}

impl Submission {
    fn belongs_to(&self, process: ProcessId, loop_: &Bound<'_, PyAny>) -> bool {
        self.process == process
            && self
                .loop_ref
                .bind(loop_.py())
                .upgrade()
                .is_some_and(|previous| previous.is(loop_))
    }
}

pub(super) fn for_submission(
    loop_: &Bound<'_, PyAny>,
    completion: &RequestCompletion,
    schedule: DecodeSchedule,
) -> PyResult<DecodeSchedule> {
    LAST.try_with(|last| record(last, current_process_id(), loop_, completion, schedule))
        .unwrap_or(Ok(DecodeSchedule::Standard))
}

fn record(
    last: &Cell<Option<Submission>>,
    process: ProcessId,
    loop_: &Bound<'_, PyAny>,
    completion: &RequestCompletion,
    schedule: DecodeSchedule,
) -> PyResult<DecodeSchedule> {
    let previous = last.take().filter(|entry| entry.belongs_to(process, loop_));
    let (loop_ref, overlapped, recent) = match previous {
        Some(entry) => (
            entry.loop_ref,
            entry.completion.is_pending(),
            entry.overlapped,
        ),
        None => match PyWeakrefReference::new(loop_) {
            Ok(reference) => (reference.unbind(), false, false),
            Err(error) if error.is_instance_of::<PyTypeError>(loop_.py()) => {
                return Ok(DecodeSchedule::Standard);
            }
            Err(error) => return Err(error),
        },
    };
    last.set(Some(Submission {
        process,
        loop_ref,
        completion: completion.observer(),
        overlapped,
    }));

    // The first request may already be decoding. Protect this submission
    // and its immediate successor, without propagating the hint indefinitely.
    Ok(if overlapped || recent {
        DecodeSchedule::Standard
    } else {
        schedule
    })
}

#[cfg(test)]
mod tests;
