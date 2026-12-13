"""Stage 2 item 2.A contract tests: C1 feed isolation, C2 revisions and snapshots, C3 run phases and freshness,
coverage, close-boundary labeling, price basis, legacy migration and resumable backfill."""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from tests.conftest import regular_bars
from tests.helpers import make_system
from trading_system.data.price_basis import split_factors, to_split_basis
from trading_system.data.providers import get_provider, label_sessions, safe_request_end
from trading_system.data.providers.alpaca import AlpacaBarsProvider
from trading_system.orchestration.workflows import ingest_symbols, run_research_workflow
from trading_system.storage import market_store
from trading_system.storage.market_store import MarketStore

UTC = timezone.utc


def bars_for(cal, days, *, price=100.0, symbol="TEST", feed=None, close_boundary=False, trades=200.0):
    df = regular_bars(cal, days, price=price, symbol=symbol)
    if close_boundary:
        extra = [dict(df.iloc[0], ts=cal.bounds(d).close, session="close_boundary") for d in days]
        df = pd.concat([df, pd.DataFrame(extra)], ignore_index=True)
    df["trade_count"] = trades
    if feed:
        df["feed"] = feed
    return df


class Clock:
    """Controls the store's notion of now, so visibility times can be set (Monday, Tuesday, ...)."""

    def __init__(self, monkeypatch):
        self.now = None
        real = market_store.utc_iso

        def fake(value=None):
            return real(self.now if value is None and self.now is not None else value)
        monkeypatch.setattr(market_store, "utc_iso", fake)


# --- C1 ------------------------------------------------------------------------------------------------------
def test_yahoo_ingest_leaves_sip_inputs_byte_identical(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    store.write_bars(bars_for(cal, ["2026-11-20", "2026-11-23"]), feed="sip", adjustment="raw")
    before = store.snapshot(feed="sip", adjustment="raw")
    before_bars = before.load_bars("TEST")
    store.write_bars(bars_for(cal, ["2026-11-20", "2026-11-23"], price=250.0), feed="yahoo", adjustment="unknown")
    after = store.snapshot(feed="sip", adjustment="raw")
    assert after.revisions == before.revisions
    pd.testing.assert_frame_equal(after.load_bars("TEST"), before_bars)
    for _, rel in after.revisions.values():
        assert "feed=sip" in rel and "adjustment=raw" in rel
    assert store.snapshot(feed="iex", adjustment="raw").load_bars("TEST").empty     # no fallback to another feed


def test_reads_and_writes_must_name_feed_and_adjustment(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    df = bars_for(cal, ["2026-11-20"], feed="yahoo")
    with pytest.raises(TypeError):
        store.write_bars(df)                                             # no implicit feed
    with pytest.raises(ValueError):
        store.write_bars(df, feed="sip", adjustment="raw")              # rows labeled yahoo can't enter sip
    with pytest.raises(TypeError):
        store.snapshot()
    with pytest.raises(ValueError):
        store.snapshot(feed="bloomberg", adjustment="raw")


def test_raw_and_split_series_are_separate(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    store.write_bars(bars_for(cal, ["2026-11-20"], price=1000.0), feed="sip", adjustment="raw")
    store.write_bars(bars_for(cal, ["2026-11-20"], price=100.0), feed="sip", adjustment="split")
    assert store.snapshot(feed="sip", adjustment="raw").load_bars("TEST")["close"].eq(1000.0).all()
    assert store.snapshot(feed="sip", adjustment="split").load_bars("TEST")["close"].eq(100.0).all()


# --- C2 ------------------------------------------------------------------------------------------------------
def test_refetch_reproduces_fingerprint_and_correction_creates_revision(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    day = ["2026-11-20"]
    first = store.write_bars(bars_for(cal, day), feed="sip", adjustment="raw", replace_days=day)
    again = store.write_bars(bars_for(cal, day), feed="sip", adjustment="raw", replace_days=day)
    assert again[0]["status"] == "unchanged" and again[0]["revision_id"] == first[0]["revision_id"]
    old = store.snapshot(feed="sip", adjustment="raw")
    corrected = bars_for(cal, day)
    corrected.loc[10, ["close", "high"]] = 101.5
    rev = store.write_bars(corrected, feed="sip", adjustment="raw", replace_days=day)
    assert rev[0]["status"] == "revised" and rev[0]["previous_revision"] == first[0]["revision_id"]
    assert old.load_bars("TEST").loc[10, "close"] == 100.0                       # old revision retrievable
    assert store.snapshot(feed="sip", adjustment="raw").load_bars("TEST").loc[10, "close"] == 101.5


def test_complete_day_replacement_drops_rows_the_provider_removed(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    day = ["2026-11-20"]
    store.write_bars(bars_for(cal, day), feed="sip", adjustment="raw", replace_days=day)
    store.write_bars(bars_for(cal, day).iloc[:300], feed="sip", adjustment="raw", replace_days=day)
    assert len(store.snapshot(feed="sip", adjustment="raw").load_bars("TEST")) == 300


def test_cutoff_selects_revision_visible_then(tmp_path, cal, monkeypatch):
    clock = Clock(monkeypatch)
    store = MarketStore(tmp_path / "m")
    day = ["2026-11-20"]
    clock.now = pd.Timestamp("2026-11-23 15:00", tz=UTC)                         # Monday: revision A
    a = store.write_bars(bars_for(cal, day), feed="sip", adjustment="raw", replace_days=day)[0]
    clock.now = pd.Timestamp("2026-11-24 15:00", tz=UTC)                         # Tuesday: correction B
    b = store.write_bars(bars_for(cal, day, price=100.5), feed="sip", adjustment="raw", replace_days=day)[0]
    clock.now = None
    monday = store.snapshot(feed="sip", adjustment="raw", cutoff="2026-11-23 20:00Z")
    wednesday = store.snapshot(feed="sip", adjustment="raw", cutoff="2026-11-25 20:00Z")
    assert monday.revisions[("TEST", "2026-11-20")][0] == a["revision_id"]
    assert wednesday.revisions[("TEST", "2026-11-20")][0] == b["revision_id"]
    assert store.snapshot(feed="sip", adjustment="raw", cutoff="2026-11-22 20:00Z").revisions == {}


def test_revision_published_mid_run_does_not_change_run_inputs(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    store.write_bars(bars_for(cal, ["2026-11-20"]), feed="sip", adjustment="raw")
    pinned = store.snapshot(feed="sip", adjustment="raw")
    store.write_bars(bars_for(cal, ["2026-11-20"], price=99.0), feed="sip", adjustment="raw",
                     replace_days=["2026-11-20"])
    assert pinned.load_bars("TEST")["close"].eq(100.0).all()


def test_simultaneous_backfill_and_refresh_lose_no_data(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    full = bars_for(cal, ["2026-11-20"])
    morning, afternoon = full.iloc[:200], full.iloc[200:]
    barrier = threading.Barrier(2)
    errors = []

    def write(part):
        try:
            barrier.wait()
            store.write_bars(part, feed="sip", adjustment="raw")
        except Exception as exc:  # pragma: no cover - surfaced by the assertion below
            errors.append(exc)
    threads = [threading.Thread(target=write, args=(p,)) for p in (morning, afternoon)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(store.snapshot(feed="sip", adjustment="raw").load_bars("TEST")) == len(full)


def test_quarantine_refused_by_new_runs_and_reported_on_replay(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    rev = store.write_bars(bars_for(cal, ["2026-11-20"]), feed="sip", adjustment="raw")[0]["revision_id"]
    monday = store.snapshot(feed="sip", adjustment="raw")
    manifest = json.loads(json.dumps(monday.to_manifest()))          # stored as JSON in the run manifest
    store.record_quality_decision([rev], "quarantine", "bad prints", "21")
    fresh = store.snapshot(feed="sip", adjustment="raw")
    assert fresh.revisions == {} and fresh.excluded[0]["revision_id"] == rev
    replay = store.snapshot_from_manifest(manifest)
    assert replay.revisions == monday.revisions and len(replay.load_bars("TEST")) == 390
    later = store.later_quarantines(replay, monday.as_of)
    assert [q["revision_id"] for q in later] == [rev]


def test_revision_tables_are_append_only(tmp_path, cal):
    import sqlite3
    store = MarketStore(tmp_path / "m")
    store.write_bars(bars_for(cal, ["2026-11-20"]), feed="sip", adjustment="raw")
    con = sqlite3.connect(store.index_path)
    for table in ("revisions", "pointer_history"):
        with pytest.raises(sqlite3.DatabaseError):
            con.execute(f"DELETE FROM {table}")
    con.close()


# --- close boundary and coverage ----------------------------------------------------------------------------
def test_close_boundary_bar_is_labeled_and_outside_regular_minutes(cal):
    ts = pd.Series(pd.to_datetime(["2026-11-23 20:59Z", "2026-11-23 21:00Z", "2026-11-23 21:01Z",
                                   "2026-11-27 17:59Z", "2026-11-27 18:00Z"], utc=True))
    assert label_sessions(ts, cal).tolist() == ["regular", "close_boundary", "post", "regular", "close_boundary"]


def test_coverage_report_classifies_every_shortfall(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    days = ["2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-27"]   # 27 Nov: 1 p.m. early close
    base = bars_for(cal, days, close_boundary=True)
    ts = pd.to_datetime(base["ts"], utc=True)

    def minutes(day, start, n):
        o = cal.bounds(day).open
        return set(pd.date_range(o + pd.Timedelta(minutes=start), periods=n, freq="1min"))
    halt = minutes("2026-11-23", 60, 10)                                   # one symbol, one 10-minute block
    scattered = minutes("2026-11-24", 30, 1) | minutes("2026-11-24", 90, 1) | minutes("2026-11-24", 200, 1)
    outage = minutes("2026-11-25", 120, 20)                                # the same minutes for three symbols
    a = base[~ts.isin(halt | scattered | outage) & (ts.dt.strftime("%Y-%m-%d") != "2026-11-20")]
    store.write_bars(a.assign(symbol="AAA"), feed="sip", adjustment="raw")
    for sym in ("BBB", "CCC"):
        store.write_bars(base[~ts.isin(outage)].assign(symbol=sym), feed="sip", adjustment="raw")
    rep = store.coverage_report(cal, feed="sip", adjustment="raw", symbols=["AAA", "BBB", "CCC"],
                                start="2026-11-20", end="2026-11-27").set_index(["symbol", "session"])
    assert rep.loc[("AAA", "2026-11-20"), "status"] == "zero_rows"       # zero-row sessions appear
    assert rep.loc[("AAA", "2026-11-23"), "status"] == "possible_halt"
    assert rep.loc[("AAA", "2026-11-24"), "status"] == "provider_gap_likely"
    assert rep.loc[("AAA", "2026-11-25"), "status"] == "provider_outage_likely"
    assert rep.loc[("BBB", "2026-11-25"), "status"] == "provider_outage_likely"
    early = rep.loc[("BBB", "2026-11-27")]
    assert early["early_close"] and early["expected_regular"] == 210 and early["status"] == "complete"
    assert rep.loc[("BBB", "2026-11-20"), "expected_regular"] == 390
    assert rep.loc[("BBB", "2026-11-20"), "close_boundary_present"]
    assert rep.loc[("BBB", "2026-11-20"), "present_regular"] == 390      # the 16:00 bar isn't a regular minute
    assert rep.loc[("AAA", "2026-11-23"), "evidence"].startswith("10 missing minute(s)")


# --- C3: request window, run phases, freshness ---------------------------------------------------------------
class FakeBarSet:
    def __init__(self, df):
        self.df = df


class RestrictedSipClient:
    """Behaves like the free plan: any request ending inside the most recent 15 minutes is refused."""

    def __init__(self, cal, rate_limit_first: int = 0):
        self.synthetic = get_provider("synthetic", calendar=cal)
        self.requests = []
        self.rate_limit_first = rate_limit_first

    def get_stock_bars(self, request):
        self.requests.append(request)
        if self.rate_limit_first > 0:
            self.rate_limit_first -= 1
            raise RuntimeError("429 Too Many Requests")
        end = pd.Timestamp(request.end)
        end = end.tz_localize("UTC") if end.tzinfo is None else end
        if end > pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=15):
            raise RuntimeError("subscription does not permit querying recent SIP data")
        start = pd.Timestamp(request.start)
        start = start.tz_localize("UTC") if start.tzinfo is None else start
        df = self.synthetic.fetch_bars(request.symbol_or_symbols, start.to_pydatetime(), end.to_pydatetime())
        df = df[df["ts"] < end]
        out = pd.DataFrame({"symbol": df["symbol"], "timestamp": df["ts"], "open": df["open"], "high": df["high"],
                            "low": df["low"], "close": df["close"], "volume": df["volume"], "trade_count": 500.0,
                            "vwap": df["close"]})
        return FakeBarSet(out.set_index(["symbol", "timestamp"]))


class NoCorporateActions:
    def __init__(self):
        self.calls = 0

    def get_corporate_actions(self, request):
        self.calls += 1
        return {}


def test_safe_request_end_stays_out_of_the_restricted_window():
    now = datetime(2026, 11, 24, 15, 0, tzinfo=UTC)
    sip = AlpacaBarsProvider("sip", client=object())
    iex = AlpacaBarsProvider("iex", client=object())
    assert safe_request_end(sip.info, now, now) == now - timedelta(seconds=960)
    assert safe_request_end(iex.info, now, now) == now
    assert AlpacaBarsProvider("sip", client=object(), delay_seconds=0).request_end(now, now) == now  # paid plan
    # a window wholly inside the restricted period returns nothing and never calls the provider
    assert sip.fetch_bars("AAPL", datetime.now(UTC) - timedelta(minutes=5), datetime.now(UTC)).empty


def test_default_research_path_ingests_then_pins_what_it_ingested():
    s = make_system(services={"alpaca_bars_client": RestrictedSipClient(make_system().calendar),
                              "corporate_actions_client": NoCorporateActions()})
    client = s.services["alpaca_bars_client"]
    result = run_research_workflow(s, symbols=["AAPL"], days=5)          # defaults: alpaca_sip, raw
    assert result["feed"] == "sip" and result["adjustment"] == "raw" and result["mode"] == "prospective"
    assert client.requests and result["ingested"] == 4                  # AAPL plus SPY, QQQ, SMH
    limit = pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=15)
    assert all(pd.Timestamp(r.end).tz_localize("UTC") <= limit if pd.Timestamp(r.end).tzinfo is None
               else pd.Timestamp(r.end) <= limit for r in client.requests)
    stored = s.db.run_manifest(result["run_id"])
    pinned = {r["revision_id"] for r in stored["manifest"]["revisions"] if r["symbol"] == "AAPL"}
    ingested = {r["sha256"] for r in s.db.query("SELECT sha256 FROM data_ingestions WHERE run_id=? AND symbol='AAPL'",
                                                (result["run_id"],))}
    assert pinned and pinned <= ingested
    assert s.services["corporate_actions_client"].calls == 1
    technical = [f for f in s.db.findings_for_run(result["run_id"]) if f["agent_id"] == "09"]
    assert technical and technical[0]["metrics"]["price_basis"].startswith("split basis effective")


def _integrity_finding(s, feed, lag_minutes, mode="prospective"):
    cutoff = pd.Timestamp("2026-11-23 15:30", tz="America/New_York").tz_convert("UTC")
    df = bars_for(s.calendar, ["2026-11-23"])
    df = df[pd.to_datetime(df["ts"], utc=True) + pd.Timedelta(minutes=1) <= cutoff - pd.Timedelta(minutes=lag_minutes)]
    s.store.write_bars(df, feed=feed, adjustment="raw")
    run = s.orchestrator.start_run("t", {})
    s.orchestrator.pin_snapshot(run, s.store.snapshot(feed=feed, adjustment="raw"), mode, cutoff.to_pydatetime())
    return s.orchestrator.execute(s.orchestrator.submit(run, "21", {"symbol": "TEST",
                                                                     "required_tier": "test_only"}))[0]


@pytest.mark.parametrize("feed,lag,passes", [("sip", 17, True), ("sip", 25, False), ("iex", 17, False),
                                             ("iex", 2, True)])
def test_freshness_by_feed(feed, lag, passes):
    f = _integrity_finding(make_system(), feed, lag)
    assert f.metrics["passed"] is passes, f.summary
    if not passes:
        assert any("stale" in e.statement for e in f.supporting_evidence)


def test_roles_refuse_to_run_without_a_pinned_snapshot():
    s = make_system()
    s.store.write_bars(bars_for(s.calendar, ["2026-11-23"]), feed="synthetic", adjustment="raw")
    run = s.orchestrator.start_run("t", {})
    f = s.orchestrator.execute(s.orchestrator.submit(run, "21", {"symbol": "TEST", "required_tier": "test_only"}))[0]
    assert f.availability.value == "unavailable" and not f.metrics.get("passed")


def test_bars_after_the_cutoff_are_invisible_in_archive_research():
    s = make_system()
    s.store.write_bars(bars_for(s.calendar, ["2026-11-20", "2026-11-23"]), feed="synthetic", adjustment="raw")
    cutoff = pd.Timestamp("2026-11-23 11:00", tz="America/New_York").tz_convert("UTC")
    run = s.orchestrator.start_run("t", {})
    s.orchestrator.pin_snapshot(run, s.store.snapshot(feed="synthetic", adjustment="raw"), "archive_research",
                                cutoff.to_pydatetime())
    f = s.orchestrator.execute(s.orchestrator.submit(run, "09", {"symbol": "TEST"}))[0]
    assert pd.Timestamp(f.metrics["last_bar_ts"]) + pd.Timedelta(minutes=1) <= cutoff


# --- price basis and corporate actions ----------------------------------------------------------------------
SPLIT = {"action_key": "split-1", "symbol": "TEST", "action_type": "forward_split", "ex_date": "2026-11-23",
         "record_date": "2026-11-19", "payable_date": "2026-11-20", "process_date": "2026-11-23", "old_rate": 1,
         "new_rate": 10}


def test_split_basis_uses_only_actions_known_at_the_cutoff(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    store.record_corporate_actions([SPLIT], "test", retrieved_at="2026-11-23T13:00:00Z",
                                   coverage={"symbols": ["TEST"], "start": "2026-10-01", "end": "2026-11-23"})
    before, after = "2026-11-23T12:00:00Z", "2026-11-23T20:00:00Z"
    assert not store.corporate_actions_established("TEST", "2026-11-20", "2026-11-23", before)
    assert store.corporate_actions_established("TEST", "2026-11-20", "2026-11-23", after)
    assert not store.corporate_actions_established("TEST", "2026-09-01", "2026-11-23", after)   # window gap
    assert store.corporate_actions_as_of("TEST", before) == []
    factors = split_factors(store.corporate_actions_as_of("TEST", after), "2026-11-23")
    assert factors == [("2026-11-23", 10.0)]
    raw = pd.concat([bars_for(cal, ["2026-11-20"], price=1000.0), bars_for(cal, ["2026-11-23"], price=100.0)])
    raw["ts"] = pd.to_datetime(raw["ts"], utc=True)
    adjusted = to_split_basis(raw, factors)
    day = adjusted["ts"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    assert adjusted.loc[day == "2026-11-20", "close"].eq(100.0).all()          # a split never looks like a move
    assert adjusted.loc[day == "2026-11-20", "volume"].eq(1000.0).all()
    assert adjusted.loc[day == "2026-11-23", "close"].eq(100.0).all()          # latest prices stay raw
    # archive research counts the split from its ex-date only
    assert split_factors(store.corporate_actions_as_of("TEST", "2026-11-21T20:00:00Z", mode="archive_research"),
                         "2026-11-21") == []


def test_corrected_action_does_not_change_an_earlier_as_of_read(tmp_path):
    store = MarketStore(tmp_path / "m")
    div = {"action_key": "div-1", "symbol": "TEST", "action_type": "cash_dividend", "ex_date": "2026-11-20",
           "rate": 0.25}
    store.record_corporate_actions([div], "test", retrieved_at="2026-11-20T13:00:00Z")
    assert store.record_corporate_actions([div], "test", retrieved_at="2026-11-21T13:00:00Z") == 0   # unchanged
    store.record_corporate_actions([dict(div, rate=0.26)], "test", retrieved_at="2026-11-22T13:00:00Z")
    assert store.corporate_actions_as_of("TEST", "2026-11-21T20:00:00Z")[0]["details"]["rate"] == 0.25
    assert store.corporate_actions_as_of("TEST", "2026-11-23T20:00:00Z")[0]["details"]["rate"] == 0.26


# --- legacy migration ----------------------------------------------------------------------------------------
def test_legacy_migration_inventories_checksums_and_relabels(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    legacy_dir = tmp_path / "m" / "bars" / "timeframe=1min" / "symbol=AAPL"
    legacy_dir.mkdir(parents=True)
    old = bars_for(cal, ["2026-11-20"], close_boundary=True).drop(columns=["trade_count"])
    old = old.assign(symbol="AAPL", source="yahoo_chart", classification="preliminary", ingested_at="x",
                     session=lambda d: np.where(d["session"] == "close_boundary", "post", d["session"]))
    old.to_parquet(legacy_dir / "2026-11-20.parquet", index=False)
    digest = hashlib.sha256((legacy_dir / "2026-11-20.parquet").read_bytes()).hexdigest()
    assert store.legacy_inventory() == {"files": 1, "rows_by_source": {"yahoo_chart": 391}}
    result = store.migrate_legacy(cal)
    archive = tmp_path / "m" / "legacy-v1"
    sums = json.loads((archive / "CHECKSUMS.json").read_text())
    assert list(sums.values()) == [digest] and result["imported"]["yahoo/unknown"]["rows"] == 391
    archived = next(archive.rglob("*.parquet"))
    assert not archived.stat().st_mode & 0o222                                 # read-only audit artifact
    migrated = store.snapshot(feed="yahoo", adjustment="unknown").load_bars("AAPL")
    assert len(migrated) == 391 and (migrated["session"] == "close_boundary").sum() == 1
    assert store.snapshot(feed="sip", adjustment="raw").load_bars("AAPL").empty  # never converted into SIP


# --- resumable backfill ----------------------------------------------------------------------------------------
def test_backfill_resumes_and_survives_rate_limits(monkeypatch):
    import trading_system.data.providers.alpaca as alpaca_mod
    monkeypatch.setattr(alpaca_mod.time, "sleep", lambda s: None)
    probe = make_system()
    client = RestrictedSipClient(probe.calendar, rate_limit_first=2)
    s = make_system(services={"alpaca_bars_client": client})
    start = pd.Timestamp("2026-09-01", tz="America/New_York").tz_convert("UTC")
    end = pd.Timestamp("2026-11-01", tz="America/New_York").tz_convert("UTC")
    first = ingest_symbols(s, None, "alpaca_sip", ["AAPL"], start=start, end=end, adjustments=["raw"], resume=True)
    assert first["AAPL"]["ok"] and first["AAPL"]["new"] > 40 and first["AAPL"]["chunks_skipped"] == 0
    calls = len(client.requests)
    again = ingest_symbols(s, None, "alpaca_sip", ["AAPL"], start=start, end=end, adjustments=["raw"], resume=True)
    assert again["AAPL"]["chunks_skipped"] == 2 and len(client.requests) == calls   # finished months skipped


# --- 2.A coverage shortfalls verified against trades (ADR-046) -----------------------------------------------
def test_coverage_report_lists_missing_offsets(tmp_path, cal):
    store = MarketStore(tmp_path / "m")
    base = bars_for(cal, ["2026-11-23"])
    o = cal.bounds("2026-11-23").open
    gone = {o + pd.Timedelta(minutes=m) for m in (5, 6, 200)}
    store.write_bars(base[~pd.to_datetime(base["ts"], utc=True).isin(gone)].assign(symbol="AAA"), feed="sip",
                     adjustment="raw")
    rep = store.coverage_report(cal, feed="sip", adjustment="raw", symbols=["AAA"], start="2026-11-23",
                                end="2026-11-23")
    assert rep.iloc[0]["missing_offsets"] == "5 6 200"


def _trades(rows):
    return pd.DataFrame([{"ts": pd.Timestamp(ts), "price": 100.0, "size": float(size), "conditions": tuple(c),
                          "exchange": "Q"} for ts, size, c in rows], columns=["ts", "price", "size", "conditions",
                                                                             "exchange"])


def test_classify_minute_separates_odd_lots_contingent_trades_and_real_gaps():
    from trading_system.data.coverage_verify import classify_minute
    t0 = "2021-11-24 16:49:10Z"
    odd = classify_minute(_trades([(t0, 3, "@I"), (t0, 80, ["@", "I", "F"])]))
    assert odd["minute_class"] == "no_price_setting_trade" and odd["trades"] == 2 and odd["volume"] == 83
    contingent = classify_minute(_trades([(t0, 1, "@I"), (t0, 100, ["@", "7", "V"])]))
    assert contingent["minute_class"] == "no_price_setting_trade"       # a round lot that can't set the price
    assert classify_minute(_trades([]))["minute_class"] == "no_trades"
    priced = classify_minute(_trades([(t0, 1, "@I"), (t0, 200, ["@"])]))
    assert priced["minute_class"] == "unexplained_missing_bar"
    official = classify_minute(_trades([(t0, 5, "@I"), (t0, 500, ["M"])]))
    assert official["volume"] == 5                                       # M, Q and 9 don't count in volume


def test_verify_shortfalls_classifies_sessions_and_resumes(tmp_path, cal):
    from trading_system.data.coverage_verify import verify_shortfalls
    o1, o2 = cal.bounds("2026-11-23").open, cal.bounds("2026-11-24").open
    report = pd.DataFrame([
        {"symbol": "AAA", "session": "2026-11-23", "year": 2026, "expected_regular": 390, "present_regular": 387,
         "coverage": 0.9923, "status": "provider_gap_likely", "missing_offsets": "10 11 50"},
        {"symbol": "BBB", "session": "2026-11-24", "year": 2026, "expected_regular": 390, "present_regular": 388,
         "coverage": 0.9949, "status": "possible_halt", "missing_offsets": "22 23"},
        {"symbol": "CCC", "session": "2026-11-24", "year": 2026, "expected_regular": 390, "present_regular": 390,
         "coverage": 1.0, "status": "complete", "missing_offsets": ""},
    ])
    calls = []

    def fetch(symbol, start, end):
        calls.append((symbol, start, end))
        if symbol == "AAA":   # odd lots in every missing minute
            return _trades([(start + pd.Timedelta(seconds=60 * k + 5), 7, "@I")
                            for k in range(int((end - start).total_seconds() // 60))])
        return _trades([(o2 + pd.Timedelta(minutes=22, seconds=30), 2, "@I")])   # minute 23 has no trades
    ck = tmp_path / "ck.jsonl"
    v = verify_shortfalls(report, fetch, cal, checkpoint=ck)
    assert [(c[0], c[1], c[2]) for c in calls] == [
        ("AAA", o1 + pd.Timedelta(minutes=10), o1 + pd.Timedelta(minutes=12)),     # one request per block
        ("AAA", o1 + pd.Timedelta(minutes=50), o1 + pd.Timedelta(minutes=51)),
        ("BBB", o2 + pd.Timedelta(minutes=22), o2 + pd.Timedelta(minutes=24))]
    assert len(v.minutes) == 5 and v.minutes.iloc[0]["minute_et"] == "09:40"
    s = v.sessions.set_index("symbol")
    assert s.loc["AAA", "verified_class"] == "inactivity_no_price_setting_trade"
    assert s.loc["AAA", "barless_volume"] == 21
    assert s.loc["BBB", "verified_class"] == "no_trades_provider_gap_or_halt"
    assert "CCC" not in s.index
    calls.clear()
    again = verify_shortfalls(report, fetch, cal, checkpoint=ck)     # resumes from the checkpoint
    assert calls == [] and again.sessions.equals(v.sessions)


def test_fetch_trades_reads_sdk_trades_and_respects_the_delay(cal):
    from types import SimpleNamespace

    class Client:
        def __init__(self):
            self.requests = []

        def get_stock_trades(self, request):
            self.requests.append(request)
            t = SimpleNamespace(timestamp=datetime(2021, 11, 24, 16, 49, 10, tzinfo=UTC), price=2900.5, size=3,
                                conditions=["@", "I"], exchange="V")
            return SimpleNamespace(data={"GOOGL": [t]})
    client = Client()
    p = AlpacaBarsProvider(feed="sip", calendar=cal, client=client)
    out = p.fetch_trades("GOOGL", datetime(2021, 11, 24, 16, 49, tzinfo=UTC), datetime(2021, 11, 24, 16, 50, tzinfo=UTC))
    assert out.iloc[0]["conditions"] == ("@", "I") and out.iloc[0]["size"] == 3
    now = datetime.now(UTC)
    assert p.fetch_trades("GOOGL", now - timedelta(minutes=5), now).empty    # inside the delayed window
    assert len(client.requests) == 1
