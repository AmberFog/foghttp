use std::sync::atomic::{AtomicUsize, Ordering};
use tokio::sync::{Semaphore, SemaphorePermit};

pub struct BufferedDecoders {
    slots: Semaphore,
    active: AtomicUsize,
}

impl BufferedDecoders {
    pub fn new(workers: usize) -> Self {
        Self {
            slots: Semaphore::new(workers),
            active: AtomicUsize::new(0),
        }
    }

    pub async fn acquire(&self) -> DecoderPermit<'_> {
        let slot = self
            .slots
            .acquire()
            .await
            .expect("runtime decoder admission is never closed");
        self.active.fetch_add(1, Ordering::Relaxed);
        DecoderPermit {
            active: &self.active,
            _slot: slot,
        }
    }

    // A stale count can only change wake timing. The semaphore alone bounds
    // codec state, and the counter publishes no data between tasks.
    pub fn active(&self) -> usize {
        self.active.load(Ordering::Relaxed)
    }

    #[cfg(test)]
    pub fn available_permits(&self) -> usize {
        self.slots.available_permits()
    }
}

pub struct DecoderPermit<'a> {
    active: &'a AtomicUsize,
    _slot: SemaphorePermit<'a>,
}

impl Drop for DecoderPermit<'_> {
    fn drop(&mut self) {
        // Retire this decoder before the slot can admit its successor.
        self.active.fetch_sub(1, Ordering::Relaxed);
    }
}
