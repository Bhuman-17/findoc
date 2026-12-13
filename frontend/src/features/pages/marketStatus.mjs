const dateFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata', weekday: 'short', day: '2-digit', month: 'short', year: 'numeric',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

export function marketHeader(data) {
  if (!data) return '';
  const closed = !(data.market_status?.open ?? data.market_open);
  const stamp = closed ? data.market_status?.last_close : data.cards?.[0]?.as_of;
  const date = stamp ? new Date(stamp) : null;
  if (!date || !Number.isFinite(date.getTime())) return closed ? 'Last close unavailable · market closed' : 'Price time unavailable';
  const parts = Object.fromEntries(dateFormat.formatToParts(date).map(p => [p.type, p.value]));
  const time = `${parts.hour}:${parts.minute} IST`;
  return closed
    ? `Last close ${parts.weekday} ${parts.day} ${parts.month} ${parts.year}, ${time} · market closed`
    : `Updated ${time} · NSE/BSE`;
}

export function refreshFeedback({ loading, checkedAt, status, error, now = Date.now() }) {
  const minutes = Math.max(0, Math.floor((now - checkedAt) / 60000));
  return {
    spinning: loading, disabled: loading,
    text: error ? '' : loading ? 'Checking…' : checkedAt == null ? '' : minutes < 1 ? 'Checked just now' : `Checked ${minutes} min ago`,
    closedNote: !error && !loading && checkedAt != null && status?.open === false ? 'no new prices — market closed' : '',
    cachedNote: !error && !loading && checkedAt != null && status?.cached ? 'Prices refresh every 60 s' : '',
  };
}
