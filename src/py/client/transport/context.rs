use crate::core::metrics::Metrics;
use crate::core::response::BufferedBodyBudget;
use crate::py::client::acquire::AcquirePermit;
use crate::py::client::async_requests::RequestCompletion;
use crate::py::client::future::PythonFutureSetters;
use crate::py::client::runtime::BufferedDecoders;
use crate::py::client::streams::{StreamDecodeOptions, StreamRegistry};
use crate::py::response::RawResponse;
use std::sync::Arc;
use std::time::Instant;
use tokio::runtime::Handle;

pub(super) struct RawResponseContext<'a> {
    pub(super) started: Instant,
    pub(super) total_timeout: f64,
    pub(super) read_timeout: f64,
    pub(super) max_response_body_size: Option<usize>,
    pub(super) buffered_body_budget: BufferedBodyBudget,
    pub(super) buffered_decoders: Arc<BufferedDecoders>,
    pub(super) decode_schedule: super::DecodeSchedule,
    pub(super) origin: &'a str,
    pub(super) redirect_hop: usize,
    #[cfg(test)]
    pub(super) decode_checkpoint: Option<&'a super::decoding::test_control::DecodeTestControl>,
}

pub(super) struct RawStreamResponseContext {
    pub(super) started: Instant,
    pub(super) read_timeout: f64,
    pub(super) origin: String,
    pub(super) metrics: Arc<Metrics>,
    pub(super) active_streams: StreamRegistry,
    pub(super) runtime_handle: Handle,
    pub(super) completion: RequestCompletion,
    pub(super) permit: AcquirePermit,
    pub(super) future_setters: PythonFutureSetters,
    pub(super) redirect_hop: usize,
    pub(super) history: Vec<RawResponse>,
    pub(super) decode_options: StreamDecodeOptions,
}
