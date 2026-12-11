//! When the next sync is due.

use std::time::{Duration, SystemTime};

#[derive(Default)]
pub struct Schedule {
    pub paused: bool,
    pub running: bool,
    pub last: Option<SystemTime>, // when the last sync ended, however it ended
}

impl Schedule {
    pub fn next(&self, interval_minutes: u32, now: SystemTime) -> Option<SystemTime> {
        let after = |last| last + Duration::from_secs(u64::from(interval_minutes) * 60);
        (!self.paused).then(|| self.last.map_or(now, after))
    }

    /// False when one is already running.
    pub fn begin(&mut self) -> bool {
        !std::mem::replace(&mut self.running, true)
    }

    /// Ends a hold taken with `begin` that was not a sync.
    pub fn release(&mut self) {
        self.running = false;
    }

    pub fn finish(&mut self, now: SystemTime) {
        self.running = false;
        self.last = Some(now);
    }
}

#[cfg(test)]
mod tests {
    use std::time::{Duration, UNIX_EPOCH};

    use super::Schedule;

    #[test]
    fn next_sync_is_the_interval_after_the_last() {
        let mut schedule = Schedule::default();
        let now = UNIX_EPOCH + Duration::from_secs(1000);
        assert_eq!(schedule.next(15, now), Some(now), "the first is due at once");
        assert!(schedule.begin());
        schedule.finish(now);
        assert_eq!(schedule.next(15, now), Some(now + Duration::from_secs(900)));
    }

    #[test]
    fn paused_has_no_next_sync() {
        let schedule = Schedule { paused: true, ..Schedule::default() };
        assert_eq!(schedule.next(15, UNIX_EPOCH), None);
    }

    #[test]
    fn a_second_sync_is_refused_while_one_runs() {
        let mut schedule = Schedule::default();
        assert!(schedule.begin());
        assert!(!schedule.begin());
        schedule.finish(UNIX_EPOCH);
        assert!(schedule.begin());
    }

    #[test]
    fn giving_up_a_hold_does_not_count_as_a_sync() {
        let mut schedule = Schedule::default();
        assert!(schedule.begin());
        schedule.release();
        assert_eq!(schedule.next(15, UNIX_EPOCH), Some(UNIX_EPOCH), "still due");
        assert!(schedule.begin());
    }
}
