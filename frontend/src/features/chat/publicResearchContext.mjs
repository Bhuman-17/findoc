/** Avoid routing public-company follow-ups into an unrelated selected PDF/old Board. */
export function publicResearchFollowup(query, messages, scopeMode) {
  // Candidate routing only; the backend enforces source scope and tool policy.
  if(/\b(?:news|headlines?|websearch|web\s*search|statusnews|iponews)\b/i.test(query)&&!/\b(?:buy|sell|invest\w*|recommend\w*|rebalance|allocat\w*|portfolio|uploaded|attached)\b/i.test(query))return true;
  if(/\b(?:historical|weekly)\b/i.test(query)&&/\bportfolio\b/i.test(query)&&/\b(?:risk|var|volatility|shortfall)\b/i.test(query)&&/%/.test(query)&&!/\b(?:buy|sell|invest\w*|rebalance|allocat\w*|recommend\w*)\b/i.test(query))return true;
  const intent=query.replace(/\binvestment committee\b/ig,'committee');
  const previous=[...messages].reverse().find(m=>m.role==='assistant')?.payload?.audit;
  if(scopeMode==='AUTO' && previous?.research_kind==='saved-local-analytics' && !/\b(?:uploaded|attached|using only|selected report|invest\w*|buy|sell|rebalance|allocat\w*|strategy|resume|pause)\b/i.test(intent) && /\b(?:explain|summari[sz]e|assumptions?|sensitivity|chart|graph|this|that)\b/i.test(query))return true;
  if(scopeMode !== 'AUTO' || /\b(?:uploaded|attached|using only|selected report|invest\w*|buy|sell|rebalance|allocat\w*|strategy|portfolio|resume|pause)\b/i.test(intent)) return false;
  const last = [...messages].reverse().find(m=>m.role==='assistant');
  const audit = last?.payload?.audit;
  if(audit?.scope_mode !== 'AUTO' || !audit.public_symbols?.length) return false;
  return /\b(?:its?|their|these companies|both|that company|risks?|chart|graph|news|summari[sz]e|performance|technicals?|indicators?)\b/i.test(query);
}
