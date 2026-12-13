import {useMemo,useRef,useState} from 'react';
import {Search,Trash2,Pencil} from 'lucide-react';
import {renameConversation} from '../../services/api';
import {groupConversations} from './designV2.mjs';

// Design v2 sidebar (p17): "Search chats" stays outside the scrolling list; Recent is grouped
// Today / Yesterday / Last 7 days / Older. Titles use the full row (ellipsis at the end, full title
// in the tooltip); rename/delete overlay the row on hover or focus. Up/Down move, Enter opens.
export default function ConversationHistory({conversations,activeId,onOpen,onDelete,onRefresh}) {
  const [search,setSearch]=useState('');
  const [editing,setEditing]=useState(null);
  const [title,setTitle]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const listRef=useRef(null);
  const groups=useMemo(()=>groupConversations(conversations.filter(c=>c.title.toLowerCase().includes(search.trim().toLowerCase()))),[conversations,search]);
  const save=async()=>{
    if(!title.trim()||busy)return;
    setBusy(true);setError('');
    try{await renameConversation(editing,title.trim());setEditing(null);await onRefresh();}
    catch(e){setError(e.message||'Could not rename this chat.');}
    finally{setBusy(false);}
  };
  const move=(e)=>{
    if(e.key!=='ArrowDown'&&e.key!=='ArrowUp')return;
    const items=[...(listRef.current?.querySelectorAll('button.conversation')||[])];
    if(!items.length)return;
    e.preventDefault();
    const at=items.indexOf(document.activeElement);
    const next=e.key==='ArrowDown'?Math.min(items.length-1,at+1):Math.max(0,at<0?0:at-1);
    items[next].focus();
  };
  return <div className="conversation-history">
    <label className="chat-search"><Search size={14} aria-hidden="true"/><input type="search" aria-label="Search chats" placeholder="Search chats" value={search} onChange={e=>setSearch(e.target.value)} onKeyDown={e=>{if(e.key==='ArrowDown'){e.preventDefault();listRef.current?.querySelector('button.conversation')?.focus();}}}/></label>
    {error&&<p role="alert">{error}</p>}
    <div className="conversation-list" aria-label="Recent chats" ref={listRef} onKeyDown={move}>
      {!groups.length&&<div className="muted-empty">{search?'No matching chats.':'No chats yet.'}</div>}
      {groups.map(g=><div className="conversation-group" key={g.label} role="group" aria-label={g.label}>
        <div className="conversation-group-label">{g.label}</div>
        {g.items.map(c=><div className={`conversation-history-row${activeId===c.conversation_id?' active':''}`} key={c.conversation_id}>
          {editing===c.conversation_id?<div className="conversation-title-edit"><input aria-label="Chat title" maxLength={160} value={title} autoFocus onChange={e=>setTitle(e.target.value)} onKeyDown={e=>{if(e.key==='Enter')save();if(e.key==='Escape')setEditing(null)}}/><button disabled={busy||!title.trim()} onClick={save}>Save</button><button disabled={busy} onClick={()=>setEditing(null)}>Cancel</button></div>:<>
            <button className={`conversation ${activeId===c.conversation_id?'active':''}`} aria-current={activeId===c.conversation_id?'page':undefined} onClick={()=>onOpen(c.conversation_id)} title={c.title}><span>{c.title}</span></button>
            <span className="conversation-controls">
              <button className="conversation-control" aria-label={`Rename ${c.title}`} title="Rename" onClick={()=>{setEditing(c.conversation_id);setTitle(c.title);setError('')}}><Pencil size={13}/></button>
              <button className="conversation-control" aria-label={`Delete chat ${c.title}`} title="Delete" onClick={e=>onDelete(e,c.conversation_id)}><Trash2 size={13}/></button>
            </span>
          </>}
        </div>)}
      </div>)}
    </div>
  </div>;
}
