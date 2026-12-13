/** Source identity is part of every dashboard snapshot, including the sample workspace. */
export const dashboardSourceKey=source=>JSON.stringify([source.account||'',source.documentId||'',Number(source.year)]);
export const dashboardForSource=(snapshot,source)=>snapshot?.key===dashboardSourceKey(source)?snapshot.value:null;
export function createDashboardLoader(fetchDashboard,publish,isCurrent) {
  const pending=new Map();
  return source=>{
    const key=dashboardSourceKey(source);
    if(pending.has(key))return pending.get(key);
    const task=Promise.resolve().then(()=>fetchDashboard(source)).then(value=>{
      if(isCurrent(key))publish({key,value});
      return value;
    }).finally(()=>pending.delete(key));
    pending.set(key,task);return task;
  };
}
