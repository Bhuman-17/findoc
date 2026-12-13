import assert from 'node:assert/strict';
import {boardCandidate,issuerChoices,boardFailureMessage} from './boardRouting.mjs';
import {boardFollowupCandidate} from './boardRouting.mjs';
for(const prompt of ['50000 in jio for 5 years','500000 implemented in jIO IPO what will scenario after 5 years shall i do it?','Evaluate Mercedes-Benz and BMW as long-term investments','What is the Tata Steel stock quote?'])assert.equal(boardCandidate(prompt,null),true,prompt);
for(const prompt of ['Show the revenue chart','What was EBIT in FY2025?','What is the debt ratio?'])assert.equal(boardCandidate(prompt,null),false,prompt);
assert.equal(boardCandidate('Make it more conservative',{}),true);
assert.equal(boardCandidate('Make it more conservative',null),false);
for(const prompt of ['Show me the tools used by each agent','Resume my investment analysis','Continue my saved analysis','Analyze BMW fundamentals using the annual report'])assert.equal(boardCandidate(prompt,{}),true,prompt);
assert.equal(boardCandidate('Complete the analysis using only permitted uploaded information.',{}),true);
assert.equal(boardCandidate('What was revenue in FY2025?',{}),false);
console.log('Investment routing: 15 assertions passed');

const choices=issuerChoices('50000 in jio for 5 years',{investment:true,clarification:'Jio Platforms or JIOFIN?'});
assert.deepEqual(choices.map(c=>c.prompt),['50000 in Jio IPO for 5 years','50000 in Jio Financial Services for 5 years']);
assert.equal(issuerChoices('50000 in jio for 5 years',{investment:true,clarification:'Selected Only excludes external sources.'}).length,0);
console.log('Issuer choice: 2 assertions passed; original amount/period preserved');

assert.equal(boardCandidate('Reassess the recommendation after assuming a 20% reduction in automotive demand.',{run_id:'owned'}),true);

for (const prompt of ['Explain this in simple words','What does this mean?','Summarize my investment plan']) assert.equal(boardCandidate(prompt,{run_id:'owned'}),true,prompt);
assert.equal(boardCandidate('What does this mean?',null),false);
console.log('Saved summary follow-ups: 4 assertions passed');

assert.match(boardFailureMessage({status:503},'intent'),/No evaluation was started/);
assert.match(boardFailureMessage({status:503},'start'),/Check Strategy history/);
assert.match(boardFailureMessage(new TypeError('Failed to fetch'),'intent'),/question is valid/);
assert.match(boardFailureMessage({status:422,message:'Choose a permitted period'}),/Choose a permitted period/);
console.log('Investment recovery messages: 4 assertions passed');

assert.equal(boardCandidate('Evaluate BMW using only the uploaded Mercedes-Benz report.',{run_id:'owned'}),true);
assert.equal(boardCandidate('Explain this in simple words. What did you find and what is uncertain?',{run_id:'owned'}),true);
console.log('Contextual report evaluation and compound explanation: 2 assertions passed');

for(const query of ['SIP','I have 50000 rupess to invest in SIP please suggest','Suggest mutual funds for my monthly budget'])assert.equal(boardCandidate(query,null),true,query);

// Phase 1: new questions are routed by the backend; only open-strategy requests go straight to the Board.
const run={run_id:'r1'};
assert.equal(boardFollowupCandidate('Should I invest 10 lakh in banks?',null),false);
assert.equal(boardFollowupCandidate('What is Zomato share price?',run),false);
assert.equal(boardFollowupCandidate('Parag Parikh mutual fund returns',run),false);
assert.equal(boardFollowupCandidate('pause it',run),true);
assert.equal(boardFollowupCandidate('show me the saved strategy',run),true);
assert.equal(boardFollowupCandidate('make it more conservative',run),true);
assert.equal(boardFollowupCandidate('pause it',null),false);
console.log('Board follow-up routing: 7 assertions passed');
