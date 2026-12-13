const investmentWords=/\b(sips?|systematic investment plans?|mutual funds?|stocks?|shares?|ipo|quotes?|sectors?|renewables?|invest(?:ment|ments|ing)?|portfolio|rebalanc\w*|allocat\w*|strategy|strategies)\b/i;
const summaryFollowup=/^(?:please\s+)?(?:(?:explain|summari[sz]e|simplify)\s+(?:this|that|it|(?:my|this|the|that)\s+(?:investment plan|investment summary|result|strategy|portfolio|assessment|recommendation))(?:\s+(?:in simple (?:words|terms)|simply|for a beginner))?|what does (?:this|that|it) mean)[.?!]*$/i;
const followupWords=/\b(?:reassess(?:ment)?|more conservative|more aggressive|that strategy|these holdings|this allocation|tasks? completed|tools? used|execution|resume|pause|stop|saved analysis|fundamentals|outlook|complete the analysis)\b/i;
export const boardCandidate=(q,previous)=>investmentWords.test(q)
  || (/\d/.test(q)&&/\b(?:years?|yrs?|months?|mos?)\b/i.test(q))
  || (Boolean(previous)&&((/^(?:please\s+)?(?:evaluate|assess)\b/i.test(q)&&/\b(?:compan(?:y|ies)|reports?|using|based on)\b/i.test(q))||followupWords.test(q)||summaryFollowup.test(q.trim().split(/(?<=[.!?])\s+/,1)[0])));


// New questions are routed by the backend front door (LangGraph + LangChain);
// only requests about an already open strategy go straight to the Board here.
const boardCommandWords=/\b(?:status|pause|resume|stop|delete|remove|rename|compare (?:it|this|these|the) (?:with|to)|show (?:me )?(?:the |my )?(?:saved )?(?:strateg(?:y|ies)|plan|trace|review))\b/i;
export const boardFollowupCandidate=(q,previous)=>Boolean(previous)&&(
  boardCommandWords.test(q)||followupWords.test(q)||summaryFollowup.test(q.trim().split(/(?<=[.!?])\s+/,1)[0])
  ||(/^(?:please\s+)?(?:evaluate|assess)\b/i.test(q)&&/\b(?:compan(?:y|ies)|reports?|using|based on)\b/i.test(q)));

export function issuerChoices(query,intent){
  if(!intent?.investment||!/Jio Platforms/.test(intent.clarification||'')||!/JIOFIN/.test(intent.clarification||'')||!/\bjio\b/i.test(query))return [];
  return [{label:'Jio Platforms / IPO',prompt:query.replace(/\bjio\b/ig,'Jio IPO')},{label:'Jio Financial Services',prompt:query.replace(/\bjio\b/ig,'Jio Financial Services')}];
}


export function boardFailureMessage(error,phase='intent') {
  if(error?.status===401)return 'Your session could not be verified. Your question is kept below; reconnect to your account before retrying.';
  const unavailable=error?.status>=500 || error instanceof TypeError || /network|failed to fetch|service unavailable|timed? out/i.test(error?.message||'');
  if(unavailable){
    return phase==='start'
      ? 'The service did not confirm whether the evaluation started. Check Strategy history before trying again, so you do not create a duplicate. Your question is kept below.'
      : 'Investment research is temporarily unavailable. Your question is valid and is kept below so you can retry. No evaluation was started by this request.';
  }
  return `The investment request could not be completed: ${error?.message||'Check the selected sources and try again.'}`;
}
