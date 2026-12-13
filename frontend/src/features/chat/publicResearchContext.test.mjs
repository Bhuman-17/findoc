import assert from 'node:assert/strict';
import {publicResearchFollowup as followup} from './publicResearchContext.mjs';
const turns=[{role:'assistant',payload:{audit:{scope_mode:'AUTO',public_symbols:['SUZLON']}}}];
for(const q of ['How has its financial performance changed over three years?','What are the important risks?','Compare it with Tata Power','Show a chart','What is the latest news affecting these companies?','Summarize everything for an investment committee']) assert.equal(followup(q,turns,'AUTO'),true,q);
for(const q of ['Analyze only the uploaded report','Invest in this stock','Pause my strategy']) assert.equal(followup(q,turns,'AUTO'),false,q);
assert.equal(followup('Show a chart',turns,'CURRENT'),false);
assert.equal(followup('Show a chart',[...turns,{role:'assistant',payload:{audit:{scope_mode:'CURRENT'}}}],'AUTO'),false);
assert.equal(followup('Show a chart',[],'AUTO'),false);
console.log('Public research continuity: 12 assertions passed');
// Broad financial news must reach the server's scope/security gates, including
// restricted scopes where the server returns an explicit source-setting notice.
assert.equal(followup('enable websearch and tell global financial news',[],'AUTO'),true);
assert.equal(followup('Jio ipo statusnews',[],'AUTO'),true);
assert.equal(followup('global financial news',[],'CURRENT'),true);
assert.equal(followup('news using only the uploaded report',[],'AUTO'),false);
