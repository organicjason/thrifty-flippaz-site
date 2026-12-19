import {test} from 'node:test';
import assert from 'node:assert/strict';
import {resumeOneShot} from './workbench_recover.mjs';
test('no model workflow or unknown workflow may query, rerun, or dispatch itself',async()=>{
  for (const workflow of ['guide-improve.yml','deepseek-agent.yml','studio.yml','video-pipeline.yml','ebay-nightly.yml','unknown.yml']) {
    let calls=0;
    const actual=await resumeOneShot(workflow,{api:async()=>{calls++;throw Error('unexpected API call')},env:{GUIDE_AUTOMATION_ENABLED:'true',GUIDE_PAID_RETRIES_AUTHORIZED:'true'}});
    assert.equal(actual.action,'terminal');
    assert.equal(calls,0);
  }
});
