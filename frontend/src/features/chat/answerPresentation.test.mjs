import assert from 'node:assert/strict';
import {answerFigures,evidenceStatus} from './answerPresentation.js';
const payload={route:'SQL',audit:{financial_context:{document_ids:['A'],metric_ids:['revenue_growth'],years:[2024,2025]},numeric_verification:{verified:true},citation_verification:{verified:true}},evidence:[
 {metric:'Total Revenue',display_value:'EUR 180mn',period:'FY2025',document_id:'A'},
 {metric:'Revenue Growth',display_value:'-10.00%',period:'FY2024 to FY2025',document_id:'A'},
 {metric:'Revenue Growth',display_value:'99%',period:'FY2024 to FY2025',document_id:'B'},
 {metric:'Revenue Growth',display_value:'11%',period:'FY2022 to FY2023',document_id:'A'}]};
assert.deepEqual(answerFigures(payload).map(x=>x.value),['-10.00%']);
assert.equal(evidenceStatus(payload).tone,'success');
assert.equal(evidenceStatus({...payload,audit:{...payload.audit,numeric_verification:{verified:false}}}).tone,'warning');
assert.equal(evidenceStatus({...payload,audit:{}}).label,'Sources attached · checks incomplete');
assert.equal(evidenceStatus({...payload,audit:{...payload.audit,limitations:['Missing prior year']}}).label,'Missing calculation inputs');
assert.equal(evidenceStatus({route:'ACTION',artifact:{artifactId:'saved'}}).label,'Artifact saved');
assert.equal(evidenceStatus({route:'MCP',audit:{mcp_available:false}}).tone,'warning');
assert.equal(answerFigures({...payload,audit:{}}).length,0);
const withEval=evaluation=>({...payload,citations:[{citation_id:'S1'}],audit:{...payload.audit,evaluation}});
assert.equal(evidenceStatus(withEval({judge_available:false,judge_mode:'background'})).label,'Checks passed');
assert.equal(evidenceStatus(withEval({judge_available:false})).label,'Quality evaluation unavailable');
assert.equal(evidenceStatus({...payload,citations:[],evidence:[],audit:{agent:{answer_kind:'general-knowledge'}}}).label,'General explanation · no live data');
assert.equal(evidenceStatus({...payload,citations:[],evidence:[],audit:{agent:{answer_kind:'conversation'}}}).label,'Ready to help');
console.log('Answer presentation: 11 assertions passed');
