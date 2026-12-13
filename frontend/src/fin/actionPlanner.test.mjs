import assert from 'node:assert/strict';
import { planFinAction } from './actionPlanner.js';
let passed=0;
function expect(name, fn) { fn(); passed++; console.log('PASS',name); }
const docs=[{document_id:'M',company_name:'Mercedes-Benz',filename:'Mercedes_2025.pdf'},
 {document_id:'B',company_name:'BMW',filename:'BMW_2025.pdf'}];
expect('Chart BMW revenue growth FY2023-FY2025',()=>{
 const a=planFinAction('Graph BMW revenue growth FY2023–FY2025',{documents:docs,selectedDocumentId:'M'});
 assert.equal(a.action_type,'create_chart'); assert.equal(a.document_id,'B'); assert.equal(a.growth,true);
 assert.deepEqual(a.years,[2023,2024,2025]);
});
expect('Missing metric prompts clarification, never ROE',()=>{
 const a=planFinAction('Graph BMW growth',{documents:docs,selectedDocumentId:'M'});
 assert.match(a.clarification,/which financial metric/i);
});
expect('KPI selection enables anaphoric chart command',()=>{
 const a=planFinAction('Chart this',{documents:docs,selectedDocumentId:'M',selectedFinMetric:{metric:'Gross margin'}});
 assert.equal(a.metric_id,'gross_margin');
});
expect('Selected Only cannot silently pull another report',()=>{
 const a=planFinAction('Graph BMW revenue',{documents:docs,selectedDocumentId:'M',questionScope:'CURRENT'});
 assert.match(a.clarification,/Selected Only/);
});
expect('Financial table follow-up preserves metric',()=>{
 const a=planFinAction('Make that a table',{documents:docs,selectedDocumentId:'M',previousArtifact:{payload:{metricId:'revenue'},documentIds:['M']}});
 assert.equal(a.action_type,'create_table');assert.equal(a.metric_id,'revenue');
});
expect('Gold typo does not become chart action',()=>{
 assert.equal(planFinAction('What is the rate og gold?',{documents:docs}),null);
});
expect('Chart with unknown source does not invent figures',()=>{
 const a=planFinAction('Chart revenue FY2023-FY2025',{});
 assert.match(a.clarification,/Choose or upload/);
});
console.log(JSON.stringify({type:'Node pure planner tests',passed}));
expect('Explaining an existing chart never creates an artifact',()=>{
 for(const query of ['Explain this chart','What caused the largest change in this chart?','Explain the biggest revenue decline visible in the chart I just created.'])
  assert.equal(planFinAction(query,{documents:docs,selectedDocumentId:'M',selectedFinMetric:{metric:'Gross margin'}}),null);
});
expect('Fiscal range written with to includes the intervening year',()=>{
 const a=planFinAction('Create a line chart showing Mercedes revenue from FY2023 to FY2025',{documents:docs});
 assert.deepEqual(a.years,[2023,2024,2025]);
});
const prior={artifactId:'FIN-owned',documentIds:['M'],payload:{metricId:'gross_margin',data:[]}};
expect('Bar conversion targets the existing owned artifact',()=>{
 const a=planFinAction('Convert this into a bar chart and display the year-over-year growth percentages.',{previousArtifact:prior,selectedDocumentId:'M'});
 assert.equal(a.action_type,'set_chart_type');assert.equal(a.artifact_id,'FIN-owned');assert.equal(a.chart_kind,'bar');assert.equal(a.show_growth,true);
});
expect('Pin and title are mutations, never chart creation',()=>{
 const a=planFinAction('Pin this chart to my Dashboard and name it "Margin Review".',{previousArtifact:prior,selectedDocumentId:'M'});
 assert.equal(a.action_type,'pin_dashboard_widget');assert.equal(a.title,'Margin Review');assert.equal(a.artifact_id,'FIN-owned');
});
expect('Conversion cannot escape Selected Only',()=>{
 assert.match(planFinAction('Change this to a bar chart',{previousArtifact:prior,selectedDocumentId:'B',questionScope:'CURRENT'}).clarification,/Selected Only/);
});
expect('Three-year KPI request carries an explicit period count',()=>{
 const a=planFinAction('Create a three-year trend chart for this KPI',{documents:docs,selectedDocumentId:'M',selectedFinMetric:{metric:'Gross margin'}});
 assert.equal(a.period_count,3);assert.equal(a.metric_id,'gross_margin');
});
expect('Multi-company charts carry all named sources',()=>{
 const a=planFinAction('Create a comparison chart of BMW and Mercedes revenues for FY2023-FY2025',{documents:docs});
 assert.equal(a.action_type,'create_chart'); assert.deepEqual(a.document_ids,['M','B']);
});
console.log(JSON.stringify({type:'Node planner including acceptance regressions',passed}));

expect('Comparison follow-up retains structured operation, periods and sources',()=>{
 const a=planFinAction('Create a chart for that comparison',{documents:docs,selectedDocumentId:'M',financialContext:{metric_ids:['revenue_growth'],document_ids:['B','M'],years:[2024,2025]}});
 assert.equal(a.growth,true);assert.deepEqual(a.document_ids,['B','M']);assert.deepEqual(a.years,[2024,2025]);
});
expect('Non-fixture company names resolve without hardcoded brands',()=>{
 const a=planFinAction('Create a bar chart comparing Northstar and Alpine revenues FY2024 to FY2025',{documents:[{document_id:'N',company_name:'Northstar Motors'},{document_id:'A',company_name:'Alpine Group'}]});
 assert.deepEqual(a.document_ids,['N','A']);assert.equal(a.chart_kind,'bar');
});
expect('Selected Only rejects a contextual comparison',()=>{
 const a=planFinAction('Chart that comparison',{documents:docs,selectedDocumentId:'M',questionScope:'CURRENT',financialContext:{metric_ids:['revenue_growth'],document_ids:['M','B'],years:[2024,2025]}});
 assert.match(a.clarification,/Selected Only/);
});
console.log(JSON.stringify({type:'Node planner final total',passed}));

expect('Multi-metric table never silently selects one of three requested metrics',()=>{
 const a=planFinAction("Show Mercedes-Benz's FY2025 revenue, EBIT and net profit in a table.",{documents:docs});
 assert.equal(a.action_type,'create_table');assert.deepEqual(a.metric_ids,['revenue','ebit','net_income']);assert.deepEqual(a.years,[2025]);
});
expect('Different chart metrics require an explicit decision instead of silent substitution',()=>{
 assert.match(planFinAction('Create a revenue and gross margin chart for BMW',{documents:docs}).clarification,/one metric/);
});
console.log(JSON.stringify({type:'Node planner complete total',passed}));

expect('Recreating a saved growth chart retains the growth operation',()=>{
 const a=planFinAction('Show that comparison as a chart.',{documents:docs,selectedDocumentId:'M',previousArtifact:{payload:{metricId:'revenue',growth:true},documentIds:['M','B']},financialContext:{metric_ids:['revenue_growth'],document_ids:['M','B'],years:[2024,2025]}});
 assert.equal(a.growth,true);assert.deepEqual(a.document_ids,['M','B']);assert.deepEqual(a.years,[2024,2025]);
});
expect('Share-price chart goes to chat, not a report-metric artifact',()=>{
 assert.equal(planFinAction('Show me the chart that explains the ups and downs of TMPV shares',{documents:docs,selectedDocumentId:'M'}),null);
 assert.equal(planFinAction('Chart HDFC Bank share price over a year',{documents:docs,selectedDocumentId:'M'}),null);
 assert.equal(planFinAction('Graph BMW revenue growth FY2023-FY2025',{documents:docs,selectedDocumentId:'M'}).action_type,'create_chart');
});
console.log(JSON.stringify({type:'Node planner total including saved growth context',passed}));

{
  // Market charts/tables are chat answers, not report-metric artifacts (live run 2026-11-12).
  assert.equal(planFinAction('Show Sensex chart', {}), null);
  assert.equal(planFinAction('show that as a table', {}), null);
  assert.equal(planFinAction('Make a chart of daily closing figures for Nifty', {}), null);
  console.log('Market chart requests stay in chat: 3 assertions passed');
}
