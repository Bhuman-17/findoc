import { useEffect, useState } from 'react';
import { getUserMemory, deleteUserMemory, clearUserMemory } from '../../services/api';

// `open`: Mobile v3 shows this panel already expanded inside a bottom sheet (opened from the composer's + menu).
export default function UserMemoryPanel({ open = false }) {
  const [data,setData]=useState(null), [error,setError]=useState(''), [busy,setBusy]=useState(false);
  const refresh=()=>getUserMemory().then(value=>{setData(value);setError('');}).catch(()=>setError('Saved preferences could not be loaded.'));
  useEffect(()=>{ refresh(); },[]);
  const remove=async id=>{
    if (id==null && !window.confirm('Clear all saved preferences? Your conversation history will remain available.')) return;
    setBusy(true);setError('');
    try { await (id==null?clearUserMemory():deleteUserMemory(id));await refresh(); }
    catch { setError('The preference could not be removed. Please retry.'); }
    finally { setBusy(false); }
  };
  return <details className="v1-card" open={open || undefined} onToggle={e=>{if(e.currentTarget.open)refresh();}}>
    <summary>What FinDoc remembers</summary>
    <p>Stable finance preferences you share can be used in future chats. You control what stays saved.</p>
    {error&&<p role="alert">{error}</p>}
    {!data?<p role="status">Loading saved preferences…</p>:!data.available?<p>Memory is unavailable. Preferences will not be saved right now.</p>:<>
      {data.items.length?<ul>{data.items.map(item=><li key={item.id}><strong>{item.key.replaceAll('_',' ')}:</strong> {item.value} <button disabled={busy} onClick={()=>remove(item.id)}>Delete</button></li>)}</ul>:<p>No saved preferences.</p>}
      <button disabled={busy||!data.items.length} onClick={()=>remove(null)}>Clear all saved preferences</button>
    </>}
  </details>;
}
