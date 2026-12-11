//! The title's clocks at the player's chosen game speed (the settings'
//! `game_speed` row): its performance counter and tick count, the clocks a
//! game timer reads its frame times from, run at that speed.
//!
//! The title gets these through its imports, so they are answered here
//! instead of by the host, each from one virtual clock anchored where the
//! real clock and the virtual one last agreed: changing the speed
//! re-anchors at the current instant, so the clock never jumps, and a
//! reading never goes backwards. At the default speed (x1) the virtual
//! clock is the real one. The layer's own timing is untouched: it calls
//! the host APIs directly, not through the title's import table.
//!
//! `QueryPerformanceFrequency` is not hooked: the scaled counts still
//! divide by the host's frequency. Sleeps stay real; because the elapsed
//! time the title measures is scaled, a frame limiter that sleeps out the
//! rest of its interval sleeps less, and its next step is that much
//! larger.
#![allow(non_snake_case)]

use std::sync::Mutex;

use windows_sys::Win32::System::Performance::{
    QueryPerformanceCounter as host_counter, QueryPerformanceFrequency as host_frequency,
};
use windows_sys::Win32::System::SystemInformation::GetTickCount64 as host_tick_count64;

use crate::{HleModule, hle_export};

/// One clock's virtual reading as a function of the real one: anchored
/// where they last agreed, running at `speed` times real time since.
#[derive(Clone, Copy)]
struct VirtualClock {
    /// How fast virtual time runs against real time (1 is normal speed).
    speed: i128,
    /// The real reading at the anchor, and the virtual one there.
    anchor_real: i128,
    anchor_virtual: i128,
    /// The last reading given out, that no later one goes behind.
    last: i128,
    /// Whether an anchor has been taken.
    anchored: bool,
}

impl VirtualClock {
    const fn new() -> VirtualClock {
        VirtualClock {
            speed: 1,
            anchor_real: 0,
            anchor_virtual: 0,
            last: 0,
            anchored: false,
        }
    }

    /// The virtual reading for the real one `real`.
    fn scaled(&mut self, real: i128) -> i128 {
        if !self.anchored {
            self.anchored = true;
            self.anchor_real = real;
            self.anchor_virtual = real;
            self.last = real;
        }
        let virt = self.anchor_virtual + (real - self.anchor_real) * self.speed;
        let virt = virt.max(self.last);
        self.last = virt;
        virt
    }

    /// Runs at `speed` from the real reading `real` on: re-anchored at
    /// what `scaled(real)` gives, so the reading does not jump.
    fn set_speed(&mut self, speed: i128, real: i128) {
        let now = self.scaled(real);
        self.speed = speed.max(1);
        self.anchor_real = real;
        self.anchor_virtual = now;
    }
}

/// The two clocks scaled: the performance counter's counts and the tick
/// count's milliseconds, each anchored on its own first reading, and
/// re-anchored together on every speed change.
#[derive(Clone, Copy)]
struct Clocks {
    counter: VirtualClock,
    tick: VirtualClock,
}

static CLOCKS: Mutex<Clocks> = Mutex::new(Clocks {
    counter: VirtualClock::new(),
    tick: VirtualClock::new(),
});

fn clocks() -> std::sync::MutexGuard<'static, Clocks> {
    CLOCKS.lock().unwrap_or_else(|e| e.into_inner())
}

/// The real performance counter, as the host reads it.
fn host_counter_now() -> i64 {
    let mut count = 0i64;
    // SAFETY: a count of the right kind, ours to fill.
    unsafe { host_counter(&mut count) };
    count
}

/// The real tick count in milliseconds, as the host reads it.
fn host_tick_now() -> u64 {
    // SAFETY: no arguments, nothing to fill.
    unsafe { host_tick_count64() }
}

/// The speed the title's clocks run at now (1 is normal speed).
pub fn speed() -> u32 {
    clocks().counter.speed as u32
}

/// A line for the menu, where it can say: the speed now.
pub fn status() -> String {
    format!("game speed x{}", speed())
}

/// Runs the title's clocks at `to` times real time (1 is normal speed),
/// from now on, without a jump in what they read.
pub fn set_speed(to: u32) {
    let to = i128::from(to.clamp(1, 10));
    if to == i128::from(speed()) {
        return;
    }
    let (counter, tick) = (host_counter_now(), host_tick_now());
    let mut clocks = clocks();
    clocks.counter.set_speed(to, i128::from(counter));
    clocks.tick.set_speed(to, i128::from(tick));
    println!("settings       menu: game speed -> x{to}");
}

/// `QueryPerformanceCounter(counter)`: the counter at the game speed.
pub extern "system" fn QueryPerformanceCounter(counter: *mut i64) -> i32 {
    if counter.is_null() {
        return 0;
    }
    let real = host_counter_now();
    let virt = clocks().counter.scaled(i128::from(real));
    // SAFETY: the title passes a count of the right kind.
    unsafe { *counter = virt as i64 };
    1
}

/// `GetTickCount64()`: the tick count in milliseconds at the game speed.
pub extern "system" fn GetTickCount64() -> u64 {
    let real = host_tick_now();
    clocks().tick.scaled(i128::from(real)) as u64
}

/// `GetTickCount()`: the tick count in milliseconds (wrapping at 2^32),
/// at the game speed, from the same clock as [`GetTickCount64`].
pub extern "system" fn GetTickCount() -> u32 {
    GetTickCount64() as u32
}

/// The invalid-parameter status `NtQueryPerformanceCounter` returns for a
/// null counter.
const STATUS_INVALID_PARAMETER: i32 = -1073741811;

/// `NtQueryPerformanceCounter(counter, frequency)`: the counter at the
/// game speed, and the host's frequency in counts a second, as the real
/// call leaves it.
pub extern "system" fn NtQueryPerformanceCounter(counter: *mut i64, frequency: *mut i64) -> i32 {
    if counter.is_null() {
        return STATUS_INVALID_PARAMETER;
    }
    let real = host_counter_now();
    let virt = clocks().counter.scaled(i128::from(real));
    // SAFETY: the title passes counts of the right kind.
    unsafe { *counter = virt as i64 };
    if !frequency.is_null() {
        let mut freq = 0i64;
        // SAFETY: a count of the right kind, ours to fill.
        unsafe { host_frequency(&mut freq) };
        // SAFETY: as above.
        unsafe { *frequency = freq };
    }
    0
}

pub(crate) fn module() -> HleModule {
    HleModule {
        name: "clock",
        dlls: &[
            "kernel32.dll",
            "kernelbase.dll",
            "api-ms-win-core-profile-*",
            "api-ms-win-core-synch-*",
            "api-ms-win-core-time-*",
            "ntdll.dll",
        ],
        exports: vec![
            hle_export!(QueryPerformanceCounter),
            hle_export!(GetTickCount64),
            hle_export!(GetTickCount),
            hle_export!(NtQueryPerformanceCounter),
        ],
    }
}

#[cfg(test)]
mod tests {
    use super::VirtualClock;

    #[test]
    fn normal_speed_reads_the_real_clock() {
        let mut clock = VirtualClock::new();
        assert_eq!(clock.scaled(123_456), 123_456);
        assert_eq!(clock.scaled(223_456), 223_456);
    }

    #[test]
    fn twice_the_speed_runs_twice_as_far_from_the_same_start() {
        let mut clock = VirtualClock::new();
        assert_eq!(clock.scaled(1_000_000), 1_000_000);
        clock.set_speed(2, 1_000_000);
        assert_eq!(clock.scaled(1_000_500), 1_001_000);
        assert_eq!(clock.scaled(2_000_000), 3_000_000);
    }

    #[test]
    fn changing_speed_mid_run_does_not_jump() {
        let mut clock = VirtualClock::new();
        clock.scaled(1_000);
        clock.set_speed(3, 2_000);
        // The reading at the change is what it was: 2_000 at x1, then x3 on.
        assert_eq!(clock.scaled(2_000), 2_000);
        assert_eq!(clock.scaled(3_000), 5_000);
        clock.set_speed(1, 3_000);
        assert_eq!(clock.scaled(3_000), 5_000);
        assert_eq!(clock.scaled(4_000), 6_000);
        clock.set_speed(10, 4_000);
        assert_eq!(clock.scaled(4_100), 7_000);
    }

    #[test]
    fn a_reading_never_goes_backwards() {
        let mut clock = VirtualClock::new();
        clock.scaled(5_000);
        clock.set_speed(10, 6_000);
        assert_eq!(clock.scaled(7_000), 16_000);
        // The real clock steps back (a wall-clock correction): the
        // virtual one holds its last reading rather than follow.
        assert_eq!(clock.scaled(1_000), 16_000);
        assert_eq!(clock.scaled(2_000), 16_000);
    }

    #[test]
    fn every_offered_speed_is_within_the_clamp() {
        for speed in [1, 2, 3, 4, 5, 10] {
            let mut clock = VirtualClock::new();
            clock.set_speed(speed, 100);
            assert_eq!(clock.scaled(200), 100 + 100 * speed, "x{speed}");
        }
        // A speed below normal runs at normal speed, never backwards.
        let mut clock = VirtualClock::new();
        clock.set_speed(0, 100);
        assert_eq!(clock.scaled(200), 200);
    }
}
