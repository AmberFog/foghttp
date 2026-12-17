use super::*;
use DecodeSchedule::{HybridGzip, Standard};

#[pyclass(weakref)]
struct Loop;

fn new_loop(py: Python<'_>) -> Bound<'_, PyAny> {
    Bound::new(py, Loop).unwrap().into_any()
}

fn submit(loop_: &Bound<'_, PyAny>, request: &RequestCompletion) -> DecodeSchedule {
    for_submission(loop_, request, DecodeSchedule::for_async(2)).unwrap()
}

#[test]
fn overlap_protects_exactly_one_successor_after_the_burst() {
    Python::initialize();
    Python::attach(|py| {
        let loop_ = new_loop(py);
        let first = RequestCompletion::default();
        let second = RequestCompletion::default();
        assert!(matches!(submit(&loop_, &first), HybridGzip));
        assert!(matches!(submit(&loop_, &second), Standard));
        assert!(first.finish());
        assert!(second.finish());
        let next = RequestCompletion::default();
        assert!(matches!(submit(&loop_, &next), Standard));
        assert!(next.finish());
        assert!(matches!(
            submit(&loop_, &RequestCompletion::default()),
            HybridGzip
        ));
    });
}

#[test]
fn consecutive_overlaps_renew_protection_even_for_different_worker_counts() {
    Python::initialize();
    Python::attach(|py| {
        let loop_ = new_loop(py);
        let first = RequestCompletion::default();
        let second = RequestCompletion::default();
        let third = RequestCompletion::default();
        let single = DecodeSchedule::for_async(1);
        assert!(matches!(
            for_submission(&loop_, &first, single).unwrap(),
            Standard
        ));
        assert!(matches!(submit(&loop_, &second), Standard));
        assert!(first.finish());
        assert!(matches!(submit(&loop_, &third), Standard));
        assert!(second.finish());
        assert!(third.finish());
        assert!(matches!(
            submit(&loop_, &RequestCompletion::default()),
            Standard
        ));
    });
}

#[test]
fn finished_and_abandoned_requests_do_not_start_a_burst() {
    Python::initialize();
    Python::attach(|py| {
        let loop_ = new_loop(py);
        let first = RequestCompletion::default();
        submit(&loop_, &first);
        assert!(first.finish());
        assert!(!first.finish());
        let abandoned = RequestCompletion::default();
        assert!(matches!(submit(&loop_, &abandoned), HybridGzip));
        drop(abandoned);
        assert!(matches!(
            submit(&loop_, &RequestCompletion::default()),
            HybridGzip
        ));
    });
}

#[test]
fn switching_loops_resets_history_and_does_not_keep_a_loop_alive() {
    Python::initialize();
    Python::attach(|py| {
        let first = new_loop(py);
        let second = new_loop(py);
        let pending = RequestCompletion::default();
        submit(&first, &pending);
        assert!(matches!(submit(&first, &pending), Standard));
        assert!(matches!(submit(&second, &pending), HybridGzip));
        let weak = PyWeakrefReference::new(&second).unwrap();
        drop(second);
        assert!(weak.upgrade().is_none());
        assert!(matches!(submit(&first, &pending), HybridGzip));
    });
}

#[test]
fn unsupported_loop_falls_back_and_clears_the_previous_hint() {
    Python::initialize();
    Python::attach(|py| {
        let loop_ = new_loop(py);
        let pending = RequestCompletion::default();
        submit(&loop_, &pending);
        assert!(matches!(submit(py.None().bind(py), &pending), Standard));
        assert!(matches!(submit(&loop_, &pending), HybridGzip));
    });
}

#[test]
fn child_process_ignores_inherited_history() {
    Python::initialize();
    Python::attach(|py| {
        let loop_ = new_loop(py);
        let pending = RequestCompletion::default();
        let last = Cell::new(None);
        let send = |pid| record(&last, pid, &loop_, &pending, HybridGzip).unwrap();
        assert!(matches!(send(41), HybridGzip));
        assert!(matches!(send(41), Standard));
        assert!(matches!(send(42), HybridGzip));
    });
}

#[test]
fn submission_history_is_local_to_the_calling_thread() {
    Python::initialize();
    let pending = RequestCompletion::default();
    let (main_loop, other_loop) = Python::attach(|py| {
        let loop_ = new_loop(py);
        submit(&loop_, &pending);
        (loop_.clone().unbind(), loop_.unbind())
    });
    std::thread::spawn(move || {
        Python::attach(|py| {
            assert!(matches!(
                submit(other_loop.bind(py), &RequestCompletion::default()),
                HybridGzip
            ));
        });
    })
    .join()
    .unwrap();
    Python::attach(|py| {
        assert!(matches!(submit(main_loop.bind(py), &pending), Standard));
    });
}
