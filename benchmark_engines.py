"""Benchmark pandas, Polars and DuckDB on messy business tables (clean + duplicate match).

Run:  python benchmark_engines.py --rows 20000          (smoke test)
      python benchmark_engines.py --rows 1000000        (full run)

Each test runs in its own subprocess. Only files inside --out are written or deleted.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import json
import os
import platform
import random
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from importlib import metadata
from itertools import groupby
from pathlib import Path

import psutil

ENGINES = ["pandas", "polars", "duckdb"]
COLUMNS = ["id", "first_name", "last_name", "email", "phone", "company", "job_title",
           "country", "state", "city", "postal_code", "signup_date", "last_active",
           "revenue", "status", "lead_source", "website", "notes", "unsubscribed", "owner"]
MATCH_COLS = ["first_name", "last_name", "email", "phone", "postal_code"]
CHUNK = 50_000
MAX_BLOCK = 500
THRESHOLD = 88
CLEAN_TARGET_S, TARGET_MB = 600, 4000

COUNTRY_MAP = {
    "us": "US", "usa": "US", "united states": "US", "u.s.a.": "US",
    "de": "DE", "germany": "DE", "deutschland": "DE",
    "gb": "GB", "uk": "GB", "united kingdom": "GB", "great britain": "GB",
    "fr": "FR", "france": "FR", "in": "IN", "india": "IN",
    "br": "BR", "brazil": "BR", "brasil": "BR",
}
YES, NO = ["yes", "y", "1", "true"], ["no", "n", "0", "false"]

# Date and number shapes. The same patterns are used by all three engines.
ISO_RE = r"^\d{4}-\d{2}-\d{2}$"
COMPACT_RE = r"^\d{8}$"
TEXT_RE = r"^\d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{4}$"
SLASH_RE = r"^\d{1,2}/\d{1,2}/\d{4}$"
US_RE = r"^\$?(\d{1,3}(,\d{3})+|\d+)(\.\d{1,2})?$"         # $1,234.50
EU_RE = r"^(\d{1,3}(\.\d{3})+|\d+),\d{1,2}$"               # 1.234,50
KM_RE = r"^\$?\d+(\.\d{1,3})?[kKmM]$"                      # 5k, 2M

# ---------------------------------------------------------------- data generator

FIRST = ["John", "Mary", "Ahmed", "Priya", "Wei", "Carlos", "Anna", "David", "Fatima",
         "Lucas", "Emma", "Olivia", "Noah", "Liam", "Sofia", "Hans", "Pierre", "Rahim",
         "José", "Zoë", "François", "Jürgen", "Søren", "Łukasz",
         "Ελένη", "Νίκος", "Ольга", "Дмитрий", "伟", "さくら"]
LAST_FIXED = ["Smith", "Jones", "Brown", "García", "Müller", "Dubois", "Rossi", "Khan",
              "O'Neil", "Nguyễn", "Παπαδόπουλο", "Иванов", "Петрова", "王", "田中"]
SYL1 = ["Bar", "Kal", "Mor", "Sen", "Tal", "Vin", "Har", "Lun", "Pet", "Gro", "Ash", "Wil"]
SYL2 = ["der", "lin", "ton", "ma", "ro", "ven", "ka", "shi", "bel", "nar", "ett", "o"]
SYL3 = ["son", "man", "s", "ez", "ski", "berg", "er", "a", "ford", "ley", "i", ""]
COMPANY = ["Acme", "Globex", "Initech", "Umbrella", "Northwind", "Contoso", "Hooli", "Stark"]
SUFFIX = [" Ltd", " LIMITED", ", inc.", " GmbH", " LLC", ""]
JOBS = ["Manager", "sales rep", "CEO", "Engineer", "Buyer", "Director of Ops", "Analyst"]
COUNTRIES = ["US", "usa", "United States", "U.S.A.", "DE", "Germany", "Deutschland", "GB",
             "United Kingdom", "uk", "FR", "France", "IN", "India", "BR", "Brasil",
             "??", "N/A", "Narnia", "12345"]
STATES = ["CA", "NY", "TX", "Bavaria", "Kent", "MH", "SP", ""]
CITIES = ["Boston", "Berlin", "London", "Paris", "Mumbai", "São Paulo", "München", "Austin"]
STATUS = ["Active", "active", "ACTIVE", "Inactive", "in-active", "Lead", "lead ", "Churned"]
SOURCE = ["Web", "web site", "Referral", "referal", "Trade Show", "tradeshow", "Cold Call"]
DOMAINS = ["gmail.com", "yahoo.com", "outlook.com", "example.com", "company.co.uk"]
TYPOS = ["gmial.com", "yaho.com", "outlok.com"]
WORDS = ["call", "back", "quote", "sent", "follow-up", "\"urgent\"", "price,", "demo",
         "renewal", "😀", "📞", "asked", "for", "discount", "next", "week,", "ok"]
OWNERS = [f"{f} {l}" for f in ["Sam", "Alex", "Kim", "Lee", "Max"]
          for l in ["Reed", "Cole", "Shah", "Park", "Diaz", "Fox", "Hunt", "Lane", "Moss", "Ray"]]
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def mess(rng: random.Random, text: str) -> str:
    """Random case and extra spaces."""
    r = rng.random()
    if r < 0.1:
        text = text.upper()
    elif r < 0.2:
        text = text.lower()
    if rng.random() < 0.08:
        text = "  " + text + " "
    if rng.random() < 0.05:
        text = text.replace(" ", "   ")
    return text


def make_date(rng: random.Random) -> str:
    y, m, d = rng.randint(2018, 2026), rng.randint(1, 12), rng.randint(1, 28)
    return rng.choice([f"{y}-{m:02}-{d:02}", f"{d:02}/{m:02}/{y}", f"{m:02}/{d:02}/{y}",
                       f"{d} {MONTHS[m - 1]} {y}", f"{y}{m:02}{d:02}"])


def make_revenue(rng: random.Random) -> str:
    v = rng.randint(100, 5_000_000) / 100
    us = f"{v:,.2f}"
    eu = us.replace(",", "_").replace(".", ",").replace("_", ".")
    return rng.choice(["$" + us, eu, f"{rng.randint(1, 900)}k", f"{rng.randint(1, 9)}M",
                       f"approx {rng.randint(1, 9) * 100}", ""])


def make_email(rng: random.Random, first: str, last: str) -> str:
    def ascii_part(s: str) -> str:
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
        return re.sub(r"[^A-Za-z]", "", s) or "user"

    r = rng.random()
    if r < 0.03:
        return ""
    if r < 0.04:
        return "a@b,co"
    if r < 0.041:
        return "info@example.com"  # shared mailbox: creates one very large block
    domain = rng.choice(TYPOS) if rng.random() < 0.02 else rng.choice(DOMAINS)
    email = f"{ascii_part(first)}.{ascii_part(last)}{rng.randint(1, 9999)}@{domain}"
    return mess(rng, email)


def new_person(rng: random.Random) -> list[str]:
    first = rng.choice(FIRST)
    if rng.random() < 0.15:
        last = rng.choice(LAST_FIXED)
    else:
        last = rng.choice(SYL1) + rng.choice(SYL2) + rng.choice(SYL3)
    email = make_email(rng, first, last)
    a, b, c = rng.randint(200, 989), rng.randint(100, 999), rng.randint(0, 9999)
    phone = rng.choice([f"+44 20 {b:04} {c:04}", f"({a}) {b}-{c:04}", f"0044 {a} {b} {c:04}",
                        f"{a}.{b}.{c:04}", f"+1-{a}-{b}-{c:04} x{rng.randint(1, 999)}", ""])
    postal = f"{rng.randint(0, 99999):05}"
    if rng.random() < 0.1:
        postal = postal[:3] + " " + postal[3:]
    site = rng.choice(COMPANY).lower() + ".com"
    site = rng.choice(["", "https://", "www.", "https://www."]) + site + rng.choice(["", "/"])
    notes = ""
    target = rng.randint(20, 200)
    while len(notes) < target:
        notes += rng.choice(WORDS) + ("\n" if rng.random() < 0.03 else " ")
    return ["", "" if rng.random() < 0.03 else mess(rng, first),
            "" if rng.random() < 0.03 else mess(rng, last), email, phone,
            rng.choice(COMPANY) + rng.choice(SUFFIX), mess(rng, rng.choice(JOBS)),
            rng.choice(COUNTRIES), rng.choice(STATES), mess(rng, rng.choice(CITIES)), postal,
            make_date(rng), make_date(rng), make_revenue(rng), rng.choice(STATUS),
            rng.choice(SOURCE), site, notes[:200],
            rng.choice(["yes", "no", "Y", "N", "1", "0", "true", "false", ""]),
            rng.choice(OWNERS)]


def near_duplicate(rng: random.Random, old: list[str]) -> list[str]:
    """Same person with small changes."""
    row = list(old)
    for i in (1, 2, 3):
        if rng.random() < 0.3:
            row[i] = mess(rng, row[i])
    if rng.random() < 0.15 and len(row[2]) > 3:  # one-letter typo in the last name
        p = rng.randrange(1, len(row[2]) - 1)
        row[2] = row[2][:p] + row[2][p + 1:]
    if rng.random() < 0.3:
        row[3] = make_email(rng, row[1].strip(), row[2].strip())
    for i in (11, 12):
        if rng.random() < 0.3:
            row[i] = make_date(rng)
    return row


def generate(paths: dict[int, Path], rows: int, seed: int) -> None:
    """Write the main file plus 'first N rows' files for the match sizes, in chunks."""
    rng = random.Random(seed)
    pool: list[list[str]] = []  # bounded sample of earlier rows to duplicate from
    files = {n: open(p, "w", encoding="utf-8", newline="") for n, p in paths.items()}
    try:
        writers = {n: csv.writer(f, lineterminator="\n") for n, f in files.items()}
        for w in writers.values():
            w.writerow(COLUMNS)
        for start in range(0, rows, CHUNK):
            chunk = []
            for i in range(start, min(start + CHUNK, rows)):
                if pool and rng.random() < 0.15:
                    row = near_duplicate(rng, rng.choice(pool))
                else:
                    row = new_person(rng)
                    if len(pool) < 20_000:
                        pool.append(row)
                    else:
                        pool[rng.randrange(20_000)] = row
                row = list(row)
                row[0] = f"{i + 1:07}"
                chunk.append(row)
            for n, w in writers.items():
                if start < n:
                    w.writerows(chunk[: n - start])
            print(f"  generated {start + len(chunk):,} rows", flush=True)
    finally:
        for f in files.values():
            f.close()

# ---------------------------------------------------------------- pandas

def pandas_read(path: str, cols=None):
    import pandas as pd
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_filter=False,
                       usecols=cols, encoding="utf-8")


def pandas_trim(s):
    return s.str.replace(r" {2,}", " ", regex=True).str.strip(" ")


def pandas_email(s):
    s = s.str.lower()
    return s.where((s.str.count("@") == 1) & ~s.str.contains(",", regex=False), "")


def pandas_clean(path: str, out: str) -> dict:
    import pandas as pd
    df = pandas_read(path)
    rows_in = len(df)
    for c in df.columns:
        df[c] = pandas_trim(df[c])
    df["email"] = pandas_email(df["email"])
    mapped = df["country"].str.lower().map(COUNTRY_MAP)
    df["country"] = mapped.where(mapped.notna(), df["country"])
    for c in ("signup_date", "last_active"):
        s = df[c]
        slash = s.str.match(SLASH_RE)
        first = pd.to_numeric(s[slash].str.split("/").str[0])
        slash_fmt = "%d/%m/%Y" if (first > 12).any() else "%m/%d/%Y"
        result = s.copy()
        for mask, fmt in ((s.str.match(ISO_RE), "%Y-%m-%d"), (s.str.match(COMPACT_RE), "%Y%m%d"),
                          (s.str.match(TEXT_RE), "%d %b %Y"), (slash, slash_fmt)):
            parsed = pd.to_datetime(s[mask], format=fmt, errors="coerce").dropna()
            result.loc[parsed.index] = parsed.dt.strftime("%Y-%m-%d")
        df[c] = result
    s = df["revenue"]
    us = s.str.match(US_RE)
    eu = s.str.match(EU_RE) & ~us
    km = s.str.match(KM_RE)
    num = pd.Series(float("nan"), index=df.index)
    num[us] = s[us].str.replace(r"[$,]", "", regex=True).astype(float)
    num[eu] = s[eu].str.replace(".", "", regex=False).str.replace(",", ".", regex=False).astype(float)
    mult = s[km].str[-1].str.lower().map({"k": 1_000, "m": 1_000_000}).astype(float)
    num[km] = s[km].str[:-1].str.lstrip("$").astype(float) * mult
    ok = num.notna()
    df.loc[ok, "revenue"] = num[ok].map("{:.2f}".format)
    low = df["unsubscribed"].str.lower()
    df["unsubscribed"] = ""
    df.loc[low.isin(YES), "unsubscribed"] = "yes"
    df.loc[low.isin(NO), "unsubscribed"] = "no"
    dups = int(df.duplicated(["first_name", "last_name", "email"]).sum())
    df.to_csv(out, index=False, lineterminator="\n", encoding="utf-8")
    return {"rows_in": rows_in, "rows_out": len(df), "duplicates": dups}


def pandas_match(path: str) -> dict:
    df = pandas_read(path, MATCH_COLS)
    for c in MATCH_COLS:
        df[c] = pandas_trim(df[c])
    name = pandas_trim(df["first_name"] + " " + df["last_name"])
    digits = df["phone"].str.replace(r"[^0-9]", "", regex=True)
    keys = {
        "a": pandas_email(df["email"]),
        "b": digits.str[-9:].where(digits.str.len() >= 9, ""),
        "c": (df["last_name"].str[:3].str.lower() + "|" + df["postal_code"]).where(
            (df["last_name"] != "") & (df["postal_code"] != ""), ""),
    }
    skipped = 0
    for k, s in keys.items():
        s = s.where(s != "")
        counts = s.map(s.value_counts())
        skipped += int(s[counts > MAX_BLOCK].nunique())
        keys[k] = s.where((counts >= 2) & (counts <= MAX_BLOCK))
    ka = keys["a"].astype(object).where(keys["a"].notna(), None)
    kb = keys["b"].astype(object).where(keys["b"].notna(), None)
    pairs = 0
    for level in "abc":
        idx = keys[level].dropna().sort_values(kind="stable").index
        pairs += count_pairs(zip(keys[level].loc[idx], name.loc[idx], ka.loc[idx], kb.loc[idx]), level)
    return {"pairs": pairs, "skipped_big_blocks": skipped}

# ---------------------------------------------------------------- Polars

def pl_trim(expr):
    return expr.str.replace_all(r" {2,}", " ").str.strip_chars(" ")


def pl_email(e):
    import polars as pl
    ok = (e.str.count_matches("@", literal=True) == 1) & ~e.str.contains(",", literal=True)
    return pl.when(ok).then(e).otherwise(pl.lit(""))


def pl_scan(path: str):
    import polars as pl
    return pl.scan_csv(path, infer_schema=False).with_columns(pl.all().fill_null(""))


def polars_clean(path: str, out: str) -> dict:
    import polars as pl
    lf = pl_scan(path).with_columns(pl_trim(pl.all()))
    # First pass: decide DD/MM or MM/DD for each date column.
    dates = ["signup_date", "last_active"]
    flags = lf.select([
        (pl.col(c).str.contains(SLASH_RE)
         & (pl.col(c).str.extract(r"^(\d+)/").cast(pl.Int32, strict=False) > 12)).any().alias(c)
        for c in dates]).collect(engine="streaming").row(0, named=True)
    exprs = [pl_email(pl.col("email").str.to_lowercase()).alias("email"),
             pl.col("country").str.to_lowercase()
             .replace_strict(COUNTRY_MAP, default=pl.col("country"), return_dtype=pl.String)
             .alias("country")]
    for c in dates:
        col = pl.col(c)
        slash_fmt = "%d/%m/%Y" if flags[c] else "%m/%d/%Y"
        parsed = [pl.when(col.str.contains(rx)).then(col).str.to_date(fmt, strict=False)
                  for rx, fmt in ((ISO_RE, "%Y-%m-%d"), (COMPACT_RE, "%Y%m%d"),
                                  (TEXT_RE, "%d %b %Y"), (SLASH_RE, slash_fmt))]
        exprs.append(pl.coalesce(pl.coalesce(parsed).dt.strftime("%Y-%m-%d"), col).alias(c))
    r = pl.col("revenue")
    number = (
        pl.when(r.str.contains(US_RE))
        .then(r.str.replace_all(r"[$,]", "").cast(pl.Float64, strict=False))
        .when(r.str.contains(EU_RE))
        .then(r.str.replace_all(".", "", literal=True).str.replace(",", ".", literal=True)
              .cast(pl.Float64, strict=False))
        .when(r.str.contains(KM_RE))
        .then(r.str.replace(r"^\$", "").str.replace(r"[kKmM]$", "").cast(pl.Float64, strict=False)
              * pl.when(r.str.to_lowercase().str.ends_with("k")).then(1000).otherwise(1_000_000))
    )
    cents = (number * 100).round(0).cast(pl.Int64)
    text = (cents // 100).cast(pl.String) + "." + (cents % 100).cast(pl.String).str.zfill(2)
    exprs.append(pl.coalesce(text, r).alias("revenue"))
    low = pl.col("unsubscribed").str.to_lowercase()
    exprs.append(pl.when(low.is_in(YES)).then(pl.lit("yes")).when(low.is_in(NO))
                 .then(pl.lit("no")).otherwise(pl.lit("")).alias("unsubscribed"))
    lf.with_columns(exprs).sink_csv(out)
    # Count rows and duplicates by scanning only three columns of the file just written.
    stats = pl_scan(out).select(
        pl.len().alias("n"),
        pl.struct("first_name", "last_name", "email").n_unique().alias("u"),
    ).collect(engine="streaming").row(0, named=True)
    rows_in = pl.scan_csv(path, infer_schema=False).select(pl.len()).collect(engine="streaming").item()
    return {"rows_in": rows_in, "rows_out": stats["n"], "duplicates": stats["n"] - stats["u"]}


def polars_match(path: str) -> dict:
    import polars as pl
    c = pl.col
    digits = c("phone").str.replace_all(r"[^0-9]", "")
    df = (pl_scan(path).select(MATCH_COLS).with_columns(pl_trim(pl.all()))
          .select(
              pl_trim(c("first_name") + " " + c("last_name")).alias("name"),
              pl_email(c("email").str.to_lowercase()).alias("a"),
              pl.when(digits.str.len_chars() >= 9).then(digits.str.tail(9))
              .otherwise(pl.lit("")).alias("b"),
              pl.when((c("last_name") != "") & (c("postal_code") != ""))
              .then(c("last_name").str.slice(0, 3).str.to_lowercase() + "|" + c("postal_code"))
              .otherwise(pl.lit("")).alias("c"))
          .collect(engine="streaming"))
    skipped = 0
    for k in "abc":
        n = pl.len().over(k)
        skipped += df.filter((c(k) != "") & (n > MAX_BLOCK))[k].n_unique()
        df = df.with_columns(pl.when((c(k) != "") & (n >= 2) & (n <= MAX_BLOCK))
                             .then(c(k)).alias(k))
    pairs = 0
    for level in "abc":
        sub = df.filter(c(level).is_not_null()).sort(level).select(
            c(level).alias("key"), "name", c("a").alias("ka"), c("b").alias("kb"))
        pairs += count_pairs((row for part in sub.iter_slices(CHUNK) for row in part.iter_rows()), level)
    return {"pairs": pairs, "skipped_big_blocks": skipped}

# ---------------------------------------------------------------- DuckDB

def q(text: str) -> str:
    """SQL string literal."""
    return "'" + text.replace("'", "''") + "'"


def duck_connect(work: Path, memory: str):
    import duckdb
    con = duckdb.connect(str(work / "work.duckdb"))
    con.execute(f"SET memory_limit={q(memory)}")
    con.execute(f"SET temp_directory={q(str(work / 'spill'))}")
    con.execute("SET enable_progress_bar=false")
    return con


def duck_source(path: str) -> str:
    cols = ", ".join(f"{q(c)}: 'VARCHAR'" for c in COLUMNS)
    return (f"read_csv({q(path)}, auto_detect=false, header=true, delim=',', quote='\"', "
            f"escape='\"', new_line='\\n', columns={{{cols}}})")


def duck_trim(c: str) -> str:
    return f"trim(regexp_replace(coalesce({c}, ''), ' {{2,}}', ' ', 'g'), ' ')"


def duck_email(e: str) -> str:
    return (f"CASE WHEN length({e}) - length(replace({e}, '@', '')) = 1 "
            f"AND NOT contains({e}, ',') THEN {e} ELSE '' END")


def duckdb_clean(path: str, out: str, work: Path, memory: str) -> dict:
    con = duck_connect(work, memory)
    trimmed = ", ".join(f"{duck_trim(c)} AS {c}" for c in COLUMNS)
    con.execute(f"CREATE TABLE raw AS SELECT {trimmed} FROM {duck_source(path)}")
    rows_in = con.execute("SELECT count(*) FROM raw").fetchone()[0]
    case = " ".join(f"WHEN {q(k)} THEN {q(v)}" for k, v in COUNTRY_MAP.items())
    repl = {"email": duck_email("lower(email)"),
            "country": f"CASE lower(country) {case} ELSE country END"}
    for c in ("signup_date", "last_active"):
        day_first = con.execute(
            f"SELECT coalesce(bool_or(try_cast(split_part({c}, '/', 1) AS INT) > 12), false) "
            f"FROM raw WHERE regexp_matches({c}, {q(SLASH_RE)})").fetchone()[0]
        slash_fmt = "%d/%m/%Y" if day_first else "%m/%d/%Y"
        parsed = ", ".join(
            f"CASE WHEN regexp_matches({c}, {q(rx)}) THEN try_strptime({c}, {q(fmt)}) END"
            for rx, fmt in ((ISO_RE, "%Y-%m-%d"), (COMPACT_RE, "%Y%m%d"),
                            (TEXT_RE, "%d %b %Y"), (SLASH_RE, slash_fmt)))
        repl[c] = f"coalesce(strftime(coalesce({parsed}), '%Y-%m-%d'), {c})"
    number = f"""CASE
        WHEN regexp_matches(revenue, {q(US_RE)})
          THEN try_cast(regexp_replace(revenue, '[$,]', '', 'g') AS DOUBLE)
        WHEN regexp_matches(revenue, {q(EU_RE)})
          THEN try_cast(replace(replace(revenue, '.', ''), ',', '.') AS DOUBLE)
        WHEN regexp_matches(revenue, {q(KM_RE)})
          THEN try_cast(regexp_replace(revenue, '[$kKmM]', '', 'g') AS DOUBLE)
               * CASE WHEN ends_with(lower(revenue), 'k') THEN 1000 ELSE 1000000 END
        END"""
    repl["revenue"] = f"coalesce(printf('%.2f', {number}), revenue)"
    yes, no = ", ".join(map(q, YES)), ", ".join(map(q, NO))
    repl["unsubscribed"] = (f"CASE WHEN lower(unsubscribed) IN ({yes}) THEN 'yes' "
                            f"WHEN lower(unsubscribed) IN ({no}) THEN 'no' ELSE '' END")
    select = ", ".join(f"{repl.get(c, c)} AS {c}" for c in COLUMNS)
    con.execute(f"CREATE TABLE clean AS SELECT {select} FROM raw")
    con.execute("DROP TABLE raw")
    rows_out, unique = con.execute(
        "SELECT sum(n), count(*) FROM (SELECT count(*) AS n FROM clean "
        "GROUP BY first_name, last_name, email)").fetchone()
    con.execute(f"COPY clean TO {q(out)} (HEADER, DELIMITER ',')")
    con.close()
    return {"rows_in": rows_in, "rows_out": int(rows_out), "duplicates": int(rows_out - unique)}


def duckdb_match(path: str, work: Path, memory: str) -> dict:
    con = duck_connect(work, memory)
    trimmed = ", ".join(f"{duck_trim(c)} AS {c}" for c in MATCH_COLS)
    con.execute(f"""CREATE TABLE k AS
        WITH t AS (SELECT {trimmed} FROM {duck_source(path)}),
        d AS (SELECT *, regexp_replace(phone, '[^0-9]', '', 'g') AS digits FROM t)
        SELECT {duck_trim("first_name || ' ' || last_name")} AS name,
               {duck_email('lower(email)')} AS a,
               CASE WHEN length(digits) >= 9 THEN right(digits, 9) ELSE '' END AS b,
               CASE WHEN last_name <> '' AND postal_code <> ''
                    THEN lower(left(last_name, 3)) || '|' || postal_code ELSE '' END AS c
        FROM d""")
    skipped = 0
    for k in "abc":
        skipped += con.execute(f"SELECT count(*) FROM (SELECT {k} FROM k WHERE {k} <> '' "
                               f"GROUP BY {k} HAVING count(*) > {MAX_BLOCK})").fetchone()[0]
    eligible = ", ".join(
        f"CASE WHEN {k} <> '' AND count(*) OVER (PARTITION BY {k}) BETWEEN 2 AND {MAX_BLOCK} "
        f"THEN {k} END AS {k}" for k in "abc")
    con.execute(f"CREATE TABLE e AS SELECT name, {eligible} FROM k")
    pairs = 0
    for level in "abc":
        cur = con.execute(f"SELECT {level}, name, a, b FROM e WHERE {level} IS NOT NULL ORDER BY {level}")
        pairs += count_pairs((row for part in iter(lambda: cur.fetchmany(CHUNK), []) for row in part), level)
    con.close()
    return {"pairs": pairs, "skipped_big_blocks": skipped}

# ---------------------------------------------------------------- shared pair counting

def count_pairs(rows, level: str) -> int:
    """rows = (block_key, name, email_key, phone_key) sorted by block_key.

    A pair is counted only in the first rule (a, b, c) where the two rows share a block,
    so no set of seen pairs is needed. Names are compared in lower case; blank names never match.
    """
    import numpy as np
    from rapidfuzz import fuzz, process

    total = 0
    for _, group in groupby(rows, key=lambda r: r[0]):
        block = [(n.lower(), a, b) for _, n, a, b in group if n]
        size = len(block)
        if size < 2:
            continue
        names = [x[0] for x in block]
        scores = process.cdist(names, names, scorer=fuzz.token_sort_ratio,
                               score_cutoff=THRESHOLD, dtype=np.float64)
        for i, j in zip(*np.nonzero(np.triu(scores >= THRESHOLD, k=1))):
            x, y = block[i], block[j]
            if level != "a" and x[1] is not None and x[1] == y[1]:
                continue  # already counted by the email rule
            if level == "c" and x[2] is not None and x[2] == y[2]:
                continue  # already counted by the phone rule
            total += 1
    return total

# ---------------------------------------------------------------- worker process

def own_peak_mb() -> tuple[float | None, float | None]:
    """(peak working set, peak committed memory) of this process, in MB."""
    info = psutil.Process().memory_info()
    if hasattr(info, "peak_wset"):  # Windows
        return info.peak_wset / 2**20, info.peak_pagefile / 2**20
    try:  # Linux
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmHWM"):
                return int(line.split()[1]) / 1024, None
    except OSError:
        pass
    return None, None


def worker(job: dict) -> None:
    work = Path(job["work"])
    engine, test = job["engine"], job["test"]
    try:
        if test == "clean":
            if engine == "duckdb":
                result = duckdb_clean(job["input"], job["output"], work, job["duckdb_memory"])
            else:
                func = pandas_clean if engine == "pandas" else polars_clean
                result = func(job["input"], job["output"])
        elif engine == "duckdb":
            result = duckdb_match(job["input"], work, job["duckdb_memory"])
        else:
            result = (pandas_match if engine == "pandas" else polars_match)(job["input"])
        result["status"] = "OK"
    except MemoryError:
        result = {"status": "ABORTED_MEMORY", "error": "MemoryError inside the test"}
    except Exception as exc:
        text = f"{type(exc).__name__}: {exc}"
        oom = "out of memory" in text.lower()
        result = {"status": "ABORTED_MEMORY" if oom else "FAILED", "error": text[:500]}
    result["self_peak"], result["peak_commit"] = own_peak_mb()
    Path(job["result"]).write_text(json.dumps(result), encoding="utf-8")

# ---------------------------------------------------------------- parent: run and measure

def tree(proc: psutil.Process) -> list:
    # On Windows a venv's python.exe is a small launcher that starts the real Python
    # as a child process, so the whole process tree must be measured and killed.
    try:
        return [proc] + proc.children(recursive=True)
    except psutil.Error:
        return [proc]


def kill_tree(proc: psutil.Process) -> None:
    procs = tree(proc)
    for p in procs:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=30)


def run_test(job: dict, max_mb: float, max_seconds: float) -> dict:
    """Start one worker, watch time and memory, return the result record."""
    work = Path(job["work"])
    shutil.rmtree(work, ignore_errors=True)  # our own scratch folder inside --out
    work.mkdir(parents=True)
    env = dict(os.environ, TMP=str(work), TEMP=str(work), TMPDIR=str(work),
               POLARS_TEMP_DIR=str(work), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    label = f"{job['engine']:<7} {job['test']:<5} {job['size']:>9,}"
    print(f"[start] {label}", flush=True)
    started = time.perf_counter()
    popen = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker",
                              json.dumps(job)], env=env)
    proc = psutil.Process(popen.pid)
    peak, abort, next_note = 0.0, None, 15.0
    try:
        while popen.poll() is None:
            current = high = 0.0
            for p in tree(proc):
                try:
                    info = p.memory_info()
                except psutil.Error:
                    continue
                current += info.rss / 2**20
                high = max(high, getattr(info, "peak_wset", 0) / 2**20)
            peak = max(peak, current, high)
            elapsed = time.perf_counter() - started
            if max(current, high) > max_mb:
                abort = "ABORTED_MEMORY"
            elif elapsed > max_seconds:
                abort = "ABORTED_TIME"
            if abort:
                kill_tree(proc)
                break
            if elapsed >= next_note:
                print(f"        {label} running {elapsed:.0f}s, peak {peak:,.0f} MB", flush=True)
                next_note += 15
            time.sleep(0.2)
        popen.wait()
    finally:
        if popen.poll() is None:  # e.g. Ctrl+C
            kill_tree(proc)
    seconds = time.perf_counter() - started
    result_file = Path(job["result"])
    if abort:
        result = {"status": abort}
    elif result_file.exists():
        result = json.loads(result_file.read_text(encoding="utf-8"))
    else:
        result = {"status": "FAILED", "error": f"process exited with code {popen.returncode}"}
    result_file.unlink(missing_ok=True)
    shutil.rmtree(work, ignore_errors=True)
    peak = max(peak, result.pop("self_peak", None) or 0)
    if peak > max_mb and result["status"] == "OK":
        result["status"] = "ABORTED_MEMORY"
    result.update(engine=job["engine"], test=job["test"], size=job["size"],
                  seconds=round(seconds, 2), peak_mb=round(peak, 1))
    if result.get("peak_commit"):
        result["peak_commit"] = round(result["peak_commit"], 1)
    print(f"[done ] {label} {result['status']} {seconds:.1f}s peak {peak:,.0f} MB "
          f"{result.get('error', '')}", flush=True)
    return result


def system_info() -> dict:
    cpu = platform.processor()
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    elif Path("/proc/cpuinfo").exists():
        found = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        cpu = found.group(1) if found else cpu
    mem = psutil.virtual_memory()
    info = {"os": platform.platform(), "cpu": cpu,
            "cores_threads": f"{psutil.cpu_count(logical=False)} / {psutil.cpu_count()}",
            "ram_total_gb": round(mem.total / 2**30, 2),
            "ram_available_gb": round(mem.available / 2**30, 2),
            "python": platform.python_version()}
    for lib in ("pandas", "numpy", "polars", "duckdb", "rapidfuzz", "psutil", "pyarrow"):
        try:
            info[lib] = metadata.version(lib)
        except metadata.PackageNotFoundError:
            info[lib] = "not installed"
    return info


def report(results: list[dict], out: Path, info: dict, args) -> None:
    fields = ["engine", "test", "size", "status", "seconds", "peak_mb", "peak_commit",
              "rows_in", "rows_out", "duplicates", "pairs", "skipped_big_blocks",
              "match_memory_4000", "error"]
    for r in results:
        if r["test"] == "match" and r["status"] != "SKIPPED":
            ok = r["status"] == "OK" and r["peak_mb"] <= TARGET_MB
            r["match_memory_4000"] = "PASS" if ok else "FAIL"
    (out / "results.json").write_text(
        json.dumps({"system": info, "args": vars(args), "results": results}, indent=2),
        encoding="utf-8")
    with open(out / "results.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)

    shown = fields[:-1]
    heads = ["engine", "test", "size", "status", "seconds", "peak_MB", "commit_MB",
             "rows_in", "rows_out", "dups", "pairs", "skipped", "<=4000MB"]
    table = [[str(r.get(f, "")) if r.get(f) is not None else "" for f in shown] for r in results]
    widths = [max(len(h), *(len(row[i]) for row in table)) for i, h in enumerate(heads)]
    print("\n=== RESULTS ===")
    for row in [heads] + table:
        print("  ".join(v.ljust(w) for v, w in zip(row, widths)))

    print("\n=== CONSISTENCY ===")
    groups: dict = {}
    for r in results:
        if r["status"] == "OK":
            value = ((r["rows_out"], r["duplicates"]) if r["test"] == "clean"
                     else (r["pairs"], r["skipped_big_blocks"]))
            groups.setdefault((r["test"], r["size"]), {})[r["engine"]] = value
    for (test, size), values in groups.items():
        names = "(rows_out, duplicates)" if test == "clean" else "(pairs, skipped)"
        if len(values) < 2:
            print(f"{test} {size:,}: only one engine finished, nothing to compare")
        elif len(set(values.values())) > 1:
            print(f"WARNING: engines DIFFER for {test} {size:,} {names}: {values}")
        else:
            print(f"{test} {size:,}: {len(values)} engines agree {names} = {next(iter(values.values()))}")

    print("\n=== TARGETS ===")
    for r in results:
        if r["test"] == "clean":
            if r["size"] < 1_000_000:
                verdict = "NOT TESTED (needs --rows 1000000)"
            else:
                ok = (r["status"] == "OK" and r["seconds"] <= CLEAN_TARGET_S
                      and r["peak_mb"] <= TARGET_MB)
                verdict = "PASS" if ok else "FAIL"
            print(f"clean {r['engine']:<7} <=10 min and <=4000 MB: {verdict}")
        elif r["status"] != "SKIPPED":
            print(f"match {r['engine']:<7} {r['size']:>9,} <=4000 MB: {r['match_memory_4000']}")
    print(f"\nSaved {out / 'results.json'} and {out / 'results.csv'}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rows", type=int, default=1_000_000)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "bench_out"))
    ap.add_argument("--engines", default=",".join(ENGINES))
    ap.add_argument("--tests", default="clean,match")
    ap.add_argument("--match-sizes", default="100000,250000,500000,1000000")
    ap.add_argument("--keep-data", action="store_true")
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--duckdb-memory", default="3GB", help="DuckDB memory_limit")
    ap.add_argument("--max-mb", type=float, default=6500)
    ap.add_argument("--max-minutes", type=float, default=45)
    args = ap.parse_args()

    engines = [e.strip() for e in args.engines.split(",") if e.strip()]
    tests = [t.strip() for t in args.tests.split(",") if t.strip()]
    if set(engines) - set(ENGINES) or set(tests) - {"clean", "match"} or args.rows < 1:
        ap.error("unknown engine or test name, or --rows below 1")
    sizes = sorted({int(s) for s in args.match_sizes.split(",") if s.strip()})
    sizes = [s for s in sizes if 0 < s <= args.rows]
    if "match" in tests and not sizes:
        sizes = [args.rows]
        print(f"All --match-sizes exceed --rows, so match runs at {args.rows:,} rows.")

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    info = system_info()
    print("=== SYSTEM ===")
    for k, v in info.items():
        print(f"{k}: {v}")

    main_csv = out / f"messy_{args.rows}.csv"
    size_csv = {n: out / f"messy_{n}.csv" for n in (sizes if "match" in tests else [])}
    paths = {args.rows: main_csv, **size_csv}
    results: list[dict] = []
    big_files = list(paths.values()) + [out / f"clean_{e}.csv" for e in engines]
    try:
        print(f"\n=== GENERATING {args.rows:,} rows (seed {args.seed}) ===")
        t0 = time.perf_counter()
        generate(paths, args.rows, args.seed)
        print(f"generated in {time.perf_counter() - t0:.1f}s, "
              f"main CSV {main_csv.stat().st_size / 2**20:.1f} MB\n")

        def job(engine, test, size, source):
            return {"engine": engine, "test": test, "size": size, "input": str(source),
                    "output": str(out / f"clean_{engine}.csv"), "work": str(out / "_tmp_bench"),
                    "result": str(out / "_worker_result.json"),
                    "duckdb_memory": args.duckdb_memory}

        limits = (args.max_mb, args.max_minutes * 60)
        if "clean" in tests:
            for engine in engines:
                results.append(run_test(job(engine, "clean", args.rows, main_csv), *limits))
                report_path = out / "results.json"  # save progress after every test
                report_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
        if "match" in tests:
            for engine in engines:
                stopped = False
                for size in sizes:
                    if stopped:
                        results.append({"engine": engine, "test": "match", "size": size,
                                        "status": "SKIPPED"})
                        continue
                    results.append(run_test(job(engine, "match", size, size_csv[size]), *limits))
                    stopped = results[-1]["status"].startswith("ABORTED")
                    (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        report(results, out, info, args)
    finally:
        if not args.keep_data:
            for path in big_files:
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        worker(json.loads(sys.argv[2]))
    else:
        main()
