import {evidenceStatus} from '../features/chat/answerPresentation.js';
import {friendlyStatus} from '../features/chat/answerText.mjs';
const stages={
  greeting:['greeting','Welcome back'],
  guardrails:['thinking','Checking request'],routing:['thinking','Choosing sources'],thinking:['thinking','Thinking'],
  retrieval:['reading','Reading reports'],reading:['reading','Reading reports'],searching:['searching','Searching'],mcp:['searching','Checking market sources'],
  sql:['calculating','Calculating'],calculation:['calculating','Calculating'],calculating:['calculating','Calculating'],
  comparing:['comparing','Comparing'],focused:['focused','Combining evidence'],verifying:['verifying','Verifying'],evaluation:['verifying','Evaluating evidence'],
  conversation:['thinking','Preparing response'],uploaded:['reading','Upload received'],parsing:['reading','Reading document'],
  vector:['focused','Indexing document'],structured:['calculating','Extracting metrics'],working:['determined','Working'],
  refining:['skeptical','Refining the evidence'],
  listening:['listening','Listening'],speaking:['speaking','Speaking'],
};
export const moodForStage=stage=>(stages[String(stage).toLowerCase()]||['thinking'])[0];
export function resultOutcome(payload) {
  const check=evidenceStatus(payload);
  let mood=check.tone==='error'?'error':check.tone==='success'?'confident':check.tone==='warning'?'cautious':'neutral';
  if (payload?.route==='CHAT') mood=check.label==='Clarification needed'?'curious':'neutral';
  if (payload?.route==='ACTION' && payload.artifact?.artifactId) mood='happy';
  if (payload?.audit?.limitations?.length || check.label==='Supporting evidence unavailable' || check.label==='Market source unavailable') mood='unable_to_find';
  // Front-door answers: Fin waves at greetings and looks pleased with sourced answers (release 9).
  const agent=payload?.audit?.agent;
  if (agent) {
    const friendly=friendlyStatus(payload);
    const types=new Set((payload.citations||[]).map(c=>c.source_type));
    if (agent.answer_kind==='conversation') return {mood:'greeting',label:'Hello!',caption:'Ask me about a stock, a fund, the news or your documents.'};
    if (mood!=='error' && mood!=='unable_to_find') mood=(types.has('CALCULATION')||types.has('PORTFOLIO_REVIEW'))?'confident':'happy';
    return {mood,label:friendly?.label||'Answer ready',caption:'Answer ready. Sources are shown under it.'};
  }
  return {mood,label:check.label,caption:check.tone==='success'?'Completed with source links and recorded checks.':check.label};
}
export const moodForResult=payload=>resultOutcome(payload).mood;
export const initialFinState={operations:{},sequence:0};
/** Correlate every update with its operation; delayed callbacks cannot replace newer work. */
export function finReducer(state,event) {
  const current=state.operations[event.channel];
  if(event.type==='begin') {
    return {sequence:state.sequence+1,operations:{...state.operations,[event.channel]:{id:event.id,channel:event.channel,stage:event.stage||'thinking',caption:event.caption||'',active:true,sequence:state.sequence+1}}};
  }
  if(!current || current.id!==event.id) return state;
  if(event.type==='step' && current.active) return {...state,operations:{...state.operations,[event.channel]:{...current,stage:event.stage,caption:event.caption||''}}};
  if(event.type==='finish' && current.active) return {sequence:state.sequence+1,operations:{...state.operations,[event.channel]:{...current,active:false,outcome:event.outcome||{mood:'neutral',label:'Completed'},sequence:state.sequence+1}}};
  if(event.type==='release' && !current.active) {
    const operations={...state.operations};delete operations[event.channel];return {...state,operations};
  }
  return state;
}
const priority={speech:100,microphone:90,query:80,board:75,comparison:70,research:60,ingestion:50,crew:40};
export function selectFinActivity(state) {
  const operations=Object.values(state.operations), active=operations.filter(op=>op.active);
  const op=(active.length?active.sort((a,b)=>(priority[b.channel]||10)-(priority[a.channel]||10)||b.sequence-a.sequence):operations.sort((a,b)=>b.sequence-a.sequence))[0];
  if(!op) return {mood:'idle',label:'Ready',caption:'Ask about a report, a calculation or your next research step.',active:false};
  if(!op.active) return {...op,...op.outcome};
  const [mood,label]=stages[op.stage]||['thinking','Working'];
  return {...op,mood,label};
}
