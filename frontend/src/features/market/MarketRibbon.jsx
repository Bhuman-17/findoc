// Static market strip for Markets & news (design v2): index prices with their day change, no
// scrolling ticker and no repeated items. Headlines live in "Top stories", not in the strip.
export function MarketRibbon({ data }) {
  const items = (data?.items || []).filter(x => x.available !== false && x.price != null);
  if (!items.length) return null;
  return <div className="market-strip" aria-label="Markets today">
    {items.map(x => {
      const pct = x.change_pct != null ? Number(x.change_pct) : null;
      return <span key={x.symbol || x.label} className="market-strip-item">
        <b>{x.label || x.symbol}</b>
        <span>{Number(x.price).toLocaleString('en-IN', { maximumFractionDigits: 2 })}</span>
        {pct != null && Number.isFinite(pct) && <em className={pct >= 0 ? 'up' : 'down'}>{pct >= 0 ? '+' : ''}{pct.toFixed(2)}%</em>}
      </span>;
    })}
  </div>;
}

export default MarketRibbon;
