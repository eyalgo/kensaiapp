use thiserror::Error;

/// __PROJECT__'s single named base error. One variant per distinct failure condition.
#[derive(Debug, Error)]
pub enum Error {
    // One variant per condition this crate raises, e.g.:
    // #[error("...")]
    // SomeCondition,
}

#[cfg(test)]
mod tests;
