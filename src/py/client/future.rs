use bytes::Bytes;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::{PyAny, PyBytes};
use pyo3::IntoPyObjectExt;

pub struct PythonFutureSetters {
    set_result_if_pending: Py<PyAny>,
    set_exception_if_pending: Py<PyAny>,
}

impl PythonFutureSetters {
    pub fn new(py: Python<'_>) -> PyResult<Self> {
        let module = py.import("foghttp._client.asyncio_futures")?;
        Ok(Self {
            set_result_if_pending: module.getattr("set_result_if_pending")?.unbind(),
            set_exception_if_pending: module.getattr("set_exception_if_pending")?.unbind(),
        })
    }

    #[cfg(test)]
    pub(super) fn unused_for_test(py: Python<'_>) -> Self {
        Self {
            set_result_if_pending: py.None(),
            set_exception_if_pending: py.None(),
        }
    }

    pub fn clone_ref(&self, py: Python<'_>) -> Self {
        Self {
            set_result_if_pending: self.set_result_if_pending.clone_ref(py),
            set_exception_if_pending: self.set_exception_if_pending.clone_ref(py),
        }
    }
}

pub fn cancel_python_future(loop_: &Py<PyAny>, future: &Py<PyAny>) {
    Python::attach(|py| {
        if let Err(err) = schedule_cancel(loop_.bind(py), future.bind(py)) {
            err.write_unraisable(py, Some(future.bind(py)));
        }
    });
}

pub fn complete_python_future<T: for<'py> IntoPyObject<'py>>(
    loop_: &Py<PyAny>,
    future: &Py<PyAny>,
    setters: &PythonFutureSetters,
    result: PyResult<T>,
) {
    Python::attach(|py| {
        let result = result.and_then(|response| response.into_bound_py_any(py));
        complete(loop_.bind(py), future.bind(py), setters, result);
    });
}

pub fn complete_python_bytes_future(
    loop_: &Py<PyAny>,
    future: &Py<PyAny>,
    setters: &PythonFutureSetters,
    result: PyResult<Option<Bytes>>,
) {
    Python::attach(|py| {
        let result = result.map(|chunk| match chunk {
            Some(bytes) => PyBytes::new(py, &bytes).into_any(),
            None => py.None().into_bound(py),
        });
        complete(loop_.bind(py), future.bind(py), setters, result);
    });
}

fn complete(
    loop_: &Bound<'_, PyAny>,
    future: &Bound<'_, PyAny>,
    setters: &PythonFutureSetters,
    result: PyResult<Bound<'_, PyAny>>,
) {
    let py = loop_.py();
    let (setter, value) = match result {
        Ok(value) => (&setters.set_result_if_pending, value),
        Err(error) => (
            &setters.set_exception_if_pending,
            error.into_value(py).into_bound(py).into_any(),
        ),
    };
    if let Err(error) = schedule_setter(loop_, future, setter.bind(py), value) {
        error.write_unraisable(py, Some(future));
    }
}

fn schedule_setter(
    loop_: &Bound<'_, PyAny>,
    future: &Bound<'_, PyAny>,
    setter: &Bound<'_, PyAny>,
    value: Bound<'_, PyAny>,
) -> PyResult<()> {
    let delivery = loop_.call_method1("call_soon_threadsafe", (setter, future, value));
    check_delivery(loop_, future, delivery)
}

fn schedule_cancel(loop_: &Bound<'_, PyAny>, future: &Bound<'_, PyAny>) -> PyResult<()> {
    let cancel = future.getattr("cancel")?;
    let delivery = loop_.call_method1("call_soon_threadsafe", (cancel,));
    check_delivery(loop_, future, delivery)
}

fn check_delivery(
    loop_: &Bound<'_, PyAny>,
    future: &Bound<'_, PyAny>,
    delivery: PyResult<Bound<'_, PyAny>>,
) -> PyResult<()> {
    let Err(error) = delivery else { return Ok(()) };
    let py = loop_.py();
    // Cancellation can win between native completion and callback submission.
    // Inspect the future only after its owner loop has stopped permanently.
    if error.get_type(py).is(py.get_type::<PyRuntimeError>())
        && loop_
            .call_method0("is_closed")
            .and_then(|v| v.extract::<bool>())
            .unwrap_or(false)
        && future
            .call_method0("cancelled")
            .and_then(|v| v.extract::<bool>())
            .unwrap_or(false)
    {
        return Ok(());
    }
    Err(error)
}

#[cfg(test)]
mod tests;
