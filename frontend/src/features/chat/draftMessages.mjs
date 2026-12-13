/**
 * Live draft text for Ask FinDoc streaming.
 *
 * The backend streams redacted partial text as {type:'draft', delta} or
 * {type:'draft', text, reset:true}. It is shown as an unverified draft and is
 * always replaced by the verified final answer (or removed on error).
 * Pure functions over the messages array, so they work with React setState
 * updaters and are testable with node.
 */

export function applyDraft(messages, draftId, event) {
  const index = messages.findIndex(m => m.draftId === draftId);
  if (event?.restate) {
    // 2.6: the restatement is shown above the streamed answer, never mixed into its text.
    const restatement = String(event.text || '').trim();
    if (!restatement) return messages;
    if (index < 0) return [...messages, { role: 'assistant', content: '', restatement, draft: true, draftId }];
    const next = messages.slice();
    next[index] = { ...messages[index], restatement };
    return next;
  }
  if (index < 0) {
    const text = event.reset ? (event.text || '') : (event.delta || '');
    if (!text) return messages;
    return [...messages, { role: 'assistant', content: text, draft: true, draftId }];
  }
  const current = messages[index];
  const content = event.reset ? (event.text || '') : current.content + (event.delta || '');
  if (content === current.content) return messages;
  const next = messages.slice();
  next[index] = { ...current, content };
  return next;
}

/** Replace the draft with the verified message, or append if no draft was shown. */
export function finalizeDraft(messages, draftId, finalMessage) {
  const index = messages.findIndex(m => m.draftId === draftId);
  if (index < 0) return [...messages, finalMessage];
  const next = messages.slice();
  next[index] = finalMessage;
  return next;
}

/** Drop an unverified draft (stream failed); its text must not look like an answer. */
export function discardDraft(messages, draftId) {
  return messages.some(m => m.draftId === draftId) ? messages.filter(m => m.draftId !== draftId) : messages;
}
