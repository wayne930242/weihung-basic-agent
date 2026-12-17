export const title='Live handoff';
export function state(v){
 const active=v.phase==='active';
 const label=active?`第 ${Number(v.owner)+1} 位主代理指揮`:
  v.phase==='offered'?'已準備移交':v.phase==='recover'?'重新核對':v.receipts.length?'已收到簽收':Object.values(v.custody).some(n=>n===v.attempt)?'接班者已認領':'等待接班者認領';
 const status=v.pending.length?'回報待收':v.applied.length?'回報已處理':v.published.length?'回報遺失':'子代理工作中';
 return {指揮權:label,子代理:status};
}
export const step=(name,from,to)=>name==='Next'&&from.receipts.length<to.receipts.length?'核對簽收':({Prepare:'暫停下令',Withdraw:'撤回',Replace:'換工作階段',Claim:'認領',Acknowledge:'核對簽收',Activate:'開始指揮',Interrupt:'中斷',Recover:'接續交接',OldReturns:'前任再上線',Publish:'送來回報',Consume:'處理回報',Redeliver:'重送',StaleReceipt:'舊簽收送達',Finish:'結束'})[name]||name;
