use super::constants::{
    DEFAULT_RUNTIME_WORKER_CAP, MAX_RUNTIME_WORKERS, RUNTIME_WORKERS_ENV, RUNTIME_WORKERS_OPTION,
    SHARED_RUNTIME_WORKERS_ENV, SHARED_RUNTIME_WORKER_FALLBACK,
};
use crate::errors::FogHttpError;
use pyo3::prelude::*;
use std::env;
use std::ffi::OsStr;

pub(super) fn shared_runtime_workers() -> PyResult<usize> {
    if let Some(value) = env::var_os(SHARED_RUNTIME_WORKERS_ENV) {
        return parse_shared_runtime_workers(&value).map_err(FogHttpError::new_err);
    }

    let parallelism = std::thread::available_parallelism().ok().map(usize::from);
    Ok(shared_runtime_workers_from_parallelism(parallelism))
}

pub(super) fn shared_runtime_workers_from_parallelism(parallelism: Option<usize>) -> usize {
    parallelism
        .unwrap_or(SHARED_RUNTIME_WORKER_FALLBACK)
        .clamp(1, DEFAULT_RUNTIME_WORKER_CAP)
}

pub(super) fn parse_shared_runtime_workers(value: &OsStr) -> Result<usize, String> {
    let digits = value
        .to_str()
        .filter(|text| text.bytes().all(|byte| byte.is_ascii_digit()))
        .ok_or_else(|| runtime_workers_error(SHARED_RUNTIME_WORKERS_ENV))?;
    parse_runtime_workers(SHARED_RUNTIME_WORKERS_ENV, digits)
}

pub(super) fn runtime_workers(
    max_active_requests: usize,
    explicit_workers: Option<usize>,
) -> PyResult<usize> {
    if let Some(workers) = explicit_workers {
        return validate_runtime_workers(RUNTIME_WORKERS_OPTION, workers)
            .map_err(FogHttpError::new_err);
    }

    match env::var(RUNTIME_WORKERS_ENV) {
        Ok(value) => resolve_runtime_workers(max_active_requests, None, Some(value.as_str()))
            .map_err(FogHttpError::new_err),
        Err(env::VarError::NotPresent) => {
            resolve_runtime_workers(max_active_requests, None, None).map_err(FogHttpError::new_err)
        }
        Err(err) => Err(FogHttpError::new_err(err.to_string())),
    }
}

pub(super) fn resolve_runtime_workers(
    max_active_requests: usize,
    explicit_workers: Option<usize>,
    env_workers: Option<&str>,
) -> Result<usize, String> {
    if let Some(workers) = explicit_workers {
        return validate_runtime_workers(RUNTIME_WORKERS_OPTION, workers);
    }
    if let Some(value) = env_workers {
        return parse_runtime_workers(RUNTIME_WORKERS_ENV, value);
    }

    Ok(max_active_requests.clamp(1, DEFAULT_RUNTIME_WORKER_CAP))
}

fn parse_runtime_workers(source: &str, value: &str) -> Result<usize, String> {
    let workers = value
        .parse::<usize>()
        .map_err(|_| runtime_workers_error(source))?;
    validate_runtime_workers(source, workers)
}

fn validate_runtime_workers(source: &str, workers: usize) -> Result<usize, String> {
    if (1..=MAX_RUNTIME_WORKERS).contains(&workers) {
        return Ok(workers);
    }

    Err(runtime_workers_error(source))
}

fn runtime_workers_error(source: &str) -> String {
    format!("{source} must be an integer between 1 and {MAX_RUNTIME_WORKERS}")
}
