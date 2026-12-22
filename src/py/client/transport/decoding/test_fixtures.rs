use super::super::test_control::{
    DecodeCheckpointEvent, DecodeCheckpointTarget, DecodeTestControl,
};
use super::super::DecodeSchedule;
use crate::core::metrics::Metrics;
use crate::core::response::{response_body_decoding_plan, BufferedBodyBudget, CollectedBody};
use crate::py::client::acquire::AcquireGate;
use crate::py::client::runtime::BufferedDecoders;
use crate::py::client::transport::context::RawResponseContext;
use flate2::write::{DeflateEncoder, GzEncoder};
use flate2::Compression;
use hyper::header::CONTENT_ENCODING;
use hyper::HeaderMap;
use pyo3::prelude::*;
use std::io::Write;
use std::sync::Arc;
use std::time::{Duration, Instant};
use tokio::sync::oneshot;
use tokio::task::JoinHandle;

pub(super) const WATCHDOG: Duration = Duration::from_secs(10);
pub(super) const BODY_SIZE: usize = 32 * 1024;
pub(super) static BODY: [u8; BODY_SIZE] = [b'x'; BODY_SIZE];

pub(super) fn gzip(content: &[u8]) -> Vec<u8> {
    let mut encoder = GzEncoder::new(Vec::new(), Compression::fast());
    encoder.write_all(content).unwrap();
    encoder.finish().unwrap()
}

pub(super) fn decode_checkpoints() -> [(DecodeCheckpointTarget, DecodeSchedule); 6] {
    use DecodeCheckpointTarget::{BetweenLayers, Finished, Output, RawDeflate};
    use DecodeSchedule::{HybridGzip, Standard};

    let output = Output {
        layer: 0,
        minimum: 1,
    };
    [
        (output, Standard),
        (BetweenLayers { remaining: 1 }, Standard),
        (RawDeflate, Standard),
        (Finished, Standard),
        (output, HybridGzip),
        (Finished, HybridGzip),
    ]
}

fn encoded_case(target: DecodeCheckpointTarget) -> (Vec<u8>, &'static str) {
    match target {
        DecodeCheckpointTarget::BetweenLayers { .. } => (gzip(&gzip(&BODY)), "gzip,gzip"),
        DecodeCheckpointTarget::RawDeflate => {
            let mut encoder = DeflateEncoder::new(Vec::new(), Compression::fast());
            encoder.write_all(&BODY).unwrap();
            (encoder.finish().unwrap(), "deflate")
        }
        _ => (gzip(&BODY), "gzip"),
    }
}

pub(super) struct ControlledDecode {
    pub control: Arc<DecodeTestControl>,
    pub reached: oneshot::Receiver<DecodeCheckpointEvent>,
    pub release: oneshot::Sender<()>,
    pub task: JoinHandle<PyResult<crate::core::response::ResponseBody>>,
    pub metrics: Arc<Metrics>,
    pub decoders: Arc<BufferedDecoders>,
    pub acquire: AcquireGate,
    pub started: Instant,
}

pub(super) async fn controlled_decode(
    target: DecodeCheckpointTarget,
    decode_schedule: DecodeSchedule,
    total_timeout: f64,
    redirect_hop: usize,
) -> ControlledDecode {
    let (encoded, coding) = encoded_case(target);
    let metrics = Arc::new(Metrics::default());
    let acquire = AcquireGate::new(1, None, 1, Arc::clone(&metrics));
    let permit = acquire
        .acquire("http://collected.example", 10.0, 0)
        .await
        .unwrap();
    let decoders = Arc::new(BufferedDecoders::new(1));
    let buffered_decoders = Arc::clone(&decoders);
    let budget = BufferedBodyBudget::new(Some(BODY_SIZE * 4), Arc::clone(&metrics));
    let mut reservation = budget.start_response();
    reservation.reserve_chunk(encoded.len()).unwrap();
    let collected = CollectedBody {
        content: encoded,
        reservation,
    };
    let mut headers = HeaderMap::new();
    headers.insert(CONTENT_ENCODING, coding.parse().unwrap());
    let plan = response_body_decoding_plan(&headers);
    let (control, reached, release) = DecodeTestControl::new(target);
    let control = Arc::new(control);
    let task_control = Arc::clone(&control);
    let started = Instant::now();
    let task = tokio::spawn(async move {
        let _permit = permit;
        let context = RawResponseContext {
            started,
            total_timeout,
            read_timeout: 10.0,
            max_response_body_size: Some(BODY_SIZE),
            buffered_body_budget: budget,
            buffered_decoders,
            decode_schedule,
            origin: "http://collected.example",
            redirect_hop,
            decode_checkpoint: Some(&task_control),
        };
        super::super::decode_response_body(collected, plan, &context).await
    });
    ControlledDecode {
        control,
        reached,
        release,
        task,
        metrics,
        decoders,
        acquire,
        started,
    }
}

pub(super) async fn reach_checkpoint(
    reached: oneshot::Receiver<DecodeCheckpointEvent>,
) -> DecodeCheckpointEvent {
    tokio::time::timeout(WATCHDOG, reached)
        .await
        .expect("decoder did not reach selected post-EOF checkpoint")
        .expect("decoder task exited before selected checkpoint")
}
