use super::super::test_control::{DecodeCheckpointTarget, DecodeTestControl};
use super::super::{decode_response_body, DecodeSchedule, GZIP_YIELD_INTERVAL};
use super::test_fixtures::{gzip, WATCHDOG};
use crate::core::metrics::Metrics;
use crate::core::response::{response_body_decoding_plan, BufferedBodyBudget, CollectedBody};
use crate::errors::FogHttpTimeoutError;
use crate::messages::REQUEST_TOTAL_TIMEOUT;
use crate::py::client::acquire::AcquireGate;
use crate::py::client::runtime::BufferedDecoders;
use crate::py::client::transport::context::RawResponseContext;
use hyper::header::CONTENT_ENCODING;
use hyper::HeaderMap;
use pyo3::prelude::*;
use std::future::{poll_fn, Future};
use std::io::Write;
use std::pin::Pin;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::task::{Context, Poll, Wake, Waker};
use std::time::Instant;
use tokio::runtime::Builder;

#[test]
fn hybrid_gzip_is_limited_to_a_single_active_request_per_client() {
    let runtime = Builder::new_current_thread().enable_time().build().unwrap();
    runtime.block_on(async {
        let metrics = Arc::new(Metrics::default());
        let gate = AcquireGate::new(8, None, 0, Arc::clone(&metrics));
        let schedule = DecodeSchedule::for_async(2);
        let selected = || schedule.for_response(&metrics);
        assert!(matches!(selected(), DecodeSchedule::Standard));
        let first = gate.acquire("http://first.example", 1.0, 0).await.unwrap();
        assert!(matches!(selected(), DecodeSchedule::HybridGzip));
        assert!(matches!(
            DecodeSchedule::for_async(1).for_response(&metrics),
            DecodeSchedule::Standard
        ));
        let second = gate.acquire("http://second.example", 1.0, 0).await.unwrap();
        assert!(matches!(selected(), DecodeSchedule::Standard));
        drop(second);
        assert!(matches!(selected(), DecodeSchedule::HybridGzip));
        drop(first);
        assert!(matches!(selected(), DecodeSchedule::Standard));
    });
}

#[test]
fn suspended_decoders_are_bounded_before_codec_work() {
    let runtime = Builder::new_current_thread().enable_time().build().unwrap();
    let payload = vec![b'x'; 256 * 1024];
    let mut compressor = brotli::CompressorWriter::new(Vec::new(), 8192, 1, 24);
    compressor.write_all(&payload).unwrap();
    compressor.flush().unwrap();
    let encoded = compressor.into_inner();
    runtime.block_on(async {
        let metrics = Arc::new(Metrics::default());
        let budget = BufferedBodyBudget::new(Some(1024 * 1024), Arc::clone(&metrics));
        let (control, _reached, _release) =
            DecodeTestControl::new(DecodeCheckpointTarget::Output {
                layer: 0,
                minimum: 0,
            });
        let context = RawResponseContext {
            started: Instant::now(),
            total_timeout: 30.0,
            read_timeout: 10.0,
            max_response_body_size: Some(payload.len()),
            buffered_body_budget: budget,
            buffered_decoders: Arc::new(BufferedDecoders::new(1)),
            decode_schedule: DecodeSchedule::Standard,
            origin: "http://collected.example",
            redirect_hop: 0,
            decode_checkpoint: Some(&control),
        };
        let mut headers = HeaderMap::new();
        headers.insert(CONTENT_ENCODING, "br".parse().unwrap());
        let mut decoders = Vec::new();
        let mut task_context = Context::from_waker(Waker::noop());
        for _ in 0..3 {
            let mut reservation = context.buffered_body_budget.start_response();
            reservation.reserve_chunk(encoded.len()).unwrap();
            let mut decoder = Box::pin(decode_response_body(
                CollectedBody {
                    content: encoded.clone(),
                    reservation,
                },
                response_body_decoding_plan(&headers),
                &context,
            ));
            assert!(decoder.as_mut().poll(&mut task_context).is_pending());
            decoders.push(decoder);
        }
        assert_eq!(
            control.visits(),
            1,
            "waiting decoders must not allocate codec workspace"
        );
        assert_eq!(context.buffered_decoders.active(), 1);
        let reserved = metrics.snapshot().buffered_response_bytes;
        drop(decoders.remove(1));
        assert_eq!(context.buffered_decoders.active(), 1);
        assert_eq!(
            metrics.snapshot().buffered_response_bytes,
            reserved - encoded.len()
        );
        assert_eq!(context.buffered_decoders.available_permits(), 0);
        drop(decoders.remove(0));
        assert_eq!(context.buffered_decoders.active(), 0);
        assert!(decoders[0].as_mut().poll(&mut task_context).is_pending());
        assert_eq!(context.buffered_decoders.active(), 1);
        assert_eq!(
            control.visits(),
            2,
            "cancelled waiter must not consume the released slot"
        );
        drop(decoders);
        assert_eq!(context.buffered_decoders.active(), 0);
        assert_eq!(metrics.snapshot().buffered_response_bytes, 0);
        assert_eq!(context.buffered_decoders.available_permits(), 1);
    });
}

fn collected(content: Vec<u8>, budget: &BufferedBodyBudget) -> CollectedBody {
    let mut reservation = budget.start_response();
    reservation.reserve_chunk(content.len()).unwrap();
    CollectedBody {
        content,
        reservation,
    }
}

fn response_context(budget: BufferedBodyBudget) -> RawResponseContext<'static> {
    RawResponseContext {
        started: Instant::now(),
        total_timeout: 30.0,
        read_timeout: 0.0,
        max_response_body_size: Some(1024 * 1024),
        buffered_body_budget: budget,
        buffered_decoders: Arc::new(BufferedDecoders::new(1)),
        decode_schedule: DecodeSchedule::Standard,
        origin: "http://collected.example",
        redirect_hop: 3,
        decode_checkpoint: None,
    }
}

// A self-wake runs inside poll. Tokio defers a spawned task's yield_now
// wake until after poll returns. Forward both to the real task.
struct StepWake {
    task: Waker,
    called: AtomicBool,
}

impl StepWake {
    fn was_called(&self) -> bool {
        self.called.load(Ordering::Relaxed)
    }
}

impl Wake for StepWake {
    fn wake(self: Arc<Self>) {
        self.called.store(true, Ordering::Relaxed);
        self.task.wake_by_ref();
    }
}

fn poll_with_wake<F: Future>(
    decoder: Pin<&mut F>,
    task: &Waker,
) -> (Poll<F::Output>, Arc<StepWake>) {
    let wake = Arc::new(StepWake {
        task: task.clone(),
        called: AtomicBool::new(false),
    });
    let waker = Waker::from(Arc::clone(&wake));
    let result = decoder.poll(&mut Context::from_waker(&waker));
    (result, wake)
}

fn wakes_immediately<F: Future>(decoder: Pin<&mut F>) -> bool {
    let (result, wake) = poll_with_wake(decoder, Waker::noop());
    assert!(result.is_pending());
    wake.was_called()
}

async fn decode_large_gzip(context: &RawResponseContext<'_>) {
    let mut headers = HeaderMap::new();
    headers.insert(CONTENT_ENCODING, "gzip".parse().unwrap());
    decode_response_body(
        collected(gzip(&vec![b'x'; 256 * 1024]), &context.buffered_body_budget),
        response_body_decoding_plan(&headers),
        context,
    )
    .await
    .unwrap();
}

#[test]
fn cancelling_a_woken_waiter_hands_the_slot_to_the_next_gzip() {
    let runtime = Builder::new_current_thread().enable_time().build().unwrap();
    runtime.block_on(async {
        let metrics = Arc::new(Metrics::default());
        let context = response_context(BufferedBodyBudget::new(None, Arc::clone(&metrics)));
        let decoders = &context.buffered_decoders;
        let held = decoders.acquire().await;
        let mut first = Box::pin(decode_large_gzip(&context));
        let mut next = Box::pin(decode_large_gzip(&context));
        let (result, first_wake) = poll_with_wake(first.as_mut(), Waker::noop());
        assert!(result.is_pending());
        let reserved = metrics.snapshot().buffered_response_bytes;
        assert!(reserved > 0);
        let (result, next_wake) = poll_with_wake(next.as_mut(), Waker::noop());
        assert!(result.is_pending());
        assert!(!first_wake.was_called());

        drop(held);
        assert!(first_wake.was_called());
        assert!(!next_wake.was_called());
        assert_eq!(decoders.active(), 0);
        drop(first);
        assert!(next_wake.was_called());
        assert_eq!(metrics.snapshot().buffered_response_bytes, reserved);
        assert_eq!(decoders.active(), 0);
        tokio::time::timeout(WATCHDOG, next).await.unwrap();
        assert_eq!(decoders.active(), 0);
        assert_eq!(decoders.available_permits(), 1);
        assert_eq!(metrics.snapshot().buffered_response_bytes, 0);
    });
}

#[test]
fn shared_decoders_defer_wakes_until_the_contended_body_ends() {
    let runtime = Builder::new_multi_thread()
        .worker_threads(2)
        .enable_time()
        .build()
        .unwrap();
    let task = runtime.spawn(async {
        let decoders = Arc::new(BufferedDecoders::new(2));
        let client = |metrics: &Arc<Metrics>| RawResponseContext {
            buffered_decoders: Arc::clone(&decoders),
            decode_schedule: DecodeSchedule::for_async(2),
            ..response_context(BufferedBodyBudget::new(None, Arc::clone(metrics)))
        };
        let first = Arc::new(Metrics::default());
        let second = Arc::new(Metrics::default());
        let first_context = client(&first);
        let second_context = client(&second);
        let mut original = Box::pin(decode_large_gzip(&first_context));
        assert!(wakes_immediately(original.as_mut()));
        let mut neighbor = Box::pin(decode_large_gzip(&second_context));
        assert!(!wakes_immediately(neighbor.as_mut()));
        assert_eq!(decoders.active(), 2);
        assert!(!wakes_immediately(original.as_mut()), "second step");
        drop(neighbor);
        assert_eq!(second.snapshot().buffered_response_bytes, 0);
        assert_eq!(decoders.active(), 1);
        assert!(!wakes_immediately(original.as_mut()), "third step");
        poll_fn(|cx| {
            let (result, wake) = poll_with_wake(original.as_mut(), cx.waker());
            assert!(
                !wake.was_called(),
                "resumed immediate wakes after contention"
            );
            result
        })
        .await;
        assert_eq!(decoders.active(), 0);
        assert_eq!(first.snapshot().buffered_response_bytes, 0);

        let mut next = Box::pin(decode_large_gzip(&first_context));
        assert!(wakes_immediately(next.as_mut()));
        drop(next);
        assert_eq!(first.snapshot().buffered_response_bytes, 0);
        assert_eq!(decoders.active(), 0);
        assert_eq!(decoders.available_permits(), 2);
    });
    runtime.block_on(async {
        tokio::time::timeout(WATCHDOG, task).await.unwrap().unwrap();
    });
}

#[test]
fn spawned_gzip_keeps_the_permit_and_yields_after_every_step() {
    let runtime = Builder::new_multi_thread()
        .worker_threads(2)
        .enable_time()
        .build()
        .unwrap();
    let schedule = DecodeSchedule::for_async(runtime.metrics().num_workers());
    let task = runtime.spawn(async move {
        let metrics = Arc::new(Metrics::default());
        let mut context = response_context(BufferedBodyBudget::new(None, Arc::clone(&metrics)));
        context.decode_schedule = schedule;
        // NativeReturn observes each step but can only suspend in raw_response,
        // outside the decoder being polled here.
        let (observer, _reached, _release) =
            DecodeTestControl::new(DecodeCheckpointTarget::NativeReturn);
        context.decode_checkpoint = Some(&observer);
        let mut headers = HeaderMap::new();
        headers.insert(CONTENT_ENCODING, "gzip".parse().unwrap());
        let payload = vec![b'x'; 256 * 1024];
        let mut decode = std::pin::pin!(decode_response_body(
            collected(gzip(&payload), &context.buffered_body_budget),
            response_body_decoding_plan(&headers),
            &context,
        ));
        let mut immediate = Vec::new();
        let response = poll_fn(|cx| {
            let (result, wake) = poll_with_wake(decode.as_mut(), cx.waker());
            if result.is_pending() {
                immediate.push(wake.was_called());
                assert_eq!(context.buffered_decoders.available_permits(), 0);
            }
            assert_eq!(observer.visits(), immediate.len());
            result
        })
        .await
        .unwrap();
        let interval = usize::from(GZIP_YIELD_INTERVAL);
        assert!(immediate.len() > interval + 1);
        assert_ne!(
            immediate.len() % interval,
            0,
            "finish between periodic yields"
        );
        assert_eq!(immediate.pop(), Some(false));
        for (index, woke) in immediate.into_iter().enumerate() {
            assert_eq!(woke, (index + 1) % interval != 0, "step {}", index + 1);
        }
        assert_eq!(response.content, payload);
        assert_eq!(context.buffered_decoders.available_permits(), 1);
        drop(response);
        assert_eq!(metrics.snapshot().buffered_response_bytes, 0);
    });
    runtime.block_on(async {
        tokio::time::timeout(WATCHDOG, task).await.unwrap().unwrap();
    });
}

#[test]
fn queued_decoder_uses_original_total_and_releases_body_without_codec_work() {
    Python::initialize();
    let runtime = Builder::new_current_thread().enable_time().build().unwrap();
    runtime.block_on(async {
        let metrics = Arc::new(Metrics::default());
        let budget = BufferedBodyBudget::new(None, Arc::clone(&metrics));
        let mut context = response_context(budget);
        context.total_timeout = 1.0;
        let held = context.buffered_decoders.acquire().await;
        let (control, _reached, _release) =
            DecodeTestControl::new(DecodeCheckpointTarget::Output {
                layer: 0,
                minimum: 0,
            });
        context.decode_checkpoint = Some(&control);
        let mut headers = HeaderMap::new();
        headers.insert(CONTENT_ENCODING, "br".parse().unwrap());
        let mut decode = Box::pin(decode_response_body(
            collected(vec![0xff; 16], &context.buffered_body_budget),
            response_body_decoding_plan(&headers),
            &context,
        ));
        assert!(decode
            .as_mut()
            .poll(&mut Context::from_waker(Waker::noop()))
            .is_pending());
        assert_eq!(control.visits(), 0);
        assert_eq!(context.buffered_decoders.active(), 1);
        let result = tokio::time::timeout(super::test_fixtures::WATCHDOG, decode)
            .await
            .unwrap();
        let Err(error) = result else {
            panic!("queued decode outlived total")
        };
        Python::attach(|py| {
            assert!(error.get_type(py).is(py.get_type::<FogHttpTimeoutError>()));
            let args: (String, String, f64, f64, String, usize) =
                error.value(py).getattr("args").unwrap().extract().unwrap();
            assert_eq!(args.0, REQUEST_TOTAL_TIMEOUT);
            assert_eq!(args.1, "response_body");
            assert!(args.2 >= 1.0);
            assert_eq!(args.3.to_bits(), 1.0_f64.to_bits());
            assert_eq!(args.4, context.origin);
            assert_eq!(args.5, 3);
        });
        assert_eq!(control.visits(), 0);
        assert_eq!(metrics.snapshot().buffered_response_bytes, 0);
        assert_eq!(context.buffered_decoders.available_permits(), 0);
        drop(held);
        assert_eq!(context.buffered_decoders.active(), 0);
        assert_eq!(context.buffered_decoders.available_permits(), 1);
    });
}

#[test]
fn successful_and_failed_decode_release_admission_for_next_response() {
    Python::initialize();
    let runtime = Builder::new_current_thread().enable_time().build().unwrap();
    runtime.block_on(async {
        let metrics = Arc::new(Metrics::default());
        let context = response_context(BufferedBodyBudget::new(None, Arc::clone(&metrics)));
        let mut headers = HeaderMap::new();
        headers.insert(CONTENT_ENCODING, "gzip".parse().unwrap());
        for valid in [false, true, false, true] {
            let bytes = if valid {
                gzip(b"healthy")
            } else {
                vec![0xff; 16]
            };
            let response = decode_response_body(
                collected(bytes, &context.buffered_body_budget),
                response_body_decoding_plan(&headers),
                &context,
            )
            .await;
            assert_eq!(response.is_ok(), valid);
            assert_eq!(context.buffered_decoders.active(), 0);
            assert_eq!(context.buffered_decoders.available_permits(), 1);
            if let Ok(body) = &response {
                assert_eq!(body.content, b"healthy");
            }
            drop(response);
            assert_eq!(metrics.snapshot().buffered_response_bytes, 0);
        }
    });
}
