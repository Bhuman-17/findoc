import assert from 'node:assert/strict';
import {sourceLocation} from './sourceLocation.mjs';
import {checkFile,ACCEPT_ATTR} from '../upload/uploadSteps.mjs';
assert.equal(sourceLocation({sheet_name:'North',row_start:2,row_end:81}),'Sheet North · rows 2–81');
assert.equal(sourceLocation({source_kind:'image',page_number:1}),'Image');
assert.equal(sourceLocation({page_number:4,table_id:'p4-t2'}),'Page 4 · table p4-t2');
for (const ext of ['png','jpg','jpeg','webp']) {
  assert.equal(checkFile({name:`chart.${ext}`,size:100}),null);
  assert(ACCEPT_ATTR.includes(`.${ext}`));
}
assert(checkFile({name:'program.exe',size:100}));
