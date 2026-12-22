use crate::core::metrics::Metrics;
use crate::core::telemetry::RequestTelemetry;
use crate::py::client::future::cancel_python_future;
use pyo3::prelude::*;
use pyo3::types::PyAny;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Weak};
use tokio::task::AbortHandle;

pub(super) struct ActiveAsyncRequest {
    abort_handle: AbortHandle,
    loop_: Py<PyAny>,
    future: Py<PyAny>,
    metrics: Arc<Metrics>,
    telemetry: Option<RequestTelemetry>,
    completion: RequestCompletion,
}

impl ActiveAsyncRequest {
    pub(super) fn new(
        abort_handle: AbortHandle,
        loop_: Py<PyAny>,
        future: Py<PyAny>,
        metrics: Arc<Metrics>,
        telemetry: Option<RequestTelemetry>,
        completion: RequestCompletion,
    ) -> Self {
        Self {
            abort_handle,
            loop_,
            future,
            metrics,
            telemetry,
            completion,
        }
    }

    pub(super) fn abort(self) {
        let Self {
            abort_handle,
            metrics,
            telemetry,
            completion,
            ..
        } = self;

        if completion.finish() {
            if let Some(telemetry) = telemetry {
                telemetry.cancel();
            }
            abort_handle.abort();
            metrics.request_finished(true);
        }
    }

    pub(super) fn abort_and_cancel_python(self) {
        let Self {
            abort_handle,
            loop_,
            future,
            metrics,
            telemetry,
            completion,
        } = self;

        if completion.finish() {
            if let Some(telemetry) = telemetry {
                telemetry.cancel();
            }
            abort_handle.abort();
            metrics.request_finished(true);
        }
        cancel_python_future(&loop_, &future);
    }
}

#[derive(Clone, Default)]
pub(crate) struct RequestCompletion {
    finished: Arc<AtomicBool>,
}

pub(super) struct CompletionObserver(Weak<AtomicBool>);

impl CompletionObserver {
    pub(super) fn is_pending(&self) -> bool {
        self.0
            .upgrade()
            .is_some_and(|finished| !finished.load(Ordering::Acquire))
    }
}

impl RequestCompletion {
    pub(super) fn observer(&self) -> CompletionObserver {
        CompletionObserver(Arc::downgrade(&self.finished))
    }

    pub(crate) fn finish(&self) -> bool {
        self.finished
            .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
    }

    pub(super) fn is_finished(&self) -> bool {
        self.finished.load(Ordering::Acquire)
    }
}
