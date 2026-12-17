use super::*;
use pyo3::exceptions::PyValueError;

#[test]
fn late_delivery_to_a_cancelled_future_survives_loop_shutdown() {
    Python::initialize();
    Python::attach(|py| {
        let asyncio = py.import("asyncio").unwrap();
        let loop_ = asyncio.call_method0("new_event_loop").unwrap();
        let cancelled = loop_.call_method0("create_future").unwrap();
        let pending = loop_.call_method0("create_future").unwrap();
        let future_type = asyncio.getattr("Future").unwrap();
        let result = future_type.getattr("set_result").unwrap();
        let exception = future_type.getattr("set_exception").unwrap();
        cancelled.call_method0("cancel").unwrap();
        loop_.call_method0("close").unwrap();

        schedule_setter(&loop_, &cancelled, &result, py.None().into_bound(py)).unwrap();
        let failure = PyValueError::new_err("request failed")
            .into_value(py)
            .into_bound(py);
        schedule_setter(&loop_, &cancelled, &exception, failure.into_any()).unwrap();
        schedule_cancel(&loop_, &cancelled).unwrap();

        let error =
            schedule_setter(&loop_, &pending, &result, py.None().into_bound(py)).unwrap_err();
        assert!(error.is_instance_of::<PyRuntimeError>(py));
        assert!(schedule_cancel(&loop_, &pending).is_err());
    });
}

#[test]
fn delivery_preserves_unrelated_errors_even_after_cancellation() {
    Python::initialize();
    Python::attach(|py| {
        let loop_ = py
            .import("asyncio")
            .unwrap()
            .call_method0("new_event_loop")
            .unwrap();
        let future = loop_.call_method0("create_future").unwrap();
        future.call_method0("cancel").unwrap();
        let failure = PyRuntimeError::new_err("scheduler failed");
        let open = check_delivery(&loop_, &future, Err(failure.clone_ref(py)));
        loop_.call_method0("close").unwrap();
        assert!(open.unwrap_err().value(py).is(failure.value(py)));

        let failure = PyValueError::new_err("bad callback");
        let closed = check_delivery(&loop_, &future, Err(failure.clone_ref(py)));
        assert!(closed.unwrap_err().value(py).is(failure.value(py)));
    });
}
