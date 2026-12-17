import {writeFileSync} from 'node:fs';
const guards=['withdraw','identity','all','inbox','dedup','fence','recovery'];
const properties=['OneController','ReceiptMatches','NoPartialControl','NoLoss','NoReplay','CanAdvance'];
for(const name of ['small','family','events',...guards]){
 const small=name==='small',many=name==='events';
 const parts=small?'bundle':many?'controlUnit, jobs':guards.includes(name)?'ledger, jobs':'children, ledger, jobs';
 const events=small||guards.includes(name)?'result':many?'result, question, wake':'result, wake';
 const base=`INIT Init\nNEXT Next\nCONSTANTS\n Limit = ${small?1:2}\n Parts = {${parts}}\n Events = {${events}}\n Faults = ${small?'FALSE':'TRUE'}\n Omit = "${guards.includes(name)?name:'none'}"\n`;
 const check=guards.includes(name)?[{withdraw:'NoPartialControl',identity:'ReceiptMatches',all:'NoPartialControl',inbox:'NoLoss',dedup:'NoReplay',fence:'OneController',recovery:'CanAdvance'}[name]]:properties;
 writeFileSync(`${name}.cfg`,base+'INVARIANTS '+check.join(' ')+'\n');
 if(!guards.includes(name))writeFileSync(`${name}-size.cfg`,base);
}
