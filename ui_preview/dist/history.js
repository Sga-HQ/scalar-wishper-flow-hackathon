// Receipt metadata only: shared-device history never stores names or addresses.
export const HISTORY_KEY='civic-demo-receipts-v1';
export function receiptHistory(value){
 if(!Array.isArray(value))return [];
 return value.filter(row=>row?.simulation===true&&/^DEMO-[A-F0-9]{10}$/.test(row.reference)&&typeof row.created_at==='string'&&row.department&&typeof row.department.en==='string').slice(0,20)
  .map(row=>({reference:row.reference,created_at:row.created_at,department:row.department,simulation:true}));
}
export function addReceipt(rows,intake,now=new Date().toISOString()){
 const receipt=intake?.receipt;
 if(!receipt?.mock_sent||receipt.official_submission!==false||!/^DEMO-[A-F0-9]{10}$/.test(receipt.reference))return receiptHistory(rows);
 return receiptHistory([{reference:receipt.reference,created_at:now,department:receipt.suggested_department?.labels||{en:'Municipal services'},simulation:true},...receiptHistory(rows).filter(row=>row.reference!==receipt.reference)]);
}
