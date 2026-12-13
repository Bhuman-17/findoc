import { Component } from 'react';

// v1.4.1: last line of defence. An uncaught render error used to unmount React and leave a blank navy screen;
// now the user sees a short message and a Reload button. No extra DOM when nothing fails.
export default class AppErrorBoundary extends Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error) { if (typeof console !== 'undefined') console.error('FinDoc error:', error?.message || error); }
  render() {
    if (!this.state.failed) return this.props.children;
    return <div role="alert" style={{ minHeight: '100dvh', display: 'grid', placeItems: 'center', background: '#070D1A', color: '#F1F5FB',
      fontFamily: 'Inter, system-ui, sans-serif', padding: 24, textAlign: 'center' }}>
      <div><p style={{ fontSize: 18, fontWeight: 600, margin: '0 0 16px' }}>Something went wrong</p>
        <button type="button" onClick={() => window.location.reload()} style={{ minHeight: 44, padding: '0 22px', border: 0, borderRadius: 22,
          background: '#2DD4BF', color: '#062420', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>Reload</button></div>
    </div>;
  }
}
