//! Dependency-free native validation and overlap reconciliation worker.
//! The application sends UTF-8, tab-delimited records over stdin, never shell
//! arguments containing private data. String keys are escaped JSON strings.
use std::collections::{BTreeMap, HashMap};
use std::io::{self, BufRead};
use std::process::ExitCode;

type Result<T> = std::result::Result<T, String>;
type Totals = [i64; 2];

fn integer(s: &str) -> Result<i64> {
    s.parse::<i64>().map_err(|_| "Invalid signed 64-bit integer".to_owned())
}
fn add(a: i64, b: i64) -> Result<i64> {
    a.checked_add(b).ok_or_else(|| "Integer total overflow".into())
}
fn sub(a: i64, b: i64) -> Result<i64> {
    a.checked_sub(b).ok_or_else(|| "Integer difference overflow".into())
}
fn accum<K: Ord>(map: &mut BTreeMap<K, Totals>, key: K, dir: usize, amount: i64) -> Result<()> {
    let cell = map.entry(key).or_default();
    cell[dir] = add(cell[dir], amount)?;
    Ok(())
}

fn finance<I: IntoIterator<Item = Result<String>>>(lines: I) -> Result<String> {
    let mut tx_hours = BTreeMap::<i64, Totals>::new();
    let mut tx_categories = BTreeMap::<String, Totals>::new();
    let mut balances = BTreeMap::<i64, (i64, Totals)>::new();
    let mut categories = BTreeMap::<String, Totals>::new();
    for line in lines {
        let line = line?;
        let fields: Vec<&str> = line.split('\t').collect();
        match fields.as_slice() {
            ["T", h, direction, amount, category] => {
                let hour = integer(h)?;
                let amount = integer(amount)?;
                let dir = match *direction { "in" => 0, "out" => 1, _ => return Err("Unsupported transaction direction".into()) };
                if amount < 0 || hour < 0 { return Err("Unsupported transaction direction/amount".into()); }
                accum(&mut tx_hours, hour, dir, amount)?;
                accum(&mut tx_categories, (*category).to_owned(), dir, amount)?;
            }
            ["B", h, balance, inc, out] => {
                let hour = integer(h)?;
                let value = (integer(balance)?, [integer(inc)?, integer(out)?]);
                if balances.insert(hour, value).is_some() { return Err("Duplicate balance observation".into()); }
            }
            ["C", category, inc, out] => {
                if categories.insert((*category).to_owned(), [integer(inc)?, integer(out)?]).is_some() {
                    return Err("Duplicate category observation".into());
                }
            }
            _ => return Err("Invalid finance protocol record".into()),
        }
    }
    for h in tx_hours.keys() {
        if !balances.contains_key(h) { return Err("Missing balance hour".into()); }
    }
    let mut previous = None;
    for (&hour, &(balance, flows)) in &balances {
        if tx_hours.get(&hour).copied().unwrap_or_default() != flows {
            return Err(format!("Transaction/hour totals disagree at {hour}"));
        }
        if let Some(old) = previous {
            if sub(balance, old)? != sub(flows[0], flows[1])? {
                return Err("Closing balance does not reconcile".into());
            }
        }
        previous = Some(balance);
    }
    if tx_categories != categories { return Err("Category totals do not reconcile".into()); }
    Ok("OK".into())
}

#[derive(Default)]
struct Multiplicity { hour: i64, existing: u64, incoming: u64 }
fn overlap<I: IntoIterator<Item = Result<String>>>(older_end: i64, lines: I) -> Result<String> {
    // Full canonical row, not only its hash: equal repeated records must survive.
    let mut counts: HashMap<String, Multiplicity> = HashMap::new();
    for line in lines {
        let line = line?;
        let mut parts = line.splitn(3, '\t');
        let side = parts.next().ok_or("Missing side")?;
        let hour = integer(parts.next().ok_or("Missing hour")?)?;
        let row = parts.next().ok_or("Missing row")?;
        if hour < 0 || hour > older_end { return Err("Overlap hour outside comparison boundary".into()); }
        let key = format!("{hour}\t{row}");
        let value = counts.entry(key).or_insert_with(|| Multiplicity { hour, ..Default::default() });
        let counter = match side { "A" => &mut value.existing, "B" => &mut value.incoming, _ => return Err("Invalid overlap side".into()) };
        *counter = counter.checked_add(1).ok_or("Multiplicity overflow")?;
    }
    let mut existing = 0_u64;
    let mut incoming = 0_u64;
    let mut historic = 0_u64;
    for n in counts.values() {
        let a = n.existing.saturating_sub(n.incoming);
        let b = n.incoming.saturating_sub(n.existing);
        existing = existing.checked_add(a).ok_or("Multiplicity overflow")?;
        incoming = incoming.checked_add(b).ok_or("Multiplicity overflow")?;
        if n.hour < older_end {
            historic = historic.checked_add(a).and_then(|x| x.checked_add(b)).ok_or("Multiplicity overflow")?;
        }
    }
    Ok(format!("{historic}\t{existing}\t{incoming}"))
}

fn run() -> Result<String> {
    let args: Vec<String> = std::env::args().collect();
    let stdin = io::stdin();
    let lines = stdin.lock().lines().map(|r| r.map_err(|e| e.to_string()));
    match args.as_slice() {
        [_, command] if command == "finance" => finance(lines),
        [_, command, end] if command == "overlap" => overlap(integer(end)?, lines),
        [_, command] if command == "--version" => Ok(format!("seed-core {}", env!("CARGO_PKG_VERSION"))),
        _ => Err("Usage: seed-core finance | overlap END_HOUR | --version".into()),
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(s) => { println!("{s}"); ExitCode::SUCCESS }
        Err(s) => { eprintln!("{s}"); ExitCode::FAILURE }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn lines(s: &str) -> impl Iterator<Item = Result<String>> + '_ {
        s.lines().map(|v| Ok(v.to_owned()))
    }
    #[test]
    fn identical_occurrences_are_not_deduplicated() {
        let data = "A\t10\t[10,5]\nA\t10\t[10,5]\nB\t10\t[10,5]\nB\t10\t[10,5]";
        assert_eq!(overlap(10, lines(data)).unwrap(), "0\t0\t0");
    }
    #[test]
    fn terminal_addition_and_historic_revision() {
        let data = "A\t9\t[9,1]\nB\t9\t[9,2]\nA\t10\t[10,1]\nB\t10\t[10,1]\nB\t10\t[10,2]";
        assert_eq!(overlap(10, lines(data)).unwrap(), "2\t1\t2");
    }
    #[test]
    fn validates_duplicate_finance_and_balance() {
        let data = "T\t100\tin\t5\t\"Sale\"\nT\t100\tin\t5\t\"Sale\"\nT\t101\tout\t4\t\"Wage\"\nB\t100\t110\t10\t0\nB\t101\t106\t0\t4\nC\t\"Sale\"\t10\t0\nC\t\"Wage\"\t0\t4";
        assert_eq!(finance(lines(data)).unwrap(), "OK");
    }
    #[test]
    fn rejects_bad_finance() {
        let data = "T\t100\tin\t5\t\"Sale\"\nB\t100\t110\t6\t0\nC\t\"Sale\"\t5\t0";
        assert!(finance(lines(data)).is_err());
    }
    #[test]
    fn rejects_amount_overflow() {
        let data = "T\t100\tin\t9223372036854775807\t\"Sale\"\nT\t100\tin\t1\t\"Sale\"";
        assert!(finance(lines(data)).is_err());
    }
}
