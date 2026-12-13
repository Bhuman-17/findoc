import { Component } from 'react';

// v1.4.1: a chart that throws (tooltip, axis or label formatter) shows "Chart unavailable" in its own box;
// the rest of the answer stays on screen. No extra DOM when nothing fails.
export default class ChartBoundary extends Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error) { if (typeof console !== 'undefined') console.warn('Chart unavailable:', error?.message || error); }
  render() {
    if (!this.state.failed) return this.props.children;
    return <div className="chart-unavailable" role="status" style={{ minHeight: Math.min(this.props.height || 120, 160), display: 'grid', placeItems: 'center',
      color: 'var(--a-muted, #93A3BD)', fontSize: 14 }}>Chart unavailable</div>;
  }
}
