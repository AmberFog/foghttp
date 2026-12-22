use super::test_fixtures::{
    controlled_decode, decode_checkpoints, reach_checkpoint, ControlledDecode, WATCHDOG,
};
use crate::py::client::async_requests::{test_support, AsyncRequestRegistry};
use pyo3::prelude::*;
use std::sync::Arc;
use tokio::runtime::Builder;

enum Cancellation {
    PythonFuture,
    ClientClose,
}

struct PythonLoop {
    loop_: Py<PyAny>,
    future: Py<PyAny>,
}

impl PythonLoop {
    fn new() -> Self {
        Python::attach(|py| {
            let loop_ = py
                .import("asyncio")
                .unwrap()
                .call_method0("new_event_loop")
                .unwrap();
            let future = loop_.call_method0("create_future").unwrap().unbind();
            Self {
                loop_: loop_.unbind(),
                future,
            }
        })
    }

    fn drain(&self) {
        Python::attach(|py| {
            let turn = py
                .import("asyncio")
                .unwrap()
                .call_method1("sleep", (0,))
                .unwrap();
            self.loop_
                .bind(py)
                .call_method1("run_until_complete", (turn,))
                .unwrap();
        });
    }
}

impl Drop for PythonLoop {
    fn drop(&mut self) {
        Python::attach(|py| {
            self.loop_.bind(py).call_method0("close").unwrap();
        });
    }
}

#[test]
fn python_cancellation_and_client_close_abort_admitted_post_eof_decode() {
    Python::initialize();
    let runtime = Builder::new_current_thread().enable_time().build().unwrap();
    for cancellation in [Cancellation::PythonFuture, Cancellation::ClientClose] {
        for (target, schedule) in decode_checkpoints() {
            runtime.block_on(async {
                let ControlledDecode {
                    control,
                    reached,
                    release,
                    task,
                    metrics,
                    acquire,
                    decoders,
                    ..
                } = controlled_decode(target, schedule, 30.0, 0).await;
                let registry = AsyncRequestRegistry::default();
                let python_loop = PythonLoop::new();
                metrics.request_started();
                let completion = Python::attach(|py| {
                    test_support::register_request(
                        py,
                        &registry,
                        task.abort_handle(),
                        &python_loop.loop_,
                        &python_loop.future,
                        Arc::clone(&metrics),
                    )
                    .unwrap()
                });
                reach_checkpoint(reached).await;
                assert_eq!(decoders.active(), 1);
                let paused = metrics.snapshot();
                assert_eq!(paused.total_requests, 1);
                assert_eq!(paused.active_requests, 1);
                assert_eq!(paused.pending_requests, 0);
                assert!(paused.buffered_response_bytes > 0);
                let visits = control.visits();
                match cancellation {
                    Cancellation::PythonFuture => {
                        Python::attach(|py| {
                            python_loop.future.bind(py).call_method0("cancel").unwrap();
                        });
                    }
                    Cancellation::ClientClose => registry.abort_all(),
                }
                python_loop.drain();
                let result = tokio::time::timeout(WATCHDOG, task).await.unwrap();
                assert!(result.is_err_and(|error| error.is_cancelled()));
                assert!(
                    !completion.finish(),
                    "request completion was already claimed by cancellation"
                );
                release
                    .send(())
                    .expect_err("aborted future must drop its checkpoint receiver");
                Python::attach(|py| {
                    assert!(python_loop
                        .future
                        .bind(py)
                        .call_method0("cancelled")
                        .unwrap()
                        .extract::<bool>()
                        .unwrap());
                });
                registry.abort_all();
                python_loop.drain();
                tokio::task::yield_now().await;
                assert_eq!(decoders.active(), 0);
                assert_eq!(decoders.available_permits(), 1);
                let stopped = metrics.snapshot();
                assert_eq!(stopped.total_requests, 1);
                assert_eq!(stopped.failed_requests, 1);
                assert_eq!(stopped.active_requests, 0);
                assert_eq!(stopped.pending_requests, 0);
                assert_eq!(stopped.buffered_response_bytes, 0);
                assert_eq!(
                    control.visits(),
                    visits,
                    "decode continued after task quiescence"
                );
                let recovery = tokio::time::timeout(
                    WATCHDOG,
                    acquire.acquire("http://collected.example", 10.0, 0),
                )
                .await
                .unwrap()
                .unwrap();
                assert_eq!(metrics.snapshot().active_requests, 1);
                drop(recovery);
                assert_eq!(metrics.snapshot().active_requests, 0);
            });
        }
    }
}
