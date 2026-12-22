use super::context::RawResponseContext;
use super::errors::response_body_error;
use crate::core::metrics::Metrics;
use crate::core::response::{
    BufferedBodyDecoder, BufferedDecodeStatus, CollectedBody, ResponseBody,
    ResponseBodyDecodingPlan,
};
use crate::messages::REQUEST_TOTAL_TIMEOUT;
use crate::py::client::timeout_diagnostics::{
    remaining_duration, timeout_error, TimeoutContext, TimeoutPhase,
};
use pyo3::prelude::*;
use std::future::poll_fn;
use std::task::Poll;

// Periodically let Tokio defer the wake so ready decoders do not keep
// the local queue busy indefinitely at the expense of sockets and timers.
const GZIP_YIELD_INTERVAL: u8 = 4;

#[derive(Clone, Copy)]
pub(in crate::py::client) enum DecodeSchedule {
    Standard,
    HybridGzip,
}

impl DecodeSchedule {
    pub(in crate::py::client) fn for_async(workers: usize) -> Self {
        if workers > 1 {
            Self::HybridGzip
        } else {
            Self::Standard
        }
    }

    pub(super) fn for_response(self, metrics: &Metrics) -> Self {
        // The current hop still holds its permit. Use the client count only
        // as a scheduling hint: other requests can start or finish at any time.
        match self {
            Self::HybridGzip if metrics.active_requests() == 1 => Self::HybridGzip,
            _ => Self::Standard,
        }
    }

    fn yield_interval(self, plan: &ResponseBodyDecodingPlan) -> u8 {
        match self {
            Self::HybridGzip if plan.is_single_gzip() => GZIP_YIELD_INTERVAL,
            _ => 1,
        }
    }
}

// Keep a cancellation point between codec calls without deferring every
// wake to the runtime's next I/O driver turn.
async fn reschedule() {
    let mut yielded = false;
    poll_fn(|cx| {
        if yielded {
            return Poll::Ready(());
        }
        yielded = true;
        cx.waker().wake_by_ref();
        Poll::Pending
    })
    .await;
}

pub(super) async fn decode_response_body(
    collected: CollectedBody,
    plan: ResponseBodyDecodingPlan,
    context: &RawResponseContext<'_>,
) -> PyResult<ResponseBody> {
    let decoding = plan.is_decoding();
    // Admit before constructing codecs; on cancellation drop decoder memory
    // before releasing the slot to another response on this runtime.
    let _permit = if decoding {
        ensure_decode_deadline(context)?;
        let total = decode_timeout_context(context);
        let remaining = remaining_duration("Timeouts.total", &total)?;
        Some(
            tokio::time::timeout(remaining, context.buffered_decoders.acquire())
                .await
                .map_err(|_| timeout_error(&total, REQUEST_TOTAL_TIMEOUT))?,
        )
    } else {
        None
    };
    let mut interval = context.decode_schedule.yield_interval(&plan);
    let mut decoder = BufferedBodyDecoder::new(collected, plan, context.max_response_body_size);
    if !decoding {
        return decoder
            .finish()
            .map_err(|error| response_body_error(&error));
    }

    let mut steps = 0;
    loop {
        ensure_decode_deadline(context)?;
        let step = decoder.step();
        #[cfg(test)]
        if let (Some(checkpoint), Ok(status)) = (context.decode_checkpoint, step.as_ref()) {
            checkpoint
                .after_step(decoder.test_progress(), *status)
                .await;
        }
        ensure_decode_deadline(context)?;
        let status = step.map_err(|error| response_body_error(&error))?;
        // Other clients can start decoding on this runtime after headers.
        // Once contention is observed, defer every wake for the rest of this body.
        if interval > 1 && context.buffered_decoders.active() > 1 {
            interval = 1;
        }
        steps += 1;
        if steps >= interval || status == BufferedDecodeStatus::Finished {
            steps = 0;
            tokio::task::yield_now().await;
        } else {
            reschedule().await;
        }
        ensure_decode_deadline(context)?;
        if status == BufferedDecodeStatus::Finished {
            let body = decoder
                .finish()
                .map_err(|error| response_body_error(&error))?;
            ensure_decode_deadline(context)?;
            return Ok(body);
        }
    }
}

pub(super) fn ensure_decode_deadline(context: &RawResponseContext<'_>) -> PyResult<()> {
    let total = decode_timeout_context(context);
    if remaining_duration("Timeouts.total", &total)?.is_zero() {
        return Err(timeout_error(&total, REQUEST_TOTAL_TIMEOUT));
    }
    Ok(())
}

fn decode_timeout_context<'a>(context: &RawResponseContext<'a>) -> TimeoutContext<'a> {
    TimeoutContext::new(
        TimeoutPhase::ResponseBody,
        context.started,
        context.total_timeout,
        context.origin,
        context.redirect_hop,
    )
}

#[cfg(test)]
pub(super) mod test_control;

#[cfg(test)]
mod tests;
