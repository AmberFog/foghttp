use super::build_shared_runtime;
use std::env;
use std::process::Command;

#[test]
fn shared_override_sizes_both_workers_and_decoder_slots() {
    const CHILD: &str = "FOGHTTP_TEST_SHARED_RUNTIME_CHILD";
    const VERIFIED: &str = "shared worker and decoder counts verified";

    if env::var_os(CHILD).is_some() {
        let resources = build_shared_runtime().unwrap();
        assert_eq!(resources.runtime.metrics().num_workers(), 17);
        assert_eq!(resources.buffered_decoders.available_permits(), 17);
        println!("{VERIFIED}");
        return;
    }

    // Keep the environment of concurrently running tests untouched.
    let output = Command::new(env::current_exe().unwrap())
        .arg("shared_override_sizes_both_workers_and_decoder_slots")
        .arg("--nocapture")
        .env(CHILD, "1")
        .env("FOGHTTP_SHARED_RUNTIME_WORKERS", "17")
        .output()
        .unwrap();
    // A filter matching zero tests also exits successfully.
    assert!(
        output.status.success() && String::from_utf8_lossy(&output.stdout).contains(VERIFIED),
        "{output:?}"
    );
}
